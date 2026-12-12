"""宏观与期权服务：纯本地 0-网络态势读取 + 显式按需单源隔离同步。"""

from __future__ import annotations

import math
import time
from collections.abc import Callable, Mapping, Sequence
from datetime import UTC, datetime, timedelta
from threading import Lock
from typing import Final, Protocol

from prophex_gateway.models.research import (
    CrossAssetCorrelationItem,
    DeribitOptionWallSnapshot,
    MacroMetricReading,
    MacroPressureLabel,
    MacroRegimeLabel,
    MacroRegimeSnapshot,
    MacroSourceStatusItem,
    ResearchUpstreamSource,
)
from prophex_gateway.services.infra.log_service import LogService
from prophex_gateway.services.infra.proxy import ProxyRuntime
from prophex_gateway.services.macro.macro_clients import (
    DeribitPublicClient,
    FredCsvClient,
    MacroUpstreamError,
    StooqCsvClient,
    YahooChartClient,
)
from prophex_gateway.services.macro.macro_store import MacroDataStore

FRED_SERIES_SPECS: Final[tuple[tuple[str, str, str, str], ...]] = (
    ("DGS10", "美债 10Y 名义利率", "US 10Y Treasury", "%"),
    ("DFII10", "美债 10Y 实际利率", "US 10Y TIPS Real Yield", "%"),
    ("T10Y2Y", "美债 10Y-2Y 利差", "US 10Y-2Y Treasury Spread", "%"),
    ("DTWEXBGS", "广义美元指数", "Broad USD Index", ""),
    ("VIXCLS", "标普波动率 VIX", "CBOE VIX", ""),
    ("BAMLH0A0HYM2", "高收益信用利差 OAS", "US High Yield OAS", "%"),
    ("DEXJPUS", "美元/日元", "USD/JPY", ""),
    ("DEXCHUS", "美元/人民币", "USD/CNY", ""),
)

# 美联储净流动性原始三件套：WALCL/WTREGEN 单位百万美元，RRPONTSYD 单位十亿美元。
_FRED_NET_LIQUIDITY_RAW: Final[tuple[str, ...]] = ("WALCL", "WTREGEN", "RRPONTSYD")

# 跨资产日线（主源 Yahoo Finance Chart v8；美股核心指数支持 FRED 官方 CSV 冷备，其余支持 Stooq CSV 尽力冷备）。
CROSS_ASSET_SPECS: Final[tuple[tuple[str, str, str, str | None, str], ...]] = (
    ("^NDX", "纳斯达克 100", "Nasdaq 100", "NASDAQ100", "^ndx"),
    ("^GSPC", "标普 500", "S&P 500", "SP500", "^spx"),
    ("GC=F", "COMEX 黄金", "Gold Futures (COMEX)", None, "xauusd"),
    ("SOXX", "半导体 ETF (SOXX)", "Semiconductors ETF (SOXX)", None, "soxx.us"),
    ("XLU", "公用事业 ETF (XLU)", "US Utilities ETF (XLU)", None, "xlu.us"),
    ("HYG", "高收益债 ETF (HYG)", "US High Yield ETF (HYG)", None, "hyg.us"),
    ("IEF", "美债 7-10Y ETF (IEF)", "US 7-10Y Treasury ETF (IEF)", None, "ief.us"),
    ("ASHR", "沪深 300 ETF (ASHR)", "China A-Shares ETF (ASHR)", None, "ashr.us"),
)

_SYNC_FRESH_HOURS: Final[int] = 12
_COOLDOWN_MINUTES_RATE_LIMIT: Final[int] = 15
_COOLDOWN_MINUTES_REGION: Final[int] = 30
_DEFAULT_YAHOO_PACE_SECONDS: Final[float] = 0.25


def _daily_returns(points: Sequence[tuple[str, float]]) -> dict[str, float]:
    ordered = sorted(points, key=lambda item: item[0])
    returns: dict[str, float] = {}
    for idx in range(1, len(ordered)):
        prev_val = ordered[idx - 1][1]
        cur_day, cur_val = ordered[idx]
        if prev_val > 0 and cur_val > 0:
            returns[cur_day] = (cur_val - prev_val) / prev_val
    return returns


