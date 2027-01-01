"""图表窗口与分析快照读取：请求路径零联网，取数失败按源如实盖章。"""

from __future__ import annotations

from collections.abc import Callable
from datetime import UTC, datetime

import httpx

from prophex_gateway.contracts.generated import TIMEFRAME_MS, MarketDataSource
from prophex_gateway.models.market import MarketChartPoint, MarketChartResponse
from prophex_gateway.models.technical import MarketAnalysisSnapshot, MarketSnapshotCandle
from prophex_gateway.services.infra.clock import SYSTEM_CLOCK, Clock
from prophex_gateway.services.infra.coverage import grid_floor, last_closed_epoch
from prophex_gateway.services.infra.log_service import LogService
from prophex_gateway.services.infra.protocols import MarketDataStoreBackend
from prophex_gateway.services.market.analysis_window import (
    ANALYSIS_WINDOW_BARS,
    ensure_analysis_window,
)
from prophex_gateway.services.market.binance_client import BinanceClient
from prophex_gateway.services.market.chart_request_cache import (
    ChartRequestCache,
    build_chart_cache_key,
)
from prophex_gateway.services.market.chart_windows import read_chart_window
from prophex_gateway.services.market.constants import CHART_POINT_LIMIT
from prophex_gateway.services.market.forming_bar import extract_forming_candle_from_store_rows
from prophex_gateway.services.market.market_formatting import (
    derive_chart_window_metrics,
    ohlc_is_usable,
    snapshot_candles,
    status_message_for_source,
    usable_live_price,
    validate_symbol,
)
from prophex_gateway.services.market.market_snapshot_cache import MarketSnapshotCache
from prophex_gateway.services.market.market_symbol_service import MarketSymbolService
from prophex_gateway.services.market.refresh_backoff import localized_refresh_reason


class MarketChartService:
    """按屏读取本地/上游 K 线，并组装分析用的只读快照。"""

    def __init__(
        self,
        *,
        symbol_service: MarketSymbolService,
        snapshots: MarketSnapshotCache,
        market_data_store: MarketDataStoreBackend | None,
        binance_client: BinanceClient | None,
        log_service: LogService | None,
        chart_requests: ChartRequestCache,
        clock: Clock = SYSTEM_CLOCK,
    ) -> None:
        self._symbol_service = symbol_service
        self._snapshots = snapshots
        self._market_data_store = market_data_store
        self._binance_client = binance_client
        self._log_service = log_service
        self._chart_requests = chart_requests
        self._clock = clock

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
        symbol = validate_symbol(symbol)
        source = self._snapshots.current_live_source()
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
                now_ms=self._clock.now_ms(),
            )
            if cacheable
            else None
        )
        started_at = self._clock.monotonic()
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

    def _elapsed_ms(self, started_at: float) -> int:
        return round((self._clock.monotonic() - started_at) * 1000)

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
                    localized_refresh_reason(self._snapshots.last_refresh_error()),
                    output_language,
                ),
                on_fetch_error=self._snapshots.record_fetch_error,
                output_language=output_language,
                clock=self._clock,
            ),
        )

    def build_snapshot(
        self,
        symbol: str,
        timeframe: str = "1h",
        progress_callback: Callable[[str], None] | None = None,
        output_language: str = "zh-CN",
        should_stop: Callable[[], bool] | None = None,
        limit: int = ANALYSIS_WINDOW_BARS,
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
        symbol = validate_symbol(symbol)
        if progress_callback is not None:
            progress_callback("market_core_loading")
        effective_limit = max(ANALYSIS_WINDOW_BARS, limit)
        self._emit_analysis_backfill(
            symbol,
            timeframe,
            progress_callback,
            output_language,
            should_stop=should_stop,
            required_bars=effective_limit,
        )
        chart = self.get_chart_window(
            symbol, timeframe=timeframe, limit=effective_limit, include_forming=False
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
        self._snapshots.ensure_snapshot_fresh()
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
            now_ms = int(now_fn()) if callable(now_fn) else self._clock.now_ms()
        except (OSError, ValueError):
            return None
        return extract_forming_candle_from_store_rows(rows, timeframe=timeframe, now_ms=now_ms)

    def build_anchored_snapshot(
        self,
        symbol: str,
        timeframe: str,
        anchor_time: datetime,
        *,
        end_time: datetime | None = None,
        max_bars: int = 5000,
    ) -> MarketAnalysisSnapshot | None:
        """按锚点时间直读本地闭盘 K 线区间，供 Anchored VWAP 绕过 600 根固定窗口截断。"""
        store = self._market_data_store
        if store is None or timeframe not in TIMEFRAME_MS:
            return None
        symbol = validate_symbol(symbol)
        now_fn = getattr(store, "now", None)
        now_ms = int(now_fn()) if callable(now_fn) else self._clock.now_ms()
        last_closed = last_closed_epoch(now_ms, timeframe)
        if end_time is not None:
            end_dt = end_time if end_time.tzinfo is not None else end_time.replace(tzinfo=UTC)
            end_ms = min(last_closed, int(end_dt.timestamp() * 1000))
        else:
            end_ms = last_closed
        anchor_dt = (
            anchor_time if anchor_time.tzinfo is not None else anchor_time.replace(tzinfo=UTC)
        )
        anchor_ms = int(anchor_dt.timestamp() * 1000)
        start_ms = max(0, grid_floor(anchor_ms, timeframe))
        if end_ms < 0 or start_ms > end_ms:
            return None
        read_range = getattr(store, "read_range_local", None)
        if not callable(read_range):
            return None
        try:
            rows = read_range(symbol, timeframe, start_ms, end_ms, limit=max_bars)
        except (OSError, ValueError):
            return None
        if not isinstance(rows, list):
            return None
        points: list[MarketChartPoint] = []
        for row in rows:
            ts_ms = row.get("open_time")
            if not isinstance(ts_ms, int):
                continue
            o, h, low, c, v = (
                str(row.get("open") or ""),
                str(row.get("high") or ""),
                str(row.get("low") or ""),
                str(row.get("close") or ""),
                str(row.get("volume") or "0"),
            )
            if not ohlc_is_usable((o, h, low, c)):
                continue
            points.append(
                MarketChartPoint(
                    ts=datetime.fromtimestamp(ts_ms / 1000, tz=UTC),
                    open=o,
                    high=h,
                    low=low,
                    close=c,
                    volume=v,
                )
            )
        if not points:
            return None
        return MarketAnalysisSnapshot(
            symbol=symbol,
            timeframe=timeframe,
            candles=snapshot_candles(points),
        )

    def _emit_analysis_backfill(
        self,
        symbol: str,
        timeframe: str,
        progress_callback: Callable[..., None] | None,
        output_language: str = "zh-CN",
        *,
        should_stop: Callable[[], bool] | None = None,
        required_bars: int = ANALYSIS_WINDOW_BARS,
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
            required_bars=required_bars,
            log_service=self._log_service,
            should_stop=should_stop,
        )
        if backfill is not None and progress_callback is not None:
            progress_callback("market_backfill", backfill_detail=backfill.detail(output_language))
