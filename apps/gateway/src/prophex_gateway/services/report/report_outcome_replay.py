"""报告选定方案事后 K 线回放状态机与终局结算规则。"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from decimal import Decimal

from prophex_gateway.contracts.generated import ReportOutcomeStatus
from prophex_gateway.models.report_outcome import ReportPlanOutcome
from prophex_gateway.models.reports import AnalysisReport, ExecutionPlan
from prophex_gateway.services.infra.coverage import grid_floor
from prophex_gateway.services.infra.price_decimal import finite_decimal, plain_decimal_str
from prophex_gateway.services.report.report_outcome_parsing import (
    CandleRow,
    ParsedTargets,
    compute_blended_realized_r,
    format_r,
)


@dataclass(frozen=True)
class ReplayPlanContext:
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
    targets: ParsedTargets
    as_of_dt: datetime
    end_closed_ms: int
    candles: list[CandleRow]


@dataclass
class _ReplayState:
    entered: bool = False
    entry_at: datetime | None = None
    resolved_at: datetime | None = None
    status: ReportOutcomeStatus = "awaiting_entry"
    note_code: str | None = None
    invalidation_before_entry: bool = False
    tp1_reached: bool = False
    tp2_reached: bool = False
    runner_reached: bool = False
    stopped_out: bool = False
    tp1_at: datetime | None = None
    tp2_at: datetime | None = None
    max_favorable: Decimal = Decimal(0)
    max_adverse: Decimal = Decimal(0)
    realized_r: Decimal | None = None
    bars_evaluated: int = 0
    last_evaluated_bar: CandleRow | None = None


def _settle_reached_target(
    *,
    targets: ParsedTargets,
    tp1_reached: bool,
    tp2_reached: bool,
    tp1_at: datetime | None,
    tp2_at: datetime | None,
    r_of: Callable[[Decimal], Decimal],
    fallback_ts: datetime | None = None,
) -> tuple[ReportOutcomeStatus, Decimal, datetime | None] | None:
    """统一已触及部分止盈后的终局选择：优先 TP2，其次 TP1；无匹配返回 None。"""
    if tp2_reached and targets.tp2 is not None:
        status: ReportOutcomeStatus = "tp2_hit"
        return status, r_of(targets.tp2), tp2_at or fallback_ts
    if tp1_reached and targets.tp1 is not None:
        status = "tp1_hit"
        return status, r_of(targets.tp1), tp1_at or fallback_ts
    return None


class _ReplayEngine:
    def __init__(self, ctx: ReplayPlanContext) -> None:
        self.ctx = ctx
        self.state = _ReplayState()
        self.is_long = ctx.plan.direction == "long"
        self.final_target = ctx.targets.runner or ctx.targets.tp2 or ctx.targets.tp1

    def r_of(self, price: Decimal) -> Decimal:
        if self.is_long:
            return (price - self.ctx.entry_fill) / self.ctx.risk
        return (self.ctx.entry_fill - price) / self.ctx.risk

    def hit_level(self, bar: CandleRow, level: Decimal | None, *, favorable: bool) -> bool:
        if level is None:
            return False
        if (self.is_long and favorable) or (not self.is_long and not favorable):
            return bar.high >= level
        return bar.low <= level

    def advance(self) -> int:
        ctx = self.ctx
        st = self.state
        floored_start = grid_floor(ctx.start_ms, ctx.timeframe)
        expected_open_ms = (
            floored_start if floored_start == ctx.start_ms else floored_start + ctx.interval_ms
        )
        for bar in ctx.candles:
            if bar.open_ms < expected_open_ms:
                continue
            if bar.open_ms > expected_open_ms:
                st.status = "data_gap"
                st.note_code = "post_report_kline_gap"
                break
            expected_open_ms = bar.open_ms + ctx.interval_ms
            st.bars_evaluated += 1
            st.last_evaluated_bar = bar
            if not st.entered:
                if self._handle_unentered_bar(bar):
                    break
                continue
            if self._handle_entered_bar(bar):
                break
        return expected_open_ms

    def _handle_unentered_bar(self, bar: CandleRow) -> bool:
        ctx = self.ctx
        st = self.state
        touched_entry = bar.low <= ctx.entry_hi and bar.high >= ctx.entry_lo
        hit_stop = self.hit_level(bar, ctx.stop, favorable=False)
        hit_tp1 = self.hit_level(bar, ctx.targets.tp1, favorable=True)

        if touched_entry and hit_stop:
            unambiguous_stop_after_entry = (
                self.is_long and bar.open >= ctx.entry_lo and not hit_tp1
            ) or (not self.is_long and bar.open <= ctx.entry_hi and not hit_tp1)
            if unambiguous_stop_after_entry:
                st.entered = True
                st.stopped_out = True
                st.entry_at = bar.ts
                st.resolved_at = bar.ts
                st.status = "invalidated"
                st.realized_r = Decimal(-1)
                st.max_adverse = min(
                    st.max_adverse,
                    self.r_of(bar.low if self.is_long else bar.high),
                )
                st.note_code = "stop_loss_hit"
                return True
            st.status = "ambiguous_intrabar"
            st.resolved_at = bar.ts
            st.note_code = "intrabar_entry_and_stop"
            return True

        if not touched_entry and hit_stop:
            st.status = "invalidated"
            st.invalidation_before_entry = True
            st.resolved_at = bar.ts
            st.note_code = "pre_entry_invalidation"
            return True

        if not touched_entry and hit_tp1:
            st.status = "missed"
            st.resolved_at = bar.ts
            st.note_code = "missed_entry_to_tp1"
            return True

        if not touched_entry:
            return False

        if hit_tp1 and (
            (self.is_long and bar.open > ctx.entry_hi)
            or (not self.is_long and bar.open < ctx.entry_lo)
        ):
            st.status = "ambiguous_intrabar"
            st.resolved_at = bar.ts
            st.note_code = "intrabar_entry_and_target"
            return True
        st.entered = True
        st.entry_at = bar.ts
        fav = self.r_of(bar.high if self.is_long else bar.low)
        adv = self.r_of(bar.low if self.is_long else bar.high)
        st.max_favorable = max(st.max_favorable, fav)
        st.max_adverse = min(st.max_adverse, adv)
        if self.hit_level(bar, ctx.targets.tp1, favorable=True):
            st.tp1_reached = True
            st.tp1_at = bar.ts
        if self.hit_level(bar, ctx.targets.tp2, favorable=True):
            st.tp2_reached = True
            st.tp2_at = bar.ts
        if self.hit_level(bar, ctx.targets.runner, favorable=True):
            st.runner_reached = True
        if self.final_target is not None and self.hit_level(bar, self.final_target, favorable=True):
            st.status = "target_hit"
            st.realized_r = self.r_of(self.final_target)
            st.resolved_at = bar.ts
            return True
        return False

    def _handle_entered_bar(self, bar: CandleRow) -> bool:
        ctx = self.ctx
        st = self.state
        fav = self.r_of(bar.high if self.is_long else bar.low)
        adv = self.r_of(bar.low if self.is_long else bar.high)
        st.max_favorable = max(st.max_favorable, fav)
        st.max_adverse = min(st.max_adverse, adv)

        hit_stop = self.hit_level(bar, ctx.stop, favorable=False)
        new_tp1 = not st.tp1_reached and self.hit_level(bar, ctx.targets.tp1, favorable=True)
        new_tp2 = not st.tp2_reached and self.hit_level(bar, ctx.targets.tp2, favorable=True)
        new_runner = not st.runner_reached and self.hit_level(
            bar, ctx.targets.runner, favorable=True
        )
        new_final = self.final_target is not None and self.hit_level(
            bar, self.final_target, favorable=True
        )

        if hit_stop and (new_tp1 or new_tp2 or new_final):
            if not st.tp1_reached:
                st.status = "ambiguous_intrabar"
                st.resolved_at = bar.ts
                st.note_code = "intrabar_stop_and_target"
                return True
            settlement = _settle_reached_target(
                targets=ctx.targets,
                tp1_reached=st.tp1_reached,
                tp2_reached=st.tp2_reached,
                tp1_at=st.tp1_at,
                tp2_at=st.tp2_at,
                r_of=self.r_of,
                fallback_ts=bar.ts,
            )
            if settlement is not None:
                st.status, st.realized_r, st.resolved_at = settlement
            st.note_code = "intrabar_stop_after_partial_tp"
            return True

        if hit_stop:
            st.stopped_out = True
            settlement = _settle_reached_target(
                targets=ctx.targets,
                tp1_reached=st.tp1_reached,
                tp2_reached=st.tp2_reached,
                tp1_at=st.tp1_at,
                tp2_at=st.tp2_at,
                r_of=self.r_of,
                fallback_ts=bar.ts,
            )
            if settlement is None:
                st.status = "invalidated"
                st.realized_r = Decimal(-1)
                st.resolved_at = bar.ts
                st.note_code = "stop_loss_hit"
            else:
                st.status, st.realized_r, st.resolved_at = settlement
                st.note_code = (
                    "stopped_after_tp2" if settlement[0] == "tp2_hit" else "stopped_after_tp1"
                )
            return True

        if new_tp1:
            st.tp1_reached = True
            st.tp1_at = bar.ts
        if new_tp2:
            st.tp2_reached = True
            st.tp2_at = bar.ts
        if new_runner:
            st.runner_reached = True
        if new_final and self.final_target is not None:
            st.status = "target_hit"
            st.realized_r = self.r_of(self.final_target)
            st.resolved_at = bar.ts
            return True
        return False

    def build_outcome(
        self,
        expected_open_ms: int,
        live_price_reader: Callable[[str], str | None] | None,
    ) -> tuple[ReportPlanOutcome, str | None]:
        ctx = self.ctx
        st = self.state
        # 尾部缺口校验：计划尚未终局却缺失截至最新已收盘时刻的本地 K 线时，绝不跨洞拿现价伪造持仓收益。
        if st.status == "awaiting_entry" and expected_open_ms <= ctx.end_closed_ms:
            st.status = "data_gap"
            st.note_code = "post_report_kline_gap"

        last_bar = st.last_evaluated_bar
        evaluated_through = (
            datetime.fromtimestamp((last_bar.open_ms + ctx.interval_ms) / 1000, tz=UTC)
            if last_bar is not None
            else None
        )
        raw_live = (
            live_price_reader(ctx.report.symbol)
            if live_price_reader and st.status != "data_gap"
            else None
        )
        live_dec = finite_decimal(raw_live)
        latest_dec = (
            live_dec
            if live_dec is not None and live_dec > 0
            else (last_bar.close if last_bar is not None else None)
        )
        unrealized_r: Decimal | None = None
        if st.status == "awaiting_entry" and st.entered:
            assert latest_dec is not None
            unrealized_r = self.r_of(latest_dec)
            st.max_favorable = max(st.max_favorable, unrealized_r)
            st.max_adverse = min(st.max_adverse, unrealized_r)
            settlement = _settle_reached_target(
                targets=ctx.targets,
                tp1_reached=st.tp1_reached,
                tp2_reached=st.tp2_reached,
                tp1_at=st.tp1_at,
                tp2_at=st.tp2_at,
                r_of=self.r_of,
            )
            if settlement is not None:
                st.status, st.realized_r, st.resolved_at = settlement
            else:
                st.status = "entered_open"

        blended_r, blended_weights = compute_blended_realized_r(
            entered=st.entered,
            status=st.status,
            note_code=st.note_code,
            targets=ctx.targets,
            tp1_reached=st.tp1_reached,
            tp2_reached=st.tp2_reached,
            runner_reached=st.runner_reached,
            stopped_out=st.stopped_out,
            latest_dec=latest_dec,
            r_of=self.r_of,
        )
        last_closed_price = plain_decimal_str(last_bar.close) if last_bar is not None else None
        return (
            _build_plan_outcome(
                ctx,
                st,
                evaluated_through=evaluated_through,
                latest_dec=latest_dec,
                unrealized_r=unrealized_r,
                blended_r=blended_r,
                blended_weights=blended_weights,
            ),
            last_closed_price,
        )


def _build_plan_outcome(
    ctx: ReplayPlanContext,
    st: _ReplayState,
    *,
    evaluated_through: datetime | None,
    latest_dec: Decimal | None,
    unrealized_r: Decimal | None,
    blended_r: Decimal | None,
    blended_weights: list[int] | None,
) -> ReportPlanOutcome:
    report = ctx.report
    plan = ctx.plan
    targets = ctx.targets
    return ReportPlanOutcome(
        report_id=report.report_id,
        symbol=report.symbol,
        timeframe=ctx.timeframe,
        plan_id=plan.plan_id,
        direction=plan.direction,
        setup=plan.setup,
        status=st.status,
        invalidation_before_entry=st.invalidation_before_entry,
        tp1_reached=st.tp1_reached,
        entry_zone=plan.entry_zone,
        entry_price=plain_decimal_str(ctx.entry_fill),
        invalidation_level=plain_decimal_str(ctx.stop),
        tp1_price=plain_decimal_str(targets.tp1) if targets.tp1 is not None else None,
        tp2_price=plain_decimal_str(targets.tp2) if targets.tp2 is not None else None,
        runner_price=plain_decimal_str(targets.runner) if targets.runner is not None else None,
        as_of=ctx.as_of_dt,
        evaluated_through=evaluated_through,
        bars_evaluated=st.bars_evaluated,
        entry_triggered_at=st.entry_at,
        resolved_at=st.resolved_at,
        latest_price=plain_decimal_str(latest_dec) if latest_dec is not None else None,
        realized_r=format_r(st.realized_r) if st.realized_r is not None else None,
        blended_realized_r=format_r(blended_r) if blended_r is not None else None,
        blended_split_weights=blended_weights,
        unrealized_r=format_r(unrealized_r) if unrealized_r is not None else None,
        mfe_r=format_r(st.max_favorable) if st.entered else None,
        mae_r=format_r(st.max_adverse) if st.entered else None,
        note_code=st.note_code,
    )


def replay_candles(
    ctx: ReplayPlanContext,
    live_price_reader: Callable[[str], str | None] | None,
) -> tuple[ReportPlanOutcome, str | None]:
    engine = _ReplayEngine(ctx)
    expected_open_ms = engine.advance()
    return engine.build_outcome(expected_open_ms, live_price_reader)
