"""纯确定性研究事实与管仓推演统一外观服务（无 LLM、零反向依赖）。"""

from __future__ import annotations

import math
from collections.abc import Callable
from datetime import UTC, datetime
from typing import Protocol

from prophex_gateway.contracts.generated import (
    TIMEFRAME_MS,
    AnalogPresetId,
    PositionActionKind,
    RecognitionScale,
    TradeDirection,
)
from prophex_gateway.models.alerts import PriceAlertResponse
from prophex_gateway.models.chart_objects import ChartAssetResponse
from prophex_gateway.models.recognition import RecognitionScanResponse
from prophex_gateway.models.report_outcome import ReportPlanOutcome
from prophex_gateway.models.reports import AnalysisReport
from prophex_gateway.models.research import (
    CyclePositionSummary,
    DailyHistoryFillResponse,
    DeribitOptionWallSnapshot,
    HistoricalAnalogSummary,
    MacroRegimeSnapshot,
    MarketBreadthSummary,
    PositionActionSimulation,
    ReportOutcomeAggregate,
    ReportToNowDiff,
    ReportUserDecision,
    SessionFlowSummary,
    VolumeProfileSummary,
)
from prophex_gateway.models.technical import DerivativeMarketContext, MarketSnapshotCandle
from prophex_gateway.services.infra.clock import SYSTEM_CLOCK, Clock
from prophex_gateway.services.infra.coverage import last_closed_epoch
from prophex_gateway.services.infra.price_decimal import finite_decimal
from prophex_gateway.services.market.binance_client import BinanceClientError
from prophex_gateway.services.research_facts.historical_analogs import (
    MIN_HISTORY_DAYS,
    scan_historical_analogs,
)
from prophex_gateway.services.research_facts.market_breadth import (
    BreadthMarketClient,
    BreadthProgressCallback,
    MarketBreadthScanner,
)
from prophex_gateway.services.research_facts.position_simulator import (
    simulate_position_action as _simulate_position_action,
)
from prophex_gateway.services.research_facts.report_review import (
    aggregate_report_outcomes,
    build_report_to_now_diff,
)
from prophex_gateway.services.research_facts.session_flow import compute_session_flow
from prophex_gateway.services.research_facts.volume_profile import compute_volume_profile

_DAY_MS = TIMEFRAME_MS["1d"]
_DAILY_FILL_MAX_PAGES = 3


class DailyHistoryFillCancelled(RuntimeError):
    """日线全历史补齐在分页检查点收到取消信号。"""


DailyHistoryProgressCallback = Callable[[int, int], None]


def _row_epoch_ms(row: dict[str, object]) -> int | None:
    raw_ts = row.get("ts")
    if isinstance(raw_ts, int):
        return raw_ts
    if isinstance(raw_ts, str):
        try:
            parsed = datetime.fromisoformat(raw_ts.replace("Z", "+00:00"))
            dt = parsed if parsed.tzinfo is not None else parsed.replace(tzinfo=UTC)
            return int(dt.timestamp() * 1000)
        except ValueError:
            return None
    return None


class FactsKlineStore(Protocol):
    def read_window(
        self, symbol: str, timeframe: str, start_epoch: int, end_epoch: int
    ) -> list[dict[str, object]]: ...

    def ensure_range(
        self,
        symbol: str,
        timeframe: str,
        start_epoch: int,
        end_epoch: int,
        *,
        max_pages: int | None = None,
        should_stop: Callable[[], bool] | None = None,
        on_page: Callable[[int], None] | None = None,
    ) -> object: ...


class FactsMarketReader(Protocol):
    def live_symbol_ticker(self, symbol: str) -> dict[str, str]: ...

    def cached_derivatives_context(self, symbol: str) -> DerivativeMarketContext | None: ...


class FactsReportReader(Protocol):
    def get(self, report_id: str) -> AnalysisReport: ...

    def list(
        self, *, symbol: str | None = None, limit: int = 50, offset: int = 0
    ) -> list[AnalysisReport]: ...


class FactsOutcomeReader(Protocol):
    def evaluate(self, report: AnalysisReport) -> ReportPlanOutcome: ...


