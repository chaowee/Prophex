from __future__ import annotations

from collections.abc import Callable
from datetime import datetime

from prophex_gateway.contracts.generated import MarketDataSource
from prophex_gateway.models.market import MarketChartResponse
from prophex_gateway.models.system import DiagnosticCheck
from prophex_gateway.models.technical import DerivativeMarketContext, MarketAnalysisSnapshot
from prophex_gateway.services.infra.clock import SYSTEM_CLOCK, Clock
from prophex_gateway.services.infra.event_bus import EventBus
from prophex_gateway.services.infra.log_service import LogService
from prophex_gateway.services.infra.protocols import (
    DerivativeStoreBackend,
    LatestReportReader,
    MarketDataStoreBackend,
    SymbolStatusProvider,
)
from prophex_gateway.services.market.binance_client import (
    BinanceClient,
    BinanceMarketProbe,
)
from prophex_gateway.services.market.chart_request_cache import ChartRequestCache
from prophex_gateway.services.market.constants import (
    CHART_POINT_LIMIT,
    SNAPSHOT_REFRESH_INTERVAL_SECONDS,
)
from prophex_gateway.services.market.fact_window import (
    FactSnapshot,
    read_fact_snapshot,
)
from prophex_gateway.services.market.market_chart_service import MarketChartService
from prophex_gateway.services.market.market_formatting import validate_symbol
from prophex_gateway.services.market.market_readiness import (
    MarketReadinessSnapshot,
    MarketReadinessTracker,
)
from prophex_gateway.services.market.market_sentiment_collector import (
    MarketSentimentCollector,
    build_derivatives_context,
)
from prophex_gateway.services.market.market_snapshot_cache import MarketSnapshotCache
from prophex_gateway.services.market.market_stream_ingest import MarketStreamIngest
from prophex_gateway.services.market.market_symbol_service import MarketSymbolService


