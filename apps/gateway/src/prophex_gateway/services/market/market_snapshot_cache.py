"""REST 行情快照缓存：有效期判据、单飞取证、退避与后台刷新线。"""

from __future__ import annotations

import threading
from collections.abc import Callable
from datetime import datetime
from typing import Any

from prophex_gateway.contracts.generated import MarketDataSource
from prophex_gateway.services.infra.cache_utils import TTLLRUCache
from prophex_gateway.services.infra.clock import SYSTEM_CLOCK, Clock
from prophex_gateway.services.infra.log_service import LogService
from prophex_gateway.services.infra.single_flight import ResolvedValue, SingleFlightGate
from prophex_gateway.services.market.binance_client import BinanceClient, BinanceClientError
from prophex_gateway.services.market.constants import (
    CACHE_TTL,
    SNAPSHOT_REFRESH_INTERVAL_SECONDS,
)
from prophex_gateway.services.market.refresh_backoff import MarketRefreshBackoff


class MarketSnapshotCache:
    """维护 Binance REST 快照与刷新健康状态，供品种、图表和就绪判据读取。"""

    def __init__(
        self,
        *,
        binance_client: BinanceClient | None,
        log_service: LogService | None,
        any_stream_ticker_is_fresh: Callable[[], bool],
        clock: Clock = SYSTEM_CLOCK,
        refresh_interval_seconds: float = SNAPSHOT_REFRESH_INTERVAL_SECONDS,
    ) -> None:
        self._binance_client = binance_client
        self._log_service = log_service
        self._any_stream_ticker_is_fresh = any_stream_ticker_is_fresh
        self._clock = clock
        self._refresh_interval_seconds = refresh_interval_seconds
        # 容器只作单格存放，快照有效期统一由 `cache_expired` 读 `_cache_ts` 判定。
        self._cache: TTLLRUCache[dict[str, Any]] = TTLLRUCache(
            max_size=1, ttl_seconds=float("inf"), clock=clock
        )
        self._cache_ts: float | None = None
        self._last_refresh_error: str | None = None
        shared_backoff = getattr(binance_client, "refresh_backoff", None)
        self._refresh_backoff = (
            shared_backoff
            if isinstance(shared_backoff, MarketRefreshBackoff)
            else MarketRefreshBackoff(clock=clock)
        )
        self._last_live_refresh_at: datetime | None = None
        self._on_refresh_success: Callable[[], None] | None = None
        # 单飞：并发调用方共享同一趟在途上游取证。
        self._refresh_flights = SingleFlightGate[bool]()
        self._refresher_thread: threading.Thread | None = None
        self._stop_refresher_event = threading.Event()

    @property
    def cache_ts(self) -> float | None:
        return self._cache_ts

    @cache_ts.setter
    def cache_ts(self, value: float | None) -> None:
        self._cache_ts = value

    @property
    def refresher_thread(self) -> threading.Thread | None:
        return self._refresher_thread

    def set_refresh_success_listener(self, listener: Callable[[], None] | None) -> None:
        self._on_refresh_success = listener

    def read_snapshot(self) -> dict[str, Any] | None:
        return self._cache.get("__snapshot__")

    def last_live_refresh_at(self) -> datetime | None:
        return self._last_live_refresh_at

    def cache_expired(self) -> bool:
        # A fresh subscribed ticker keeps the REST snapshot usable between full refreshes:
        # the snapshot still supplies static metadata while the stream supplies the live price.
        if self._any_stream_ticker_is_fresh():
            return False
        if self._cache_ts is None:
            return True
        return self._clock.monotonic() - self._cache_ts > CACHE_TTL

    def ensure_snapshot_fresh(self) -> None:
        """分析前补拉过期的 REST 快照。

        quote_volume_24h / trade_count_24h 只来自快照，且会直接进入 LLM 提示词与量能评估；
        而流新鲜时 cache_expired 为假、常规路径不会再刷新快照，所以按真实年龄补一次。
        """
        if self._cache_ts is None or self._clock.monotonic() - self._cache_ts > CACHE_TTL:
            self.refresh_binance_cache(force=True)

    def has_live_cache(self) -> bool:
        snapshot = self._cache.get("__snapshot__")
        if not isinstance(snapshot, dict):
            return False
        return bool(snapshot.get("symbols")) and bool(snapshot.get("tickers"))

    def last_refresh_error(self) -> str | None:
        return self._last_refresh_error

    def record_fetch_error(self, error: str | None) -> None:
        """记下取数失败的原话（诊断与 cached 那条 `status_message` 的来源之一）。"""
        self._last_refresh_error = error

    def current_live_source(self) -> MarketDataSource:
        if not self.has_live_cache():
            return "unavailable"
        return "cached" if self.cache_expired() else "live"

    def _current_egress(self) -> str:
        """退避判据用的出口指纹；没有客户端就没有可适用的出口。"""
        client = self._binance_client
        return "unknown" if client is None else client.egress_fingerprint

    def refresh_is_backed_off(self) -> bool:
        return self._refresh_backoff.is_active(self._current_egress())

    def _handle_refresh_failure(self, exc: BinanceClientError) -> None:
        # 限流错误在这里记下冷却（按错误自带的出口归因）；瞬时错误只留原话当诊断
        # 短语、不记账——重试的节拍属于刷新线与显式重连，冷却不该静默拦下用户。
        self._last_refresh_error = self._refresh_backoff.record(exc)
        if self._log_service:
            self._log_service.warning("gateway.market", f"Binance cache refresh failed: {exc}")

    def _refresh_is_needed(self, force: bool) -> bool:
        return not self.refresh_is_backed_off() and (
            force or not self.has_live_cache() or self.cache_expired()
        )

    def apply_refresh_success(
        self, symbols: list[dict[str, Any]], tickers: dict[str, dict[str, Any]]
    ) -> None:
        self._cache.set("__snapshot__", {"symbols": symbols, "tickers": tickers})
        self._cache_ts = self._clock.monotonic()
        self._last_refresh_error = None
        self._refresh_backoff.clear()
        self._last_live_refresh_at = self._clock.now()
        if self._on_refresh_success is not None:
            self._on_refresh_success()
        if self._log_service:
            self._log_service.info(
                "gateway.market",
                f"Binance cache refreshed symbols={len(symbols)} tickers={len(tickers)}",
            )

    def refresh_binance_cache(self, *, force: bool = False) -> bool:
        """维持 REST 快照；返回**这一次调用是否真的向上游取过证**。

        取证是**单飞**的：并发赶到（心跳、显式重连、刷新线）的调用共享同一次在途
        上游尝试及其结论，不排队各查各的——N 个并发恰好一次上游请求。快照仍新或
        限流冷却生效时直接返回 False——调用方据此决定 readiness 的证据时刻该不该
        刷新：没碰过上游就不能把 `checked_at` 盖成"现在"。
        """
        client = self._binance_client
        if client is None:
            return False
        acquired = self._refresh_flights.acquire(
            "binance_snapshot",
            resolve=lambda: False if not self._refresh_is_needed(force) else None,
        )
        if isinstance(acquired, ResolvedValue):
            return acquired.value
        flight = acquired.flight
        if not acquired.leader:
            # 在途那次的上限由客户端超时兜住（快照端点单次尝试），等待是有限的。
            flight.wait()
            return bool(flight.result)
        try:
            attempted = self._attempt_snapshot_refresh(client)
            flight.set_result(attempted)
            return attempted
        finally:
            self._refresh_flights.release(acquired)

    def _attempt_snapshot_refresh(self, client: BinanceClient) -> bool:
        """单飞 leader 的一次真实取证：成功落缓存，失败折进退避与丢失标记。"""
        try:
            symbols = client.get_usdtm_symbols()
            tickers = client.get_ticker_24h()
        except BinanceClientError as exc:
            self._handle_refresh_failure(exc)
            return True
        if symbols and tickers:
            self.apply_refresh_success(symbols, tickers)
            return True
        self._last_refresh_error = "binance_snapshot_unavailable"
        if self._log_service:
            self._log_service.warning(
                "gateway.market", "Binance cache refresh failed: empty snapshot"
            )
        return True

    def refresh_backoff_retry_after(self) -> float | None:
        return self._refresh_backoff.retry_after_seconds(self._current_egress())

    def record_probe_success(self) -> None:
        self._last_live_refresh_at = self._clock.now()
        self._last_refresh_error = None

    def start_snapshot_refresher(self) -> None:
        """启动后台快照刷新（幂等），维持快照新鲜并在出口换新或限流过期后自动恢复。"""
        if self._refresher_thread is not None and self._refresher_thread.is_alive():
            return
        self._stop_refresher_event.clear()
        self._refresher_thread = threading.Thread(
            target=self._snapshot_refresh_loop, name="market-snapshot-refresher", daemon=True
        )
        self._refresher_thread.start()

    def stop_snapshot_refresher(self) -> None:
        """停后台刷新线；join 超时仍存活时不清空引用，防止重启双刷新线并行。"""
        self._stop_refresher_event.set()
        thread = self._refresher_thread
        if thread is None:
            return
        thread.join(timeout=2)
        if not thread.is_alive():
            self._refresher_thread = None

    def _snapshot_refresh_loop(self) -> None:
        """按节拍维持 REST 快照（先刷一次再等，按 `_cache_ts` 判龄，异常记日志不退线程）。"""
        while not self._stop_refresher_event.is_set():
            try:
                if self._cache_ts is None or (
                    self._clock.monotonic() - self._cache_ts > self._refresh_interval_seconds
                ):
                    self.refresh_binance_cache(force=True)
            except Exception as exc:
                if self._log_service:
                    self._log_service.warning(
                        "gateway.market",
                        f"Snapshot refresher iteration failed: {exc}",
                    )
            self._stop_refresher_event.wait(self._refresh_interval_seconds)
