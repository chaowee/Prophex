from __future__ import annotations

import threading
import time
from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Callable

import httpx

from prophex_gateway.models.market import (
    MarketChartResponse,
    MarketDataSource,
    MarketSymbolDetail,
    MarketSymbolListItem,
)
from prophex_gateway.models.system import CheckStatus, DiagnosticCheck
from prophex_gateway.models.technical import (
    DerivativeMarketContext,
    MarketAnalysisSnapshot,
    MarketSnapshotCandle,
)
from prophex_gateway.services.infra.cache_utils import TTLLRUCache
from prophex_gateway.services.infra.event_bus import EventBus
from prophex_gateway.services.infra.log_service import LogService
from prophex_gateway.services.infra.protocols import (
    DerivativeStoreBackend,
    LatestReportReader,
    MarketDataStoreBackend,
    SymbolStatusProvider,
)
from prophex_gateway.services.market.analysis_window import (
    ANALYSIS_WINDOW_BARS,
    ensure_analysis_window,
)
from prophex_gateway.services.market.binance_client import (
    BinanceClient,
    BinanceClientError,
    BinanceMarketProbe,
)
from prophex_gateway.services.market.chart_request_cache import (
    ChartRequestCache,
    build_chart_cache_key,
)
from prophex_gateway.services.market.chart_windows import read_chart_window
from prophex_gateway.services.market.constants import (
    CACHE_TTL,
    CHART_POINT_LIMIT,
    READINESS_SNAPSHOT_TTL_SECONDS,
    SNAPSHOT_REFRESH_INTERVAL_SECONDS,
)
from prophex_gateway.services.market.fact_window import (
    FactSnapshot,
    read_fact_snapshot,
)
from prophex_gateway.services.market.forming_bar import extract_forming_candle_from_store_rows
from prophex_gateway.services.market.helpers import (
    derive_chart_window_metrics,
    ohlc_is_usable,
    snapshot_candles,
    status_message_for_source,
    usable_live_price,
    validate_symbol,
)
from prophex_gateway.services.market.market_sentiment_collector import (
    DerivativesSnapshot,
    MarketSentimentCollector,
    build_derivatives_context,
)
from prophex_gateway.services.market.market_symbol_service import MarketSymbolService
from prophex_gateway.services.market.refresh_backoff import (
    MarketRefreshBackoff,
    localized_refresh_reason,
)


@dataclass
class MarketReadinessSnapshot:
    status: CheckStatus
    data_source: MarketDataSource
    detail: str
    # 上游真实取证时刻；退避跳过刷新时沿用上次证据时刻，从未探测则为 None。
    checked_at: datetime | None


@dataclass
class _SnapshotAttempt:
    """一次在途快照取证：`done` 供后来者等待，`attempted` 说明这次是否真的碰了上游。"""

    done: threading.Event = field(default_factory=threading.Event)
    attempted: bool = False


