"""用户手绘画布资产的执行计划候选构建器（`setup="canvas_level"`）。

从当前可见的 `risk_reward`、`rectangle`、`horizontal_line` 与 `anchored_vwap` 图层中提取落在合理风控带
（止损距离 `0.3..3.5 × ATR`）且满足最低盈亏比 `MIN_PLAN_RR` 的多空候选 `long_canvas` / `short_canvas`，
并复用系统统一的评级、结构扣分与现价复核逻辑，供 Judge 正式采纳与仓位阶段联动测算。
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any, Final, cast

from prophex_gateway.contracts.generated import (
    ExecutionPlanStatus,
    PlanTargetSource,
    TradeDirection,
)
from prophex_gateway.localization import localize
from prophex_gateway.models.prompting import (
    SentimentAssessmentBlock,
    TechnicalAssessmentBlock,
)
from prophex_gateway.models.reports import (
    ExecutionPlan,
    PlanTargetRef,
)
from prophex_gateway.models.technical import MarketSnapshotCandle, TechnicalFacts
from prophex_gateway.services.deterministic.plans import (
    finalize_actionable_plan,
    grade_plan,
    primary_window,
    targets_above,
    targets_below,
)
from prophex_gateway.services.deterministic.values import fmt_price, fmt_rr, rr_meets_min, to_float
from prophex_gateway.services.deterministic.wide_targets import (
    TargetCandidate,
    invalidation_candidates,
)

CANVAS_PLAN_KINDS: Final[frozenset[str]] = frozenset(
    {"risk_reward", "rectangle", "horizontal_line", "anchored_vwap"}
)
CANVAS_STOP_ATR_BAND: Final[tuple[float, float]] = (0.3, 3.5)


@dataclass(frozen=True)
class _CanvasRawSetup:
    priority: int
    distance_to_ref: float
    asset_id: str
    kind: str
    entry_zone: str
    entry: float
    stop: float
    target: float
    target_source: PlanTargetSource
    target_note: str


def _within_stop_band(risk: float, atr: float | None) -> bool:
    if risk <= 0:
        return False
    if atr is None or atr <= 0:
        return True
    low, high = CANVAS_STOP_ATR_BAND
    return low <= (risk / atr) <= high


def _canvas_levels_on_side(
    direction: TradeDirection,
    entry: float,
    readouts: Sequence[Mapping[str, Any]],
) -> list[tuple[float, str]]:
    """收集位于入场有利方向的其它手绘水平线/矩形边界作为画布目标池。"""
    found: list[tuple[float, str]] = []
    for item in readouts:
        status = item.get("readout_status")
        if status not in {"ok", "partial"}:
            continue
        kind = str(item.get("kind") or "")
        asset_id = str(item.get("asset_id") or "")
        values = item.get("values")
        if not isinstance(values, Mapping):
            continue
        if kind == "horizontal_line":
            lvl = to_float(str(values.get("price") or ""))
            if lvl is not None and (
                (direction == "long" and lvl > entry) or (direction == "short" and lvl < entry)
            ):
                found.append((lvl, f"horizontal_line {asset_id}"))
        elif kind == "anchored_vwap":
            lvl = to_float(str(values.get("vwap_price") or ""))
            if lvl is not None and (
                (direction == "long" and lvl > entry) or (direction == "short" and lvl < entry)
            ):
                found.append((lvl, f"anchored_vwap {asset_id}"))
        elif kind == "rectangle":
            lo = to_float(str(values.get("lower_price") or ""))
            hi = to_float(str(values.get("upper_price") or ""))
            edge = lo if direction == "long" else hi
            if edge is not None and (
                (direction == "long" and edge > entry) or (direction == "short" and edge < entry)
            ):
                found.append((edge, f"rectangle {asset_id}"))
    found.sort(key=lambda pair: abs(pair[0] - entry))
    return found


def _best_target_for_entry(
    *,
    direction: TradeDirection,
    entry: float,
    risk: float,
    technical_facts: TechnicalFacts,
    readouts: Sequence[Mapping[str, Any]],
    ladder: Sequence[TargetCandidate],
) -> tuple[float, PlanTargetSource, str] | None:
    """按画布对向资产 -> 管理周期结构 -> 宽目标阶梯顺序挑选首个满足 MIN_PLAN_RR 的目标。"""
    for price, note in _canvas_levels_on_side(direction, entry, readouts):
        reward = price - entry if direction == "long" else entry - price
        if reward > 0 and rr_meets_min(reward / risk):
            return price, "canvas_asset", note

    primary = primary_window(technical_facts.multi_window_structure)
    if primary is not None:
        struct_prices = (
            targets_above(entry, primary) if direction == "long" else targets_below(entry, primary)
        )
        for price in struct_prices:
            reward = price - entry if direction == "long" else entry - price
            if reward > 0 and rr_meets_min(reward / risk):
                return price, "range_structure", f"{primary.window}-bar structure"

    ordered_ladder = sorted(ladder, key=lambda cand: abs(cand.price - entry))
    for cand in ordered_ladder:
        reward = cand.price - entry if direction == "long" else entry - cand.price
        if reward > 0 and rr_meets_min(reward / risk):
            return (
                cand.price,
                cast(PlanTargetSource, cand.source),
                cand.note or f"{cand.timeframe} structure",
            )
    return None


def _resolve_horizontal_stop(
    *,
    direction: TradeDirection,
    entry: float,
    atr: float | None,
    buffer: float,
    primary_low: float | None,
    primary_high: float | None,
    ladder: Sequence[TargetCandidate],
) -> float | None:
    if atr is not None and atr > 0:
        stops = invalidation_candidates(
            ladder, direction=direction, entry=entry, atr=atr, buffer=buffer
        )
        for cand in stops:
            stop_p = cand.price - buffer if direction == "long" else cand.price + buffer
            risk = entry - stop_p if direction == "long" else stop_p - entry
            if _within_stop_band(risk, atr):
                return stop_p
    if direction == "long" and primary_low is not None:
        stop_p = primary_low - buffer
        if _within_stop_band(entry - stop_p, atr):
            return stop_p
    if direction == "short" and primary_high is not None:
        stop_p = primary_high + buffer
        if _within_stop_band(stop_p - entry, atr):
            return stop_p
    if atr is not None and atr > 0:
        return entry - atr if direction == "long" else entry + atr
    return None


@dataclass(frozen=True)
class _CanvasContext:
    side: TradeDirection
    eligible_ids: frozenset[str]
    ref_price: float
    atr: float | None
    buffer: float
    proximity_pad: float
    primary_low: float | None
    primary_high: float | None
    technical_facts: TechnicalFacts
    readouts: Sequence[Mapping[str, Any]]
    ladder: Sequence[TargetCandidate]


def _risk_reward_setup(
    context: _CanvasContext, *, asset_id: str, values: Mapping[str, Any]
) -> _CanvasRawSetup | None:
    side = context.side
    if values.get("direction") != side:
        return None
    entry = to_float(str(values.get("entry_price") or ""))
    stop = to_float(str(values.get("stop_price") or ""))
    target = to_float(str(values.get("target_price") or ""))
    if entry is None or stop is None or target is None:
        return None
    risk = entry - stop if side == "long" else stop - entry
    reward = target - entry if side == "long" else entry - target
    if not _within_stop_band(risk, context.atr) or reward <= 0 or not rr_meets_min(reward / risk):
        return None
    return _CanvasRawSetup(
        priority=0,
        distance_to_ref=abs(entry - context.ref_price),
        asset_id=asset_id,
        kind="risk_reward",
        entry_zone=fmt_price(entry),
        entry=entry,
        stop=stop,
        target=target,
        target_source="canvas_asset",
        target_note=f"risk_reward {asset_id}",
    )


def _rectangle_setup(
    context: _CanvasContext, *, asset_id: str, values: Mapping[str, Any]
) -> _CanvasRawSetup | None:
    side = context.side
    lo = to_float(str(values.get("lower_price") or ""))
    hi = to_float(str(values.get("upper_price") or ""))
    if lo is None or hi is None or hi <= lo:
        return None
    if side == "long" and lo <= context.ref_price + context.proximity_pad:
        entry = hi
        stop = lo - context.buffer
    elif side == "short" and hi >= context.ref_price - context.proximity_pad:
        entry = lo
        stop = hi + context.buffer
    else:
        return None
    risk = entry - stop if side == "long" else stop - entry
    if not _within_stop_band(risk, context.atr):
        return None
    picked = _best_target_for_entry(
        direction=side,
        entry=entry,
        risk=risk,
        technical_facts=context.technical_facts,
        readouts=context.readouts,
        ladder=context.ladder,
    )
    if picked is None:
        return None
    t_price, t_src, t_note = picked
    return _CanvasRawSetup(
        priority=1,
        distance_to_ref=abs(entry - context.ref_price),
        asset_id=asset_id,
        kind="rectangle",
        entry_zone=f"{fmt_price(lo)} - {fmt_price(hi)}",
        entry=entry,
        stop=stop,
        target=t_price,
        target_source=t_src,
        target_note=t_note,
    )


def _level_setup(
    context: _CanvasContext, *, asset_id: str, kind: str, values: Mapping[str, Any]
) -> _CanvasRawSetup | None:
    side = context.side
    raw_key = "vwap_price" if kind == "anchored_vwap" else "price"
    lvl = to_float(str(values.get(raw_key) or ""))
    if lvl is None or lvl <= 0:
        return None
    if side == "long" and lvl > context.ref_price + context.proximity_pad:
        return None
    if side == "short" and lvl < context.ref_price - context.proximity_pad:
        return None
    stop = _resolve_horizontal_stop(
        direction=side,
        entry=lvl,
        atr=context.atr,
        buffer=context.buffer,
        primary_low=context.primary_low,
        primary_high=context.primary_high,
        ladder=context.ladder,
    )
    if stop is None:
        return None
    risk = lvl - stop if side == "long" else stop - lvl
    if not _within_stop_band(risk, context.atr):
        return None
    picked = _best_target_for_entry(
        direction=side,
        entry=lvl,
        risk=risk,
        technical_facts=context.technical_facts,
        readouts=context.readouts,
        ladder=context.ladder,
    )
    if picked is None:
        return None
    t_price, t_src, t_note = picked
    return _CanvasRawSetup(
        priority=2,
        distance_to_ref=abs(lvl - context.ref_price),
        asset_id=asset_id,
        kind=kind,
        entry_zone=fmt_price(lvl),
        entry=lvl,
        stop=stop,
        target=t_price,
        target_source=t_src,
        target_note=t_note,
    )


def _readout_candidate(
    context: _CanvasContext, readout: Mapping[str, Any]
) -> _CanvasRawSetup | None:
    asset_id = str(readout.get("asset_id") or "")
    if asset_id not in context.eligible_ids:
        return None
    if readout.get("readout_status") not in {"ok", "partial"}:
        return None
    kind = str(readout.get("kind") or "")
    values = readout.get("values")
    if not isinstance(values, Mapping):
        return None
    if kind == "risk_reward":
        return _risk_reward_setup(context, asset_id=asset_id, values=values)
    if kind == "rectangle":
        return _rectangle_setup(context, asset_id=asset_id, values=values)
    if kind in {"horizontal_line", "anchored_vwap"}:
        return _level_setup(context, asset_id=asset_id, kind=kind, values=values)
    return None


def _canvas_plan(
    chosen: _CanvasRawSetup,
    *,
    side: TradeDirection,
    technical_facts: TechnicalFacts,
    technical_assessment: TechnicalAssessmentBlock,
    sentiment_assessment: SentimentAssessmentBlock,
    current_price: float | None,
    forming_bar: MarketSnapshotCandle | None,
    output_language: str,
) -> ExecutionPlan:
    risk = chosen.entry - chosen.stop if side == "long" else chosen.stop - chosen.entry
    reward = chosen.target - chosen.entry if side == "long" else chosen.entry - chosen.target
    rr = reward / risk
    printed_rr = float(fmt_rr(rr))
    grade = grade_plan(
        direction=side,
        rr=printed_rr,
        technical_assessment=technical_assessment,
        sentiment_assessment=sentiment_assessment,
        windows=technical_facts.multi_window_structure,
    )
    status: ExecutionPlanStatus = "actionable" if grade != "watch" else "watch_only"
    kind_label = localize(
        f"deterministic.canvas.kind.{chosen.kind}",
        output_language,
        fallback=chosen.kind,
    )
    side_label = localize(f"deterministic.canvas.side.{side}", output_language)
    rationale = localize(
        "deterministic.canvas.rationale",
        output_language,
        side=side_label,
        kind=kind_label,
        entry=fmt_price(chosen.entry),
        stop=fmt_price(chosen.stop),
        target=fmt_price(chosen.target),
    )
    plan = ExecutionPlan(
        direction=side,
        plan_id=f"{side}_canvas",
        setup="canvas_level",
        entry_zone=chosen.entry_zone,
        entry_price_hint=fmt_price(chosen.entry),
        stop_loss=fmt_price(chosen.stop),
        invalidation_level=fmt_price(chosen.stop),
        targets=[fmt_price(chosen.target)],
        target_refs=[
            PlanTargetRef(
                price=fmt_price(chosen.target),
                source=chosen.target_source,
                timeframe=technical_facts.timeframe,
                note=chosen.target_note,
            )
        ],
        rr=fmt_rr(rr),
        grade=grade,
        status=status,
        watch_only_reason=None if status == "actionable" else "grade downgraded to watch",
        rationale=rationale,
    )
    return finalize_actionable_plan(
        plan,
        technical_facts=technical_facts,
        technical_assessment=technical_assessment,
        sentiment_assessment=sentiment_assessment,
        current_price=current_price,
        forming_bar=forming_bar,
        output_language=output_language,
    )


def build_canvas_plans(
    *,
    technical_facts: TechnicalFacts,
    technical_assessment: TechnicalAssessmentBlock,
    sentiment_assessment: SentimentAssessmentBlock,
    chart_content: Sequence[Mapping[str, Any]] = (),
    geometry_readouts: Sequence[Mapping[str, Any]] = (),
    ladder: Sequence[TargetCandidate] = (),
    atr: float | None = None,
    current_price: float | None = None,
    forming_bar: MarketSnapshotCandle | None = None,
    output_language: str = "zh-CN",
) -> list[ExecutionPlan]:
    """从当前可见手绘资产生成 `long_canvas` / `short_canvas` 候选（无符合条件图层时返回空表）。"""
    if not chart_content or not geometry_readouts:
        return []
    eligible_ids = frozenset(
        str(item.get("asset_id") or "")
        for item in chart_content
        if str(item.get("kind") or "") in CANVAS_PLAN_KINDS and item.get("asset_id")
    )
    if not eligible_ids:
        return []

    ref_price = current_price if current_price is not None else to_float(technical_facts.price)
    if ref_price is None or ref_price <= 0:
        return []
    primary = primary_window(technical_facts.multi_window_structure)
    buffer = (
        to_float(primary.volatility_buffer)
        if primary is not None and primary.volatility_buffer
        else ((atr * 0.3) if atr is not None and atr > 0 else ref_price * 0.002)
    ) or (ref_price * 0.002)
    primary_low = to_float(primary.support_zone.lower) if primary is not None else None
    primary_high = to_float(primary.resistance_zone.upper) if primary is not None else None
    proximity_pad = (atr * 0.5) if atr is not None and atr > 0 else ref_price * 0.01

    results: list[ExecutionPlan] = []
    for direction in ("long", "short"):
        side: TradeDirection = "long" if direction == "long" else "short"
        context = _CanvasContext(
            side=side,
            eligible_ids=eligible_ids,
            ref_price=ref_price,
            atr=atr,
            buffer=buffer,
            proximity_pad=proximity_pad,
            primary_low=primary_low,
            primary_high=primary_high,
            technical_facts=technical_facts,
            readouts=geometry_readouts,
            ladder=ladder,
        )
        raw_candidates: list[_CanvasRawSetup] = []
        for readout in geometry_readouts:
            candidate = _readout_candidate(context, readout)
            if candidate is not None:
                raw_candidates.append(candidate)

        if not raw_candidates:
            continue
        chosen = sorted(raw_candidates, key=lambda item: (item.priority, item.distance_to_ref))[0]
        results.append(
            _canvas_plan(
                chosen,
                side=side,
                technical_facts=technical_facts,
                technical_assessment=technical_assessment,
                sentiment_assessment=sentiment_assessment,
                current_price=current_price,
                forming_bar=forming_bar,
                output_language=output_language,
            )
        )

    return results
