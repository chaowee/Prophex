"""衍生品基线预热服务：统一承接显式行情下载后的按标的预热与自选列表后台低频增量预热。

为什么独立成一个协作组件：
1. 显式下载（`MarketDownloadService`）与后台节拍共用同一个容错单标的入口 `warm_symbol`，
   取消旗标与结构化日志口径一致，且下载任务不会因为某路衍生品瞬时超时而污染已完成的 K 线分段；
2. 后台线程只在 `GatewayRuntime.startup` 启动、`shutdown` 受控回收，单元测试直接构造
   `MarketService` 时不拉起任何后台线程，保持测试完全确定；
3. 后台节拍严格守在 `market_source_state() == "live"` 且未处于上游限流退避时运行，品种之间穿插可中断
   让路间隔；本地已有近 20 天 `1h×500` 底仓后，每轮仅补最新几格尾数，上游权重开销极低。
"""

from __future__ import annotations

import threading
from collections.abc import Callable, Sequence

from prophex_gateway.contracts.generated import (
    MarketDataSource,
)
from prophex_gateway.services.infra.log_service import LogService
from prophex_gateway.services.market.request_budget import background_budget_pacing

DEFAULT_DERIVATIVES_WARMUP_INTERVAL_SECONDS = 3600.0
DEFAULT_DERIVATIVES_WARMUP_PACE_SECONDS = 1.0
DEFAULT_DERIVATIVES_WARMUP_INITIAL_DELAY_SECONDS = 5.0
_LOG_CATEGORY = "gateway.market"


class DerivativesWarmupService:
    """按自选列表低频维持本地衍生品 20 天底仓与最新快照，并向显式下载暴露同步预热入口。"""

    def __init__(
        self,
        *,
        watchlist_symbols: Callable[[], Sequence[str]],
        warm_symbol_fn: Callable[[str], str],
        market_source_state: Callable[[], MarketDataSource],
        is_backed_off: Callable[[], bool] | None = None,
        log_service: LogService | None = None,
        interval_seconds: float = DEFAULT_DERIVATIVES_WARMUP_INTERVAL_SECONDS,
        pace_seconds: float = DEFAULT_DERIVATIVES_WARMUP_PACE_SECONDS,
        initial_delay_seconds: float = DEFAULT_DERIVATIVES_WARMUP_INITIAL_DELAY_SECONDS,
    ) -> None:
        self._watchlist_symbols = watchlist_symbols
        self._warm_symbol_fn = warm_symbol_fn
        self._market_source_state = market_source_state
        self._is_backed_off = is_backed_off or (lambda: False)
        self._log_service = log_service
        self._interval_seconds = max(interval_seconds, 0.05)
        self._pace_seconds = max(pace_seconds, 0.0)
        self._initial_delay_seconds = max(initial_delay_seconds, 0.0)
        self._stop_event = threading.Event()
        self._thread: threading.Thread | None = None

    def warm_symbol(
        self,
        symbol: str,
        should_stop: Callable[[], bool] | None = None,
    ) -> bool:
        """预热单个交易对的衍生品底仓与快照；被取消或全源不可用时返回 `False`，异常记日志不外抛。"""
        if should_stop is not None and should_stop():
            return False
        normalized = symbol.strip().upper()
        if not normalized:
            return False
        try:
            with background_budget_pacing(should_stop=should_stop):
                status = self._warm_symbol_fn(normalized)
        except Exception as exc:
            if self._log_service is not None:
                self._log_service.warning(
                    _LOG_CATEGORY,
                    f"Derivatives warmup failed: {exc}",
                    symbol=normalized,
                )
            return False
        if status == "unavailable":
            if self._log_service is not None:
                self._log_service.debug(
                    _LOG_CATEGORY,
                    "Derivatives warmup skipped: upstream unavailable",
                    symbol=normalized,
                )
            return False
        return True

    def warm_watchlist_once(self) -> int:
        """跑一轮自选列表预热（仅在实时行情就绪且未退避时执行），返回成功预热的品种数。"""
        if self._market_source_state() != "live" or self._is_backed_off():
            return 0
        try:
            symbols = list(dict.fromkeys(self._watchlist_symbols()))
        except Exception as exc:
            if self._log_service is not None:
                self._log_service.warning(
                    _LOG_CATEGORY,
                    f"Failed to list watchlist symbols for derivatives warmup: {exc}",
                )
            return 0
        warmed = 0
        for index, symbol in enumerate(symbols):
            if self._stop_event.is_set() or self._is_backed_off():
                break
            if self._market_source_state() != "live":
                break
            if self.warm_symbol(symbol, self._stop_event.is_set):
                warmed += 1
            if index + 1 < len(symbols) and self._pace_seconds > 0:
                if self._stop_event.wait(self._pace_seconds):
                    break
        return warmed

    def start(self) -> None:
        """启动后台自选衍生品预热线程（幂等）。"""
        if self._thread is not None and self._thread.is_alive():
            return
        self._stop_event.clear()
        self._thread = threading.Thread(
            target=self._run_loop,
            name="derivatives-watchlist-warmup",
            daemon=True,
        )
        self._thread.start()

    def shutdown(self) -> None:
        """发出停止信号并等待预热线程受控退出。"""
        self._stop_event.set()
        thread = self._thread
        if thread is None:
            return
        if thread.ident != threading.current_thread().ident and thread.is_alive():
            thread.join(timeout=2)
        if not thread.is_alive():
            self._thread = None

    def _run_loop(self) -> None:
        if self._initial_delay_seconds > 0 and self._stop_event.wait(self._initial_delay_seconds):
            return
        while not self._stop_event.is_set():
            try:
                self.warm_watchlist_once()
            except Exception as exc:
                if self._log_service is not None:
                    self._log_service.warning(
                        _LOG_CATEGORY,
                        f"Derivatives warmup loop iteration failed: {exc}",
                    )
            self._stop_event.wait(self._interval_seconds)
