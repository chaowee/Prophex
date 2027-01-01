"""执行方案族：从结构窗口建多/空方案、评级、结构扣分与触发价复核。

方案判据与结构/情绪读数互不调用，集中在这一册；数值读法与印法在 `values.py`。
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import Sequence

from prophex_gateway.contracts.generated import (
    MIN_PLAN_RR,
    ExecutionPlanGrade,
    ExecutionPlanStatus,
    PlanCurrentPricingState,
    TradeDirection,
)
from prophex_gateway.models.prompting import (
    SentimentAssessmentBlock,
    TechnicalAssessmentBlock,
)
from prophex_gateway.models.reports import (
    CONDITIONAL_PLAN_SETUPS,
    ExecutionPlan,
    ExecutionPlanPenaltyAction,
    ExecutionPlanStructurePenalty,
    PlanTargetRef,
)
from prophex_gateway.models.technical import (
    MarketSnapshotCandle,
    MultiWindowStructure,
    TechnicalFacts,
)
from prophex_gateway.services.deterministic.constants import (
    GRADE_RANK,
    LIVE_STOP_MIN_ATR,
)
from prophex_gateway.services.deterministic.plan_quality import (
    PlanStructurePenalty,
    divergence_opposition_detail,
    downgrade_grade,
    plan_structure_penalty,
)
from prophex_gateway.services.deterministic.values import fmt_price, fmt_rr, rr_meets_min, to_float
from prophex_gateway.services.infra.price_range_parser import parse_price_bounds_float

logger = logging.getLogger(__name__)


def plan_atr(technical_facts: TechnicalFacts) -> float | None:
    """方案生成与宽目标门槛用的振幅基准：内部止损标尺 ATR(14) 优先，缺失时退主结构窗口 ATR。"""
    window = primary_window(technical_facts.multi_window_structure)
    return to_float(technical_facts.atr.value or "") or to_float(
        (window.atr if window is not None else "") or ""
    )


def primary_window(windows: Sequence[MultiWindowStructure]) -> MultiWindowStructure | None:
    """方案读的那一档结构：20 根在前、50 根兜底。

    单独一个函数是因为**它有两个调用点**：建方案（`build_direction_plan`）与装配期复算
    结构扣分（`plan_structure_penalty_for`）。口径抄两遍就会出现"建的时候看 20 根、
    复核的时候看 50 根"这种没人能解释对不上的账。
    """
    return next(
        (item for item in windows if item.window == 20),
        next((item for item in windows if item.window == 50), None),
    )


def plan_stop_level(plan: ExecutionPlan) -> str | None:
    """方案的失效位：`invalidation_level` 是结构读数，`stop_loss` 是它的计算副本。

    两者都有时读失效位——与 `structured_levels_for_plan`、报告卡与旧画布框同序。目标
    地图 RR、执行目标 RR、结构扣分与触发价复核都从这里取；各写一遍优先级就会出现
    "目标地图按失效位算、执行目标按副本算"的两套账。
    """
    return plan.invalidation_level or plan.stop_loss or None


def plan_stop_price(plan: ExecutionPlan) -> float | None:
    """`plan_stop_level` 的数值读法；没有失效位/止损时返回 `None`，不猜 0。"""
    return to_float(plan_stop_level(plan) or "")


def plan_awaits_trigger(plan: ExecutionPlan) -> bool:
    """条件单尚未确认成交：没有成交价，也没有可算的 RR/交易止损。

    `trigger_state=None`（这次没有快照可评估）与 waiting/failed/missed 同属未成交；
    只有 triggered 才用真实回抽/失败极值重算止损。
    """
    return plan.setup in CONDITIONAL_PLAN_SETUPS and plan.trigger_state != "triggered"


def plan_target_price(plan: ExecutionPlan) -> float | None:
    """方案的执行目标：系统按结构选定的 TP1 优先，否则第一目标。

    结构扣分、触发价复核与结构化价位都从这里读：三处若各写一遍"读 targets[0]"，目标
    地图把 TP1 落在后面的结构位时，一边按 TP1 算账、另一边仍按第一目标算账。
    """
    if plan.selected_target:
        value = to_float(plan.selected_target)
        if value is not None:
            return value
    return to_float(plan.targets[0]) if plan.targets else None


def plan_structure_penalty_for(
    *,
    plan: ExecutionPlan,
    technical_facts: TechnicalFacts,
    entry_override: float | None = None,
    output_language: str = "zh-CN",
) -> PlanStructurePenalty:
    """从**方案与事实**复算同一个结构扣分。

    两个调用点（`build_direction_plan` 建方案时、`report_assembler_service` 按现价复核时）
    用的是同一份判据与同一批输入：方案的入场/失效/目标（四位小数的字符串读回）与
    primary 结构窗口的带与 ATR。四处各写一遍阈值就是四个答案。
    """
    direction = plan.direction
    window = primary_window(technical_facts.multi_window_structure)
    if window is None:
        return PlanStructurePenalty()
    atr = to_float(window.atr) or to_float(technical_facts.atr.value or "")
    resistance = to_float(window.resistance_zone.lower), to_float(window.resistance_zone.upper)
    support = to_float(window.support_zone.lower), to_float(window.support_zone.upper)
    band_lower, band_upper = resistance if direction == "long" else support
    structure_ctx = getattr(technical_facts, "structure_context", None)
    poc_wall = to_float(structure_ctx.poc_wall_price) if structure_ctx is not None else None
    return plan_structure_penalty(
        direction=direction,
        entry=entry_override
        if entry_override is not None
        else to_float(plan.entry_price_hint or ""),
        stop=plan_stop_price(plan),
        atr=atr,
        target=plan_target_price(plan),
        band_lower=band_lower,
        band_upper=band_upper,
        poc=poc_wall,
        # 按**方案自己的**方向判，不按 `selected_direction` 判：两个方案各自被独立看一眼。
        # 方向选择读的是降档之后的 (评级, rr)，所以这一条从不自己指定方向。
        opposition_detail=divergence_opposition_detail(
            technical_facts.divergence_readings,
            direction,
            timeframe=technical_facts.timeframe,
            output_language=output_language,
        ),
    )


def finalize_actionable_plan(
    plan: ExecutionPlan,
    *,
    technical_facts: TechnicalFacts,
    technical_assessment: TechnicalAssessmentBlock,
    sentiment_assessment: SentimentAssessmentBlock,
    current_price: float | None,
    forming_bar: MarketSnapshotCandle | None = None,
    output_language: str = "zh-CN",
) -> ExecutionPlan:
    """对可执行方案统一落结构扣分并按冻结现价与盘中影线做风控复核。"""
    if plan.status != "actionable":
        return plan
    penalized = apply_structure_penalty(
        plan,
        plan_structure_penalty_for(
            plan=plan,
            technical_facts=technical_facts,
            output_language=output_language,
        ),
    )
    return _with_current_pricing(
        penalized,
        price=current_price,
        technical_facts=technical_facts,
        technical_assessment=technical_assessment,
        sentiment_assessment=sentiment_assessment,
        windows=technical_facts.multi_window_structure,
        forming_bar=forming_bar,
    )


def apply_structure_penalty(plan: ExecutionPlan, penalty: PlanStructurePenalty) -> ExecutionPlan:
    """把扣分落到方案上：降档并写入结构化 `structure_penalty`，不向 `rationale` 拼接编码文本。"""
    if penalty.steps == 0:
        return plan
    downgraded = downgrade_grade(plan.grade, penalty.steps)
    action: ExecutionPlanPenaltyAction = "caution" if downgraded == plan.grade else "downgrade"
    return plan.model_copy(
        update={
            "grade": downgraded,
            "structure_penalty": ExecutionPlanStructurePenalty(
                action=action,
                from_grade=plan.grade,
                to_grade=downgraded,
                reasons=list(penalty.structured_reasons),
            ),
        }
    )


def _range_setup(
    direction: TradeDirection,
    primary: MultiWindowStructure,
    entry_price: float,
    buffer: float | None,
) -> tuple[float | None, float | None, list[float], list[tuple[float, float]]]:
    """按方向取止损、风险、结构目标与 RR 序列。"""
    if direction == "long":
        support_lower = to_float(primary.support_zone.lower)
        stop = (
            (support_lower - buffer) if (support_lower is not None and buffer is not None) else None
        )
        risk = entry_price - stop if stop is not None else None
        structure_targets = targets_above(entry_price, primary)
        rr_values = [
            (target, (target - entry_price) / risk)
            for target in structure_targets
            if risk and risk > 0 and target > entry_price
        ]
        return stop, risk, structure_targets, rr_values
    resistance_upper = to_float(primary.resistance_zone.upper)
    stop = (
        (resistance_upper + buffer)
        if (resistance_upper is not None and buffer is not None)
        else None
    )
    risk = stop - entry_price if stop is not None else None
    structure_targets = targets_below(entry_price, primary)
    rr_values = [
        (target, (entry_price - target) / risk)
        for target in structure_targets
        if risk and risk > 0 and target < entry_price
    ]
    return stop, risk, structure_targets, rr_values


def build_direction_plan(
    *,
    direction: TradeDirection,
    technical_facts: TechnicalFacts,
    technical_assessment: TechnicalAssessmentBlock,
    sentiment_assessment: SentimentAssessmentBlock,
    current_price: float | None = None,
    forming_bar: MarketSnapshotCandle | None = None,
    output_language: str = "zh-CN",
) -> ExecutionPlan:
    """区间方案：入场/止损/目标按结构窗口定，rr 与评级按参考价口径。

    `current_price` 是按下分析那一刻冻结的实时价（快照 `live_price`），只喂
    现价复核那一格；入场 fallback 仍取末根收盘价，与 rr/评级同一参考价基准。
    """
    price = to_float(technical_facts.price)
    windows = technical_facts.multi_window_structure
    primary = primary_window(windows)
    if price is None or primary is None:
        return ExecutionPlan(
            direction=direction,
            grade="watch",
            status="watch_only",
            watch_only_reason="insufficient price or structure window",
            rationale="No executable plan because required deterministic inputs are missing.",
        )

    entry_zone = (
        f"{primary.support_zone.lower} - {primary.support_zone.upper}"
        if direction == "long"
        else f"{primary.resistance_zone.lower} - {primary.resistance_zone.upper}"
    )
    support_upper = to_float(primary.support_zone.upper)
    resistance_lower = to_float(primary.resistance_zone.lower)
    entry_price = entry_price_from_zone(
        direction=direction,
        support_upper=support_upper,
        resistance_lower=resistance_lower,
        fallback_price=price,
    )
    # buffer 取不到就**不给**：这里还有一个 `max(entry×0.001, 1.0)` 的兜底——
    # 它是同一个"编一个振幅基准"的第二个副本（另一处 0.005、基准还是现价）。没有 buffer
    # → 没有止损 → 方案退 watch（理由"invalid stop distance"），而不是给一个假距离。
    buffer = to_float(primary.volatility_buffer)
    stop, risk, structure_targets, rr_values = _range_setup(direction, primary, entry_price, buffer)

    if stop is None or risk is None or risk <= 0:
        return ExecutionPlan(
            direction=direction,
            entry_zone=entry_zone,
            entry_price_hint=fmt_price(entry_price),
            grade="watch",
            status="watch_only",
            watch_only_reason="invalid stop distance",
            rationale="No executable plan because stop distance is zero or invalid.",
        )

    accepted = [(target, rr) for target, rr in rr_values if rr_meets_min(rr)]
    if not accepted:
        return ExecutionPlan(
            direction=direction,
            entry_zone=entry_zone,
            entry_price_hint=fmt_price(entry_price),
            stop_loss=fmt_price(stop),
            invalidation_level=fmt_price(stop),
            targets=[fmt_price(target) for target in structure_targets[:1]],
            target_refs=[
                PlanTargetRef(
                    price=fmt_price(target),
                    source="range_structure",
                    timeframe=technical_facts.timeframe,
                    note=f"{primary.window}-bar structure",
                )
                for target in structure_targets[:1]
            ],
            rr=fmt_rr(max([rr for _, rr in rr_values], default=0.0)),
            grade="watch",
            status="watch_only",
            watch_only_reason=f"RR below {MIN_PLAN_RR}",
            rationale="Nearest structure target does not provide enough reward relative to the stop distance.",
        )

    target, rr = accepted[0]
    # 评级读**印出来的那个数**（`printed_rr`），不是那个多几位小数的原值：rr 1.996 会印成
    # "盈亏比 2.00"，读者照印出来的数复核就该评 A——阈值不变，只是让它与页面上那个数
    # 读的是同一个值（那一格本来就是舍入过的）。
    printed_rr = float(fmt_rr(rr))
    grade = grade_plan(
        direction=direction,
        rr=printed_rr,
        technical_assessment=technical_assessment,
        sentiment_assessment=sentiment_assessment,
        windows=windows,
    )
    status: ExecutionPlanStatus = "actionable" if grade != "watch" else "watch_only"
    plan = ExecutionPlan(
        direction=direction,
        entry_zone=entry_zone,
        entry_price_hint=fmt_price(entry_price),
        stop_loss=fmt_price(stop),
        invalidation_level=fmt_price(stop),
        targets=[fmt_price(target)],
        target_refs=[
            PlanTargetRef(
                price=fmt_price(target),
                source="range_structure",
                timeframe=technical_facts.timeframe,
                note=f"{primary.window}-bar structure",
            )
        ],
        rr=fmt_rr(rr),
        grade=grade,
        status=status,
        watch_only_reason=None if status == "actionable" else "grade downgraded to watch",
        # buffer 缺席（ATR 取不到）时那半句**不提**：不输出 "volatility buffer None"——
        # 占位符不是读数，而这句话是给模型读的方案自述。
        rationale=(
            f"{direction} plan uses {primary.window}-bar structure"
            + (
                f", volatility buffer {primary.volatility_buffer}"
                if primary.volatility_buffer
                else ""
            )
            + ", and the nearest structure target passing the RR filter."
        ),
    )
    # 结构扣分只碰**可执行**的方案：另外两条早退路的 `watch` 不在降档梯子上，而它们各自的
    # `watch_only_reason` 已经把那件事说清楚了（"止损距离无效"比"结构扣分"更具体）。
    return finalize_actionable_plan(
        plan,
        technical_facts=technical_facts,
        technical_assessment=technical_assessment,
        sentiment_assessment=sentiment_assessment,
        current_price=current_price,
        forming_bar=forming_bar,
        output_language=output_language,
    )


def _forming_bar_breached_stop(
    *,
    direction: TradeDirection,
    stop: float,
    forming_bar: MarketSnapshotCandle | None,
) -> bool:
    """检查当前主周期未收盘 K 线影线极值是否已触穿方案止损位。"""
    if forming_bar is None:
        return False
    if direction == "long":
        low = to_float(forming_bar.low)
        return low is not None and low <= stop
    high = to_float(forming_bar.high)
    return high is not None and high >= stop


def _with_current_pricing(
    plan: ExecutionPlan,
    *,
    price: float | None,
    technical_facts: TechnicalFacts,
    technical_assessment: TechnicalAssessmentBlock,
    sentiment_assessment: SentimentAssessmentBlock,
    windows: Sequence[MultiWindowStructure],
    forming_bar: MarketSnapshotCandle | None = None,
) -> ExecutionPlan:
    """给可执行方案补现价复核读数与主观交易风控状态。

    `price` 是按下分析那一刻冻结的实时价（快照 `live_price`），`forming_bar` 是同周期
    未收盘形成中 K 线。依次校验：现价破止损、现价已过目标、未收盘影线已触损、现价距
    止损落入 `< 0.5 ATR` 噪声区；任一触发均不输出虚高 `current_rr`，并写入诚实状态码。
    """
    if price is None or plan.status != "actionable":
        return plan.model_copy(
            update={
                "current_price": None,
                "current_rr": None,
                "current_grade": None,
                "current_pricing_state": None,
            }
        )
    stop = plan_stop_price(plan)
    target = plan_target_price(plan)
    formatted_price = fmt_price(price)
    if stop is not None:
        stop_breached = (price <= stop) if plan.direction == "long" else (price >= stop)
        if stop_breached:
            return plan.model_copy(
                update={
                    "current_price": formatted_price,
                    "current_rr": None,
                    "current_grade": None,
                    "current_pricing_state": "stop_breached",
                }
            )
    if target is not None:
        target_reached = (price >= target) if plan.direction == "long" else (price <= target)
        if target_reached:
            return plan.model_copy(
                update={
                    "current_price": formatted_price,
                    "current_rr": None,
                    "current_grade": None,
                    "current_pricing_state": "target_reached",
                }
            )
    if stop is not None and _forming_bar_breached_stop(
        direction=plan.direction, stop=stop, forming_bar=forming_bar
    ):
        return plan.model_copy(
            update={
                "current_price": formatted_price,
                "current_rr": None,
                "current_grade": "watch",
                "current_pricing_state": "intrabar_stop_breached",
            }
        )
    atr = plan_atr(technical_facts)
    if stop is not None and atr is not None and atr > 0:
        if abs(price - stop) < LIVE_STOP_MIN_ATR * atr:
            return plan.model_copy(
                update={
                    "current_price": formatted_price,
                    "current_rr": None,
                    "current_grade": "watch",
                    "current_pricing_state": "stop_too_close",
                }
            )
    alignment, opposite_flow, crowding_high = plan_alignment_flags(
        direction=plan.direction,
        technical_assessment=technical_assessment,
        sentiment_assessment=sentiment_assessment,
        windows=windows,
    )
    gap = execution_plan_trigger_gap(
        plan,
        trigger_price=price,
        directional_alignment=alignment,
        opposite_flow=opposite_flow,
        crowding_high=crowding_high,
        structure_penalty_steps=plan_structure_penalty_for(
            plan=plan, technical_facts=technical_facts, entry_override=price
        ).steps,
    )
    if gap is None:
        state: PlanCurrentPricingState = "outside_risk_band"
        return plan.model_copy(
            update={
                "current_price": formatted_price,
                "current_rr": None,
                "current_grade": None,
                "current_pricing_state": state,
            }
        )
    pricing_state: PlanCurrentPricingState = "ok"
    entry_bounds = parse_price_bounds_float(plan.entry_zone)
    if entry_bounds is not None:
        zone_low, zone_high = entry_bounds
        buffer = 0.25 * atr if atr is not None and atr > 0 else zone_low * 0.005
        if price < zone_low - buffer or price > zone_high + buffer:
            pricing_state = "outside_entry_zone"
    return plan.model_copy(
        update={
            "current_price": formatted_price,
            "current_rr": fmt_rr(gap.trigger_rr),
            "current_grade": gap.trigger_grade,
            "current_pricing_state": pricing_state,
        }
    )


def entry_price_from_zone(
    *,
    direction: TradeDirection,
    support_upper: float | None,
    resistance_lower: float | None,
    fallback_price: float,
) -> float:
    if direction == "long" and support_upper is not None:
        return support_upper
    if direction == "short" and resistance_lower is not None:
        return resistance_lower
    return fallback_price


def targets_above(entry_price: float, window: MultiWindowStructure) -> list[float]:
    targets: list[float] = []
    for raw in (window.resistance_zone.lower, window.resistance_zone.upper):
        value = to_float(raw)
        if value is not None and value > entry_price and value not in targets:
            targets.append(value)
    for point in window.swing_highs:
        value = to_float(point.price)
        if value is not None and value > entry_price and value not in targets:
            targets.append(value)
    return sorted(targets)


def targets_below(entry_price: float, window: MultiWindowStructure) -> list[float]:
    targets: list[float] = []
    for raw in (window.support_zone.upper, window.support_zone.lower):
        value = to_float(raw)
        if value is not None and value < entry_price and value not in targets:
            targets.append(value)
    for point in window.swing_lows:
        value = to_float(point.price)
        if value is not None and value < entry_price and value not in targets:
            targets.append(value)
    return sorted(targets, reverse=True)


def plan_alignment_flags(
    *,
    direction: TradeDirection,
    technical_assessment: TechnicalAssessmentBlock,
    sentiment_assessment: SentimentAssessmentBlock,
    windows: Sequence[MultiWindowStructure],
) -> tuple[bool, bool, bool]:
    """`grade_plan` 用的三个开关：`(directional_alignment, opposite_flow, crowding_high)`。

    单独一个函数是因为**它有两个调用点**：评级本身，以及"按触发价重算评级"（那份复核跑在
    报告装配时，手里只有确定性包，不该再把这三条判据抄一遍——抄一遍就是两套阈值）。
    """
    aligned_direction = "bullish" if direction == "long" else "bearish"
    major_alignment = any(
        (direction == "long" and window.breakout_state == "breakout")
        or (direction == "short" and window.breakout_state == "breakdown")
        for window in windows
        if window.window in {50, 100, 200}
    )
    return (
        technical_assessment.trend_bias == aligned_direction
        or technical_assessment.momentum_bias == aligned_direction
        or major_alignment,
        (direction == "long" and sentiment_assessment.flow_confirmation == "confirmed_selling")
        or (direction == "short" and sentiment_assessment.flow_confirmation == "confirmed_buying"),
        # 拥挤按**计划方向**取格：顺向拥挤才是风险——多头计划怕多头拥挤、
        # 空头计划怕空头拥挤。只挂"多头拥挤"一格的话，空头计划遇上极端空头拥挤
        # （p≤5）时风险面完全不响。
        (
            sentiment_assessment.crowding_longs_risk == "high"
            if direction == "long"
            else sentiment_assessment.crowding_shorts_risk == "high"
        ),
    )


def grade_plan(
    *,
    direction: TradeDirection,
    rr: float,
    technical_assessment: TechnicalAssessmentBlock,
    sentiment_assessment: SentimentAssessmentBlock,
    windows: Sequence[MultiWindowStructure],
) -> ExecutionPlanGrade:
    alignment, opposite_flow, crowding_high = plan_alignment_flags(
        direction=direction,
        technical_assessment=technical_assessment,
        sentiment_assessment=sentiment_assessment,
        windows=windows,
    )
    return grade_for_rr(
        rr=rr,
        directional_alignment=alignment,
        opposite_flow=opposite_flow,
        crowding_high=crowding_high,
        data_quality_low=technical_assessment.data_quality == "low",
    )


def grade_for_rr(
    *,
    rr: float,
    directional_alignment: bool,
    opposite_flow: bool,
    crowding_high: bool,
    data_quality_low: bool = False,
) -> ExecutionPlanGrade:
    """**只看 rr 与四个开关**的评级。`grade_plan` 与"按触发价重算"共用它——两套阈值就是两个答案。

    单独存在还有一个用途：`trigger_implied_grade` 要拿同一组阈值算"如果在触发价成交，评级会是什么"
    （见 `execution_plan_trigger_gap`）。如果那边照着写一遍 2.0 / 1.5 / `MIN_PLAN_RR`，
    改了这里忘了那里就会出现"报告说 A、复核说 C"而没人知道哪个对。
    """
    if rr < MIN_PLAN_RR or data_quality_low:
        return "watch"
    if rr >= 2.0 and directional_alignment and not opposite_flow and not crowding_high:
        return "A"
    if rr >= 1.5 and not opposite_flow:
        return "B"
    if rr >= MIN_PLAN_RR:
        return "C"
    return "watch"


#: 一张方案里"能不能按它自己写的条件成交"的复核结论。`downgraded` 是判据：触发价下的评级
#: 比参考价下的**低一档或更多**，那说明标题里的评级建立在一个你不会成交的价格上。
@dataclass(frozen=True)
class TriggerGap:
    reference_rr: float
    trigger_rr: float
    reference_grade: ExecutionPlanGrade
    trigger_grade: ExecutionPlanGrade

    @property
    def downgraded(self) -> bool:
        return GRADE_RANK.get(self.trigger_grade, 99) > GRADE_RANK.get(self.reference_grade, 99)


def execution_plan_trigger_gap(
    plan: ExecutionPlan,
    *,
    trigger_price: float | None,
    directional_alignment: bool,
    opposite_flow: bool,
    crowding_high: bool,
    #: **必填**：这个参数的默认值只会是 0，而 0 恰好是"让复核比报告高一档"的那一个——
    #: 漏传不会有任何东西变红，报告却会自己跟自己打架。必填让漏传在调用点当场失败。
    structure_penalty_steps: int,
) -> TriggerGap | None:
    """把方案自述的**触发价**代进同一组止损/目标，重算 rr 与评级。

    为什么需要它（实测）：`entry_price_hint` 取的是观察区**上沿**（`entry_price_from_zone`），
    而同一份报告写的触发条件是"日线收盘重新站回 82282.80 上方"。把触发价代进去，长方案的
    rr 从 2.7531 掉到 1.3814、评级从 A 掉到 C；而 C 与 C 之间按 rr 择优时**空方案会胜出**
    （1.8755 > 1.3814）——也就是说标题里那个方向建立在一个方案自己的确认规则禁止成交的价位上。

    系统并没有隐瞒这个性质（`entry_hint_role` 原文是 `reference price used for risk/reward
    calculation`），但**没有任何一处把触发价下的 rr 也算一遍**的话，两者可以永远不对账。

    取不到触发价、取不到止损/目标时返回 `None`——**不猜一个触发价**。触发价与这一单的
    止损/目标**不构成一次成交**时也返回 `None`：多头的触发价必须严格落在止损与目标之间
    （`stop < trigger < target`，空头反向），否则"按触发价成交"这件事根本不存在。
    只挂 `|触发价 − 止损| > 0` 一条守卫，越位的触发价会干两件坏事：越过失效位的
    空方案算出 rr 10.0、评级 A、**整条账哑掉**（本该报"这个价上根本没有这一单"）；落在止损
    之外的长方案则把一个不存在的成交印成"盈亏比 1.73（评级 B）"。两件都是拿一个编出来的数
    当结论。这条判据不额外记质量议题——`condition` 建议不携带方向，"不是这单的触发价"与
    "模型写的是另一件事"今天分不开，误报比沉默更糟；只在日志里留一句。

    **参考价那一侧的评级取方案上印着的那一档**（`plan.grade`），不重算：这条账问的是
    "报告写的评级，在触发价上还站不站得住"，所以左边必须是**报告写的那个数**。
    右侧带上同一个 `structure_penalty_steps`（结构扣分的档数，由调用方从事实复算）——
    否则一次结构扣分会让左边印着 B、右边重算成 A，报告自己跟自己打架。
    """
    if trigger_price is None:
        return None
    stop = plan_stop_price(plan)
    target = plan_target_price(plan)
    reference = to_float(plan.entry_price_hint or "")
    reference_rr = to_float(plan.rr or "")
    if stop is None or target is None or reference is None or reference_rr is None:
        return None
    fill = _fill_risk_and_reward(
        direction=plan.direction, trigger=trigger_price, stop=stop, target=target
    )
    if fill is None:
        logger.warning(
            "Trigger price %.4f is not a fill for the %s plan (stop %.4f / target %.4f): "
            "no trigger-fill reconciliation for this report.",
            trigger_price,
            plan.direction,
            stop,
            target,
        )
        return None
    risk, reward = fill
    # 与建方案那一侧同规：评级读**印出来的那个数**（`fmt_rr` 的两位小数就是读者看到的那个）。
    trigger_rr = float(fmt_rr(reward / risk))
    return TriggerGap(
        reference_rr=reference_rr,
        trigger_rr=trigger_rr,
        reference_grade=plan.grade,
        trigger_grade=downgrade_grade(
            grade_for_rr(
                rr=trigger_rr,
                directional_alignment=directional_alignment,
                opposite_flow=opposite_flow,
                crowding_high=crowding_high,
            ),
            structure_penalty_steps,
        ),
    )


def _fill_risk_and_reward(
    *,
    direction: TradeDirection,
    trigger: float,
    stop: float,
    target: float,
) -> tuple[float, float] | None:
    """这个触发价上的**风险与回报**；它落不到这一单里时 `None`。

    多头的成交价必须严格在止损之上、目标之下（空头反过来），两段距离才都是正的。
    写成带符号的差而不是 `abs(...)`：一旦为负，那就是"这一单不存在"，而不是"风险为正的
    另一段距离"——`abs` 恰好会把后者伪装成前者。
    """
    if direction == "long":
        risk, reward = trigger - stop, target - trigger
    else:
        risk, reward = stop - trigger, trigger - target
    if risk <= 0 or reward <= 0:
        return None
    return risk, reward
