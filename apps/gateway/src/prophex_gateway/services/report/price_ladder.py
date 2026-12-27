"""确定性空间价位尺构造器：按价格从高到低汇总现价、方案阶梯、筹码峰谷与识别/手绘共振位。"""

from __future__ import annotations

import math
import re
from dataclasses import dataclass, field

from prophex_gateway.contracts.generated import (
    INVALIDATION_LEVEL_PLAN_BASIS,
    OBSERVATION_ZONE_PLAN_BASIS,
    PlanTargetRole,
    PriceLadderRole,
    PricePositionSide,
)
from prophex_gateway.localization import localize
from prophex_gateway.models.report_provenance import ReportInputProvenance
from prophex_gateway.models.reports import (
    ExecutionPlans,
    PlanMap,
    PriceLadderItem,
    SegmentContext,
    StructuredLevels,
)
from prophex_gateway.models.technical import TechnicalFacts
from prophex_gateway.services.deterministic.plan_levels import selected_execution_plan
from prophex_gateway.services.deterministic.plans import plan_atr, plan_stop_level
from prophex_gateway.services.deterministic.values import fmt_price, to_float

_RANGE_SPLIT_RE = re.compile(r"\s*(?:–|—|(?<![eE])-(?=\s*\d)|\.\.|~)\s*")
_POS_NUMBERS_RE = re.compile(
    r"(?<![A-Za-z0-9_.])((?:(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?|\.\d+)(?:[eE][+-]?\d+)?)"
)
_STALE_PROJECTION_RE = re.compile(
    r"\s*·\s*(?:投影|proj\.?)\s*([+-]?\d+(?:\.\d+)?)\s*$", re.IGNORECASE
)
_MAX_LADDER_ITEMS = 10

_TARGET_ROLE_MAP: dict[PlanTargetRole, PriceLadderRole] = {
    "tp1": "plan_tp1",
    "tp2": "plan_tp2",
    "runner": "plan_runner",
}


@dataclass
class _LadderCluster:
    price: float
    price_text: str
    roles: list[PriceLadderRole] = field(default_factory=list)
    priority: int = 99
    range_text: str | None = None
    label_hint: str | None = None


def _parse_range(raw: str | None) -> tuple[float | None, str | None]:
    if not raw:
        return None, None
    parts = [part for part in _RANGE_SPLIT_RE.split(raw.strip()) if part]
    if len(parts) >= 2:
        left_m = _POS_NUMBERS_RE.search(parts[0])
        right_m = _POS_NUMBERS_RE.search(parts[1])
        left_v = to_float(left_m.group(1)) if left_m is not None else None
        right_v = to_float(right_m.group(1)) if right_m is not None else None
        if (
            left_v is not None
            and right_v is not None
            and math.isfinite(left_v)
            and math.isfinite(right_v)
            and left_v > 0
            and right_v > 0
        ):
            low, high = min(left_v, right_v), max(left_v, right_v)
            if abs(high - low) > 1e-9:
                return (low + high) / 2.0, f"{fmt_price(low)} - {fmt_price(high)}"
            return low, None
    matches = [to_float(item) for item in _POS_NUMBERS_RE.findall(raw)]
    nums = [val for val in matches if val is not None and math.isfinite(val) and val > 0]
    if not nums:
        return None, None
    if len(nums) >= 2:
        low, high = min(nums[0], nums[1]), max(nums[0], nums[1])
        mid = (low + high) / 2.0
        if abs(high - low) > 1e-9:
            return mid, f"{fmt_price(low)} - {fmt_price(high)}"
        return low, None
    return nums[0], None


def _collect_plan_candidates(
    execution_plans: ExecutionPlans | None,
    raw: list[_LadderCluster],
) -> None:
    if execution_plans is None:
        return
    active = selected_execution_plan(execution_plans)
    if active is not None and execution_plans.ruling_state == "actionable_selected":
        _append_plan_and_map(
            plan_entry_hint=active.entry_price_hint,
            plan_entry_zone=active.entry_zone,
            plan_stop=plan_stop_level(active),
            plan_targets=active.targets,
            plan_map=execution_plans.plan_map,
            entry_role="plan_entry",
            stop_role="plan_stop",
            priority=1,
            raw=raw,
        )
        return

    resting_id = execution_plans.resting_plan_id or execution_plans.selected_plan
    resting_plan = execution_plans.resting_plan or (
        next((item for item in execution_plans.candidates if item.plan_id == resting_id), None)
        if resting_id
        else active
    )
    resting_map = execution_plans.resting_plan_map or execution_plans.plan_map
    if resting_plan is not None:
        _append_plan_and_map(
            plan_entry_hint=resting_plan.entry_price_hint,
            plan_entry_zone=resting_plan.entry_zone,
            plan_stop=plan_stop_level(resting_plan),
            plan_targets=resting_plan.targets,
            plan_map=resting_map,
            entry_role="observation_zone",
            stop_role="invalidation",
            priority=2,
            raw=raw,
        )