class MarketService:
    """市场数据服务：交易品种、详情、K 线图表、市场心跳，以及 Binance 数据源的缓存与就绪状态。"""

    def __init__(
        self,
        task_service: SymbolStatusProvider,
        log_service: LogService | None = None,
        binance_client: BinanceClient | None = None,
        report_service: LatestReportReader | None = None,
        event_bus: EventBus | None = None,
        market_data_store: MarketDataStoreBackend | None = None,
        derivative_store: DerivativeStoreBackend | None = None,
    ) -> None:
        self._task_service = task_service
        self._log_service = log_service
        self._binance_client = binance_client
        self._report_service = report_service
        self._event_bus = event_bus
        self._market_data_store = market_data_store
        # 容器只作单格存放，快照有效期统一由 `_cache_expired` 读 `_cache_ts` 判定。
        self._cache: TTLLRUCache[dict[str, Any]] = TTLLRUCache(max_size=1, ttl_seconds=float("inf"))
        self._cache_ts: float | None = None
        self._last_refresh_error: str | None = None
        shared_backoff = getattr(binance_client, "refresh_backoff", None)
        self._refresh_backoff = (
            shared_backoff
            if isinstance(shared_backoff, MarketRefreshBackoff)
            else MarketRefreshBackoff()
        )
        self._last_live_refresh_at: datetime | None = None
        self._readiness_snapshot: MarketReadinessSnapshot | None = None
        # 单飞：并发调用方共享同一趟在途上游取证。
        self._refresh_flight_lock = threading.Lock()
        self._inflight_refresh: _SnapshotAttempt | None = None
        self._refresher_thread: threading.Thread | None = None
        self._stop_refresher_event = threading.Event()
        self._chart_requests = ChartRequestCache()
        self._symbol_service = MarketSymbolService(
            log_service=log_service,
            task_service=task_service,
            report_service=report_service,
            # 只报当前来源状态，**不在请求线程里刷上游**：后台 `start_snapshot_refresher`
            # 是快照唯一的刷新者。冷启动时缓存未就绪 → unavailable，由前端重试/轮询
            # 等到后台那一拍落地；不把一次 30s+ 的上游等待塞进品种列表/详情的 HTTP 请求。
            source_state=self.current_live_source,
            read_snapshot=lambda: self._cache.get("__snapshot__"),
            last_live_refresh_at=lambda: self._last_live_refresh_at,
        )
        self._sentiment_collector = MarketSentimentCollector(
            binance_client=binance_client,
            log_service=log_service,
            market_data_store=market_data_store,
            derivative_store=derivative_store,
        )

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
        """读一屏 K 线：**请求线程不联网**——上游快照的刷新交给后台线程。

        行情源的判据仍然在这儿（`current_live_source`，与自选/详情同一套），但请求不为
        过期快照替整个上游买单：补刷由 `start_snapshot_refresher` 起的后台线维持。

        **源不是 live 不等于拒答**：本地库有什么就先给什么，`source` 只决定
        `response_source` 的章（live 源 ⇒ live，否则 cached）——这一屏可能结束在几天前，
        `cached` / `market_available=False` / `snapshot_at=None` 是那件事的标注。
        "什么时候必须拒答"没有放松：`read_chart_window` 那张表仍是唯一的出路（取数失败
        且库里也空 ⇒ 503）；分析准入另需 live 快照（`readiness_service.analysis_blocker`），
        不经过本方法。行情库取数自带的"缺了才补"是本地数据源自己的事，不在此列。

        **画得出不等于能分析**：`cached` 的那一屏照旧答 200，而 `build_snapshot` 的闸门
        只放行 `live`（见那里的 docstring）——显示与分析对"这一屏够不够新"给不同的
        答案是**有意的**：图留着，结论不建在它上面。
        """
        validate_symbol(symbol)
        source = self.current_live_source()
        trading_state = self._symbol_service.is_symbol_trading(symbol)
        # 源与该合约交易状态共同决定盖章：已下架/交割或非活跃合约绝不盖 live 章。
        response_source: MarketDataSource = (
            "live" if source == "live" and trading_state is not False else "cached"
        )
        cacheable = (
            end_time is None
            and not include_forming
            and self._symbol_service.stream_ticker_is_fresh(symbol)
        )
        cache_key = (
            build_chart_cache_key(
                symbol=symbol,
                timeframe=timeframe,
                limit=limit,
                fill=fill,
                output_language=output_language,
                now_ms=int(time.time() * 1000),
            )
            if cacheable
            else None
        )
        started_at = time.perf_counter()
        store_pages_before = self._store_upstream_page_count()
        try:
            result = self._get_chart_response(
                symbol,
                timeframe=timeframe,
                limit=limit,
                end_time=end_time,
                cache_key=cache_key,
                response_source=response_source,
                include_forming=include_forming,
                fill=fill,
                output_language=output_language,
            )
            if self._log_service:
                cursor = end_time.isoformat() if end_time is not None else "latest"
                store_pages = self._store_upstream_page_count() - store_pages_before
                # 例行断流本地对账（fill=False 且未触发上游分页）记 DEBUG，避免每秒轮询淹没 gateway.log。
                log_fn = (
                    self._log_service.debug
                    if not fill and store_pages == 0
                    else self._log_service.info
                )
                log_fn(
                    "gateway.market",
                    "Chart requested "
                    f"timeframe={timeframe} limit={limit} cursor={cursor} source={result.data_source} "
                    f"points={len(result.points)} duration_ms={self._elapsed_ms(started_at)} "
                    f"store_pages={store_pages}",
                    symbol=symbol,
                )
            return result
        except (httpx.HTTPError, httpx.TimeoutException, ValueError, OSError) as exc:
            if self._log_service:
                cursor = end_time.isoformat() if end_time is not None else "latest"
                self._log_service.warning(
                    "gateway.market",
                    f"Chart fetch failed timeframe={timeframe} cursor={cursor} "
                    f"duration_ms={self._elapsed_ms(started_at)}: {exc}",
                    symbol=symbol,
                )
            raise

    @staticmethod
    def _elapsed_ms(started_at: float) -> int:
        return round((time.perf_counter() - started_at) * 1000)

    def _store_upstream_page_count(self) -> int:
        """行情库累计向上游取过的 K 线页数（诊断用；没配行情库时为 0）。"""
        store = self._market_data_store
        return 0 if store is None else store.upstream_page_count()

    def _get_chart_response(
        self,
        symbol: str,
        *,
        timeframe: str,
        limit: int,
        end_time: datetime | None,
        cache_key: str | None,
        response_source: MarketDataSource,
        include_forming: bool = True,
        fill: bool = True,
        output_language: str = "zh-CN",
    ) -> MarketChartResponse:
        return self._chart_requests.get_or_fetch(
            cache_key,
            lambda: read_chart_window(
                symbol=symbol,
                timeframe=timeframe,
                limit=limit,
                end_time=end_time,
                response_source=response_source,
                include_forming=include_forming,
                fill=fill,
                store=self._market_data_store,
                binance_client=self._binance_client,
                refresh_newest=end_time is None
                and not self._symbol_service.stream_ticker_is_fresh(symbol),
                status_message=status_message_for_source(
                    response_source,
                    localized_refresh_reason(self._last_refresh_error),
                    output_language,
                ),
                on_fetch_error=self._record_fetch_error,
                output_language=output_language,
            ),
        )

    def _record_fetch_error(self, error: str) -> None:
        """记下取数失败的原话（诊断与 cached 那条 `status_message` 的来源之一）。"""
        self._last_refresh_error = error

    def build_snapshot(
        self,
        symbol: str,
        timeframe: str = "1h",
        progress_callback: Callable[[str], None] | None = None,
        output_language: str = "zh-CN",
        should_stop: Callable[[], bool] | None = None,
    ) -> MarketAnalysisSnapshot:
        """出一份可分析的快照；**闸门只放行 `live` 那一屏**。

        `cached` 这一章说的是"这一屏由本地行情库作答、这一次取数没成功"（`read_chart_window` 的
        兜底）——那些根**可能结束在几天前**，分析不能建在它们上面：图仍然照画（那是显示层的事，
        它把来源与年龄说出来），而报告里的结论会被读成"当刻行情"。`unavailable`（连库都没得答）
        与"一根都没有"同理，而**整窗都是占位价**（`ohlc_is_usable` 那一判据）也算这一格：
        四条出路收成**同一个**结论 `ValueError("market_unavailable")`：
        不新增错误码、文案或概念（路由照旧把它译成既有的 503）。

        闸门刻意不搭在 `market_available` 上：那个字段是「live 行情源是否可用」的**显示**信号，
        而这里问的是"这一屏的数据配不配进分析"。判据是 `data_source` 本身：**只有 `live` 放行**，
        认不出的章一律按"不是 live"处理——那是安全的一边。

        **这一帧只含已收盘的那几根**（`include_forming=False`）；画布那一屏刻意保留形成中的那根。
        同时在这里把 ticker 实时价**冻结**进 `live_price`（连价格时刻）：整份报告是同一时刻的
        完整快照，现价观察共用这一口价；取不到就是 None，不拿末根收盘价补位。
        """
        validate_symbol(symbol)
        if progress_callback is not None:
            progress_callback("market_core_loading")
        self._emit_analysis_backfill(
            symbol,
            timeframe,
            progress_callback,
            output_language,
            should_stop=should_stop,
        )
        chart = self.get_chart_window(
            symbol, timeframe=timeframe, limit=ANALYSIS_WINDOW_BARS, include_forming=False
        )
        if chart.data_source != "live" or not chart.points:
            raise ValueError("market_unavailable")
        # 缺 OHLC 的行在库里存的是字符串 "0"（判据与理由见 `ohlc_is_usable`）：让它们进这一帧，
        # EMA/ATR 会被 0 拉平、首末根算出的涨跌幅会变成"有出处的假数"——比崩更难发现。
        # 全窗都是占位时走同一个 `market_unavailable`：那句本来就说的是"没有可用的实时行情"。
        usable_points = [
            point
            for point in chart.points
            if ohlc_is_usable((point.open, point.high, point.low, point.close))
        ]
        if not usable_points:
            raise ValueError("market_unavailable")
        chart = chart.model_copy(update={"points": usable_points})
        # 24h 量能/成交笔数只来自快照，流新鲜时它不会被刷新 → 分析前按真实年龄补拉。
        self.ensure_snapshot_fresh()
        latest_ticker = self._symbol_service.live_symbol_ticker(symbol)
        live_price = usable_live_price(latest_ticker.get("price"))
        price_at, _snapshot_at = self._symbol_service.live_symbol_ticker_times(symbol)
        window_metrics = derive_chart_window_metrics(chart)
        forming_candle = self._read_local_forming_candle(symbol, chart.timeframe)
        return MarketAnalysisSnapshot(
            symbol=symbol,
            timeframe=chart.timeframe,
            candles=snapshot_candles(chart.points),
            forming_bar_candle=forming_candle,
            live_price=live_price,
            live_price_at=price_at if live_price is not None else None,
            quote_volume_24h=latest_ticker.get("quote_volume"),
            trade_count_24h=latest_ticker.get("trade_count"),
            price_change_pct_window=window_metrics.get("price_change_pct_window"),
            volume_change_pct_window=window_metrics.get("volume_change_pct_window"),
            trade_count_change_pct_window=window_metrics.get("trade_count_change_pct_window"),
        )

    def _read_local_forming_candle(
        self, symbol: str, timeframe: str
    ) -> MarketSnapshotCandle | None:
        store = self._market_data_store
        if store is None:
            return None
        try:
            rows = store.get_window(
                symbol, timeframe=timeframe, limit=2, include_forming=True, fill=False
            )
            now_fn = getattr(store, "now", None)
            now_ms = int(now_fn()) if callable(now_fn) else int(time.time() * 1000)
        except (OSError, ValueError):
            return None
        return extract_forming_candle_from_store_rows(rows, timeframe=timeframe, now_ms=now_ms)

    def build_fact_snapshot(
        self,
        symbol: str,
        timeframe: str = "1h",
    ) -> FactSnapshot:
        """事实读取面的快照：允许 cached，**只读本地**、不触发补数。

        分析不走这里：它有 `build_snapshot`（only-live，且在任务线程里按分析预算补数）。
        """
        validate_symbol(symbol)
        return read_fact_snapshot(self, symbol, timeframe)

    def _emit_analysis_backfill(
        self,
        symbol: str,
        timeframe: str,
        progress_callback: Callable[..., None] | None,
        output_language: str = "zh-CN",
        *,
        should_stop: Callable[[], bool] | None = None,
    ) -> None:
        """分析前补齐这一屏，**真补了才发过程事件**（窗口完整时静默）。

        实现与写库代价见 `analysis_window.ensure_analysis_window` /；可见化不改其
        契约——没有阻断、没有就绪行，根数账（缺/补回/仍缺）经 `backfill_detail` 进
        任务过程事件，不进分析载荷。
        """
        backfill = ensure_analysis_window(
            store=self._market_data_store,
            symbol=symbol,
            timeframe=timeframe,
            log_service=self._log_service,
            should_stop=should_stop,
        )
        if backfill is not None and progress_callback is not None:
            progress_callback("market_backfill", backfill_detail=backfill.detail(output_language))

    def build_derivatives_context(
        self,
        symbol: str,
        progress_callback: Callable[[str], None] | None = None,
    ) -> DerivativeMarketContext:
        """Collect task-wide derivatives data once; it is never timeframe-scoped."""
        validate_symbol(symbol)
        if progress_callback is not None:
            progress_callback("market_derivatives_waiting")
        sentiment_result = self._sentiment_collector.live_sentiment_window(
            symbol, include_spot_comparison=True
        )
        # 字段映射体在 collector 模块（SentimentCollectionResult 的定义处），
        # 这里只负责采集时机与进度回调。
        return build_derivatives_context(symbol, sentiment_result)

    def cached_derivatives_context(self, symbol: str) -> DerivativesSnapshot | None:
        """只读衍生品上下文：优先命中内存短缓存，未命中时只读回退 `<symbol>.db` 快照（不发上游）。"""
        validate_symbol(symbol)
        return self._sentiment_collector.cached_derivatives_snapshot(symbol)

    def warm_derivatives(self, symbol: str) -> str:
        """主动预热单个交易对的 20 天衍生品底仓与最新快照，返回采集状态。"""
        validate_symbol(symbol)
        return self._sentiment_collector.live_sentiment_window(symbol).status

    def _cache_expired(self) -> bool:
        # A fresh subscribed ticker keeps the REST snapshot usable between full refreshes:
        # the snapshot still supplies static metadata while the stream supplies the live price.
        if self._symbol_service.any_stream_ticker_is_fresh():
            return False
        if self._cache_ts is None:
            return True
        return time.monotonic() - self._cache_ts > CACHE_TTL

    def ensure_snapshot_fresh(self) -> None:
        """分析前补拉过期的 REST 快照。

        quote_volume_24h / trade_count_24h 只来自快照，且会直接进入 LLM 提示词与量能评估；
        而流新鲜时 _cache_expired 为假、常规路径不会再刷新快照，所以按真实年龄补一次。
        """
        if self._cache_ts is None or time.monotonic() - self._cache_ts > CACHE_TTL:
            self._refresh_binance_cache(force=True)

    def has_live_cache(self) -> bool:
        snapshot = self._cache.get("__snapshot__")
        if not isinstance(snapshot, dict):
            return False
        return bool(snapshot.get("symbols")) and bool(snapshot.get("tickers"))

    def last_refresh_error(self) -> str | None:
        return self._last_refresh_error

    def current_live_source(self) -> MarketDataSource:
        if not self.has_live_cache():
            return "unavailable"
        return "cached" if self._cache_expired() else "live"

    def _current_egress(self) -> str:
        """退避判据用的出口指纹；没有客户端就没有可适用的出口。"""
        client = self._binance_client
        return "unknown" if client is None else client.egress_fingerprint

    def _refresh_is_backed_off(self) -> bool:
        return self._refresh_backoff.is_active(self._current_egress())

    def _handle_refresh_failure(self, exc: BinanceClientError) -> None:
        # 限流错误在这里记下冷却（按错误自带的出口归因）；瞬时错误只留原话当诊断
        # 短语、不记账——重试的节拍属于刷新线与显式重连，冷却不该静默拦下用户。
        self._last_refresh_error = self._refresh_backoff.record(exc)
        if self._log_service:
            self._log_service.warning("gateway.market", f"Binance cache refresh failed: {exc}")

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

    def _refresh_is_needed(self, force: bool) -> bool:
        return not self._refresh_is_backed_off() and (
            force or not self.has_live_cache() or self._cache_expired()
        )

    def _apply_refresh_success(
        self, symbols: list[dict[str, Any]], tickers: dict[str, dict[str, Any]]
    ) -> None:
        self._cache.set("__snapshot__", {"symbols": symbols, "tickers": tickers})
        self._cache_ts = time.monotonic()
        self._last_refresh_error = None
        self._refresh_backoff.clear()
        self._last_live_refresh_at = datetime.now(timezone.utc)
        if self._readiness_snapshot is not None and self._readiness_snapshot.status != "ok":
            self._readiness_snapshot = None
        if self._log_service:
            self._log_service.info(
                "gateway.market",
                f"Binance cache refreshed symbols={len(symbols)} tickers={len(tickers)}",
            )

    def _refresh_binance_cache(self, *, force: bool = False) -> bool:
        """维持 REST 快照；返回**这一次调用是否真的向上游取过证**。

        取证是**单飞**的：并发赶到（心跳、显式重连、刷新线）的调用共享同一次在途
        上游尝试及其结论，不排队各查各的——N 个并发恰好一次上游请求。快照仍新或
        限流冷却生效时直接返回 False——调用方据此决定 readiness 的证据时刻该不该
        刷新：没碰过上游就不能把 `checked_at` 盖成"现在"。
        """
        client = self._binance_client
        if client is None:
            return False
        with self._refresh_flight_lock:
            if not self._refresh_is_needed(force):
                return False
            attempt = self._inflight_refresh
            if attempt is None:
                attempt = _SnapshotAttempt()
                self._inflight_refresh = attempt
                leader = True
            else:
                leader = False
        if not leader:
            # 在途那次的上限由客户端超时兜住（快照端点单次尝试），等待是有限的。
            attempt.done.wait()
            return attempt.attempted
        try:
            attempt.attempted = self._attempt_snapshot_refresh(client)
        finally:
            with self._refresh_flight_lock:
                self._inflight_refresh = None
            attempt.done.set()
        return attempt.attempted

    def _attempt_snapshot_refresh(self, client: BinanceClient) -> bool:
        """单飞 leader 的一次真实取证：成功落缓存，失败折进退避与丢失标记。"""
        try:
            symbols = client.get_usdtm_symbols()
            tickers = client.get_ticker_24h()
        except BinanceClientError as exc:
            self._handle_refresh_failure(exc)
            return True
        if symbols and tickers:
            self._apply_refresh_success(symbols, tickers)
            return True
        self._last_refresh_error = "binance_snapshot_unavailable"
        if self._log_service:
            self._log_service.warning(
                "gateway.market", "Binance cache refresh failed: empty snapshot"
            )
        return True

    def refresh_readiness(self, *, force: bool = False) -> MarketReadinessSnapshot:
        if self._binance_client is None:
            return self._record_readiness(
                "fail", "unavailable", "Binance live client is unavailable", evidence_at=None
            )
        attempted = self._refresh_binance_cache(force=force)
        source = self.current_live_source()
        last_evidence = self._readiness_snapshot.checked_at if self._readiness_snapshot else None
        evidence_at = datetime.now(timezone.utc) if attempted else last_evidence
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

    def _remembered_readiness_snapshot(self) -> MarketReadinessSnapshot | None:
        """未过期的记忆快照；缺失或已过期返回 None，调用方必须重新取证。"""
        snapshot = self._readiness_snapshot
        if snapshot is None or snapshot.checked_at is None:
            # 没有证据时刻 = 从未真正取过证：没有"未过期"可言，调用方必须重新取证。
            return None
        age = datetime.now(timezone.utc) - snapshot.checked_at
        return None if age.total_seconds() > READINESS_SNAPSHOT_TTL_SECONDS else snapshot

    def _last_success_at_text(self) -> str:
        return (
            self._last_live_refresh_at.isoformat()
            if self._last_live_refresh_at is not None
            else "unknown"
        )

    def readiness_detail(self, source: MarketDataSource) -> str:
        if source == "live":
            if self._symbol_service.any_stream_ticker_is_fresh():
                return "fresh live stream ticker"
            return f"fresh live (last_success_at={self._last_success_at_text()})"
        if source == "cached":
            reason = localized_refresh_reason(self._last_refresh_error) or "refresh pending"
            return f"cached snapshot (last_success_at={self._last_success_at_text()}; {reason})"
        return localized_refresh_reason(self._last_refresh_error) or "unavailable"

    def analysis_ready(self) -> bool:
        snapshot = self.refresh_readiness(force=False)
        return snapshot.data_source == "live"

    def full_market_probe(
        self, symbol: str = "BTCUSDT", timeframe: str = "1h"
    ) -> BinanceMarketProbe:
        validate_symbol(symbol)
        if self._binance_client is None:
            raise ValueError("full_market_probe_requires_binance_client")
        probe = self._binance_client.full_market_probe(symbol=symbol, interval=timeframe)
        self._last_live_refresh_at = datetime.now(timezone.utc)
        self._last_refresh_error = None
        return probe

    def reconnect(self) -> MarketReadinessSnapshot:
        """用户显式重连：强制重新取证。共享在途尝试或立即单次尝试；只有上游限流
        冷却能拦（剩余秒数随响应如实返回），其余失败照常取证、照常汇报。"""
        return self.refresh_readiness(force=True)

    def refresh_backoff_retry_after(self) -> float | None:
        return self._refresh_backoff.retry_after_seconds(self._current_egress())

    def shutdown(self) -> None:
        self._stop_snapshot_refresher()
        if self._market_data_store is not None:
            self._market_data_store.close()

    def start_snapshot_refresher(self) -> None:
        """启动后台快照刷新（幂等），维持快照新鲜并在出口换新或限流过期后自动恢复。"""
        if self._refresher_thread is not None and self._refresher_thread.is_alive():
            return
        self._stop_refresher_event.clear()
        self._refresher_thread = threading.Thread(
            target=self._snapshot_refresh_loop, name="market-snapshot-refresher", daemon=True
        )
        self._refresher_thread.start()

    def _stop_snapshot_refresher(self) -> None:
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
                    time.monotonic() - self._cache_ts > SNAPSHOT_REFRESH_INTERVAL_SECONDS
                ):
                    self._refresh_binance_cache(force=True)
            except Exception as exc:
                if self._log_service:
                    self._log_service.warning(
                        "gateway.market",
                        f"Snapshot refresher iteration failed: {exc}",
                    )
            self._stop_refresher_event.wait(SNAPSHOT_REFRESH_INTERVAL_SECONDS)

    def list_symbols(
        self, *, limit: int = 50, offset: int = 0, query: str | None = None
    ) -> tuple[list[MarketSymbolListItem], int]:
        return self._symbol_service.list_symbols(limit=limit, offset=offset, query=query)

    def resolve_symbol(self, symbol: str) -> MarketSymbolListItem:
        return self._symbol_service.resolve_symbol(symbol)

    def resolve_symbols(self, symbols: list[str]) -> dict[str, MarketSymbolListItem]:
        return self._symbol_service.resolve_symbols(symbols)

    def list_symbol_items(self, symbols: list[str]) -> list[MarketSymbolListItem]:
        return self._symbol_service.list_symbol_items(symbols)

    def get_symbol_detail(self, symbol: str) -> MarketSymbolDetail:
        return self._symbol_service.get_symbol_detail(symbol)

    def live_symbol_ticker(self, symbol: str) -> dict[str, str]:
        return self._symbol_service.live_symbol_ticker(symbol)

    def live_symbol_ticker_times(self, symbol: str) -> tuple[datetime | None, datetime | None]:
        return self._symbol_service.live_symbol_ticker_times(symbol)

    def apply_stream_ticker(self, symbol: str, *, price: str, change_pct: str) -> None:
        self._symbol_service.apply_stream_ticker(symbol, price=price, change_pct=change_pct)

    def apply_stream_kline(
        self, symbol: str, timeframe: str, point: Mapping[str, object], closed: bool
    ) -> None:
        self._symbol_service.apply_stream_kline_price(symbol, price=point.get("close"))
        if self._market_data_store is not None:
            self._market_data_store.apply_realtime_kline(symbol, timeframe, point, closed)

    def persist_closed_stream_kline(
        self, symbol: str, timeframe: str, point: Mapping[str, object]
    ) -> None:
        if self._market_data_store is not None:
            self._market_data_store.apply_realtime_kline(symbol, timeframe, point, True)