def _pearson(xs: Sequence[float], ys: Sequence[float]) -> float | None:
    n = len(xs)
    if n < 8 or n != len(ys):
        return None
    mx = sum(xs) / n
    my = sum(ys) / n
    num = sum((x - mx) * (y - my) for x, y in zip(xs, ys, strict=True))
    dx = math.sqrt(sum((x - mx) ** 2 for x in xs))
    dy = math.sqrt(sum((y - my) ** 2 for y in ys))
    if dx <= 0 or dy <= 0:
        return None
    return round(max(-1.0, min(1.0, num / (dx * dy))), 3)


def _percentile_rank(
    values: Sequence[float], current: float, *, min_points: int = 20
) -> float | None:
    if len(values) < min_points:
        return None
    below_or_eq = sum(1 for item in values if item <= current)
    return round(below_or_eq / len(values) * 100.0, 1)


def _latest_on_or_before(
    series: Sequence[tuple[str, float]], target_day: str, *, max_lag_days: int = 14
) -> float | None:
    try:
        target_dt = datetime.strptime(target_day, "%Y-%m-%d").replace(tzinfo=UTC)
    except ValueError:
        return None
    matched_val: float | None = None
    matched_day: str | None = None
    for day, val in series:
        if day <= target_day:
            matched_day = day
            matched_val = val
        else:
            break
    if matched_day is None or matched_val is None:
        return None
    try:
        lag = (target_dt - datetime.strptime(matched_day, "%Y-%m-%d").replace(tzinfo=UTC)).days
    except ValueError:
        return None
    return matched_val if 0 <= lag <= max_lag_days else None


def _compute_fed_net_liquidity(
    walcl: Sequence[tuple[str, float]],
    tga: Sequence[tuple[str, float]],
    rrp: Sequence[tuple[str, float]],
) -> list[tuple[str, float]]:
    """按 FRED 单位规范计算美联储净流动性（万亿美元）：(WALCL - WTREGEN - RRPONTSYD*1000) / 1e6。"""
    if not walcl or not tga or not rrp:
        return []
    ordered_walcl = sorted(walcl, key=lambda item: item[0])
    ordered_tga = sorted(tga, key=lambda item: item[0])
    ordered_rrp = sorted(rrp, key=lambda item: item[0])
    points: list[tuple[str, float]] = []
    for day, walcl_m in ordered_walcl:
        tga_m = _latest_on_or_before(ordered_tga, day)
        rrp_b = _latest_on_or_before(ordered_rrp, day)
        if tga_m is None or rrp_b is None:
            continue
        net_liq_trillions = (walcl_m - tga_m - rrp_b * 1000.0) / 1_000_000.0
        if math.isfinite(net_liq_trillions):
            points.append((day, round(net_liq_trillions, 3)))
    return points


def _btc_daily_map(btc_candles: Sequence[Mapping[str, object]]) -> list[tuple[str, float]]:
    by_day: dict[str, float] = {}
    for row in btc_candles:
        raw_ts = row.get("ts")
        raw_close = row.get("close")
        if raw_ts is None or raw_close is None:
            continue
        day: str | None = None
        if isinstance(raw_ts, int):
            day = datetime.fromtimestamp(raw_ts / 1000, tz=UTC).strftime("%Y-%m-%d")
        elif isinstance(raw_ts, str) and len(raw_ts) >= 10:
            day = raw_ts[:10]
        try:
            close_val = float(str(raw_close))
        except ValueError:
            continue
        if day and math.isfinite(close_val) and close_val > 0:
            by_day[day] = close_val
    return sorted(by_day.items())


def _classify_pressure(metrics_by_id: Mapping[str, MacroMetricReading]) -> MacroPressureLabel:
    oas = metrics_by_id.get("BAMLH0A0HYM2")
    vix = metrics_by_id.get("VIXCLS")
    tips = metrics_by_id.get("DFII10")
    dgs10 = metrics_by_id.get("DGS10")

    if oas is None and vix is None and tips is None and dgs10 is None:
        return "unknown"
    oas_val = float(oas.value) if oas and oas.value else None
    vix_val = float(vix.value) if vix and vix.value else None
    oas_pct = oas.percentile_252d if oas else None
    tips_pct = tips.percentile_252d if tips else None
    dgs10_pct = dgs10.percentile_252d if dgs10 else None

    if (oas_val is not None and oas_val >= 5.0) or (
        oas_pct is not None and oas_pct >= 90.0 and vix_val is not None and vix_val >= 28.0
    ):
        return "credit_stress"
    high_rate = (tips_pct is not None and tips_pct >= 70.0) or (
        dgs10_pct is not None and dgs10_pct >= 75.0
    )
    elevated_vix = vix_val is not None and vix_val >= 22.0
    if high_rate or elevated_vix:
        return "tightening"
    return "tailwind"