def _append_plan_and_map(
    *,
    plan_entry_hint: str | None,
    plan_entry_zone: str | None,
    plan_stop: str | None,
    plan_targets: list[str],
    plan_map: PlanMap | None,
    entry_role: PriceLadderRole,
    stop_role: PriceLadderRole,
    priority: int,
    raw: list[_LadderCluster],
) -> None:
    entry_text = (plan_map.entry_price if plan_map else None) or plan_entry_hint
    entry_val = to_float(entry_text or "")
    zone_mid, zone_range = _parse_range(plan_entry_zone)
    resolved_entry = entry_val if entry_val is not None else zone_mid
    if resolved_entry is not None and resolved_entry > 0:
        raw.append(
            _LadderCluster(
                price=resolved_entry,
                price_text=fmt_price(resolved_entry),
                roles=[entry_role],
                priority=priority,
                range_text=zone_range,
            )
        )
    stop_text = (plan_map.stop_loss if plan_map else None) or plan_stop
    stop_val = to_float(stop_text or "")
    if stop_val is not None and stop_val > 0:
        raw.append(
            _LadderCluster(
                price=stop_val,
                price_text=fmt_price(stop_val),
                roles=[stop_role],
                priority=priority,
            )
        )
    if plan_map is not None and plan_map.targets:
        for target in plan_map.targets:
            t_val = to_float(target.price)
            if t_val is None or t_val <= 0:
                continue
            raw.append(
                _LadderCluster(
                    price=t_val,
                    price_text=fmt_price(t_val),
                    roles=[_TARGET_ROLE_MAP[target.role]],
                    priority=priority,
                    label_hint=target.timeframe,
                )
            )
    elif plan_targets:
        fallback_roles: tuple[PriceLadderRole, ...] = ("plan_tp1", "plan_tp2", "plan_runner")
        for index, raw_target in enumerate(plan_targets[: len(fallback_roles)]):
            target_val = to_float(raw_target)
            if target_val is None or target_val <= 0:
                continue
            raw.append(
                _LadderCluster(
                    price=target_val,
                    price_text=fmt_price(target_val),
                    roles=[fallback_roles[index]],
                    priority=priority,
                )
            )


def _clean_canvas_note(note: str | None, canvas_val: float) -> str | None:
    if not note:
        return None
    trimmed = note.strip()
    if not trimmed:
        return None
    match = _STALE_PROJECTION_RE.search(trimmed)
    if match:
        proj_val = to_float(match.group(1))
        if proj_val is not None and abs(proj_val - canvas_val) > max(canvas_val * 0.001, 1e-6):
            stripped = trimmed[: match.start()].strip()
            return stripped or None
    return trimmed


def _collect_structured_levels(
    structured_levels: StructuredLevels | None,
    *,
    has_plan_levels: bool,
    is_actionable_plan: bool,
    output_language: str,
    raw: list[_LadderCluster],
) -> None:
    if structured_levels is None:
        return
    if (
        not has_plan_levels
        and structured_levels.observation_zone_basis != OBSERVATION_ZONE_PLAN_BASIS
    ):
        obs_val, obs_range = _parse_range(structured_levels.observation_zone)
        if obs_val is not None and obs_val > 0:
            raw.append(
                _LadderCluster(
                    price=obs_val,
                    price_text=fmt_price(obs_val),
                    roles=["observation_zone"],
                    priority=3,
                    range_text=obs_range,
                )
            )
    if (
        not is_actionable_plan
        and structured_levels.invalidation_level_basis != INVALIDATION_LEVEL_PLAN_BASIS
    ):
        inv_val = to_float(structured_levels.invalidation_level or "")
        if inv_val is not None and inv_val > 0:
            raw.append(
                _LadderCluster(
                    price=inv_val,
                    price_text=fmt_price(inv_val),
                    roles=["invalidation"],
                    priority=3,
                    label_hint=(
                        localize("report.price_ladder.system_structure", output_language)
                        if has_plan_levels
                        else None
                    ),
                )
            )


