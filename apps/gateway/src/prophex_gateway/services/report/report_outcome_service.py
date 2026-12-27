"""报告选定方案的事后确定性 K 线回放核验服务。

设计原则（状态诚实性）：
- 纯本地只读：只读取本地 `<SYMBOL>.db` 已落盘的已收盘 K 线与内存缓存最新价，绝不联网拉取。
- 严禁盘中前视污染：回放起点严格取报告生成完成时刻（及快照末根已收盘 K 收盘边界）之后才开盘的 K 线，
  避免将报告生成前已发生的同根影线误判为事后触发。
- 同根多事件绝不猜测先后：单根 K 线同时穿刺入场与止损且无法由开盘位置唯一推演，或入场后单根同时穿刺
  止损与未达成目标时，如实返回 `ambiguous_intrabar`，不伪造胜负。
"""

from __future__ import annotations

import hashlib
import json
from bisect import bisect_left, bisect_right
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
from typing import Protocol

from prophex_gateway.contracts.generated import TIMEFRAME_MS
from prophex_gateway.models.report_outcome import ReportPlanOutcome
from prophex_gateway.models.reports import AnalysisReport, ExecutionPlan
from prophex_gateway.services.infra.clock import SYSTEM_CLOCK, Clock
from prophex_gateway.services.infra.coverage import last_closed_epoch
from prophex_gateway.services.infra.price_decimal import finite_decimal, plain_decimal_str
from prophex_gateway.services.infra.time_utils import datetime_to_epoch_ms
from prophex_gateway.services.report.reference_card import selected_plan_for_report
from prophex_gateway.services.report.report_outcome_parsing import (
    CandleRow as _CandleRow,
)
from prophex_gateway.services.report.report_outcome_parsing import (
    ParsedTargets as _ParsedTargets,
)
from prophex_gateway.services.report.report_outcome_parsing import (
    extract_targets as _extract_targets,
)
from prophex_gateway.services.report.report_outcome_parsing import (
    parse_candles as _parse_candles,
)
from prophex_gateway.services.report.report_outcome_parsing import (
    parse_entry_bounds as _parse_entry_bounds,
)
from prophex_gateway.services.report.report_outcome_parsing import (
    resolve_as_of_and_start_ms as _resolve_as_of_and_start_ms,
)
from prophex_gateway.services.report.report_outcome_parsing import (
    resolve_timeframe as _resolve_timeframe,
)
from prophex_gateway.services.report.report_outcome_replay import (
    ReplayPlanContext,
    replay_candles,
)


class OutcomeKlineReader(Protocol):
    def read_window(
        self, symbol: str, timeframe: str, start_epoch: int, end_epoch: int
    ) -> list[dict[str, object]]: ...


class OutcomeCacheStore(Protocol):
    def get_report_plan_outcomes(
        self, report_ids: Sequence[str]
    ) -> dict[tuple[str, str, str], str]: ...

    def upsert_report_plan_outcomes(self, entries: Sequence[tuple[str, str, str, str]]) -> None: ...


_IMMUTABLE_TERMINAL_STATUSES = frozenset(
    {"invalidated", "target_hit", "missed", "ambiguous_intrabar"}
)
_IMMUTABLE_PARTIAL_STOP_NOTES = frozenset(
    {"stopped_after_tp1", "stopped_after_tp2", "intrabar_stop_after_partial_tp"}
)
_OUTCOME_CACHE_VERSION = 2