def _classify_regime(correlations: Sequence[CrossAssetCorrelationItem]) -> MacroRegimeLabel:
    by_id = {item.asset_id: item for item in correlations}
    ndx = by_id.get("^NDX") or by_id.get("^GSPC")
    gold = by_id.get("GC=F")
    if (ndx is None or ndx.corr_recent_20d is None) and (
        gold is None or gold.corr_recent_20d is None
    ):
        return "insufficient"
    ndx_c = ndx.corr_recent_20d if ndx and ndx.corr_recent_20d is not None else 0.0
    gold_c = gold.corr_recent_20d if gold and gold.corr_recent_20d is not None else 0.0
    if ndx_c >= 0.55 and gold_c >= 0.45:
        return "cross_asset_drain"
    if ndx_c >= 0.50:
        return "equity_risk_sync"
    if gold_c >= 0.45:
        return "gold_hedge_sync"
    return "crypto_independent"


class MacroFredClient(Protocol):
    def fetch_series(
        self, series_id: str, *, start_date: str | None = None
    ) -> list[tuple[str, float]]: ...

    def close(self) -> None: ...


class MacroYahooClient(Protocol):
    def fetch_daily_close(
        self, ticker: str, *, range_window: str = "2y"
    ) -> list[tuple[str, float]]: ...

    def close(self) -> None: ...


class MacroStooqClient(Protocol):
    def fetch_daily_close(self, symbol: str) -> list[tuple[str, float]]: ...

    def close(self) -> None: ...


class MacroDeribitClient(Protocol):
    def fetch_option_wall(self, currency: str = "BTC") -> DeribitOptionWallSnapshot: ...

    def close(self) -> None: ...


