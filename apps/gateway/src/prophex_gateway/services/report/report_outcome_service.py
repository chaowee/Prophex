"""报告选定方案的事后确定性 K 线回放核验服务。

设计原则（状态诚实性）：
- 纯本地只读：只读取本地 `<SYMBOL>.db` 已落盘的已收盘 K 线与内存缓存最新价，绝不联网拉取。
- 严禁盘中前视污染：回放起点严格取报告生成完成时刻（及快照末根已收盘 K 收盘边界）之后才开盘的 K 线，
  避免将报告生成前已发生的同根影线误判为事后触发。
- 同根多事件绝不猜测先后：单根 K 线同时穿刺入场与止损且无法由开盘位置唯一推演，或入场后单根同时穿刺
  止损与未达成目标时，如实返回 `ambiguous_intrabar`，不伪造胜负。
"""

from __future__ import annotations

import re
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from decimal import ROUND_HALF_UP, Decimal
from typing import Protocol

from prophex_gateway.models.report_outcome import ReportOutcomeStatus, ReportPlanOutcome
from prophex_gateway.models.reports import AnalysisReport, ExecutionPlan, PlanMap, TradeSide
from prophex_gateway.services.infra.price_decimal import finite_decimal, plain_decimal_str
from prophex_gateway.services.market_store.coverage import (
    TIMEFRAME_MS,
    grid_floor,
    last_closed_epoch,
)
from prophex_gateway.services.market_store.time_utils import datetime_to_epoch_ms, iso_to_epoch_ms
from prophex_gateway.services.report.reference_card import selected_plan_for_report

_R_QUANTUM = Decimal("0.01")
_RANGE_SPLIT_RE = re.compile(r"\s*(?:–|—|-(?=\s*\d)|\.\.|~)\s*")


class OutcomeKlineReader(Protocol):
    def read_window(
        self, symbol: str, timeframe: str, start_epoch: int, end_epoch: int
    ) -> list[dict[str, object]]: ...


@dataclass(frozen=True)
class _ParsedTargets:
    tp1: Decimal | None
    tp2: Decimal | None
    runner: Decimal | None


@dataclass(frozen=True)
class _CandleRow:
    open_ms: int
    ts: datetime
    open: Decimal
    high: Decimal
    low: Decimal
    close: Decimal


@dataclass(frozen=True)
class _ReplayPlanContext:
    report: AnalysisReport
    timeframe: str
    interval_ms: int
    start_ms: int
    plan: ExecutionPlan
    entry_lo: Decimal
    entry_hi: Decimal
    entry_fill: Decimal
    stop: Decimal
    risk: Decimal
    targets: _ParsedTargets
    as_of_dt: datetime
    candles: list[_CandleRow]


def _compute_blended_realized_r(
    *,
    entered: bool,
    status: ReportOutcomeStatus,
    note_code: str | None,
    targets: _ParsedTargets,
    tp1_reached: bool,
    tp2_reached: bool,
    runner_reached: bool,
    stopped_out: bool,
    latest_dec: Decimal | None,
    r_of: Callable[[Decimal], Decimal],
) -> tuple[Decimal | None, list[int] | None]:
    """按默认分批比例计算并行参考综合 R，不覆盖主口径 `status` / `realized_r`。

    仅在已入场、含 ≥2 个有效止盈目标且无同根先后歧义/断档时估算：
    - 2 目标：50% / 50%
    - 3 目标：40% / 30% / 30%
    剩余未兑现仓位在触发止损时按 -1.0R 计，持仓未平仓时按最新价浮动 R 计。
    """
    if (
        not entered
        or status in {"ambiguous_intrabar", "data_gap"}
        or note_code == "intrabar_stop_after_partial_tp"
    ):
        return None, None
    tranches: list[tuple[bool, Decimal]] = []
    if targets.tp1 is not None:
        tranches.append((tp1_reached, targets.tp1))
    if targets.tp2 is not None:
        tranches.append((tp2_reached, targets.tp2))
    if targets.runner is not None:
        tranches.append((runner_reached, targets.runner))
    if len(tranches) == 2:
        weights_pct = [50, 50]
    elif len(tranches) == 3:
        weights_pct = [40, 30, 30]
    else:
        return None, None

    total = Decimal(0)
    remaining_pct = 100
    for pct, (reached, level) in zip(weights_pct, tranches, strict=True):
        if reached:
            total += (Decimal(pct) / Decimal(100)) * r_of(level)
            remaining_pct -= pct
    if remaining_pct > 0:
        rem_weight = Decimal(remaining_pct) / Decimal(100)
        if stopped_out:
            total += rem_weight * Decimal(-1)
        elif latest_dec is not None:
            total += rem_weight * r_of(latest_dec)
        else:
            return None, None
    return total, weights_pct