def _plan_cache_fingerprint(prep: _PreparedPlanReplay) -> str:
    payload = (
        prep.report.symbol,
        prep.timeframe,
        prep.plan.plan_id,
        prep.plan.direction,
        prep.plan.setup,
        prep.plan.entry_zone,
        plain_decimal_str(prep.entry_lo),
        plain_decimal_str(prep.entry_hi),
        plain_decimal_str(prep.entry_fill),
        plain_decimal_str(prep.stop),
        plain_decimal_str(prep.targets.tp1) if prep.targets.tp1 is not None else None,
        plain_decimal_str(prep.targets.tp2) if prep.targets.tp2 is not None else None,
        plain_decimal_str(prep.targets.runner) if prep.targets.runner is not None else None,
        prep.as_of_dt.isoformat(),
        prep.start_ms,
    )
    raw = json.dumps(payload, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()[:24]


def _is_immutable_terminal(outcome: ReportPlanOutcome) -> bool:
    """仅已由已收盘 K 线终局且不依赖现价的核验结论可持久化复用。"""
    if outcome.evaluated_through is None or not outcome.plan_id:
        return False
    if outcome.status in _IMMUTABLE_TERMINAL_STATUSES:
        return True
    return (
        outcome.status in {"tp1_hit", "tp2_hit"}
        and outcome.note_code in _IMMUTABLE_PARTIAL_STOP_NOTES
    )


@dataclass(frozen=True)
class _PreparedPlanReplay:
    report: AnalysisReport
    timeframe: str
    interval_ms: int
    start_ms: int
    end_closed_ms: int
    as_of_dt: datetime
    plan: ExecutionPlan
    entry_lo: Decimal
    entry_hi: Decimal
    entry_fill: Decimal
    stop: Decimal
    risk: Decimal
    targets: _ParsedTargets


class ReportOutcomeService:
    """对历史分析报告执行确定性事后 K 线回放。"""

    def __init__(
        self,
        kline_reader: OutcomeKlineReader,
        *,
        live_price_reader: Callable[[str], str | None] | None = None,
        now_ms: Callable[[], int] | None = None,
        outcome_cache: OutcomeCacheStore | None = None,
        clock: Clock = SYSTEM_CLOCK,
    ) -> None:
        self._kline_reader = kline_reader
        self._live_price_reader = live_price_reader
        self.now_ms: Callable[[], int] = now_ms or clock.now_ms
        self._outcome_cache = outcome_cache

    def _hydrate_cached(
        self,
        payload_json: str,
        *,
        expected_fingerprint: str,
        symbol: str,
        end_closed_ms: int,
        interval_ms: int,
    ) -> ReportPlanOutcome | None:
        try:
            envelope = json.loads(payload_json)
        except ValueError:
            return None
        if (
            not isinstance(envelope, dict)
            or envelope.get("v") != _OUTCOME_CACHE_VERSION
            or envelope.get("fp") != expected_fingerprint
        ):
            return None
        raw_outcome = envelope.get("outcome")
        if not isinstance(raw_outcome, dict):
            return None
        try:
            cached = ReportPlanOutcome.model_validate(raw_outcome)
        except ValueError:
            return None
        if cached.evaluated_through is None:
            return None
        if datetime_to_epoch_ms(cached.evaluated_through) > end_closed_ms + interval_ms:
            return None
        if self._live_price_reader is not None:
            live_dec = finite_decimal(self._live_price_reader(symbol))
            if live_dec is not None and live_dec > 0:
                live_str = plain_decimal_str(live_dec)
                if live_str != cached.latest_price:
                    return cached.model_copy(update={"latest_price": live_str})
        return cached

    def _prepare_replay(
        self, report: AnalysisReport, *, now_epoch_ms: int
    ) -> tuple[_PreparedPlanReplay | None, ReportPlanOutcome | None]:
        plan, plan_map = selected_plan_for_report(report)
        timeframe = _resolve_timeframe(report, plan_map)
        if plan is None:
            return None, ReportPlanOutcome(
                report_id=report.report_id,
                symbol=report.symbol,
                timeframe=timeframe,
                status="not_applicable",
                note_code="no_selected_plan",
            )
        if plan.status != "actionable":
            return None, ReportPlanOutcome(
                report_id=report.report_id,
                symbol=report.symbol,
                timeframe=timeframe,
                plan_id=plan.plan_id,
                direction=plan.direction,
                setup=plan.setup,
                status="not_applicable",
                entry_zone=plan.entry_zone,
                invalidation_level=plan.invalidation_level or plan.stop_loss,
                note_code="watch_only_plan",
            )

        raw_entry = (
            plan_map.entry_price if plan_map is not None else None
        ) or plan.entry_price_hint
        raw_stop = (
            (plan_map.stop_loss if plan_map is not None else None)
            or plan.invalidation_level
            or plan.stop_loss
        )
        entry_hint = finite_decimal(raw_entry)
        stop = finite_decimal(raw_stop)
        if entry_hint is None or entry_hint <= 0:
            lo_fb, hi_fb = _parse_entry_bounds(plan.entry_zone, Decimal(0))
            entry_hint = (lo_fb + hi_fb) / Decimal(2) if lo_fb > 0 and hi_fb > 0 else None
        if entry_hint is None or stop is None or stop <= 0:
            return None, ReportPlanOutcome(
                report_id=report.report_id,
                symbol=report.symbol,
                timeframe=timeframe,
                plan_id=plan.plan_id,
                direction=plan.direction,
                setup=plan.setup,
                status="not_applicable",
                entry_zone=plan.entry_zone,
                invalidation_level=raw_stop,
                note_code="insufficient_plan_levels",
            )

        entry_lo, entry_hi = _parse_entry_bounds(plan.entry_zone, entry_hint)
        entry_fill = entry_hint
        direction = plan.direction
        valid_side = (direction == "long" and stop < entry_fill and stop < entry_lo) or (
            direction == "short" and stop > entry_fill and stop > entry_hi
        )
        risk = abs(entry_fill - stop)
        if not valid_side or risk <= 0:
            return None, ReportPlanOutcome(
                report_id=report.report_id,
                symbol=report.symbol,
                timeframe=timeframe,
                plan_id=plan.plan_id,
                direction=direction,
                setup=plan.setup,
                status="not_applicable",
                entry_zone=plan.entry_zone,
                entry_price=plain_decimal_str(entry_fill),
                invalidation_level=plain_decimal_str(stop),
                note_code="insufficient_plan_levels",
            )

        targets = _extract_targets(direction, entry_fill, plan, plan_map)
        interval_ms = TIMEFRAME_MS.get(timeframe)
        if interval_ms is None:
            return None, ReportPlanOutcome(
                report_id=report.report_id,
                symbol=report.symbol,
                timeframe=timeframe,
                plan_id=plan.plan_id,
                direction=direction,
                setup=plan.setup,
                status="no_post_data",
                entry_zone=plan.entry_zone,
                entry_price=plain_decimal_str(entry_fill),
                invalidation_level=plain_decimal_str(stop),
                note_code="unsupported_timeframe",
            )

        as_of_dt, start_ms = _resolve_as_of_and_start_ms(report, timeframe)
        end_closed_ms = last_closed_epoch(now_epoch_ms, timeframe)
        return (
            _PreparedPlanReplay(
                report=report,
                timeframe=timeframe,
                interval_ms=interval_ms,
                start_ms=start_ms,
                end_closed_ms=end_closed_ms,
                as_of_dt=as_of_dt,
                plan=plan,
                entry_lo=entry_lo,
                entry_hi=entry_hi,
                entry_fill=entry_fill,
                stop=stop,
                risk=risk,
                targets=targets,
            ),
            None,
        )

    @staticmethod
    def _no_post_data_outcome(prep: _PreparedPlanReplay) -> ReportPlanOutcome:
        return ReportPlanOutcome(
            report_id=prep.report.report_id,
            symbol=prep.report.symbol,
            timeframe=prep.timeframe,
            plan_id=prep.plan.plan_id,
            direction=prep.plan.direction,
            setup=prep.plan.setup,
            status="no_post_data",
            entry_zone=prep.plan.entry_zone,
            entry_price=plain_decimal_str(prep.entry_fill),
            invalidation_level=plain_decimal_str(prep.stop),
            tp1_price=plain_decimal_str(prep.targets.tp1) if prep.targets.tp1 is not None else None,
            tp2_price=plain_decimal_str(prep.targets.tp2) if prep.targets.tp2 is not None else None,
            runner_price=(
                plain_decimal_str(prep.targets.runner) if prep.targets.runner is not None else None
            ),
            as_of=prep.as_of_dt,
            bars_evaluated=0,
            note_code="no_closed_bars_after_report",
        )

    def _run_prepared(
        self, prep: _PreparedPlanReplay, candles: list[_CandleRow]
    ) -> tuple[ReportPlanOutcome, str | None]:
        if not candles:
            return self._no_post_data_outcome(prep), None
        return self._replay_candles(
            ReplayPlanContext(
                report=prep.report,
                timeframe=prep.timeframe,
                interval_ms=prep.interval_ms,
                start_ms=prep.start_ms,
                plan=prep.plan,
                entry_lo=prep.entry_lo,
                entry_hi=prep.entry_hi,
                entry_fill=prep.entry_fill,
                stop=prep.stop,
                risk=prep.risk,
                targets=prep.targets,
                as_of_dt=prep.as_of_dt,
                end_closed_ms=prep.end_closed_ms,
                candles=candles,
            )
        )

    def evaluate(self, report: AnalysisReport) -> ReportPlanOutcome:
        return self.evaluate_many((report,))[0]

    def evaluate_many(self, reports: Sequence[AnalysisReport]) -> list[ReportPlanOutcome]:
        """批量回放核验：先命中已持久化终态缓存，未命中按 (symbol, timeframe) 合并读库与解析。"""
        if not reports:
            return []
        now_epoch_ms = self.now_ms()
        cached_map = (
            self._outcome_cache.get_report_plan_outcomes([r.report_id for r in reports])
            if self._outcome_cache is not None
            else {}
        )
        results: list[ReportPlanOutcome | None] = [None] * len(reports)
        pending_by_key: dict[tuple[str, str], list[tuple[int, _PreparedPlanReplay, str]]] = {}

        for idx, report in enumerate(reports):
            prep, immediate = self._prepare_replay(report, now_epoch_ms=now_epoch_ms)
            if immediate is not None:
                results[idx] = immediate
                continue
            assert prep is not None
            fingerprint = _plan_cache_fingerprint(prep)
            if prep.plan.plan_id:
                cache_key = (report.report_id, prep.plan.plan_id, prep.timeframe)
                raw_cached = cached_map.get(cache_key)
                if raw_cached is not None:
                    hydrated = self._hydrate_cached(
                        raw_cached,
                        expected_fingerprint=fingerprint,
                        symbol=report.symbol,
                        end_closed_ms=prep.end_closed_ms,
                        interval_ms=prep.interval_ms,
                    )
                    if hydrated is not None:
                        results[idx] = hydrated
                        continue
            if prep.end_closed_ms < prep.start_ms:
                results[idx] = self._no_post_data_outcome(prep)
                continue
            pending_by_key.setdefault((report.symbol, prep.timeframe), []).append(
                (idx, prep, fingerprint)
            )

        to_persist: list[tuple[str, str, str, str]] = []
        for (symbol, timeframe), group in pending_by_key.items():
            min_start = min(prep.start_ms for _, prep, _ in group)
            max_end = max(prep.end_closed_ms for _, prep, _ in group)
            raw_rows = self._kline_reader.read_window(symbol, timeframe, min_start, max_end)
            parsed = _parse_candles(raw_rows)
            open_times = [row.open_ms for row in parsed]
            for idx, prep, fingerprint in group:
                lo = bisect_left(open_times, prep.start_ms)
                hi = bisect_right(open_times, prep.end_closed_ms)
                outcome, last_closed_price = self._run_prepared(prep, parsed[lo:hi])
                results[idx] = outcome
                if (
                    self._outcome_cache is not None
                    and prep.plan.plan_id
                    and _is_immutable_terminal(outcome)
                ):
                    cached_outcome = (
                        outcome.model_copy(update={"latest_price": last_closed_price})
                        if last_closed_price is not None
                        and outcome.latest_price != last_closed_price
                        else outcome
                    )
                    envelope = json.dumps(
                        {
                            "v": _OUTCOME_CACHE_VERSION,
                            "fp": fingerprint,
                            "outcome": cached_outcome.model_dump(mode="json"),
                        },
                        separators=(",", ":"),
                    )
                    to_persist.append(
                        (
                            prep.report.report_id,
                            prep.plan.plan_id,
                            prep.timeframe,
                            envelope,
                        )
                    )

        if to_persist and self._outcome_cache is not None:
            self._outcome_cache.upsert_report_plan_outcomes(to_persist)

        return [item for item in results if item is not None]

    def _replay_candles(self, ctx: ReplayPlanContext) -> tuple[ReportPlanOutcome, str | None]:
        return replay_candles(ctx, self._live_price_reader)