class MarketService:
    """市场数据门面：组合行情快照、图表读取、品种目录、衍生品与流式落地协作器。"""

    def __init__(
        self,
        task_service: SymbolStatusProvider,
        log_service: LogService | None = None,
        binance_client: BinanceClient | None = None,
        report_service: LatestReportReader | None = None,
        event_bus: EventBus | None = None,
        market_data_store: MarketDataStoreBackend | None = None,
        derivative_store: DerivativeStoreBackend | None = None,
        clock: Clock = SYSTEM_CLOCK,
    ) -> None:
        self._task_service = task_service
        self._log_service = log_service
        self._binance_client = binance_client
        self._report_service = report_service
        self._event_bus = event_bus
        self._market_data_store = market_data_store
        self._clock = clock
        self._chart_requests = ChartRequestCache(clock=clock)
        self._symbol_service: MarketSymbolService
        self._snapshots = MarketSnapshotCache(
            binance_client=binance_client,
            log_service=log_service,
            any_stream_ticker_is_fresh=lambda: self._symbol_service.any_stream_ticker_is_fresh(),
            clock=clock,
            refresh_interval_seconds=SNAPSHOT_REFRESH_INTERVAL_SECONDS,
        )
        self._readiness = MarketReadinessTracker(
            snapshots=self._snapshots,
            binance_client=binance_client,
            any_stream_ticker_is_fresh=lambda: self._symbol_service.any_stream_ticker_is_fresh(),
            clock=clock,
        )
        self._symbol_service = MarketSymbolService(
            log_service=log_service,
            task_service=task_service,
            report_service=report_service,
            # 只报当前来源状态，**不在请求线程里刷上游**：后台 `start_snapshot_refresher`
            # 是快照唯一的刷新者。冷启动时缓存未就绪 → unavailable，由前端重试/轮询
            # 等到后台那一拍落地；不把一次 30s+ 的上游等待塞进品种列表/详情的 HTTP 请求。
            source_state=lambda: self._snapshots.current_live_source(),
            read_snapshot=lambda: self._snapshots.read_snapshot(),
            last_live_refresh_at=lambda: self._snapshots.last_live_refresh_at(),
            clock=clock,
        )
        self._snapshots.set_refresh_success_listener(self._readiness.clear_degraded_snapshot)
        self._charts = MarketChartService(
            symbol_service=self._symbol_service,
            snapshots=self._snapshots,
            market_data_store=market_data_store,
            binance_client=binance_client,
            log_service=log_service,
            chart_requests=self._chart_requests,
            clock=clock,
        )
        self._stream_ingest = MarketStreamIngest(
            symbol_service=self._symbol_service,
            market_data_store=market_data_store,
        )
        self._sentiment_collector = MarketSentimentCollector(
            binance_client=binance_client,
            log_service=log_service,
            market_data_store=market_data_store,
            derivative_store=derivative_store,
            clock=clock,
        )
        self.list_symbols = self._symbol_service.list_symbols
        self.resolve_symbol = self._symbol_service.resolve_symbol
        self.resolve_symbols = self._symbol_service.resolve_symbols
        self.list_symbol_items = self._symbol_service.list_symbol_items
        self.get_symbol_detail = self._symbol_service.get_symbol_detail
        self.live_symbol_ticker = self._symbol_service.live_symbol_ticker
        self.live_symbol_ticker_times = self._symbol_service.live_symbol_ticker_times
        self.apply_stream_ticker = self._stream_ingest.apply_stream_ticker
        self.apply_stream_kline = self._stream_ingest.apply_stream_kline
        self.persist_closed_stream_kline = self._stream_ingest.persist_closed_stream_kline
        self.cached_derivatives_context = self._sentiment_collector.cached_derivatives_context
        self.warm_derivatives = self._sentiment_collector.warm_derivatives
        self.start_snapshot_refresher = self._snapshots.start_snapshot_refresher
        self._record_fetch_error = self._snapshots.record_fetch_error

    def get_chart_window(
        self,
        symbol: str,
        *,
        timeframe: str = "1h",
        limit: int = CHART_POINT_LIMIT,
        end_time: datetime | None = None,
        include_forming: bool = True,
        fill: bool = True,
        output_language: str = "zh-CN",
    ) -> MarketChartResponse:
        return self._charts.get_chart_window(
            symbol,
            timeframe=timeframe,
            limit=limit,
            end_time=end_time,
            include_forming=include_forming,
            fill=fill,
            output_language=output_language,
        )

    def build_snapshot(
        self,
        symbol: str,
        timeframe: str = "1h",
        progress_callback: Callable[[str], None] | None = None,
        output_language: str = "zh-CN",
        should_stop: Callable[[], bool] | None = None,
        limit: int | None = None,
    ) -> MarketAnalysisSnapshot:
        if limit is None:
            return self._charts.build_snapshot(
                symbol,
                timeframe=timeframe,
                progress_callback=progress_callback,
                output_language=output_language,
                should_stop=should_stop,
            )
        return self._charts.build_snapshot(
            symbol,
            timeframe=timeframe,
            progress_callback=progress_callback,
            output_language=output_language,
            should_stop=should_stop,
            limit=limit,
        )

    def build_fact_snapshot(
        self,
        symbol: str,
        timeframe: str = "1h",
        *,
        limit: int | None = None,
    ) -> FactSnapshot:
        """事实读取面的快照：允许 cached，**只读本地**、不触发补数。

        分析不走这里：它有 `build_snapshot`（only-live，且在任务线程里按分析预算补数）。
        """
        symbol = validate_symbol(symbol)
        if limit is not None:
            return read_fact_snapshot(self, symbol, timeframe, limit=limit)
        return read_fact_snapshot(self, symbol, timeframe)

    def build_anchored_snapshot(
        self,
        symbol: str,
        timeframe: str,
        anchor_time: datetime,
        *,
        end_time: datetime | None = None,
        max_bars: int = 5000,
    ) -> MarketAnalysisSnapshot | None:
        return self._charts.build_anchored_snapshot(
            symbol, timeframe, anchor_time, end_time=end_time, max_bars=max_bars
        )

    def build_derivatives_context(
        self,
        symbol: str,
        progress_callback: Callable[[str], None] | None = None,
    ) -> DerivativeMarketContext:
        """Collect task-wide derivatives data once; it is never timeframe-scoped."""
        symbol = validate_symbol(symbol)
        if progress_callback is not None:
            progress_callback("market_derivatives_waiting")
        sentiment_result = self._sentiment_collector.live_sentiment_window(
            symbol, include_spot_comparison=True
        )
        # 字段映射体在 collector 模块（SentimentCollectionResult 的定义处），
        # 这里只负责采集时机与进度回调。
        return build_derivatives_context(symbol, sentiment_result)

    def ensure_snapshot_fresh(self) -> None:
        self._snapshots.ensure_snapshot_fresh()

    def has_live_cache(self) -> bool:
        return self._snapshots.has_live_cache()

    def last_refresh_error(self) -> str | None:
        return self._snapshots.last_refresh_error()

    def current_live_source(self) -> MarketDataSource:
        return self._snapshots.current_live_source()

    def refresh_readiness(self, *, force: bool = False) -> MarketReadinessSnapshot:
        return self._readiness.refresh_readiness(force=force)

    def build_readiness_check(self, *, force_refresh: bool = False) -> DiagnosticCheck:
        return self._readiness.build_readiness_check(force_refresh=force_refresh)

    def readiness_detail(self, source: MarketDataSource) -> str:
        return self._readiness.readiness_detail(source)

    def analysis_ready(self) -> bool:
        return self._readiness.analysis_ready()

    def full_market_probe(
        self, symbol: str = "BTCUSDT", timeframe: str = "1h"
    ) -> BinanceMarketProbe:
        return self._readiness.full_market_probe(symbol, timeframe)

    def reconnect(self) -> MarketReadinessSnapshot:
        return self._readiness.reconnect()

    def refresh_backoff_retry_after(self) -> float | None:
        return self._snapshots.refresh_backoff_retry_after()

    def shutdown(self) -> None:
        self._snapshots.stop_snapshot_refresher()
        if self._market_data_store is not None:
            self._market_data_store.close()

    def _cache_expired(self) -> bool:
        return self._snapshots.cache_expired()

    @property
    def _last_refresh_error(self) -> str | None:
        return self._snapshots.last_refresh_error()
