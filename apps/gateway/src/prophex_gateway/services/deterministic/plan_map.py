"""目标地图：TP1 / TP2 / runner。

TP1 取管理周期的最近结构目标，TP2 取目标周期上严格越过 TP1 的最近结构目标，
runner 取宽阶梯上更远的一档。三档都是**盘面上已有的**结构位，不是按 R 倍数或
固定百分比算出来的；每一档带自己的 RR，系统不预设分批比例。

条件单（突破回抽 / 失败反转）未触发时只给三档价位、不给 RR：没有成交价，暂定失效位
不是交易止损，用区间另一侧除目标算出来的赔率是假精度。`notes` 里的
`conditional_not_triggered` 说明这件事；触发后才按真实回抽/失败极值重算。

目标周期（`objective_timeframe`）只用于 TP2 与周期关系：它不进入参考周期的对齐投票，
也不把目标周期的观点当成方向门槛。周期相反时 TP2 照给，只在 `alignment` 与 `notes`
里如实标注——那是一个风险读数，不是拦截。

没有结构目标时返回一张空地图并写明缺什么；不把"没读到"编成一个价位。
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence

from prophex_gateway.contracts.generated import (
    MIN_PLAN_RR,
    PlanMapAlignment,
    PlanTargetRole,
    PlanTargetSource,
    TradeDirection,
)
from prophex_gateway.models.prompting import (
    SentimentAssessmentBlock,
    TechnicalAssessmentBlock,
)
from prophex_gateway.models.reports import (
    ExecutionPlan,
    ExecutionPlans,
    PlanMap,
    PlanMapTarget,
)
from prophex_gateway.models.technical import (
    MarketAnalysisSnapshot,
    MultiWindowStructure,
    TechnicalFacts,
)
from prophex_gateway.services.deterministic.constants import (
    AWAITING_TP1_MIN_ATR,
    PLAN_MAP_MIN_GAP_ATR,
)
from prophex_gateway.services.deterministic.plan_levels import selected_execution_plan
from prophex_gateway.services.deterministic.plans import (
    plan_atr,
    plan_awaits_trigger,
    plan_stop_price,
    primary_window,
    targets_above,
    targets_below,
)
from prophex_gateway.services.deterministic.trend_readings import facts_trend_topology
from prophex_gateway.services.deterministic.values import fmt_price, fmt_rr, rr_meets_min, to_float
from prophex_gateway.services.deterministic.wide_targets import (
    TargetCandidate,
    build_target_ladder,
)


def plan_map_ladder(
    *,
    snapshot: MarketAnalysisSnapshot,
    technical_facts: TechnicalFacts,
    reference_snapshots: Sequence[MarketAnalysisSnapshot] = (),
    objective_snapshot: MarketAnalysisSnapshot | None = None,
    recognized_structures: Sequence[Mapping[str, object]] = (),
) -> list[TargetCandidate]:
    """目标地图读的宽阶梯：参考周期 + 目标周期 + 自动识别结构关键位，按周期去重。

    目标周期若已在参考周期里就复用那一份：同一次分析里同一周期取两份快照，会让
    "参考周期看到的高点"与"目标周期看到的高点"在报告里对不上。它只进这张阶梯，
    不进 `reference_snapshots`——对齐投票仍是用户选的那几档。
    """
    references = list(reference_snapshots)
    if objective_snapshot is not None and all(
        item.timeframe != objective_snapshot.timeframe for item in references
    ):
        references.append(objective_snapshot)
    return build_target_ladder(
        snapshot=snapshot,
        windows=technical_facts.multi_window_structure,
        references=references,
        recognized_structures=recognized_structures,
        atr=plan_atr(technical_facts),
    )


def build_plan_map(
    *,
    plan: ExecutionPlan,
    technical_facts: TechnicalFacts,
    ladder: Sequence[TargetCandidate],
    objective_timeframe: str | None,
    objective_technical_facts: TechnicalFacts | None,
) -> PlanMap:
    """按结构与目标周期构造一张目标地图；没有 TP1 时返回空地图 + 原因。"""
    management = technical_facts.timeframe
    atr = plan_atr(technical_facts)
    gap = max(PLAN_MAP_MIN_GAP_ATR * (atr or 0.0), 1e-9)
    plan_id = plan.plan_id or f"{plan.direction}_{plan.setup or 'plan'}"
    entry = to_float(plan.entry_price_hint or "")
    stop = plan_stop_price(plan)
    primary = primary_window(technical_facts.multi_window_structure)
    alignment = _alignment(plan.direction, objective_timeframe, objective_technical_facts)
    awaiting_trigger = plan_awaits_trigger(plan)
    notes: list[str] = []
    if awaiting_trigger:
        notes.append("conditional_not_triggered")
    if objective_timeframe is None:
        notes.append("no_objective_timeframe")
    elif objective_technical_facts is None:
        notes.append("objective_timeframe_unavailable")

    if entry is None:
        notes.append("insufficient_plan_levels")
        return _map(
            plan_id, plan, management, objective_timeframe, entry, stop, [], alignment, notes
        )

    tp1 = _tp1(
        plan,
        entry=entry,
        stop=stop,
        primary=primary,
        ladder=ladder,
        management=management,
        gap=gap,
        atr=atr,
        awaiting_trigger=awaiting_trigger,
    )
    if tp1 is None:
        notes.append("no_tp1")
        return _map(
            plan_id, plan, management, objective_timeframe, entry, stop, [], alignment, notes
        )

    targets: list[PlanMapTarget] = [tp1]
    tp2 = _tp2(
        plan.direction,
        entry=entry,
        stop=stop,
        tp1=to_float(tp1.price),
        ladder=ladder,
        objective_timeframe=objective_timeframe,
        objective_technical_facts=objective_technical_facts,
        gap=gap,
    )
    if tp2 is not None:
        targets.append(tp2)
    elif objective_timeframe is not None and objective_technical_facts is not None:
        notes.append("no_tp2_beyond_tp1")

    anchor = to_float(tp2.price) if tp2 is not None else to_float(tp1.price)
    runner = _runner(
        plan,
        entry=entry,
        stop=stop,
        anchor=anchor,
        ladder=ladder,
        management=management,
        gap=gap,
        atr=atr,
    )
    if runner is not None:
        targets.append(runner)
    elif anchor is not None:
        notes.append("no_runner_beyond_tp2" if tp2 is not None else "no_runner_beyond_tp1")

    if alignment == "conflicted":
        notes.append("objective_opposes_plan_direction")
    if awaiting_trigger:
        # 没有成交价，三档 RR 都不成立；价位照给，让读者看见结构目标。
        targets = [item.model_copy(update={"rr": None}) for item in targets]
    return _map(
        plan_id,
        plan,
        management,
        objective_timeframe,
        entry,
        stop,
        targets,
        alignment,
        notes,
    )


def attach_default_plan_map(
    plans: ExecutionPlans,
    *,
    snapshot: MarketAnalysisSnapshot,
    technical_facts: TechnicalFacts,
    technical_assessment: TechnicalAssessmentBlock,
    sentiment_assessment: SentimentAssessmentBlock,
    reference_snapshots: Sequence[MarketAnalysisSnapshot] = (),
    objective_snapshot: MarketAnalysisSnapshot | None = None,
    objective_technical_facts: TechnicalFacts | None = None,
    objective_timeframe: str | None = None,
    recognized_structures: Sequence[Mapping[str, object]] = (),
) -> ExecutionPlans:
    """给默认（Judge 未选）方案挂上目标地图，并把执行目标落到 TP1。

    默认方案就是报告此刻要展示的那一张（`selected_execution_plan` 的同一判据），
    所以这里不能另选一张：地图写趋势、卡片写区间是最难解释的一种错位。
    """
    selected = selected_execution_plan(plans)
    if selected is None:
        if not plans.selected_plan:
            plans.selected_direction = "neutral"
        plans.plan_map = None
        plans.ruling_state = "resting_watch" if plans.resting_plan_id else "standby"
        return plans
    ladder = plan_map_ladder(
        snapshot=snapshot,
        technical_facts=technical_facts,
        reference_snapshots=reference_snapshots,
        objective_snapshot=objective_snapshot,
        recognized_structures=recognized_structures,
    )
    # 延迟导入：`plan_target` 复用本册所依赖的 `plans` 评级函数，模块级互相导入会成环。
    from prophex_gateway.services.deterministic.constants import GRADE_RANK
    from prophex_gateway.services.deterministic.plan_target import with_execution_target

    live_price = to_float(snapshot.live_price) if snapshot.live_price else None
    evaluated_maps: dict[TradeDirection, PlanMap] = {}

    def _evaluate_slot(slot_plan: ExecutionPlan) -> PlanMap:
        slot_map = build_plan_map(
            plan=slot_plan,
            technical_facts=technical_facts,
            ladder=ladder,
            objective_timeframe=objective_timeframe,
            objective_technical_facts=objective_technical_facts,
        )
        evaluated_maps[slot_plan.direction] = slot_map
        slot_tp1 = slot_map.target_for("tp1")
        if slot_tp1 is None:
            return slot_map
        recomputed = with_execution_target(
            slot_plan,
            slot_tp1.price,
            technical_facts=technical_facts,
            technical_assessment=technical_assessment,
            sentiment_assessment=sentiment_assessment,
            current_price=live_price,
            forming_bar=snapshot.forming_bar_candle,
        )
        if recomputed.direction == "long":
            plans.long_plan = recomputed
        else:
            plans.short_plan = recomputed
        return slot_map

    first_map = _evaluate_slot(selected)
    if plans.selected_plan:
        plans.plan_map = first_map
        plans.ruling_state = (
            "resting_watch"
            if plan_awaits_trigger(selected) or selected.status != "actionable"
            else "actionable_selected"
        )
        return plans

    def _best_actionable() -> ExecutionPlan | None:
        actionable = [
            plan
            for plan in (plans.long_plan, plans.short_plan)
            if plan is not None and plan.status == "actionable"
        ]
        if not actionable:
            return None
        return sorted(
            actionable,
            key=lambda plan: (GRADE_RANK.get(plan.grade, 99), -(float(plan.rr or 0))),
        )[0]

    best = _best_actionable()
    if best is not None and best.direction not in evaluated_maps:
        _evaluate_slot(best)
        best = _best_actionable()
    if best is not None:
        plans.selected_direction = best.direction
        plans.plan_map = evaluated_maps.get(best.direction)
        plans.ruling_state = "resting_watch" if plan_awaits_trigger(best) else "actionable_selected"
        plans.resting_plan_id = None
        plans.resting_plan_map = None
    else:
        plans.selected_direction = "neutral"
        plans.plan_map = None
        plans.ruling_state = "standby"
    return plans


def _tp1(
    plan: ExecutionPlan,
    *,
    entry: float,
    stop: float | None,
    primary: MultiWindowStructure | None,
    ladder: Sequence[TargetCandidate],
    management: str,
    gap: float,
    atr: float | None,
    awaiting_trigger: bool,
) -> PlanMapTarget | None:
    """第一止盈：突破/失败反转先看方案自己的目标，其余先看管理周期最近结构。

    未触发条件单仍过滤 `< AWAITING_TP1_MIN_ATR` 的近端噪声位，防止极近回踩边冒充第一目标。
    """
    effective_gap = max(gap, (atr or 0.0) * AWAITING_TP1_MIN_ATR) if awaiting_trigger else gap
    if not awaiting_trigger and stop is not None:
        filtered = _resolve_tp1_with_min_rr(
            plan,
            entry=entry,
            stop=stop,
            primary=primary,
            ladder=ladder,
            management=management,
            gap=effective_gap,
            min_rr=MIN_PLAN_RR,
        )
        if filtered is not None:
            return filtered
    return _resolve_tp1_with_min_rr(
        plan,
        entry=entry,
        stop=stop,
        primary=primary,
        ladder=ladder,
        management=management,
        gap=effective_gap,
        min_rr=None,
    )


def _resolve_tp1_with_min_rr(
    plan: ExecutionPlan,
    *,
    entry: float,
    stop: float | None,
    primary: MultiWindowStructure | None,
    ladder: Sequence[TargetCandidate],
    management: str,
    gap: float,
    min_rr: float | None,
) -> PlanMapTarget | None:
    setup = plan.setup or "range_reversion"
    # 区间/突破/失败反转先看方案自己的目标：区间方案选的是**过了最低 RR 的**最近结构，
    # 若再从整条结构里取最近，会把一个赔率不够的近端阻力抬成 TP1，反而把可执行方案降成
    # watch。趋势承接的入场在支撑带，方案目标是远端主目标，TP1 才需要从管理周期取。
    if setup in {"range_reversion", "breakout_retest", "failure_reversal", "canvas_level"}:
        chosen = _nearest_plan_target(
            plan,
            entry=entry,
            stop=stop,
            management=management,
            gap=gap,
            min_rr=min_rr,
        )
        if chosen is not None:
            return chosen
    if primary is not None:
        candidates = (
            targets_above(entry, primary)
            if plan.direction == "long"
            else targets_below(entry, primary)
        )
        for price in candidates:
            if not _beyond(plan.direction, price, entry, gap):
                continue
            if min_rr is not None:
                rr = _rr_value(plan.direction, entry, stop, price)
                if rr is None or not rr_meets_min(rr, min_rr):
                    continue
            return _target(
                "tp1",
                price,
                source="range_structure",
                timeframe=management,
                note=f"{primary.window}-bar structure",
                direction=plan.direction,
                entry=entry,
                stop=stop,
            )
    chosen = _nearest_plan_target(
        plan,
        entry=entry,
        stop=stop,
        management=management,
        gap=gap,
        min_rr=min_rr,
    )
    if chosen is not None:
        return chosen
    candidate = _nearest_candidate(
        ladder,
        plan.direction,
        entry,
        gap,
        prefer_structural=True,
        stop=stop,
        min_rr=min_rr,
    )
    if candidate is None:
        return None
    return _target(
        "tp1",
        candidate.price,
        source=candidate.source,
        timeframe=candidate.timeframe,
        note=candidate.note or "wide target",
        direction=plan.direction,
        entry=entry,
        stop=stop,
    )


def _tp2(
    direction: TradeDirection,
    *,
    entry: float,
    stop: float | None,
    tp1: float | None,
    ladder: Sequence[TargetCandidate],
    objective_timeframe: str | None,
    objective_technical_facts: TechnicalFacts | None,
    gap: float,
) -> PlanMapTarget | None:
    """第二止盈：目标周期上严格越过 TP1 的最近结构目标。"""
    if tp1 is None or objective_timeframe is None or objective_technical_facts is None:
        return None
    objective_levels = [item for item in ladder if item.timeframe == objective_timeframe]
    candidate = _nearest_candidate(objective_levels, direction, tp1, gap)
    if candidate is not None:
        return _target(
            "tp2",
            candidate.price,
            source=candidate.source,
            timeframe=candidate.timeframe or objective_timeframe,
            note=candidate.note or f"{objective_timeframe} structure",
            direction=direction,
            entry=entry,
            stop=stop,
        )
    primary = primary_window(objective_technical_facts.multi_window_structure)
    if primary is None:
        return None
    candidates = targets_above(tp1, primary) if direction == "long" else targets_below(tp1, primary)
    for price in candidates:
        if _beyond(direction, price, tp1, gap):
            return _target(
                "tp2",
                price,
                source="range_structure",
                timeframe=objective_timeframe,
                note=f"{primary.window}-bar structure on {objective_timeframe}",
                direction=direction,
                entry=entry,
                stop=stop,
            )
    return None


def _runner(
    plan: ExecutionPlan,
    *,
    entry: float,
    stop: float | None,
    anchor: float | None,
    ladder: Sequence[TargetCandidate],
    management: str,
    gap: float,
    atr: float | None = None,
) -> PlanMapTarget | None:
    """延伸目标：方案自己的主目标若在锚点之外且在战术射程内则采用，否则在宽阶梯中选取有效结构延伸位。"""
    if anchor is None:
        return None
    max_reach = (
        min(entry * 0.55, max(entry * 0.42, 16.0 * atr))
        if (atr is not None and atr > 0 and plan.direction == "short")
        else min(entry * 0.60, max(entry * 0.42, 16.0 * atr))
        if (atr is not None and atr > 0)
        else None
    )
    plan_target = to_float(plan.targets[0]) if plan.targets else None
    if (
        plan_target is not None
        and _beyond(plan.direction, plan_target, anchor, gap)
        and (max_reach is None or abs(plan_target - entry) <= max_reach)
    ):
        ref = next((item for item in plan.target_refs if item.price == plan.targets[0]), None)
        return _target(
            "runner",
            plan_target,
            source=ref.source if ref is not None else "wide_structure",
            timeframe=ref.timeframe if ref is not None else management,
            note=ref.note if ref is not None else "plan target",
            direction=plan.direction,
            entry=entry,
            stop=stop,
        )
    beyond = [item for item in ladder if _beyond(plan.direction, item.price, anchor, gap)]
    if not beyond:
        return None
    for source in (
        "wide_structure",
        "reference_timeframe",
        "measured_move",
        "recognized_structure",
        "round_number",
    ):
        pool = [item for item in beyond if item.source == source]
        if not pool:
            continue
        if max_reach is not None:
            reachable = [item for item in pool if abs(item.price - entry) <= max_reach]
            if not reachable:
                continue
            chosen = (
                max(reachable, key=lambda item: item.price)
                if plan.direction == "long"
                else min(reachable, key=lambda item: item.price)
            )
        else:
            chosen = (
                max(pool, key=lambda item: item.price)
                if plan.direction == "long"
                else min(pool, key=lambda item: item.price)
            )
        return _target(
            "runner",
            chosen.price,
            source=chosen.source,
            timeframe=chosen.timeframe or management,
            note=chosen.note or "wide target",
            direction=plan.direction,
            entry=entry,
            stop=stop,
        )
    return None


def _nearest_plan_target(
    plan: ExecutionPlan,
    *,
    entry: float,
    stop: float | None,
    management: str,
    gap: float,
    min_rr: float | None = None,
) -> PlanMapTarget | None:
    """方案阶梯里的第一止盈：最近的结构位，整数关只在没有结构位时兜底。

    整数关是目标阶梯的一档，但把它抬成 TP1 会让地图与方案自己的结构目标对不上；
    有结构位时先排除 `round_number`，再按距离取最近。
    """
    refs = {item.price: item for item in plan.target_refs}
    options: list[tuple[float, float, str, PlanTargetSource]] = []
    for raw in plan.targets:
        price = to_float(raw)
        if price is None or not _beyond(plan.direction, price, entry, gap):
            continue
        if min_rr is not None:
            rr = _rr_value(plan.direction, entry, stop, price)
            if rr is None or not rr_meets_min(rr, min_rr):
                continue
        ref = refs.get(raw)
        source: PlanTargetSource = ref.source if ref is not None else "range_structure"
        options.append((abs(price - entry), price, raw, source))
    if not options:
        return None
    structural = [item for item in options if item[3] != "round_number"]
    _, price, raw, source = min(structural or options, key=lambda item: item[0])
    ref = refs.get(raw)
    return _target(
        "tp1",
        price,
        source=source,
        timeframe=(ref.timeframe if ref is not None else management) or management,
        note=ref.note if ref is not None else "plan target",
        direction=plan.direction,
        entry=entry,
        stop=stop,
    )


def _nearest_candidate(
    candidates: Sequence[TargetCandidate],
    direction: TradeDirection,
    anchor: float,
    gap: float,
    *,
    prefer_structural: bool = False,
    stop: float | None = None,
    min_rr: float | None = None,
) -> TargetCandidate | None:
    eligible = [
        item
        for item in candidates
        if _beyond(direction, item.price, anchor, gap)
        and (min_rr is None or (_rr_value(direction, anchor, stop, item.price) or 0.0) >= min_rr)
    ]
    if not eligible:
        return None
    if prefer_structural:
        structural = [item for item in eligible if item.source != "round_number"]
        eligible = structural or eligible
    return min(eligible, key=lambda item: abs(item.price - anchor))


def _target(
    role: PlanTargetRole,
    price: float,
    *,
    source: PlanTargetSource,
    timeframe: str | None,
    note: str | None,
    direction: TradeDirection,
    entry: float,
    stop: float | None,
) -> PlanMapTarget:
    return PlanMapTarget(
        role=role,
        price=fmt_price(price),
        source=source,
        timeframe=timeframe or None,
        rr=_rr(direction, entry, stop, price),
        note=note,
    )


def _rr_value(
    direction: TradeDirection,
    entry: float,
    stop: float | None,
    target: float,
) -> float | None:
    if stop is None:
        return None
    if direction == "long":
        risk, reward = entry - stop, target - entry
    else:
        risk, reward = stop - entry, entry - target
    if risk <= 0 or reward <= 0:
        return None
    return reward / risk


def _rr(
    direction: TradeDirection,
    entry: float,
    stop: float | None,
    target: float,
) -> str | None:
    value = _rr_value(direction, entry, stop, target)
    return fmt_rr(value) if value is not None else None


def _beyond(direction: TradeDirection, price: float, anchor: float, gap: float) -> bool:
    return price > anchor + gap if direction == "long" else price < anchor - gap


def _alignment(
    direction: TradeDirection,
    objective_timeframe: str | None,
    objective_technical_facts: TechnicalFacts | None,
) -> PlanMapAlignment:
    # 周期关系要求"有一个目标周期"且"有那一档的事实"；只有事实没有周期名时不能判，
    # 否则 1w 分析的旧调用方误传一份事实就会凭空多出一个周期关系。
    if objective_timeframe is None or objective_technical_facts is None:
        return "unknown"
    topology = facts_trend_topology(objective_technical_facts)
    if topology == "mixed":
        return "unknown"
    aligned = (direction == "long" and topology == "bullish") or (
        direction == "short" and topology == "bearish"
    )
    return "aligned" if aligned else "conflicted"


def _map(
    plan_id: str,
    plan: ExecutionPlan,
    management: str,
    objective_timeframe: str | None,
    entry: float | None,
    stop: float | None,
    targets: list[PlanMapTarget],
    alignment: PlanMapAlignment,
    notes: list[str],
) -> PlanMap:
    return PlanMap(
        plan_id=plan_id,
        direction=plan.direction,
        management_timeframe=management,
        objective_timeframe=objective_timeframe,
        entry_price=fmt_price(entry) if entry is not None else None,
        stop_loss=fmt_price(stop) if stop is not None else None,
        targets=targets,
        alignment=alignment,
        notes=list(dict.fromkeys(notes)),
    )