def _format_r(value: Decimal) -> str:
    quantized = value.quantize(_R_QUANTUM, rounding=ROUND_HALF_UP)
    if quantized == 0:
        return "0.00"
    return format(quantized, "f")


def _parse_entry_bounds(entry_zone: str | None, fallback: Decimal) -> tuple[Decimal, Decimal]:
    if not entry_zone or not entry_zone.strip():
        return fallback, fallback
    raw = entry_zone.strip().replace(",", "")
    parts = [p.strip() for p in _RANGE_SPLIT_RE.split(raw) if p.strip()]
    decimals = [d for p in parts if (d := finite_decimal(p)) is not None and d > 0]
    if not decimals:
        single = finite_decimal(raw)
        if single is not None and single > 0:
            return single, single
        return fallback, fallback
    return min(decimals), max(decimals)


def _profitable(direction: TradeSide, price: Decimal, entry: Decimal) -> bool:
    return price > entry if direction == "long" else price < entry


def _extract_targets(
    direction: TradeSide,
    entry: Decimal,
    plan: ExecutionPlan,
    plan_map: PlanMap | None,
) -> _ParsedTargets:
    if plan_map is not None and plan_map.targets:
        by_role: dict[str, Decimal] = {}
        for item in plan_map.targets:
            dec = finite_decimal(item.price)
            if dec is not None and _profitable(direction, dec, entry):
                by_role.setdefault(item.role, dec)
        return _ParsedTargets(
            tp1=by_role.get("tp1"),
            tp2=by_role.get("tp2"),
            runner=by_role.get("runner"),
        )
    ordered: list[Decimal] = []
    for raw in plan.targets:
        dec = finite_decimal(raw)
        if dec is not None and _profitable(direction, dec, entry):
            ordered.append(dec)
    return _ParsedTargets(
        tp1=ordered[0] if len(ordered) >= 1 else None,
        tp2=ordered[1] if len(ordered) >= 2 else None,
        runner=ordered[2] if len(ordered) >= 3 else None,
    )


def _resolve_timeframe(report: AnalysisReport, plan_map: PlanMap | None) -> str:
    if plan_map is not None and plan_map.management_timeframe:
        return plan_map.management_timeframe
    if report.provenance is not None and report.provenance.primary_timeframe:
        return report.provenance.primary_timeframe
    if report.summary is not None and report.summary.primary_timeframe:
        return report.summary.primary_timeframe
    if report.segment_context is not None and report.segment_context.timeframe:
        return report.segment_context.timeframe
    return "1h"


def _resolve_as_of_and_start_ms(
    report: AnalysisReport, timeframe: str, interval_ms: int
) -> tuple[datetime, int]:
    finalized_utc = report.updated_at.astimezone(UTC)
    finalized_ms = datetime_to_epoch_ms(finalized_utc)
    snapshot_open_ms: int | None = None
    if report.provenance is not None:
        for bg in report.provenance.backgrounds:
            if bg.timeframe == timeframe and bg.as_of:
                try:
                    snapshot_open_ms = iso_to_epoch_ms(bg.as_of)
                    break
                except ValueError:
                    continue
    if snapshot_open_ms is not None:
        as_of_dt = datetime.fromtimestamp((snapshot_open_ms + interval_ms) / 1000, tz=UTC)
        start_ms = max(snapshot_open_ms + interval_ms, finalized_ms)
        return as_of_dt, start_ms
    return finalized_utc, finalized_ms