class MacroService:
    """编排 FRED / Yahoo Finance / Deribit 增量缓存、单源隔离同步与 0-网络宏观体制读数。"""

    def __init__(
        self,
        store: MacroDataStore,
        *,
        proxy_runtime: ProxyRuntime | None = None,
        egress_fingerprint_fn: Callable[[], str] | None = None,
        fred_client: MacroFredClient | None = None,
        yahoo_client: MacroYahooClient | None = None,
        stooq_client: MacroStooqClient | None = None,
        deribit_client: MacroDeribitClient | None = None,
        log_service: LogService | None = None,
        now_fn: Callable[[], datetime] | None = None,
        yahoo_pace_seconds: float = _DEFAULT_YAHOO_PACE_SECONDS,
        sleep_fn: Callable[[float], None] | None = None,
    ) -> None:
        self._store = store
        self._proxy_runtime = proxy_runtime
        self._egress_fingerprint_fn = egress_fingerprint_fn
        self._fred: MacroFredClient = fred_client or FredCsvClient(proxy_runtime=proxy_runtime)
        self._yahoo: MacroYahooClient = yahoo_client or YahooChartClient(
            proxy_runtime=proxy_runtime
        )
        self._stooq: MacroStooqClient = stooq_client or StooqCsvClient(proxy_runtime=proxy_runtime)
        self._deribit: MacroDeribitClient = deribit_client or DeribitPublicClient(
            proxy_runtime=proxy_runtime, now_fn=now_fn
        )
        self._log_service = log_service
        self._now_fn = now_fn or (lambda: datetime.now(UTC))
        self._yahoo_pace_seconds = max(0.0, yahoo_pace_seconds)
        self._sleep_fn = sleep_fn or time.sleep
        self._sync_lock = Lock()

    def close(self) -> None:
        self._fred.close()
        self._yahoo.close()
        self._stooq.close()
        self._deribit.close()
        self._store.close()

    def _current_egress(self) -> str:
        if self._egress_fingerprint_fn is not None:
            return self._egress_fingerprint_fn()
        if self._proxy_runtime is None:
            return "direct"
        return self._proxy_runtime.current().egress_fingerprint

    def _can_skip_cooldown(self, source: ResearchUpstreamSource, *, force: bool) -> bool:
        if force:
            return False
        status = self._store.get_source_status(source)
        if status.cooldown_until is None:
            return False
        stored_egress = self._store.get_source_egress(source)
        if stored_egress and stored_egress != self._current_egress():
            return False
        return self._now_fn().astimezone(UTC) < status.cooldown_until

    def _is_fresh(self, source: ResearchUpstreamSource, *, force: bool) -> bool:
        if force:
            return False
        status = self._store.get_source_status(source)
        if status.health != "ok" or status.last_success_at is None:
            return False
        return (self._now_fn().astimezone(UTC) - status.last_success_at) < timedelta(
            hours=_SYNC_FRESH_HOURS
        )

    def sync_sources(
        self,
        *,
        sources: Sequence[ResearchUpstreamSource] | None = None,
        currency: str = "BTC",
        force: bool = False,
    ) -> list[MacroSourceStatusItem]:
        targets: list[ResearchUpstreamSource] = list(
            sources if sources else ("fred", "yahoo", "deribit")
        )
        with self._sync_lock:
            for src in targets:
                if src == "fred":
                    self._sync_fred(force=force)
                elif src == "yahoo":
                    self._sync_yahoo(force=force)
                elif src == "deribit":
                    self._sync_deribit(currency=currency, force=force)
        external_sources: tuple[ResearchUpstreamSource, ...] = ("fred", "yahoo", "deribit")
        return [self._store.get_source_status(src) for src in external_sources]

    def _record_failure(self, source: ResearchUpstreamSource, exc: MacroUpstreamError) -> None:
        now = self._now_fn().astimezone(UTC)
        cooldown: datetime | None = None
        if exc.health == "rate_limited":
            cooldown = now + timedelta(minutes=_COOLDOWN_MINUTES_RATE_LIMIT)
        elif exc.health == "region_restricted":
            cooldown = now + timedelta(minutes=_COOLDOWN_MINUTES_REGION)
        self._store.record_source_status(
            source=source,
            health=exc.health,
            updated_at=now,
            last_error_code=exc.code,
            last_error_detail=exc.detail,
            egress_fingerprint=self._current_egress(),
            cooldown_until=cooldown,
        )
        if self._log_service is not None:
            self._log_service.warning(
                "gateway.macro",
                f"Macro source {source} sync failed ({exc.health}): {exc.detail}",
                upstream=source,
                code=exc.code,
            )

    def _sync_fred(self, *, force: bool) -> None:
        if self._is_fresh("fred", force=force) or self._can_skip_cooldown("fred", force=force):
            return
        now = self._now_fn().astimezone(UTC)
        start_date = (now - timedelta(days=420)).strftime("%Y-%m-%d")
        latest_date: str | None = None
        any_ok = False
        last_err: MacroUpstreamError | None = None
        all_series_ids = [s[0] for s in FRED_SERIES_SPECS] + list(_FRED_NET_LIQUIDITY_RAW)
        for series_id in all_series_ids:
            try:
                pts = self._fred.fetch_series(series_id, start_date=start_date)
                if pts:
                    self._store.upsert_series_points(
                        source="fred", series_id=series_id, points=pts, updated_at=now
                    )
                    any_ok = True
                    if latest_date is None or pts[-1][0] > latest_date:
                        latest_date = pts[-1][0]
            except MacroUpstreamError as exc:
                last_err = exc
                if exc.health in {"region_restricted", "rate_limited"}:
                    break
        if any_ok:
            self._store.record_source_status(
                source="fred",
                health="ok",
                updated_at=now,
                last_success_at=now,
                latest_data_date=latest_date,
                egress_fingerprint=self._current_egress(),
            )
        elif last_err is not None:
            self._record_failure("fred", last_err)

    def _sync_yahoo(self, *, force: bool) -> None:
        if self._is_fresh("yahoo", force=force) or self._can_skip_cooldown("yahoo", force=force):
            return
        now = self._now_fn().astimezone(UTC)
        cutoff = (now - timedelta(days=420)).strftime("%Y-%m-%d")
        latest_date: str | None = None
        any_ok = False
        last_err: MacroUpstreamError | None = None
        yahoo_blocked = False
        stooq_blocked = False
        yahoo_attempts = 0
        for ticker, _label_zh, _label_en, fred_fallback, stooq_symbol in CROSS_ASSET_SPECS:
            pts: list[tuple[str, float]] = []
            if not yahoo_blocked:
                if yahoo_attempts > 0 and self._yahoo_pace_seconds > 0:
                    self._sleep_fn(self._yahoo_pace_seconds)
                yahoo_attempts += 1
                try:
                    pts = [p for p in self._yahoo.fetch_daily_close(ticker) if p[0] >= cutoff]
                except MacroUpstreamError as exc:
                    last_err = exc
                    if exc.health in {"region_restricted", "rate_limited"}:
                        yahoo_blocked = True
            if not pts and fred_fallback:
                try:
                    pts = [
                        p
                        for p in self._fred.fetch_series(fred_fallback, start_date=cutoff)
                        if p[0] >= cutoff
                    ]
                except MacroUpstreamError as exc:
                    last_err = last_err or exc
            if not pts and not stooq_blocked and stooq_symbol:
                try:
                    pts = [p for p in self._stooq.fetch_daily_close(stooq_symbol) if p[0] >= cutoff]
                except MacroUpstreamError as exc:
                    last_err = last_err or exc
                    if exc.health in {"region_restricted", "rate_limited"}:
                        stooq_blocked = True
            if pts:
                self._store.upsert_series_points(
                    source="yahoo", series_id=ticker, points=pts, updated_at=now
                )
                any_ok = True
                if latest_date is None or pts[-1][0] > latest_date:
                    latest_date = pts[-1][0]
        if any_ok:
            self._store.record_source_status(
                source="yahoo",
                health="ok",
                updated_at=now,
                last_success_at=now,
                latest_data_date=latest_date,
                egress_fingerprint=self._current_egress(),
            )
        elif last_err is not None:
            self._record_failure("yahoo", last_err)

    def _sync_deribit(self, *, currency: str, force: bool) -> None:
        if self._can_skip_cooldown("deribit", force=force):
            return
        now = self._now_fn().astimezone(UTC)
        try:
            snap = self._deribit.fetch_option_wall(currency=currency)
        except MacroUpstreamError as exc:
            self._record_failure("deribit", exc)
            return
        self._store.save_option_wall(snap)
        self._store.record_source_status(
            source="deribit",
            health="ok",
            updated_at=now,
            last_success_at=now,
            latest_data_date=now.strftime("%Y-%m-%d"),
            egress_fingerprint=self._current_egress(),
        )

    def get_cached_option_wall(self, currency: str = "BTC") -> DeribitOptionWallSnapshot:
        ccy = currency.upper()
        cached = self._store.get_option_wall(ccy)
        status = self._store.get_source_status("deribit")
        if cached is not None:
            if status.health in {"region_restricted", "rate_limited", "error"}:
                return cached.model_copy(
                    update={"status": "cached", "error_detail": status.last_error_detail}
                )
            return cached
        return DeribitOptionWallSnapshot(
            currency=ccy,
            status=status.health,
            error_detail=status.last_error_detail,
        )

    def get_cached_regime_snapshot(
        self,
        *,
        btc_daily_candles: Sequence[Mapping[str, object]] = (),
        language: str = "zh-CN",
    ) -> MacroRegimeSnapshot:
        now = self._now_fn().astimezone(UTC)
        metrics: list[MacroMetricReading] = []
        metrics_by_id: dict[str, MacroMetricReading] = {}
        data_gaps: list[str] = []

        en = language == "en-US"
        for series_id, label_zh, label_en, unit in FRED_SERIES_SPECS:
            pts = self._store.read_series(source="fred", series_id=series_id, limit=300)
            if not pts:
                data_gaps.append(f"fred:{series_id}")
                continue
            vals = [v for _d, v in pts[-252:]]
            latest_day, latest_val = pts[-1]
            change_20d: str | None = None
            if len(pts) > 20:
                delta = latest_val - pts[-21][1]
                change_20d = f"{delta:+.2f}"
            reading = MacroMetricReading(
                series_id=series_id,
                source="fred",
                label=label_en if en else label_zh,
                latest_date=latest_day,
                value=f"{latest_val:.2f}",
                change_20d=change_20d,
                percentile_252d=_percentile_rank(vals, latest_val),
                unit=unit or None,
            )
            metrics.append(reading)
            metrics_by_id[series_id] = reading

        net_liq_pts = _compute_fed_net_liquidity(
            self._store.read_series(source="fred", series_id="WALCL", limit=120),
            self._store.read_series(source="fred", series_id="WTREGEN", limit=120),
            self._store.read_series(source="fred", series_id="RRPONTSYD", limit=320),
        )
        if net_liq_pts:
            nl_vals = [v for _d, v in net_liq_pts[-52:]]
            nl_day, nl_val = net_liq_pts[-1]
            nl_delta: str | None = None
            if len(net_liq_pts) >= 5:
                nl_delta = f"{nl_val - net_liq_pts[-5][1]:+.3f}"
            nl_reading = MacroMetricReading(
                series_id="FED_NET_LIQ",
                source="fred",
                label="Fed Net Liquidity" if en else "美联储净流动性",
                latest_date=nl_day,
                value=f"{nl_val:.3f}",
                change_20d=nl_delta,
                percentile_252d=_percentile_rank(nl_vals, nl_val, min_points=12),
                unit="T USD" if en else "万亿美元",
            )
            metrics.insert(0, nl_reading)
            metrics_by_id["FED_NET_LIQ"] = nl_reading
        else:
            data_gaps.append("fred:FED_NET_LIQ")

        btc_daily = _btc_daily_map(btc_daily_candles)
        btc_rets = _daily_returns(btc_daily)
        correlations: list[CrossAssetCorrelationItem] = []

        for ticker, label_zh, label_en, _fred_fallback, _stooq_symbol in CROSS_ASSET_SPECS:
            pts = self._store.read_series(source="yahoo", series_id=ticker, limit=300)
            if not pts:
                data_gaps.append(f"yahoo:{ticker}")
                continue
            peak = max(v for _d, v in pts[-252:])
            cur_val = pts[-1][1]
            dd_pct = round((cur_val - peak) / peak * 100.0, 2) if peak > 0 else None
            asset_rets = _daily_returns(pts)
            common_days = sorted(set(btc_rets) & set(asset_rets))
            recent_days = common_days[-20:]
            base_days = common_days[-120:]
            corr_recent = _pearson(
                [btc_rets[d] for d in recent_days], [asset_rets[d] for d in recent_days]
            )
            corr_base = _pearson(
                [btc_rets[d] for d in base_days], [asset_rets[d] for d in base_days]
            )
            shift = (
                round(corr_recent - corr_base, 3)
                if corr_recent is not None and corr_base is not None
                else None
            )
            correlations.append(
                CrossAssetCorrelationItem(
                    asset_id=ticker,
                    label=label_en if en else label_zh,
                    corr_recent_20d=corr_recent,
                    corr_baseline_120d=corr_base,
                    shift=shift,
                    drawdown_from_high_pct=dd_pct,
                )
            )

        pressure = _classify_pressure(metrics_by_id)
        regime = _classify_regime(correlations)
        external_sources: tuple[ResearchUpstreamSource, ...] = ("fred", "yahoo", "deribit")
        sources = [self._store.get_source_status(src) for src in external_sources]
        summary = _regime_summary_text(regime, pressure, language=language)
        return MacroRegimeSnapshot(
            as_of=now,
            regime=regime,
            pressure=pressure,
            summary=summary,
            metrics=metrics,
            correlations=correlations,
            sources=sources,
            data_gaps=data_gaps,
        )