def _collect_segment_context(
    segment_context: SegmentContext | None,
    raw: list[_LadderCluster],
) -> None:
    if segment_context is None:
        return
    poc_val = to_float(segment_context.poc_wall_price or "")
    if poc_val is not None and poc_val > 0:
        raw.append(
            _LadderCluster(
                price=poc_val,
                price_text=fmt_price(poc_val),
                roles=["poc_wall"],
                priority=3,
            )
        )
    if segment_context.box is not None:
        box_label = f"{segment_context.box.window}B"
        upper_val = to_float(segment_context.box.upper or "")
        lower_val = to_float(segment_context.box.lower or "")
        if upper_val is not None and upper_val > 0:
            raw.append(
                _LadderCluster(
                    price=upper_val,
                    price_text=fmt_price(upper_val),
                    roles=["box_upper"],
                    priority=4,
                    label_hint=box_label,
                )
            )
        if lower_val is not None and lower_val > 0:
            raw.append(
                _LadderCluster(
                    price=lower_val,
                    price_text=fmt_price(lower_val),
                    roles=["box_lower"],
                    priority=4,
                    label_hint=box_label,
                )
            )
    for hvn in segment_context.high_volume_zones[:1]:
        hvn_mid, hvn_range = _parse_range(hvn.range)
        if hvn_mid is not None and hvn_mid > 0:
            raw.append(
                _LadderCluster(
                    price=hvn_mid,
                    price_text=fmt_price(hvn_mid),
                    roles=["hvn_band"],
                    priority=5,
                    range_text=hvn_range,
                    label_hint=f"{hvn.share_pct:.1f}%" if hvn.share_pct is not None else None,
                )
            )


def _collect_canvas_levels(
    provenance: ReportInputProvenance,
    raw: list[_LadderCluster],
) -> None:
    for entry in provenance.canvas_evidence.entries:
        canvas_val = to_float(entry.reference_price or "")
        if canvas_val is None or canvas_val <= 0:
            continue
        raw.append(
            _LadderCluster(
                price=canvas_val,
                price_text=fmt_price(canvas_val),
                roles=["canvas_level"],
                priority=3 if entry.citations else 5,
                range_text=entry.range_text,
                label_hint=_clean_canvas_note(entry.note, canvas_val),
            )
        )


def _collect_recognized_structures(
    provenance: ReportInputProvenance,
    raw: list[_LadderCluster],
) -> None:
    structures = sorted(
        [item for item in (provenance.recognized_structures or []) if item.reference_price],
        key=lambda item: -(item.score or 0.0),
    )
    deduped_structures: list[_LadderCluster] = []
    for struct in structures:
        s_val = to_float(struct.reference_price or "")
        if s_val is None or s_val <= 0:
            continue
        hit = next(
            (
                item
                for item in deduped_structures
                if abs(item.price - s_val) <= max(s_val * 0.0015, 1e-9)
            ),
            None,
        )
        if hit is not None:
            if (
                struct.title
                and hit.label_hint
                and struct.title not in hit.label_hint
                and " / " not in hit.label_hint
            ):
                hit.label_hint = f"{hit.label_hint} / {struct.title}"
            continue
        deduped_structures.append(
            _LadderCluster(
                price=s_val,
                price_text=fmt_price(s_val),
                roles=["recognized_sr"],
                priority=4,
                label_hint=struct.title,
            )
        )
        if len(deduped_structures) >= 4:
            break
    raw.extend(deduped_structures)


def _collect_structure_and_provenance(
    *,
    structured_levels: StructuredLevels | None,
    segment_context: SegmentContext | None,
    provenance: ReportInputProvenance | None,
    has_plan_levels: bool,
    is_actionable_plan: bool,
    output_language: str = "zh-CN",
    raw: list[_LadderCluster],
) -> None:
    _collect_structured_levels(
        structured_levels,
        has_plan_levels=has_plan_levels,
        is_actionable_plan=is_actionable_plan,
        output_language=output_language,
        raw=raw,
    )
    _collect_segment_context(segment_context, raw)
    if provenance is not None:
        _collect_canvas_levels(provenance, raw)
        _collect_recognized_structures(provenance, raw)


def _resolve_anchor_and_atr(
    live_price: str | None,
    technical_facts: TechnicalFacts | None,
) -> tuple[float | None, float | None]:
    live_val = to_float(live_price or "")
    raw_close = getattr(technical_facts, "price", None) if technical_facts is not None else None
    close_val = to_float(raw_close or "") if isinstance(raw_close, str) else None
    anchor_val = (
        live_val
        if (live_val is not None and live_val > 0)
        else close_val
        if (close_val is not None and close_val > 0)
        else None
    )
    atr = (
        plan_atr(technical_facts)
        if technical_facts is not None and hasattr(technical_facts, "atr")
        else None
    )
    return anchor_val, atr


