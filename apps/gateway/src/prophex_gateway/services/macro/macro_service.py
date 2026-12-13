"""宏观与期权服务：纯本地 0-网络态势读取 + 显式按需单源隔离同步。"""

from __future__ import annotations

import time
from collections.abc import Callable, Mapping, Sequence
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import UTC, datetime, timedelta
from threading import Event, Lock
from typing import Final, Literal, Protocol

from prophex_gateway.models.research import (
    CrossAssetCorrelationItem,
    DeribitOptionWallSnapshot,
    MacroMetricReading,
    MacroRegimeSnapshot,
    MacroSourceStatusItem,
    ResearchSourceHealth,
    ResearchUpstreamSource,
)
from prophex_gateway.services.infra.log_service import LogService
from prophex_gateway.services.infra.proxy import ProxyRuntime
from prophex_gateway.services.macro.macro_analytics import (
    CROSS_ASSET_SPECS,
    FRED_NET_LIQUIDITY_RAW,
    FRED_SERIES_SPECS,
    btc_daily_map,
    classify_pressure,
    classify_regime,
    compute_fed_net_liquidity,
    daily_returns,
    pearson,
    percentile_rank,
    regime_summary_text,
)
from prophex_gateway.services.macro.macro_clients import (
    DeribitPublicClient,
    FredCsvClient,
    MacroUpstreamError,
    StooqCsvClient,
    YahooChartClient,
)
from prophex_gateway.services.macro.macro_store import MacroDataStore

_SYNC_FRESH_HOURS: Final[int] = 12
_COOLDOWN_MINUTES_RATE_LIMIT: Final[int] = 15
_COOLDOWN_MINUTES_REGION: Final[int] = 30
_DEFAULT_YAHOO_PACE_SECONDS: Final[float] = 0.25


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