def _regime_summary_text(
    regime: MacroRegimeLabel,
    pressure: MacroPressureLabel,
    *,
    language: str,
) -> str:
    en = language == "en-US"
    if en:
        r_map = {
            "crypto_independent": "Crypto-native pricing",
            "equity_risk_sync": "Equity risk-sync regime",
            "gold_hedge_sync": "Gold/hedge sync regime",
            "cross_asset_drain": "Cross-asset liquidity drain",
            "insufficient": "Macro correlation cache pending",
        }
        p_map = {
            "tailwind": "macro liquidity tailwind",
            "tightening": "rates/volatility tightening",
            "credit_stress": "credit spread stress warning",
            "unknown": "macro rates uncached",
        }
        return f"{r_map[regime]}; {p_map[pressure]}."
    r_zh = {
        "crypto_independent": "加密内生定价",
        "equity_risk_sync": "美股风险偏好同步",
        "gold_hedge_sync": "黄金避险同步",
        "cross_asset_drain": "跨资产流动性同步抽水",
        "insufficient": "跨资产相关性待同步",
    }
    p_zh = {
        "tailwind": "宏观风压温和顺风",
        "tightening": "利率与波动率紧缩承压",
        "credit_stress": "高收益信用利差预警",
        "unknown": "宏观利率序列尚未缓存",
    }
    return f"{r_zh[regime]}；{p_zh[pressure]}。"