def _parse_candles(rows: list[dict[str, object]]) -> list[_CandleRow]:
    parsed: list[_CandleRow] = []
    for row in rows:
        raw_open_time = row.get("ts")
        open_ms: int | None = None
        if isinstance(raw_open_time, int):
            open_ms = raw_open_time
        elif isinstance(raw_open_time, str):
            try:
                open_ms = iso_to_epoch_ms(raw_open_time)
            except ValueError:
                open_ms = None
        o_dec = finite_decimal(row.get("open"))
        h_dec = finite_decimal(row.get("high"))
        l_dec = finite_decimal(row.get("low"))
        c_dec = finite_decimal(row.get("close"))
        if open_ms is None or o_dec is None or h_dec is None or l_dec is None or c_dec is None:
            continue
        parsed.append(
            _CandleRow(
                open_ms=open_ms,
                ts=datetime.fromtimestamp(open_ms / 1000, tz=UTC),
                open=o_dec,
                high=h_dec,
                low=l_dec,
                close=c_dec,
            )
        )
    parsed.sort(key=lambda item: item.open_ms)
    return parsed


class ReportOutcomeService:
    """对历史分析报告执行确定性事后 K 线回放。"""

    def __init__(
        self,
        kline_reader: OutcomeKlineReader,
        *,
        live_price_reader: Callable[[str], str | None] | None = None,
        now_ms: Callable[[], int] | None = None,
    ) -> None:
        self._kline_reader = kline_reader
        self._live_price_reader = live_price_reader
        self.now_ms: Callable[[], int] = now_ms or (
            lambda: int(datetime.now(UTC).timestamp() * 1000)
        )

    def evaluate(self, report: AnalysisReport) -> ReportPlanOutcome:
        plan, plan_map = selected_plan_for_report(report)
        timeframe = _resolve_timeframe(report, plan_map)
        if plan is None:
            return ReportPlanOutcome(
                report_id=report.report_id,
                symbol=report.symbol,
                timeframe=timeframe,
                status="not_applicable",
                note_code="no_selected_plan",
            )
        if plan.status != "actionable":
            return ReportPlanOutcome(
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
            return ReportPlanOutcome(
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
            return ReportPlanOutcome(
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
            return ReportPlanOutcome(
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

        as_of_dt, start_ms = _resolve_as_of_and_start_ms(report, timeframe, interval_ms)
        end_closed_ms = last_closed_epoch(self.now_ms(), timeframe)
        candles: list[_CandleRow] = []
        if end_closed_ms >= start_ms:
            raw_rows = self._kline_reader.read_window(
                report.symbol, timeframe, start_ms, end_closed_ms
            )
            candles = [
                row
                for row in _parse_candles(raw_rows)
                if row.open_ms >= start_ms and row.open_ms <= end_closed_ms
            ]

        if not candles:
            return ReportPlanOutcome(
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
                tp1_price=plain_decimal_str(targets.tp1) if targets.tp1 is not None else None,
                tp2_price=plain_decimal_str(targets.tp2) if targets.tp2 is not None else None,
                runner_price=(
                    plain_decimal_str(targets.runner) if targets.runner is not None else None
                ),
                as_of=as_of_dt,
                bars_evaluated=0,
                note_code="no_closed_bars_after_report",
            )

        return self._replay_candles(
            _ReplayPlanContext(
                report=report,
                timeframe=timeframe,
                interval_ms=interval_ms,
                start_ms=start_ms,
                plan=plan,
                entry_lo=entry_lo,
                entry_hi=entry_hi,
                entry_fill=entry_fill,
                stop=stop,
                risk=risk,
                targets=targets,
                as_of_dt=as_of_dt,
                candles=candles,
            )
        )

    def _replay_candles(self, ctx: _ReplayPlanContext) -> ReportPlanOutcome:
        report = ctx.report
        timeframe = ctx.timeframe
        interval_ms = ctx.interval_ms
        start_ms = ctx.start_ms
        plan = ctx.plan
        entry_lo = ctx.entry_lo
        entry_hi = ctx.entry_hi
        entry_fill = ctx.entry_fill
        stop = ctx.stop
        risk = ctx.risk
        targets = ctx.targets
        as_of_dt = ctx.as_of_dt
        candles = ctx.candles
        direction = plan.direction
        is_long = direction == "long"

        def r_of(price: Decimal) -> Decimal:
            return (price - entry_fill) / risk if is_long else (entry_fill - price) / risk

        def hit_level(bar: _CandleRow, level: Decimal | None, *, favorable: bool) -> bool:
            if level is None:
                return False
            if (is_long and favorable) or (not is_long and not favorable):
                return bar.high >= level
            return bar.low <= level

        entered = False
        entry_at: datetime | None = None
        resolved_at: datetime | None = None
        status: ReportOutcomeStatus = "awaiting_entry"
        note_code: str | None = None
        invalidation_before_entry = False
        tp1_reached = False
        tp2_reached = False
        runner_reached = False
        stopped_out = False
        tp1_at: datetime | None = None
        tp2_at: datetime | None = None
        max_favorable = Decimal(0)
        max_adverse = Decimal(0)
        realized_r: Decimal | None = None
        bars_evaluated = 0
        last_evaluated_bar: _CandleRow | None = None

        final_target = targets.runner or targets.tp2 or targets.tp1
        floored_start = grid_floor(start_ms, timeframe)
        expected_open_ms = (
            floored_start if floored_start == start_ms else floored_start + interval_ms
        )

        for bar in candles:
            if bar.open_ms < expected_open_ms:
                continue
            if bar.open_ms > expected_open_ms:
                status = "data_gap"
                note_code = "post_report_kline_gap"
                break
            expected_open_ms = bar.open_ms + interval_ms
            bars_evaluated += 1
            last_evaluated_bar = bar
            if not entered:
                touched_entry = bar.low <= entry_hi and bar.high >= entry_lo
                hit_stop = hit_level(bar, stop, favorable=False)
                hit_tp1 = hit_level(bar, targets.tp1, favorable=True)

                if touched_entry and hit_stop:
                    unambiguous_stop_after_entry = (
                        is_long and bar.open >= entry_lo and not hit_tp1
                    ) or (not is_long and bar.open <= entry_hi and not hit_tp1)
                    if unambiguous_stop_after_entry:
                        entered = True
                        stopped_out = True
                        entry_at = bar.ts
                        resolved_at = bar.ts
                        status = "invalidated"
                        realized_r = Decimal(-1)
                        max_adverse = min(max_adverse, r_of(bar.low if is_long else bar.high))
                        note_code = "stop_loss_hit"
                        break
                    status = "ambiguous_intrabar"
                    resolved_at = bar.ts
                    note_code = "intrabar_entry_and_stop"
                    break

                if not touched_entry and hit_stop:
                    status = "invalidated"
                    invalidation_before_entry = True
                    resolved_at = bar.ts
                    note_code = "pre_entry_invalidation"
                    break

                if not touched_entry and hit_tp1:
                    status = "missed"
                    resolved_at = bar.ts
                    note_code = "missed_entry_to_tp1"
                    break

                if touched_entry:
                    if hit_tp1 and (
                        (is_long and bar.open > entry_hi) or (not is_long and bar.open < entry_lo)
                    ):
                        status = "ambiguous_intrabar"
                        resolved_at = bar.ts
                        note_code = "intrabar_entry_and_target"
                        break
                    entered = True
                    entry_at = bar.ts
                    fav = r_of(bar.high if is_long else bar.low)
                    adv = r_of(bar.low if is_long else bar.high)
                    max_favorable = max(max_favorable, fav)
                    max_adverse = min(max_adverse, adv)
                    if hit_level(bar, targets.tp1, favorable=True):
                        tp1_reached = True
                        tp1_at = bar.ts
                    if hit_level(bar, targets.tp2, favorable=True):
                        tp2_reached = True
                        tp2_at = bar.ts
                    if hit_level(bar, targets.runner, favorable=True):
                        runner_reached = True
                    if final_target is not None and hit_level(bar, final_target, favorable=True):
                        status = "target_hit"
                        realized_r = r_of(final_target)
                        resolved_at = bar.ts
                        break
                continue

            # 已入场后的后续 K 线推进
            fav = r_of(bar.high if is_long else bar.low)
            adv = r_of(bar.low if is_long else bar.high)
            max_favorable = max(max_favorable, fav)
            max_adverse = min(max_adverse, adv)

            hit_stop = hit_level(bar, stop, favorable=False)
            new_tp1 = not tp1_reached and hit_level(bar, targets.tp1, favorable=True)
            new_tp2 = not tp2_reached and hit_level(bar, targets.tp2, favorable=True)
            new_runner = not runner_reached and hit_level(bar, targets.runner, favorable=True)
            new_final = final_target is not None and hit_level(bar, final_target, favorable=True)

            if hit_stop and (new_tp1 or new_tp2 or new_final):
                if not tp1_reached:
                    status = "ambiguous_intrabar"
                    resolved_at = bar.ts
                    note_code = "intrabar_stop_and_target"
                    break
                if tp2_reached and targets.tp2 is not None:
                    status = "tp2_hit"
                    realized_r = r_of(targets.tp2)
                    resolved_at = tp2_at or bar.ts
                elif targets.tp1 is not None:
                    status = "tp1_hit"
                    realized_r = r_of(targets.tp1)
                    resolved_at = tp1_at or bar.ts
                note_code = "intrabar_stop_after_partial_tp"
                break

            if hit_stop:
                stopped_out = True
                if tp2_reached and targets.tp2 is not None:
                    status = "tp2_hit"
                    realized_r = r_of(targets.tp2)
                    resolved_at = tp2_at or bar.ts
                    note_code = "stopped_after_tp2"
                elif tp1_reached and targets.tp1 is not None:
                    status = "tp1_hit"
                    realized_r = r_of(targets.tp1)
                    resolved_at = tp1_at or bar.ts
                    note_code = "stopped_after_tp1"
                else:
                    status = "invalidated"
                    realized_r = Decimal(-1)
                    resolved_at = bar.ts
                    note_code = "stop_loss_hit"
                break

            if new_tp1:
                tp1_reached = True
                tp1_at = bar.ts
            if new_tp2:
                tp2_reached = True
                tp2_at = bar.ts
            if new_runner:
                runner_reached = True
            if new_final and final_target is not None:
                status = "target_hit"
                realized_r = r_of(final_target)
                resolved_at = bar.ts
                break

        last_bar = last_evaluated_bar
        evaluated_through = (
            datetime.fromtimestamp((last_bar.open_ms + interval_ms) / 1000, tz=UTC)
            if last_bar is not None
            else None
        )
        raw_live = (
            self._live_price_reader(report.symbol)
            if self._live_price_reader and status != "data_gap"
            else None
        )
        live_dec = finite_decimal(raw_live)
        latest_dec = (
            live_dec
            if live_dec is not None and live_dec > 0
            else (last_bar.close if last_bar is not None else None)
        )

        unrealized_r: Decimal | None = None
        if status == "awaiting_entry" and entered:
            assert latest_dec is not None
            unrealized_r = r_of(latest_dec)
            max_favorable = max(max_favorable, unrealized_r)
            max_adverse = min(max_adverse, unrealized_r)
            if tp2_reached and targets.tp2 is not None:
                status = "tp2_hit"
                realized_r = r_of(targets.tp2)
                resolved_at = tp2_at
            elif tp1_reached and targets.tp1 is not None:
                status = "tp1_hit"
                realized_r = r_of(targets.tp1)
                resolved_at = tp1_at
            else:
                status = "entered_open"

        blended_r, blended_weights = _compute_blended_realized_r(
            entered=entered,
            status=status,
            note_code=note_code,
            targets=targets,
            tp1_reached=tp1_reached,
            tp2_reached=tp2_reached,
            runner_reached=runner_reached,
            stopped_out=stopped_out,
            latest_dec=latest_dec,
            r_of=r_of,
        )

        return ReportPlanOutcome(
            report_id=report.report_id,
            symbol=report.symbol,
            timeframe=timeframe,
            plan_id=plan.plan_id,
            direction=direction,
            setup=plan.setup,
            status=status,
            invalidation_before_entry=invalidation_before_entry,
            tp1_reached=tp1_reached,
            entry_zone=plan.entry_zone,
            entry_price=plain_decimal_str(entry_fill),
            invalidation_level=plain_decimal_str(stop),
            tp1_price=plain_decimal_str(targets.tp1) if targets.tp1 is not None else None,
            tp2_price=plain_decimal_str(targets.tp2) if targets.tp2 is not None else None,
            runner_price=plain_decimal_str(targets.runner) if targets.runner is not None else None,
            as_of=as_of_dt,
            evaluated_through=evaluated_through,
            bars_evaluated=bars_evaluated,
            entry_triggered_at=entry_at,
            resolved_at=resolved_at,
            latest_price=plain_decimal_str(latest_dec) if latest_dec is not None else None,
            realized_r=_format_r(realized_r) if realized_r is not None else None,
            blended_realized_r=_format_r(blended_r) if blended_r is not None else None,
            blended_split_weights=blended_weights,
            unrealized_r=_format_r(unrealized_r) if unrealized_r is not None else None,
            mfe_r=_format_r(max_favorable) if entered else None,
            mae_r=_format_r(max_adverse) if entered else None,
            note_code=note_code,
        )