def _merge_clusters(
    raw: list[_LadderCluster],
    tolerance: float,
) -> list[_LadderCluster]:
    merged: list[_LadderCluster] = []
    for candidate in sorted(raw, key=lambda item: (item.priority, -item.price)):
        existing = next(
            (item for item in merged if abs(item.price - candidate.price) <= tolerance),
            None,
        )
        if existing is not None:
            for role in candidate.roles:
                if role not in existing.roles:
                    existing.roles.append(role)
            if existing.range_text is None and candidate.range_text is not None:
                existing.range_text = candidate.range_text
            if existing.label_hint is None and candidate.label_hint is not None:
                existing.label_hint = candidate.label_hint
            continue
        merged.append(candidate)
    return merged


def _select_ladder_clusters(
    merged: list[_LadderCluster],
    anchor_val: float | None,
) -> list[_LadderCluster]:
    has_anchor = anchor_val is not None and anchor_val > 0
    cap = _MAX_LADDER_ITEMS - (1 if has_anchor else 0)
    kept = sorted(merged, key=lambda item: (item.priority, abs(item.price - (anchor_val or 0.0))))[
        : max(cap, 0)
    ]
    if has_anchor and anchor_val is not None:
        anchor_hit = next(
            (
                item
                for item in kept
                if abs(item.price - anchor_val) <= max(anchor_val * 0.0002, 1e-9)
            ),
            None,
        )
        if anchor_hit is not None:
            anchor_hit.price = anchor_val
            anchor_hit.price_text = fmt_price(anchor_val)
            anchor_hit.roles = [
                "live_price",
                *[role for role in anchor_hit.roles if role != "live_price"],
            ]
            anchor_hit.priority = 0
        else:
            kept.append(
                _LadderCluster(
                    price=anchor_val,
                    price_text=fmt_price(anchor_val),
                    roles=["live_price"],
                    priority=0,
                )
            )
    kept.sort(key=lambda item: item.price, reverse=True)
    return kept


def _to_price_ladder_item(
    cluster: _LadderCluster,
    anchor_val: float | None,
) -> PriceLadderItem:
    if "live_price" in cluster.roles:
        dist: float | None = 0.0
        side: PricePositionSide = "at"
    elif anchor_val is not None and anchor_val > 0:
        dist = round(((cluster.price - anchor_val) / anchor_val) * 100.0, 2)
        side = (
            "above"
            if cluster.price > anchor_val
            else "below"
            if cluster.price < anchor_val
            else "at"
        )
    else:
        dist = None
        side = "at"
    return PriceLadderItem(
        price=cluster.price_text,
        range_text=cluster.range_text,
        roles=cluster.roles,
        label_hint=cluster.label_hint,
        distance_pct=dist,
        side=side,
    )


def build_price_ladder(
    *,
    live_price: str | None = None,
    technical_facts: TechnicalFacts | None = None,
    execution_plans: ExecutionPlans | None = None,
    structured_levels: StructuredLevels | None = None,
    segment_context: SegmentContext | None = None,
    provenance: ReportInputProvenance | None = None,
    output_language: str = "zh-CN",
) -> list[PriceLadderItem]:
    """生成按价格严格降序排列的空间价位尺（最多 10 档，同价容差合并多重角色）。"""
    anchor_val, atr = _resolve_anchor_and_atr(live_price, technical_facts)
    raw: list[_LadderCluster] = []
    _collect_plan_candidates(execution_plans, raw)
    has_plan_levels = any(
        role in item.roles
        for item in raw
        for role in ("plan_entry", "observation_zone", "plan_stop", "invalidation")
    )
    is_actionable_plan = (
        execution_plans is not None and execution_plans.ruling_state == "actionable_selected"
    )
    _collect_structure_and_provenance(
        structured_levels=structured_levels,
        segment_context=segment_context,
        provenance=provenance,
        has_plan_levels=has_plan_levels,
        is_actionable_plan=is_actionable_plan,
        output_language=output_language,
        raw=raw,
    )
    ref_scale = anchor_val or (max((item.price for item in raw), default=0.0))
    tolerance = max((atr or 0.0) * 0.08, ref_scale * 0.0015)
    merged = _merge_clusters(raw, tolerance)
    kept = _select_ladder_clusters(merged, anchor_val)
    return [_to_price_ladder_item(cluster, anchor_val) for cluster in kept]
