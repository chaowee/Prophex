"""市场行情就绪判据与诊断结论：REST 快照 + 上游探测的当前状态。"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime

from prophex_gateway.contracts.generated import MarketDataSource
from prophex_gateway.models.system import CheckStatus, DiagnosticCheck
from prophex_gateway.services.infra.clock import SYSTEM_CLOCK, Clock
from prophex_gateway.services.market.binance_client import BinanceClient, BinanceMarketProbe
from prophex_gateway.services.market.constants import READINESS_SNAPSHOT_TTL_SECONDS
from prophex_gateway.services.market.market_formatting import validate_symbol
from prophex_gateway.services.market.market_snapshot_cache import MarketSnapshotCache
from prophex_gateway.services.market.refresh_backoff import localized_refresh_reason


@dataclass
class MarketReadinessSnapshot:
    status: CheckStatus
    data_source: MarketDataSource
    detail: str
    # 上游真实取证时刻；退避跳过刷新时沿用上次证据时刻，从未探测则为 None。
    checked_at: datetime | None


class MarketReadinessTracker:
    """把快照缓存与上游探测结果折算成就绪状态与诊断检查。"""

    def __init__(
        self,
        *,
        snapshots: MarketSnapshotCache,
        binance_client: BinanceClient | None,
        any_stream_ticker_is_fresh: Callable[[], bool],
        clock: Clock = SYSTEM_CLOCK,
    ) -> None:
        self._snapshots = snapshots
        self._binance_client = binance_client
        self._any_stream_ticker_is_fresh = any_stream_ticker_is_fresh
        self._clock = clock
        self._readiness_snapshot: MarketReadinessSnapshot | None = None

    @property
    def readiness_snapshot(self) -> MarketReadinessSnapshot | None:
        return self._readiness_snapshot

    @readiness_snapshot.setter
    def readiness_snapshot(self, value: MarketReadinessSnapshot | None) -> None:
        self._readiness_snapshot = value

    def refresh_readiness(self, *, force: bool = False) -> MarketReadinessSnapshot:
        if self._binance_client is None:
            return self._record_readiness(
                "fail", "unavailable", "Binance live client is unavailable", evidence_at=None
            )
        attempted = self._snapshots.refresh_binance_cache(force=force)
        source = self._snapshots.current_live_source()
        last_evidence = self._readiness_snapshot.checked_at if self._readiness_snapshot else None
        evidence_at = self._clock.now() if attempted else last_evidence
        if source == "live":
            return self._record_readiness(
                "ok", source, self.readiness_detail(source), evidence_at=evidence_at
            )
        if source == "cached":
            return self._record_readiness(
                "attention", source, self.readiness_detail(source), evidence_at=evidence_at
            )
        return self._record_readiness(
            "fail", source, self.readiness_detail(source), evidence_at=evidence_at
        )

    def build_readiness_check(self, *, force_refresh: bool = False) -> DiagnosticCheck:
        # 记忆快照只代表"未过期的当前状态"；缺失或过期就必须重新取证。
        # 无条件原样复用的话，启动探针只跑一次（runtime._probe_readiness_once），
        # 而心跳轮询又会与自选列表并发读写同一份快照，启动时那一次 fail 会被
        # 无限期当成现状发出去——表现为"左栏已有实时价格、主区域却报行情不可用"。
        snapshot = None if force_refresh else self._remembered_readiness_snapshot()
        if snapshot is None:
            # force=False 只在 REST 缓存真的过期时才打 Binance，不放大上游压力。
            snapshot = self.refresh_readiness(force=force_refresh)
        # 带上快照时刻：本检查可能复用记忆中的快照（force_refresh=False），
        # 不带时间的话读者无法区分"刚查过"与"沿用了几小时前的结论"。
        return DiagnosticCheck(
            check_id="market_live",
            status=snapshot.status,
            detail=snapshot.detail,
            checked_at=snapshot.checked_at,
        )

    def readiness_detail(self, source: MarketDataSource) -> str:
        if source == "live":
            if self._any_stream_ticker_is_fresh():
                return "fresh live stream ticker"
            return f"fresh live (last_success_at={self._last_success_at_text()})"
        if source == "cached":
            reason = (
                localized_refresh_reason(self._snapshots.last_refresh_error()) or "refresh pending"
            )
            return f"cached snapshot (last_success_at={self._last_success_at_text()}; {reason})"
        return localized_refresh_reason(self._snapshots.last_refresh_error()) or "unavailable"

    def analysis_ready(self) -> bool:
        snapshot = self.refresh_readiness(force=False)
        return snapshot.data_source == "live"

    def full_market_probe(
        self, symbol: str = "BTCUSDT", timeframe: str = "1h"
    ) -> BinanceMarketProbe:
        symbol = validate_symbol(symbol)
        if self._binance_client is None:
            raise ValueError("full_market_probe_requires_binance_client")
        probe = self._binance_client.full_market_probe(symbol=symbol, interval=timeframe)
        self._snapshots.record_probe_success()
        return probe

    def reconnect(self) -> MarketReadinessSnapshot:
        """用户显式重连：强制重新取证。共享在途尝试或立即单次尝试；只有上游限流
        冷却能拦（剩余秒数随响应如实返回），其余失败照常取证、照常汇报。"""
        return self.refresh_readiness(force=True)

    def clear_degraded_snapshot(self) -> None:
        if self._readiness_snapshot is not None and self._readiness_snapshot.status != "ok":
            self._readiness_snapshot = None

    def _record_readiness(
        self,
        status: CheckStatus,
        source: MarketDataSource,
        detail: str,
        *,
        evidence_at: datetime | None,
    ) -> MarketReadinessSnapshot:
        snapshot = MarketReadinessSnapshot(
            status=status,
            data_source=source,
            detail=detail,
            checked_at=evidence_at,
        )
        self._readiness_snapshot = snapshot
        return snapshot

    def _remembered_readiness_snapshot(self) -> MarketReadinessSnapshot | None:
        """未过期的记忆快照；缺失或已过期返回 None，调用方必须重新取证。"""
        snapshot = self._readiness_snapshot
        if snapshot is None or snapshot.checked_at is None:
            # 没有证据时刻 = 从未真正取过证：没有"未过期"可言，调用方必须重新取证。
            return None
        age = self._clock.now() - snapshot.checked_at
        return None if age.total_seconds() > READINESS_SNAPSHOT_TTL_SECONDS else snapshot

    def _last_success_at_text(self) -> str:
        last_live_refresh_at = self._snapshots.last_live_refresh_at()
        return last_live_refresh_at.isoformat() if last_live_refresh_at is not None else "unknown"
