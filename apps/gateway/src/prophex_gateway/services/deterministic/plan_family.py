"""方案族选择：区间 + 趋势/突破回抽/失败反转 8 个候选与默认方向。

住在 `plans.py` 之上：这一册同时依赖 `plans`（区间方案与评级）与 `wide_plans`（宽目标族），
两边都不反向依赖它。原先 `plans.execution_plans` 在函数内延迟导入 `wide_plans`，模块级环
只是被藏起来；拆到这里后依赖方向是单向的。
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Any

from prophex_gateway.models.prompting import (
    SentimentAssessmentBlock,
    TechnicalAssessmentBlock,
)
from prophex_gateway.models.reports import (
    ExecutionPlan,
    ExecutionPlans,
    PlanSetup,
    TradeBias,
)
from prophex_gateway.models.technical import MarketAnalysisSnapshot, TechnicalFacts
from prophex_gateway.services.deterministic.canvas_plans import build_canvas_plans
from prophex_gateway.services.deterministic.constants import GRADE_RANK
from prophex_gateway.services.deterministic.plans import (
    build_direction_plan,
    plan_atr,
    plan_structure_penalty_for,
)
from prophex_gateway.services.deterministic.values import to_float
from prophex_gateway.services.deterministic.wide_plans import (
    build_breakout_retest_plan,
    build_failure_reversal_plan,
    build_trend_plan,
)
from prophex_gateway.services.deterministic.wide_targets import build_target_ladder


def execution_plans(
    *,
    technical_facts: TechnicalFacts,
    technical_assessment: TechnicalAssessmentBlock,
    sentiment_assessment: SentimentAssessmentBlock,
    snapshot: MarketAnalysisSnapshot | None = None,
    reference_snapshots: Sequence[MarketAnalysisSnapshot] = (),
    chart_content: Sequence[Mapping[str, Any]] = (),
    geometry_readouts: Sequence[Mapping[str, Any]] = (),
    recognized_structures: Sequence[Mapping[str, object]] = (),
    output_language: str = "zh-CN",
) -> ExecutionPlans:
    """生成 8 个候选（区间/趋势/突破回抽/失败反转 × 多空），默认仍选区间。

    `snapshot` 是主周期完整窗口（600 根）；没有它时宽目标为空，趋势/回抽/失败反转
    只以 `watch_only` 出现，区间方案行为与完全一致。候选的 `plan_id` 是 Judge
    唯一允许引用的身份；报告默认的 long/short 仍是区间方案。
    现价复核统一用快照冻结的实时价（`live_price`）；取不到时现价三格保持空。
    """
    atr = plan_atr(technical_facts)
    current_price = (
        to_float(snapshot.live_price) if snapshot is not None and snapshot.live_price else None
    )
    forming_bar = snapshot.forming_bar_candle if snapshot is not None else None
    ladder = (
        build_target_ladder(
            snapshot=snapshot,
            windows=technical_facts.multi_window_structure,
            references=reference_snapshots,
            recognized_structures=recognized_structures,
            atr=atr,
        )
        if snapshot is not None
        else []
    )
    long_range = _tag_plan(
        build_direction_plan(
            direction="long",
            technical_facts=technical_facts,
            technical_assessment=technical_assessment,
            sentiment_assessment=sentiment_assessment,
            current_price=current_price,
            forming_bar=forming_bar,
            output_language=output_language,
        ),
        "long_range",
        "range_reversion",
    )
    short_range = _tag_plan(
        build_direction_plan(
            direction="short",
            technical_facts=technical_facts,
            technical_assessment=technical_assessment,
            sentiment_assessment=sentiment_assessment,
            current_price=current_price,
            forming_bar=forming_bar,
            output_language=output_language,
        ),
        "short_range",
        "range_reversion",
    )
    long_trend = build_trend_plan(
        direction="long",
        technical_facts=technical_facts,
        technical_assessment=technical_assessment,
        sentiment_assessment=sentiment_assessment,
        ladder=ladder,
        atr=atr,
        current_price=current_price,
        forming_bar=forming_bar,
        output_language=output_language,
    )
    short_trend = build_trend_plan(
        direction="short",
        technical_facts=technical_facts,
        technical_assessment=technical_assessment,
        sentiment_assessment=sentiment_assessment,
        ladder=ladder,
        atr=atr,
        current_price=current_price,
        forming_bar=forming_bar,
        output_language=output_language,
    )
    long_breakout = build_breakout_retest_plan(
        direction="long",
        technical_facts=technical_facts,
        technical_assessment=technical_assessment,
        sentiment_assessment=sentiment_assessment,
        ladder=ladder,
        atr=atr,
        snapshot=snapshot,
        current_price=current_price,
        forming_bar=forming_bar,
        output_language=output_language,
    )
    short_breakout = build_breakout_retest_plan(
        direction="short",
        technical_facts=technical_facts,
        technical_assessment=technical_assessment,
        sentiment_assessment=sentiment_assessment,
        ladder=ladder,
        atr=atr,
        snapshot=snapshot,
        current_price=current_price,
        forming_bar=forming_bar,
        output_language=output_language,
    )
    long_failure = build_failure_reversal_plan(
        direction="long",
        technical_facts=technical_facts,
        technical_assessment=technical_assessment,
        sentiment_assessment=sentiment_assessment,
        atr=atr,
        ladder=ladder,
        snapshot=snapshot,
        current_price=current_price,
        forming_bar=forming_bar,
        output_language=output_language,
    )
    short_failure = build_failure_reversal_plan(
        direction="short",
        technical_facts=technical_facts,
        technical_assessment=technical_assessment,
        sentiment_assessment=sentiment_assessment,
        atr=atr,
        ladder=ladder,
        snapshot=snapshot,
        current_price=current_price,
        forming_bar=forming_bar,
        output_language=output_language,
    )
    canvas_candidates = build_canvas_plans(
        technical_facts=technical_facts,
        technical_assessment=technical_assessment,
        sentiment_assessment=sentiment_assessment,
        chart_content=chart_content,
        geometry_readouts=geometry_readouts,
        ladder=ladder,
        atr=atr,
        current_price=current_price,
        forming_bar=forming_bar,
        output_language=output_language,
    )
    candidates = [
        long_range,
        short_range,
        long_trend,
        short_trend,
        long_breakout,
        short_breakout,
        long_failure,
        short_failure,
        *canvas_candidates,
    ]
    selected_direction: TradeBias = "neutral"
    default_candidates = [plan for plan in (long_range, short_range) if plan.status == "actionable"]
    if default_candidates:
        best = sorted(
            default_candidates,
            key=lambda plan: (GRADE_RANK.get(plan.grade, 99), -(float(plan.rr or 0))),
        )[0]
        selected_direction = best.direction
    # 结构扣分的理由同时进**所有角色都读的那层**（`contradictions` → `system_observations`）。
    # 只记默认（区间）方案的：Judge 改选别的方案时，`plan_selection` 会补那一份。
    selected_plan = next(
        (plan for plan in (long_range, short_range) if plan.direction == selected_direction),
        None,
    )
    if selected_plan is not None:
        for reason in plan_structure_penalty_for(
            plan=selected_plan,
            technical_facts=technical_facts,
            output_language=output_language,
        ).reasons:
            if reason not in technical_assessment.contradictions:
                technical_assessment.contradictions.append(reason)
    return ExecutionPlans(
        long_plan=long_range,
        short_plan=short_range,
        selected_direction=selected_direction,
        ruling_state="actionable_selected" if selected_direction != "neutral" else "standby",
        candidates=candidates,
    )


def _tag_plan(plan: ExecutionPlan, plan_id: str, setup: PlanSetup) -> ExecutionPlan:
    return plan.model_copy(update={"plan_id": plan_id, "setup": setup})