class FactsMacroReader(Protocol):
    def get_cached_regime_snapshot(
        self,
        *,
        btc_daily_candles: list[dict[str, object]],
        language: str = "zh-CN",
    ) -> MacroRegimeSnapshot: ...

    def get_cached_option_wall(self, currency: str = "BTC") -> DeribitOptionWallSnapshot: ...


class FactsDecisionReader(Protocol):
    def get_report_decision(self, report_id: str) -> ReportUserDecision | None: ...

    def list_report_decisions(
        self, report_ids: list[str] | None = None
    ) -> dict[str, ReportUserDecision]: ...


class FactsAssetReader(Protocol):
    def list_assets(self, symbol: str) -> list[ChartAssetResponse]: ...


class FactsAlertReader(Protocol):
    def list_alerts(self, *, symbol: str | None = None) -> list[PriceAlertResponse]: ...


class FactsWatchlistReader(Protocol):
    def list_symbols(self) -> list[str]: ...


class FactsRecognitionReader(Protocol):
    def scan(
        self,
        *,
        symbol: str,
        timeframe: str,
        candles: list[MarketSnapshotCandle],
        scale: RecognitionScale = "standard",
        language: str = "zh-CN",
        live_price: float | None = None,
    ) -> RecognitionScanResponse: ...


def _rows_to_snapshot_candles(rows: list[dict[str, object]]) -> list[MarketSnapshotCandle]:
    out: list[MarketSnapshotCandle] = []
    for row in rows:
        raw_ts = row.get("ts")
        if isinstance(raw_ts, int):
            ts_dt = datetime.fromtimestamp(raw_ts / 1000, tz=UTC)
        elif isinstance(raw_ts, str):
            try:
                parsed = datetime.fromisoformat(raw_ts.replace("Z", "+00:00"))
                ts_dt = parsed if parsed.tzinfo is not None else parsed.replace(tzinfo=UTC)
            except ValueError:
                continue
        else:
            continue
        out.append(
            MarketSnapshotCandle(
                ts=ts_dt,
                open=str(row.get("open", "0")),
                high=str(row.get("high", "0")),
                low=str(row.get("low", "0")),
                close=str(row.get("close", "0")),
                volume=str(row.get("volume", "0")),
                quote_volume=str(row["quote_volume"])
                if row.get("quote_volume") is not None
                else None,
                taker_buy_base_volume=(
                    str(row["taker_buy_base_volume"])
                    if row.get("taker_buy_base_volume") is not None
                    else None
                ),
                taker_buy_quote_volume=(
                    str(row["taker_buy_quote_volume"])
                    if row.get("taker_buy_quote_volume") is not None
                    else None
                ),
            )
        )
    return out