MacroProgressStatus = Literal["running", "ok", "skipped", "error", "cancelled"]
MacroProgressCallback = Callable[
    [ResearchUpstreamSource, MacroProgressStatus, str | None, str | None], None
]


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

    def close_clients(self) -> None:
        self._fred.close()
        self._yahoo.close()
        self._stooq.close()
        self._deribit.close()

    def close_store(self) -> None:
        self._store.close()

    def close(self) -> None:
        self.close_clients()
        self.close_store()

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
        if status.health != "ok" or status.last_success_at is None or status.last_error_code:
            return False
        return (self._now_fn().astimezone(UTC) - status.last_success_at) < timedelta(
            hours=_SYNC_FRESH_HOURS
        )

    def _is_fresh_option_wall(self, currency: str, *, force: bool) -> bool:
        if force:
            return False
        status = self._store.get_source_status("deribit")
        if status.health != "ok" or status.last_error_code:
            return False
        cached = self._store.get_option_wall(currency.upper())
        if cached is None or cached.captured_at is None:
            return False
        return (self._now_fn().astimezone(UTC) - cached.captured_at) < timedelta(
            hours=_SYNC_FRESH_HOURS
        )

    def sync_sources(
        self,
        *,
        sources: Sequence[ResearchUpstreamSource] | None = None,
        currency: str = "BTC",
        force: bool = False,
        should_stop: Callable[[], bool] | None = None,
        progress: MacroProgressCallback | None = None,
    ) -> list[MacroSourceStatusItem]:
        targets: list[ResearchUpstreamSource] = list(
            dict.fromkeys(sources if sources else ("fred", "yahoo", "deribit"))
        )
        with self._sync_lock:
            for src in targets:
                if should_stop is not None and should_stop():
                    if progress is not None:
                        progress(src, "cancelled", None, None)
                    continue
                if src == "fred":
                    self._sync_fred(force=force, should_stop=should_stop, progress=progress)
                elif src == "yahoo":
                    self._sync_yahoo(force=force, should_stop=should_stop, progress=progress)
                elif src == "deribit":
                    self._sync_deribit(
                        currency=currency,
                        force=force,
                        should_stop=should_stop,
                        progress=progress,
                    )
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

    def _sync_fred(
        self,
        *,
        force: bool,
        should_stop: Callable[[], bool] | None = None,
        progress: MacroProgressCallback | None = None,
    ) -> None:
        if self._is_fresh("fred", force=force):
            if progress is not None:
                progress("fred", "skipped", "fresh", None)
            return
        if self._can_skip_cooldown("fred", force=force):
            if progress is not None:
                status = self._store.get_source_status("fred")
                progress("fred", "skipped", "cooldown", status.last_error_code)
            return
        now = self._now_fn().astimezone(UTC)
        start_date = (now - timedelta(days=420)).strftime("%Y-%m-%d")
        latest_date: str | None = None
        staged_points: dict[str, list[tuple[str, float]]] = {}
        errors_by_id: dict[str, MacroUpstreamError] = {}
        all_series_ids = [s[0] for s in FRED_SERIES_SPECS] + list(FRED_NET_LIQUIDITY_RAW)
        total = len(all_series_ids)
        stop_batch = Event()

        def _fetch_fred_series(
            series_id: str,
        ) -> tuple[str, list[tuple[str, float]] | None, MacroUpstreamError | None]:
            if stop_batch.is_set() or (should_stop is not None and should_stop()):
                return series_id, None, None
            try:
                return series_id, self._fred.fetch_series(series_id, start_date=start_date), None
            except MacroUpstreamError as exc:
                if exc.health in {"region_restricted", "rate_limited"}:
                    stop_batch.set()
                return series_id, None, exc

        completed_count = 0
        cancelled = False
        pool = ThreadPoolExecutor(max_workers=4)
        try:
            for offset in range(0, total, 4):
                if stop_batch.is_set():
                    break
                if should_stop is not None and should_stop():
                    cancelled = True
                    break
                batch = all_series_ids[offset : offset + 4]
                futures = [pool.submit(_fetch_fred_series, sid) for sid in batch]
                for fut in as_completed(futures):
                    if should_stop is not None and should_stop():
                        cancelled = True
                        break
                    series_id, pts, err = fut.result()
                    completed_count += 1
                    if progress is not None:
                        progress("fred", "running", f"FRED {completed_count}/{total}", None)
                    if pts:
                        staged_points[series_id] = pts
                        if latest_date is None or pts[-1][0] > latest_date:
                            latest_date = pts[-1][0]
                    elif err is not None:
                        errors_by_id[series_id] = err
                if cancelled:
                    break
        finally:
            pool.shutdown(wait=not cancelled, cancel_futures=cancelled)
        if cancelled or (should_stop is not None and should_stop()):
            if progress is not None:
                progress("fred", "cancelled", None, None)
            return

        health_priority = {"region_restricted": 3, "rate_limited": 2}
        primary_err: MacroUpstreamError | None = None
        primary_rank = 0
        for sid in all_series_ids:
            err = errors_by_id.get(sid)
            if err is None:
                continue
            rank = health_priority.get(err.health, 1)
            if primary_err is None or rank > primary_rank:
                primary_err = err
                primary_rank = rank

        missing_count = total - len(staged_points)
        if staged_points:
            err_code = "partial_failure" if missing_count > 0 and primary_err is not None else None
            err_detail = (
                f"{missing_count}/{total} series failed ({primary_err.code})"
                if missing_count > 0 and primary_err is not None
                else None
            )
            cooldown_until: datetime | None = None
            if primary_err is not None:
                if primary_err.health == "rate_limited":
                    cooldown_until = now + timedelta(minutes=_COOLDOWN_MINUTES_RATE_LIMIT)
                elif primary_err.health == "region_restricted":
                    cooldown_until = now + timedelta(minutes=_COOLDOWN_MINUTES_REGION)
            self._store.commit_source_sync(
                source="fred",
                series_points=staged_points,
                health="ok",
                updated_at=now,
                last_success_at=now,
                latest_data_date=latest_date,
                last_error_code=err_code,
                last_error_detail=err_detail,
                egress_fingerprint=self._current_egress(),
                cooldown_until=cooldown_until,
            )
            if progress is not None:
                progress("fred", "ok", err_detail or f"FRED {len(staged_points)}/{total}", err_code)
        elif primary_err is not None:
            self._record_failure("fred", primary_err)
            if progress is not None:
                progress("fred", "error", primary_err.detail, primary_err.code)
        elif progress is not None:
            progress("fred", "error", "No series returned", "empty_response")

    def _sync_yahoo(
        self,
        *,
        force: bool,
        should_stop: Callable[[], bool] | None = None,
        progress: MacroProgressCallback | None = None,
    ) -> None:
        if self._is_fresh("yahoo", force=force):
            if progress is not None:
                progress("yahoo", "skipped", "fresh", None)
            return
        if self._can_skip_cooldown("yahoo", force=force):
            if progress is not None:
                status = self._store.get_source_status("yahoo")
                progress("yahoo", "skipped", "cooldown", status.last_error_code)
            return
        now = self._now_fn().astimezone(UTC)
        cutoff = (now - timedelta(days=420)).strftime("%Y-%m-%d")
        latest_date: str | None = None
        staged_points: dict[str, list[tuple[str, float]]] = {}
        failed_count = 0
        last_err: MacroUpstreamError | None = None
        yahoo_blocked = False
        stooq_blocked = False
        yahoo_attempts = 0
        total = len(CROSS_ASSET_SPECS)
        for idx, (ticker, _label_zh, _label_en, fred_fallback, stooq_symbol) in enumerate(
            CROSS_ASSET_SPECS, start=1
        ):
            if should_stop is not None and should_stop():
                if progress is not None:
                    progress("yahoo", "cancelled", None, None)
                return
            if progress is not None:
                progress("yahoo", "running", f"YAHOO {idx}/{total}", None)
            pts: list[tuple[str, float]] = []
            ticker_err: MacroUpstreamError | None = None
            if not yahoo_blocked:
                if yahoo_attempts > 0 and self._yahoo_pace_seconds > 0:
                    self._sleep_fn(self._yahoo_pace_seconds)
                    if should_stop is not None and should_stop():
                        if progress is not None:
                            progress("yahoo", "cancelled", None, None)
                        return
                yahoo_attempts += 1
                try:
                    pts = [p for p in self._yahoo.fetch_daily_close(ticker) if p[0] >= cutoff]
                except MacroUpstreamError as exc:
                    ticker_err = exc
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
                    ticker_err = ticker_err or exc
                    last_err = last_err or exc
            if not pts and not stooq_blocked and stooq_symbol:
                try:
                    pts = [p for p in self._stooq.fetch_daily_close(stooq_symbol) if p[0] >= cutoff]
                except MacroUpstreamError as exc:
                    ticker_err = ticker_err or exc
                    last_err = last_err or exc
                    if exc.health in {"region_restricted", "rate_limited"}:
                        stooq_blocked = True
            if pts:
                staged_points[ticker] = pts
                if latest_date is None or pts[-1][0] > latest_date:
                    latest_date = pts[-1][0]
            elif ticker_err is not None:
                failed_count += 1
        if should_stop is not None and should_stop():
            if progress is not None:
                progress("yahoo", "cancelled", None, None)
            return
        if staged_points:
            err_code = "partial_failure" if failed_count > 0 and last_err is not None else None
            err_detail = (
                f"{failed_count}/{total} tickers failed ({last_err.code})"
                if failed_count > 0 and last_err is not None
                else None
            )
            self._store.commit_source_sync(
                source="yahoo",
                series_points=staged_points,
                health="ok",
                updated_at=now,
                last_success_at=now,
                latest_data_date=latest_date,
                last_error_code=err_code,
                last_error_detail=err_detail,
                egress_fingerprint=self._current_egress(),
            )
            if progress is not None:
                progress(
                    "yahoo", "ok", err_detail or f"YAHOO {len(staged_points)}/{total}", err_code
                )
        elif last_err is not None:
            self._record_failure("yahoo", last_err)
            if progress is not None:
                progress("yahoo", "error", last_err.detail, last_err.code)
        elif progress is not None:
            progress("yahoo", "error", "No series returned", "empty_response")

    def _sync_deribit(
        self,
        *,
        currency: str,
        force: bool,
        should_stop: Callable[[], bool] | None = None,
        progress: MacroProgressCallback | None = None,
    ) -> None:
        if self._is_fresh_option_wall(currency, force=force):
            if progress is not None:
                progress("deribit", "skipped", "fresh", None)
            return
        if self._can_skip_cooldown("deribit", force=force):
            if progress is not None:
                status = self._store.get_source_status("deribit")
                progress("deribit", "skipped", "cooldown", status.last_error_code)
            return
        if should_stop is not None and should_stop():
            if progress is not None:
                progress("deribit", "cancelled", None, None)
            return
        if progress is not None:
            progress("deribit", "running", f"DERIBIT {currency.upper()}", None)
        now = self._now_fn().astimezone(UTC)
        try:
            snap = self._deribit.fetch_option_wall(currency=currency)
        except MacroUpstreamError as exc:
            self._record_failure("deribit", exc)
            if progress is not None:
                progress("deribit", "error", exc.detail, exc.code)
            return
        if should_stop is not None and should_stop():
            if progress is not None:
                progress("deribit", "cancelled", None, None)
            return
        self._store.commit_option_wall_sync(
            snapshot=snap,
            updated_at=now,
            egress_fingerprint=self._current_egress(),
        )
        if progress is not None:
            progress("deribit", "ok", f"DERIBIT {currency.upper()}", None)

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
        fallback_health: ResearchSourceHealth = (
            "never_synced" if status.health == "ok" else status.health
        )
        return DeribitOptionWallSnapshot(
            currency=ccy,
            status=fallback_health,
            error_detail=None if fallback_health == "never_synced" else status.last_error_detail,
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
                percentile_252d=percentile_rank(vals, latest_val),
                unit=unit or None,
            )
            metrics.append(reading)
            metrics_by_id[series_id] = reading

        net_liq_pts = compute_fed_net_liquidity(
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
                percentile_252d=percentile_rank(nl_vals, nl_val, min_points=12),
                unit="T USD" if en else "万亿美元",
            )
            metrics.insert(0, nl_reading)
            metrics_by_id["FED_NET_LIQ"] = nl_reading
        else:
            data_gaps.append("fred:FED_NET_LIQ")

        btc_daily = btc_daily_map(btc_daily_candles)
        btc_rets = daily_returns(btc_daily)
        correlations: list[CrossAssetCorrelationItem] = []

        for ticker, label_zh, label_en, _fred_fallback, _stooq_symbol in CROSS_ASSET_SPECS:
            pts = self._store.read_series(source="yahoo", series_id=ticker, limit=300)
            if not pts:
                data_gaps.append(f"yahoo:{ticker}")
                continue
            peak = max(v for _d, v in pts[-252:])
            cur_val = pts[-1][1]
            dd_pct = round((cur_val - peak) / peak * 100.0, 2) if peak > 0 else None
            asset_rets = daily_returns(pts)
            common_days = sorted(set(btc_rets) & set(asset_rets))
            recent_days = common_days[-20:]
            base_days = common_days[-120:]
            corr_recent = pearson(
                [btc_rets[d] for d in recent_days], [asset_rets[d] for d in recent_days]
            )
            corr_base = pearson(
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

        pressure = classify_pressure(metrics_by_id)
        regime = classify_regime(correlations)
        external_sources: tuple[ResearchUpstreamSource, ...] = ("fred", "yahoo", "deribit")
        sources = [self._store.get_source_status(src) for src in external_sources]
        summary = regime_summary_text(regime, pressure, language=language)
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
