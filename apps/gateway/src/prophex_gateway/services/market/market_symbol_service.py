from __future__ import annotations

import threading
from datetime import datetime
from typing import Any, Callable

import httpx

from prophex_gateway.contracts.generated import (
    MarketDataSource,
)
from prophex_gateway.error_codes import MARKET_LIVE_UNAVAILABLE
from prophex_gateway.models.market import (
    MarketSnapshot,
    MarketSymbolDetail,
    MarketSymbolHeader,
    MarketSymbolListItem,
)
from prophex_gateway.services.infra.clock import SYSTEM_CLOCK, Clock
from prophex_gateway.services.infra.log_service import LogService
from prophex_gateway.services.infra.protocols import LatestReportReader, SymbolStatusProvider
from prophex_gateway.services.market.constants import CACHE_TTL
from prophex_gateway.services.market.market_formatting import (
    build_header_meta,
    format_change_pct,
    status_code_for_source,
    status_message_for_source,
    validate_symbol,
)


class MarketSymbolService:
    """交易品种列表与详情领域服务。

    负责从 REST 快照与 WebSocket 流式 ticker 叠加构建品种列表/详情，并叠加运行期
    分析状态。快照的**刷新**由 `MarketService` 的后台线独占；这里只读当前来源状态
    （`source_state`）与快照（`read_snapshot`），请求线程不替上游的慢买单。
    """

    def __init__(
        self,
        *,
        log_service: LogService | None,
        task_service: SymbolStatusProvider,
        report_service: LatestReportReader | None,
        source_state: Callable[[], MarketDataSource],
        read_snapshot: Callable[[], dict[str, Any] | None],
        last_live_refresh_at: Callable[[], datetime | None],
        clock: Clock = SYSTEM_CLOCK,
    ) -> None:
        self._log_service = log_service
        self._task_service = task_service
        self._report_service = report_service
        self._source_state = source_state
        self._read_snapshot = read_snapshot
        self._last_live_refresh_at = last_live_refresh_at
        self._clock = clock
        self._stream_tickers: dict[str, tuple[float, datetime, dict[str, str]]] = {}
        self._stream_kline_prices: dict[str, tuple[float, datetime, str]] = {}
        self._stream_ticker_lock = threading.Lock()

    @staticmethod
    def _match_symbols(items: list[MarketSymbolListItem], query: str) -> list[MarketSymbolListItem]:
        """按输入片段确定性排序候选：精确匹配 > `<BASE>USDT` > 前缀匹配 > 子串包含，同级按长度与字典序排列。"""
        needle = query.strip().upper()
        if not needle:
            return items
        usdt_exact = f"{needle}USDT"
        matched = [item for item in items if needle in item.symbol]
        matched.sort(
            key=lambda item: (
                0
                if item.symbol == needle
                else 1
                if item.symbol == usdt_exact
                else 2
                if item.symbol.startswith(needle)
                else 3,
                len(item.symbol),
                item.symbol,
            )
        )
        return matched

    def is_symbol_trading(self, symbol: str) -> bool | None:
        """目录尚未加载时返回 `None`；实时目录已加载时返回该合约是否仍在可交易列表中。"""
        snapshot = self._read_snapshot()
        symbols = snapshot.get("symbols") if isinstance(snapshot, dict) else None
        if not isinstance(symbols, list) or not symbols:
            return None
        target = symbol.strip().upper()
        return any(
            isinstance(row, dict) and str(row.get("symbol", "")).upper() == target
            for row in symbols
        )

    def list_symbols(
        self, *, limit: int = 50, offset: int = 0, query: str | None = None
    ) -> tuple[list[MarketSymbolListItem], int]:
        source = self._source_state()
        if source == "unavailable":
            raise ValueError(MARKET_LIVE_UNAVAILABLE)
        try:
            # 运行状态是**每项一次报告语料查找**的昂贵附件：先过滤再切片，
            # 只给这一页（≤ limit 项）装配，全宇宙 × 每标的的解码不进这条路径。
            items = self._build_live_symbol_items(source)
            if query:
                items = self._match_symbols(items, query)
            total = len(items)
            result = (
                self._with_runtime_statuses(items[offset : offset + limit]),
                total,
            )
            if self._log_service:
                self._log_service.info(
                    "gateway.market",
                    f"Symbol list requested limit={limit} offset={offset} source={source}"
                    + (f" query={query}" if query else ""),
                )
            return result
        except (httpx.HTTPError, httpx.TimeoutException, ValueError, OSError, RuntimeError) as exc:
            if self._log_service:
                self._log_service.warning("gateway.market", f"Symbol list fetch failed: {exc}")
            raise

    def resolve_symbol(self, symbol: str) -> MarketSymbolListItem:
        symbol = validate_symbol(symbol)
        source = self._source_state()
        if source == "unavailable":
            raise ValueError(MARKET_LIVE_UNAVAILABLE)
        for item in self._build_live_symbol_items(source):
            if item.symbol == symbol:
                return self._with_runtime_status(item)
        raise KeyError(symbol)

    def resolve_symbols(self, symbols: list[str]) -> dict[str, MarketSymbolListItem]:
        # 批量解析，避免 list_items 内每个 symbol 重复调用 resolve_symbol 产生的 N+1
        # （每次 resolve_symbol 都会重建 _build_live_symbol_items 全量列表）。
        symbols = [validate_symbol(symbol) for symbol in symbols]
        source = self._source_state()
        result: dict[str, MarketSymbolListItem] = {}
        if source == "unavailable":
            raise ValueError(MARKET_LIVE_UNAVAILABLE)
        live_items = {item.symbol: item for item in self._build_live_symbol_items(source)}
        ordered: list[MarketSymbolListItem] = []
        for symbol in symbols:
            if symbol not in live_items:
                raise KeyError(symbol)
            ordered.append(live_items[symbol])
        for item in self._with_runtime_statuses(ordered):
            result[item.symbol] = item
        return result

    def list_symbol_items(self, symbols: list[str]) -> list[MarketSymbolListItem]:
        """按给定顺序给这些标的各出一行。

        **列表是本地事实，报价是远端事实**：行情源 `unavailable` 时不再拒答整张列表，
        每一项都如实盖 `unavailable` / `--`，并照常叠加本地的任务与报告状态。自选列表
        因此仍可读——"没有报价"由每一项自己的字段说，不由"列表请求失败"说。与图表那条
        "源不是 live 不等于拒答"同一口径（`get_chart_window`）。
        """
        symbols = [validate_symbol(symbol) for symbol in symbols]
        source = self._source_state()
        if source == "unavailable":
            return self._with_runtime_statuses(
                [self._unavailable_item(symbol) for symbol in symbols]
            )
        # 快照只建一次；逐项取值，缺报价的那一项退到无报价行——一个标的没有 ticker 不该让
        # 整张自选列表失败（从这里抛 `KeyError` 且路由没接住的话，结果是一整个 500）。
        live_items = {item.symbol: item for item in self._build_live_symbol_items(source)}
        raw_items = [live_items.get(symbol) or self._unavailable_item(symbol) for symbol in symbols]
        return self._with_runtime_statuses(raw_items)

    def _unavailable_item(self, symbol: str) -> MarketSymbolListItem:
        """这一格没有报价时的行：占位值用 `--`，来源与状态字段逐项如实标注。"""
        return MarketSymbolListItem(
            symbol=symbol,
            price="--",
            change_24h="--",
            analysis_status="idle",
            direction=None,
            last_conclusion_at=None,
            data_source="unavailable",
            market_available=False,
            status_message=status_message_for_source("unavailable"),
            status_code=status_code_for_source("unavailable"),
        )

    def get_symbol_detail(self, symbol: str) -> MarketSymbolDetail:
        symbol = validate_symbol(symbol)
        source = self._source_state()
        if source == "unavailable":
            raise ValueError(MARKET_LIVE_UNAVAILABLE)
        try:
            result = self._build_live_detail(symbol, source)
            if self._log_service:
                self._log_service.info(
                    "gateway.market",
                    "Symbol detail requested",
                    symbol=symbol,
                )
            return result
        except (httpx.HTTPError, httpx.TimeoutException, ValueError, OSError) as exc:
            if self._log_service:
                self._log_service.warning(
                    "gateway.market",
                    f"Symbol detail fetch failed: {exc}",
                    symbol=symbol,
                )
            raise

    def _build_live_symbol_items(self, source: MarketDataSource) -> list[MarketSymbolListItem]:
        snapshot = self._read_snapshot()
        symbols = snapshot.get("symbols") if isinstance(snapshot, dict) else None
        tickers = snapshot.get("tickers") if isinstance(snapshot, dict) else None
        if not isinstance(symbols, list) or not isinstance(tickers, dict):
            return []
        items: list[MarketSymbolListItem] = []
        for symbol_row in symbols:
            if not isinstance(symbol_row, dict):
                continue
            symbol = str(symbol_row.get("symbol", ""))
            ticker = self.live_symbol_ticker(symbol) or tickers.get(symbol)
            if not isinstance(ticker, dict):
                continue
            items.append(
                MarketSymbolListItem(
                    symbol=symbol,
                    price=str(ticker.get("price", "--")),
                    change_24h=format_change_pct(ticker.get("change_pct")),
                    analysis_status="idle",
                    direction=None,
                    last_conclusion_at=None,
                    data_source=source,
                    market_available=source == "live",
                    status_message=status_message_for_source(source),
                    status_code=status_code_for_source(source),
                )
            )
        return items

    def _build_live_detail(self, symbol: str, source: MarketDataSource) -> MarketSymbolDetail:
        snapshot = self._read_snapshot()
        tickers = snapshot.get("tickers") if isinstance(snapshot, dict) else None
        if (
            not isinstance(tickers, dict)
            or symbol not in tickers
            or not isinstance(tickers[symbol], dict)
        ):
            raise KeyError(symbol)
        ticker = self.live_symbol_ticker(symbol) or tickers[symbol]
        price = str(ticker.get("price", "--"))
        change_24h = format_change_pct(ticker.get("change_pct"))
        list_item = self._with_runtime_status(
            MarketSymbolListItem(
                symbol=symbol,
                price=price,
                change_24h=change_24h,
                analysis_status="idle",
                direction=None,
                last_conclusion_at=None,
                data_source=source,
                market_available=source == "live",
                status_message=status_message_for_source(source),
                status_code=status_code_for_source(source),
            )
        )
        return MarketSymbolDetail(
            symbol=symbol,
            header=MarketSymbolHeader(
                title=symbol,
                meta=build_header_meta(
                    price=list_item.price,
                    change_24h=list_item.change_24h,
                    analysis_status=list_item.analysis_status,
                    last_conclusion_at=list_item.last_conclusion_at,
                ),
            ),
            market=MarketSnapshot(price=price, badges=[], levels=[]),
            data_source=source,
            market_available=source == "live",
            status_message=status_message_for_source(source),
            status_code=status_code_for_source(source),
            snapshot_at=self._last_live_refresh_at(),
            refreshed_at=self._last_live_refresh_at(),
        )

    def live_symbol_ticker(self, symbol: str) -> dict[str, str]:
        # A ticker event intentionally carries only the values Binance updates at
        # stream cadence. Overlay it onto the REST snapshot instead of replacing
        # it, otherwise downstream analysis loses quote volume and trade count.
        snapshot = self._read_snapshot()
        tickers = snapshot.get("tickers") if isinstance(snapshot, dict) else None
        base = tickers.get(symbol) if isinstance(tickers, dict) else None
        merged = dict(base) if isinstance(base, dict) else {}
        with self._stream_ticker_lock:
            now_mono = self._clock.monotonic()
            ticker_observed = -1.0
            entry = self._stream_tickers.get(symbol)
            if entry is not None:
                observed_at, _observed_wall, streamed = entry
                if now_mono - observed_at <= CACHE_TTL:
                    merged.update(streamed)
                    ticker_observed = observed_at
                else:
                    self._stream_tickers.pop(symbol, None)
            kline_entry = self._stream_kline_prices.get(symbol)
            if kline_entry is not None:
                kline_observed, _kline_wall, kline_price = kline_entry
                if now_mono - kline_observed <= CACHE_TTL:
                    if kline_observed > ticker_observed:
                        merged["price"] = kline_price
                else:
                    self._stream_kline_prices.pop(symbol, None)
        return merged

    def live_symbol_ticker_times(self, symbol: str) -> tuple[datetime | None, datetime | None]:
        """`(价格时刻, 24h 统计快照时刻)`：让 chat 说清“这个价是哪一刻的”。

        价格可能来自流式覆盖（只有 price/change_pct），24h 量/成交额/成交笔数仍来自
        REST 快照——两者都拿不到时给 `None`，不拿查询时刻冒充数据时刻。
        """
        snapshot_at = self._last_live_refresh_at()
        with self._stream_ticker_lock:
            now_mono = self._clock.monotonic()
            best_mono = -1.0
            best_wall: datetime | None = None
            entry = self._stream_tickers.get(symbol)
            if entry is not None:
                observed_at, observed_wall, _streamed = entry
                if now_mono - observed_at <= CACHE_TTL:
                    best_mono = observed_at
                    best_wall = observed_wall
                else:
                    self._stream_tickers.pop(symbol, None)
            kline_entry = self._stream_kline_prices.get(symbol)
            if kline_entry is not None:
                kline_observed, kline_wall, _kline_price = kline_entry
                if now_mono - kline_observed <= CACHE_TTL:
                    if kline_observed > best_mono:
                        best_wall = kline_wall
                else:
                    self._stream_kline_prices.pop(symbol, None)
            if best_wall is not None:
                return best_wall, snapshot_at
        return snapshot_at, snapshot_at

    def apply_stream_ticker(self, symbol: str, *, price: str, change_pct: str) -> None:
        """Overlay streamed values onto the same cache read by REST consumers."""
        observed_at = self._clock.monotonic()
        with self._stream_ticker_lock:
            self._stream_tickers[symbol] = (
                observed_at,
                self._clock.now(),
                {"price": price, "change_pct": change_pct},
            )

    def apply_stream_kline_price(self, symbol: str, *, price: object) -> None:
        """记录流式 K 线最新成交价，独立于 `24hrTicker` 新鲜度判断以免干扰流存活语义。"""
        if price is None:
            return
        price_text = str(price).strip()
        if not price_text:
            return
        observed_at = self._clock.monotonic()
        with self._stream_ticker_lock:
            self._stream_kline_prices[symbol] = (observed_at, self._clock.now(), price_text)

    def stream_ticker_is_fresh(self, symbol: str) -> bool:
        """**这个标的**的 ticker 新鲜吗——图表取数用它。

        与下面那个"整体还活着"是两个问题：这一条决定"这一个标的的最新那根要不要去上游补"，
        拿别的标的的 ticker 来作证，就是让 A 的推送替 B 的图背书。
        """
        with self._stream_ticker_lock:
            entry = self._stream_tickers.get(symbol)
            if entry is None:
                return False
            if self._clock.monotonic() - entry[0] > CACHE_TTL:
                self._stream_tickers.pop(symbol, None)
                return False
            return True

    def any_stream_ticker_is_fresh(self) -> bool:
        """**订阅集合里有一个标的的 ticker 新鲜**吗——"这条流还活着"用它。

        它回答的是全局问题：REST 快照（一份、含全部标的）还能不能当"仍然实时"用、
        就绪说明里那句 "fresh live stream ticker" 说不说得出口。那两处本来就不带标的，
        语义上也不该带——它们问的是"整条流有没有在送"。
        """
        with self._stream_ticker_lock:
            now = self._clock.monotonic()
            self._stream_tickers = {
                symbol: value
                for symbol, value in self._stream_tickers.items()
                if now - value[0] <= CACHE_TTL
            }
            return bool(self._stream_tickers)

    def _with_runtime_statuses(
        self, items: list[MarketSymbolListItem]
    ) -> list[MarketSymbolListItem]:
        if not items:
            return []
        batch_reader = getattr(self._report_service, "latest_conclusions_for_symbols", None)
        if not callable(batch_reader):
            return [self._with_runtime_status(item) for item in items]
        running_symbols = {
            item.symbol
            for item in items
            if self._task_service.get_symbol_status(item.symbol) == "running"
        }
        query_symbols = [item.symbol for item in items if item.symbol not in running_symbols]
        conclusions: dict[str, tuple[str | None, datetime]] = (
            batch_reader(query_symbols, statuses={"completed", "partial"}) if query_symbols else {}
        )
        enriched: list[MarketSymbolListItem] = []
        for item in items:
            if item.symbol in running_symbols:
                enriched.append(item.model_copy(update={"analysis_status": "running"}))
                continue
            conclusion = conclusions.get(item.symbol)
            if conclusion is None:
                enriched.append(
                    item.model_copy(update={"analysis_status": "idle", "last_conclusion_at": None})
                )
            else:
                direction, updated_at = conclusion
                enriched.append(
                    item.model_copy(
                        update={
                            "analysis_status": "ready",
                            "direction": direction,
                            "last_conclusion_at": updated_at,
                        }
                    )
                )
        return enriched

    def _with_runtime_status(self, item: MarketSymbolListItem) -> MarketSymbolListItem:
        active_status = self._task_service.get_symbol_status(item.symbol)
        if active_status == "running":
            return item.model_copy(update={"analysis_status": "running"})

        completed_report = (
            self._report_service.latest_for_symbol(item.symbol, statuses={"completed", "partial"})
            if self._report_service is not None
            else None
        )
        if completed_report is None:
            return item.model_copy(update={"analysis_status": "idle", "last_conclusion_at": None})

        return item.model_copy(
            update={
                "analysis_status": "ready",
                # 真实方向来自该 symbol 的最新完成报告；取不到就返回 None（前端不再
                # 把它渲染成"观察"这个系统从未得出的结论）。
                "direction": self._report_direction(completed_report),
                "last_conclusion_at": completed_report.updated_at,
            }
        )

    @staticmethod
    def _report_direction(report: object) -> str | None:
        """把报告 summary 的方向归一化为 long/short；无方向性结论时返回 None。

        上游 POP 归一化已把 偏多/偏空 映射为 long/short（见 pop_normalizer），
        neutral 表示没有方向性结论，不应冒充成"观察"。
        """
        summary = getattr(report, "summary", None)
        value = str(getattr(summary, "direction", "") or "").strip().lower()
        return {"long": "long", "short": "short", "偏多": "long", "偏空": "short"}.get(value)