class ResearchFactsService:
    """全站共享确定性事实引擎：供研究台 0-Token 态势舱、研究编排与 Chat 工具共同消费。"""

    def __init__(
        self,
        *,
        kline_store: FactsKlineStore,
        market_service: FactsMarketReader,
        report_service: FactsReportReader,
        outcome_service: FactsOutcomeReader,
        decision_reader: FactsDecisionReader,
        macro_service: FactsMacroReader | None = None,
        breadth_client: BreadthMarketClient | None = None,
        watchlist_service: FactsWatchlistReader | None = None,
        chart_asset_service: FactsAssetReader | None = None,
        alert_service: FactsAlertReader | None = None,
        recognition_service: FactsRecognitionReader | None = None,
        now_fn: Callable[[], datetime] | None = None,
        clock: Clock = SYSTEM_CLOCK,
    ) -> None:
        self._kline_store = kline_store
        self._market = market_service
        self._reports = report_service
        self._outcomes = outcome_service
        self._decisions = decision_reader
        self._macro = macro_service
        self._breadth = MarketBreadthScanner(breadth_client, now_fn=now_fn, clock=clock)
        self._watchlist = watchlist_service
        self._assets = chart_asset_service
        self._alerts = alert_service
        self._recognition = recognition_service
        self._now_fn = now_fn or clock.now

    def _now_ms(self) -> int:
        return int(self._now_fn().astimezone(UTC).timestamp() * 1000)

    def read_local_daily(self, symbol: str, *, days: int = 2600) -> list[dict[str, object]]:
        end_ms = last_closed_epoch(self._now_ms(), "1d")
        start_ms = max(0, end_ms - days * _DAY_MS)
        return self._kline_store.read_window(symbol.upper(), "1d", start_ms, end_ms)

    def cycle_position(self, symbol: str) -> CyclePositionSummary:
        sym = symbol.upper()
        rows = self.read_local_daily(sym, days=420)
        closes: list[float] = []
        highs: list[float] = []
        for row in rows:
            c_dec = finite_decimal(row.get("close"))
            h_dec = finite_decimal(row.get("high"))
            if c_dec is None or c_dec <= 0:
                continue
            c_val = float(c_dec)
            closes.append(c_val)
            highs.append(float(h_dec) if h_dec is not None and h_dec > 0 else c_val)
        if not closes:
            return CyclePositionSummary(symbol=sym, bars_covered=0)
        cur = closes[-1]
        ma200: float | None = None
        ma200_dev: float | None = None
        if len(closes) >= 200:
            ma200 = round(sum(closes[-200:]) / 200.0, 2)
            if ma200 > 0:
                ma200_dev = round((cur - ma200) / ma200 * 100.0, 2)
        window_high = max(highs[-365:]) if highs else cur
        dd_pct = round((cur - window_high) / window_high * 100.0, 2) if window_high > 0 else None

        def _ann_vol(window: int) -> float | None:
            if len(closes) <= window:
                return None
            rets = [
                math.log(closes[i] / closes[i - 1])
                for i in range(len(closes) - window, len(closes))
                if closes[i - 1] > 0 and closes[i] > 0
            ]
            if len(rets) < max(8, window // 2):
                return None
            mean = sum(rets) / len(rets)
            var = sum((r - mean) ** 2 for r in rets) / len(rets)
            return round(math.sqrt(var * 365.0) * 100.0, 1)

        return CyclePositionSummary(
            symbol=sym,
            close=round(cur, 2),
            ma200=ma200,
            ma200_deviation_pct=ma200_dev,
            drawdown_from_high_pct=dd_pct,
            realized_vol_20d_pct=_ann_vol(20),
            realized_vol_90d_pct=_ann_vol(90),
            bars_covered=len(closes),
        )

    def volume_profile(
        self,
        symbol: str,
        *,
        lookback_days: int = 180,
        bucket_count: int = 32,
    ) -> VolumeProfileSummary:
        sym = symbol.upper()
        end_ms = last_closed_epoch(self._now_ms(), "1d")
        start_ms = max(0, end_ms - lookback_days * _DAY_MS)
        # 优先使用 4h（精度更高），本地未覆盖时平滑回退到 1d，确保离线可用。
        tf = "4h" if lookback_days <= 365 else "1d"
        rows = self._kline_store.read_window(sym, tf, start_ms, end_ms)
        if len(rows) < 20 and tf != "1d":
            tf = "1d"
            rows = self._kline_store.read_window(sym, "1d", start_ms, end_ms)
        live_raw = self._market.live_symbol_ticker(sym).get("price")
        live_dec = finite_decimal(live_raw)
        live_float = float(live_dec) if live_dec is not None and live_dec > 0 else None
        return compute_volume_profile(
            rows,
            symbol=sym,
            timeframe=tf,
            lookback_days=lookback_days,
            bucket_count=bucket_count,
            current_price=live_float,
        )

    def session_flow(
        self,
        symbol: str,
        *,
        lookback_days: int = 30,
        language: str = "zh-CN",
    ) -> SessionFlowSummary:
        sym = symbol.upper()
        end_ms = last_closed_epoch(self._now_ms(), "1h")
        start_ms = max(0, end_ms - lookback_days * _DAY_MS)
        tf = "15m" if lookback_days <= 14 else "1h"
        rows = self._kline_store.read_window(sym, tf, start_ms, end_ms)
        if not rows and tf == "15m":
            tf = "1h"
            rows = self._kline_store.read_window(sym, "1h", start_ms, end_ms)
        return compute_session_flow(
            rows,
            symbol=sym,
            timeframe=tf,
            lookback_days=lookback_days,
            language=language,
        )

    def historical_analogs(
        self,
        symbol: str,
        *,
        preset: AnalogPresetId = "extreme_oversold_volume",
        threshold: float | None = None,
        language: str = "zh-CN",
    ) -> HistoricalAnalogSummary:
        sym = symbol.upper()
        rows = self.read_local_daily(sym, days=3000)
        return scan_historical_analogs(
            rows,
            symbol=sym,
            preset=preset,
            threshold=threshold,
            language=language,
        )

    def fill_full_daily_history(
        self,
        symbol: str,
        *,
        force: bool = False,
        should_stop: Callable[[], bool] | None = None,
        progress: DailyHistoryProgressCallback | None = None,
    ) -> DailyHistoryFillResponse:
        """显式按需拉取全历史 1D 日线（约 2–3 次分页请求覆盖 6–7 年，绝不在只读路径隐式调用）。"""
        sym = symbol.upper()
        if should_stop is not None and should_stop():
            raise DailyHistoryFillCancelled("daily_history_fill_cancelled")
        end_ms = last_closed_epoch(self._now_ms(), "1d")
        # 2019-09-01 UTC（Binance USDⓈ-M 永续上线起点）
        start_ms = int(datetime(2019, 9, 1, tzinfo=UTC).timestamp() * 1000)
        existing = self._kline_store.read_window(sym, "1d", start_ms, end_ms)
        earliest_ms = _row_epoch_ms(existing[0]) if existing else None
        latest_ms = _row_epoch_ms(existing[-1]) if existing else None
        contiguous = (
            earliest_ms is not None
            and latest_ms is not None
            and ((latest_ms - earliest_ms) // _DAY_MS + 1) == len(existing)
        )
        if (
            not force
            and len(existing) >= 1800
            and latest_ms is not None
            and latest_ms >= end_ms
            and contiguous
        ):
            return DailyHistoryFillResponse(
                symbol=sym,
                status="already_sufficient",
                bars_stored=len(existing),
                history_days_covered=len(existing),
            )
        if progress is not None:
            progress(0, _DAILY_FILL_MAX_PAGES)
        try:
            self._kline_store.ensure_range(
                sym,
                "1d",
                start_ms,
                end_ms,
                max_pages=_DAILY_FILL_MAX_PAGES,
                should_stop=should_stop,
                on_page=(
                    (lambda page: progress(min(page, _DAILY_FILL_MAX_PAGES), _DAILY_FILL_MAX_PAGES))
                    if progress is not None
                    else None
                ),
            )
        except (BinanceClientError, RuntimeError, ValueError, OSError) as exc:
            if should_stop is not None and should_stop():
                raise DailyHistoryFillCancelled("daily_history_fill_cancelled") from exc
            return DailyHistoryFillResponse(
                symbol=sym,
                status="upstream_unavailable",
                bars_stored=len(existing),
                history_days_covered=len(existing),
                detail=str(exc),
            )
        if should_stop is not None and should_stop():
            raise DailyHistoryFillCancelled("daily_history_fill_cancelled")
        updated = self._kline_store.read_window(sym, "1d", start_ms, end_ms)
        return DailyHistoryFillResponse(
            symbol=sym,
            status="ok",
            bars_stored=len(updated),
            history_days_covered=len(updated),
            detail=None if len(updated) >= MIN_HISTORY_DAYS else "symbol_listed_recently",
        )

    def market_breadth(
        self,
        *,
        top_n: int = 50,
        force: bool = False,
        language: str = "zh-CN",
        should_stop: Callable[[], bool] | None = None,
        progress: BreadthProgressCallback | None = None,
    ) -> MarketBreadthSummary:
        watch = self._watchlist.list_symbols() if self._watchlist is not None else []
        return self._breadth.scan(
            watchlist_symbols=watch,
            top_n=top_n,
            force=force,
            language=language,
            should_stop=should_stop,
            progress=progress,
        )

    def cached_market_breadth(self, *, language: str = "zh-CN") -> MarketBreadthSummary:
        cached = self._breadth.cached_latest(language=language)
        if cached is not None:
            return cached
        return MarketBreadthSummary(status="not_scanned")

    def macro_regime(self, *, language: str = "zh-CN") -> MacroRegimeSnapshot:
        if self._macro is None:
            return MacroRegimeSnapshot(as_of=self._now_fn().astimezone(UTC))
        btc_rows = self.read_local_daily("BTCUSDT", days=420)
        return self._macro.get_cached_regime_snapshot(btc_daily_candles=btc_rows, language=language)

    def option_wall(self, symbol_or_currency: str = "BTC") -> DeribitOptionWallSnapshot:
        ccy = symbol_or_currency.upper().removesuffix("USDT").removesuffix("USDC")
        if ccy not in {"BTC", "ETH"}:
            ccy = "BTC"
        if self._macro is None:
            return DeribitOptionWallSnapshot(currency=ccy, status="never_synced")
        return self._macro.get_cached_option_wall(ccy)

    def report_review_aggregate(
        self, *, symbol: str | None = None, limit: int = 40
    ) -> ReportOutcomeAggregate:
        reports = self._reports.list(symbol=symbol, limit=max(1, min(limit, 100)), offset=0)
        batch_eval = getattr(self._outcomes, "evaluate_many", None)
        outcomes = (
            batch_eval(reports)
            if callable(batch_eval)
            else [self._outcomes.evaluate(rpt) for rpt in reports]
        )
        pairs = list(zip(reports, outcomes, strict=True))
        decisions = self._decisions.list_report_decisions([rpt.report_id for rpt in reports])
        return aggregate_report_outcomes(
            pairs,
            decisions=decisions,
            as_of=self._now_fn().astimezone(UTC),
            symbol_filter=symbol,
        )

    def diff_report_to_now(self, report_id: str, *, language: str = "zh-CN") -> ReportToNowDiff:
        report = self._reports.get(report_id)
        outcome = self._outcomes.evaluate(report)
        sym = report.symbol.upper()
        cur_price = self._market.live_symbol_ticker(sym).get("price")
        cur_deriv = self._market.cached_derivatives_context(sym)
        assets = self._assets.list_assets(sym) if self._assets is not None else []
        alerts = self._alerts.list_alerts(symbol=sym) if self._alerts is not None else []
        decision = self._decisions.get_report_decision(report_id)

        recognized_items = []
        if self._recognition is not None and outcome.timeframe in TIMEFRAME_MS:
            tf = outcome.timeframe
            end_ms = last_closed_epoch(self._now_ms(), tf)
            span_ms = TIMEFRAME_MS[tf] * 260
            raw_rows = self._kline_store.read_window(sym, tf, max(0, end_ms - span_ms), end_ms)
            if raw_rows:
                cur_dec = finite_decimal(cur_price)
                scan = self._recognition.scan(
                    symbol=sym,
                    timeframe=tf,
                    candles=_rows_to_snapshot_candles(raw_rows),
                    scale="standard",
                    language=language,
                    live_price=float(cur_dec) if cur_dec is not None and cur_dec > 0 else None,
                )
                recognized_items = list(scan.items)

        return build_report_to_now_diff(
            report=report,
            outcome=outcome,
            current_price=cur_price,
            current_derivatives=cur_deriv,
            recognized_items=recognized_items,
            current_assets=assets,
            current_alerts=alerts,
            user_decision=decision,
            as_of=self._now_fn().astimezone(UTC),
        )

    def simulate_position_action(
        self,
        *,
        symbol: str,
        direction: TradeDirection,
        action: PositionActionKind,
        entry_price: object,
        position_size: object,
        new_stop_loss: object,
        current_price: object = None,
        initial_stop_loss: object = None,
        target_price: object = None,
        reduce_pct: object = None,
        reduce_price: object = None,
        add_size: object = None,
        add_price: object = None,
        account_capital: object = None,
        max_risk_pct: object = None,
        language: str = "zh-CN",
    ) -> PositionActionSimulation:
        sym = symbol.upper()
        eff_price = current_price
        if eff_price is None or (isinstance(eff_price, str) and not eff_price.strip()):
            cached_p = self._market.live_symbol_ticker(sym).get("price")
            if not cached_p:
                raise ValueError(f"未提供 current_price 且本地暂无 {sym} 缓存现价")
            eff_price = cached_p
        return _simulate_position_action(
            symbol=sym,
            direction=direction,
            action=action,
            entry_price=entry_price,
            position_size=position_size,
            current_price=eff_price,
            new_stop_loss=new_stop_loss,
            initial_stop_loss=initial_stop_loss,
            target_price=target_price,
            reduce_pct=reduce_pct,
            reduce_price=reduce_price,
            add_size=add_size,
            add_price=add_price,
            account_capital=account_capital,
            max_risk_pct=max_risk_pct,
            language=language,
        )
