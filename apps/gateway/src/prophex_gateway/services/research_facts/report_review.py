"""历史报告聚合核验统计与单份报告「成稿快照 vs 当前盘面」确定性时空差分。"""

from __future__ import annotations

import math
from collections.abc import Mapping, Sequence
from datetime import UTC, datetime
from decimal import Decimal
from statistics import mean

from prophex_gateway.models.alerts import PriceAlertResponse
from prophex_gateway.models.chart_objects import ChartAssetResponse
from prophex_gateway.models.recognition import RecognitionItem
from prophex_gateway.models.report_outcome import ReportPlanOutcome
from prophex_gateway.models.reports import AnalysisReport
from prophex_gateway.models.research import (
    ReportOutcomeAggregate,
    ReportReviewBucketStats,
    ReportToNowDiff,
    ReportUserDecision,
)
from prophex_gateway.models.technical import DerivativeMarketContext
from prophex_gateway.services.deterministic.plan_resolution import (
    resolve_plan_by_id,
    resolve_selected_plan,
)
from prophex_gateway.services.infra.price_decimal import finite_decimal

_WIN_STATUSES = frozenset({"tp1_hit", "tp2_hit", "target_hit"})
_LOSS_STATUSES = frozenset({"invalidated"})


def _to_float_opt(raw: object) -> float | None:
    if raw is None:
        return None
    try:
        val = float(str(raw).replace("%", "").replace(",", "").strip())
    except ValueError:
        return None
    return val if math.isfinite(val) else None


def _confidence_band(raw: str | None) -> str:
    val = _to_float_opt(raw)
    if val is None:
        return "unassessed"
    if val >= 75.0:
        return "high_75_plus"
    if val >= 55.0:
        return "medium_55_74"
    return "low_below_55"


def _setup_source(report: AnalysisReport) -> str:
    plans = report.execution_plans
    if plans is None:
        return "no_plan"
    plan = resolve_plan_by_id(plans, plans.selected_plan) if plans.selected_plan else None
    if plan is None:
        plan, _ = resolve_selected_plan(plans)
    if plan is None:
        return "no_plan"
    return "canvas_level" if plan.setup == "canvas_level" else "system_structure"


def _compute_bucket(
    bucket: str, pairs: Sequence[tuple[AnalysisReport, ReportPlanOutcome]]
) -> ReportReviewBucketStats:
    total = len(pairs)
    evaluated = 0
    triggered = 0
    wins = 0
    losses = 0
    missed = 0
    ambiguous = 0
    realized_vals: list[float] = []
    blended_vals: list[float] = []
    mfe_vals: list[float] = []
    mae_vals: list[float] = []

    for _report, outcome in pairs:
        st = outcome.status
        if st in {"not_applicable", "no_post_data", "data_gap"}:
            continue
        evaluated += 1
        if st == "missed":
            missed += 1
            continue
        if st == "ambiguous_intrabar":
            ambiguous += 1
            continue
        if st == "awaiting_entry":
            continue
        if st == "invalidated" and outcome.invalidation_before_entry:
            continue
        triggered += 1
        if st in _WIN_STATUSES:
            wins += 1
        elif st in _LOSS_STATUSES:
            losses += 1
        r_val = _to_float_opt(outcome.realized_r)
        if r_val is not None:
            realized_vals.append(r_val)
        b_val = _to_float_opt(outcome.blended_realized_r)
        if b_val is not None:
            blended_vals.append(b_val)
        mfe_v = _to_float_opt(outcome.mfe_r)
        if mfe_v is not None:
            mfe_vals.append(mfe_v)
        mae_v = _to_float_opt(outcome.mae_r)
        if mae_v is not None:
            mae_vals.append(mae_v)

    resolved = wins + losses
    return ReportReviewBucketStats(
        bucket=bucket,
        total=total,
        evaluated=evaluated,
        triggered=triggered,
        wins=wins,
        losses=losses,
        missed=missed,
        ambiguous=ambiguous,
        win_rate_pct=round(wins / resolved * 100.0, 1) if resolved > 0 else None,
        avg_realized_r=round(mean(realized_vals), 2) if realized_vals else None,
        avg_blended_r=round(mean(blended_vals), 2) if blended_vals else None,
        avg_mfe_r=round(mean(mfe_vals), 2) if mfe_vals else None,
        avg_mae_r=round(mean(mae_vals), 2) if mae_vals else None,
    )


def aggregate_report_outcomes(
    pairs: Sequence[tuple[AnalysisReport, ReportPlanOutcome]],
    *,
    decisions: Mapping[str, ReportUserDecision],
    as_of: datetime,
    symbol_filter: str | None = None,
) -> ReportOutcomeAggregate:
    """按总体、周期、方案来源、置信度分桶与用户决定三组聚合历史报告事后核验。"""
    by_tf: dict[str, list[tuple[AnalysisReport, ReportPlanOutcome]]] = {}
    by_src: dict[str, list[tuple[AnalysisReport, ReportPlanOutcome]]] = {}
    by_conf: dict[str, list[tuple[AnalysisReport, ReportPlanOutcome]]] = {}
    by_dec: dict[str, list[tuple[AnalysisReport, ReportPlanOutcome]]] = {}

    for report, outcome in pairs:
        tf = (
            outcome.timeframe
            or (report.summary.primary_timeframe if report.summary else None)
            or "unknown"
        )
        by_tf.setdefault(tf, []).append((report, outcome))
        by_src.setdefault(_setup_source(report), []).append((report, outcome))
        by_conf.setdefault(
            _confidence_band(report.summary.confidence if report.summary else None), []
        ).append((report, outcome))
        dec = decisions.get(report.report_id)
        dec_key = dec.status if dec is not None else "unmarked"
        by_dec.setdefault(dec_key, []).append((report, outcome))

    overall = _compute_bucket("overall", pairs)
    return ReportOutcomeAggregate(
        as_of=as_of.astimezone(UTC),
        symbol_filter=symbol_filter.upper() if symbol_filter else None,
        total_reports=len(pairs),
        evaluated_reports=overall.evaluated,
        overall=overall,
        by_timeframe=[_compute_bucket(k, v) for k, v in sorted(by_tf.items())],
        by_setup_source=[_compute_bucket(k, v) for k, v in sorted(by_src.items())],
        by_confidence_band=[_compute_bucket(k, v) for k, v in sorted(by_conf.items())],
        by_user_decision=[_compute_bucket(k, v) for k, v in sorted(by_dec.items())],
    )


def _pct_distance(cur: Decimal | None, target_raw: str | None) -> float | None:
    if cur is None or cur <= 0:
        return None
    target = finite_decimal(target_raw)
    if target is None or target <= 0:
        return None
    return round(float((target - cur) / cur * Decimal("100")), 2)


def build_report_to_now_diff(
    *,
    report: AnalysisReport,
    outcome: ReportPlanOutcome,
    current_price: str | None,
    current_derivatives: DerivativeMarketContext | None,
    recognized_items: Sequence[RecognitionItem] = (),
    current_assets: Sequence[ChartAssetResponse] = (),
    current_alerts: Sequence[PriceAlertResponse] = (),
    user_decision: ReportUserDecision | None = None,
    as_of: datetime,
) -> ReportToNowDiff:
    """对比历史报告成稿时刻与此刻盘面的全量确定性差值（持仓管理驾驶舱核心）。"""
    report_price_raw = report.live_price
    rep_dec = finite_decimal(report_price_raw)
    cur_dec = finite_decimal(current_price)
    price_chg_pct: float | None = None
    if rep_dec is not None and rep_dec > 0 and cur_dec is not None and cur_dec > 0:
        price_chg_pct = round(float((cur_dec - rep_dec) / rep_dec * Decimal("100")), 2)

    breached: list[str] = [
        f"{item.title} ({item.intrabar_note})" if item.intrabar_note else item.title
        for item in recognized_items
        if item.intrabar_status == "breached"
    ][:6]

    deriv_changes: list[str] = []
    data_gaps: list[str] = []
    old_d = report.derivatives_context
    new_d = current_derivatives
    if new_d is None:
        data_gaps.append("current_derivatives_not_collected")
    elif old_d is not None:
        if old_d.crowding_state != new_d.crowding_state and new_d.crowding_state:
            deriv_changes.append(
                f"crowding: {old_d.crowding_state or 'unknown'} -> {new_d.crowding_state}"
            )
        old_fr = _to_float_opt(old_d.funding_rate)
        new_fr = _to_float_opt(new_d.funding_rate)
        if old_fr is not None and new_fr is not None and abs(new_fr - old_fr) >= 0.00005:
            deriv_changes.append(f"funding_rate: {old_d.funding_rate} -> {new_d.funding_rate}")
        old_oi = _to_float_opt(old_d.open_interest)
        new_oi = _to_float_opt(new_d.open_interest)
        if old_oi is not None and old_oi > 0 and new_oi is not None:
            oi_pct = (new_oi - old_oi) / old_oi * 100.0
            if abs(oi_pct) >= 2.0:
                deriv_changes.append(f"open_interest: {oi_pct:+.2f}%")
    if cur_dec is None:
        data_gaps.append("current_price_unavailable")

    report_ts = report.updated_at.astimezone(UTC)
    added_assets = sum(
        1 for asset in current_assets if asset.created_at.astimezone(UTC) > report_ts
    )
    armed_alerts = sum(1 for a in current_alerts if a.status == "armed")
    triggered_alerts = sum(
        1 for a in current_alerts if a.status in {"triggered", "triggered_offline"}
    )

    return ReportToNowDiff(
        report_id=report.report_id,
        symbol=report.symbol,
        timeframe=outcome.timeframe
        or (report.summary.primary_timeframe if report.summary else None)
        or "unknown",
        report_created_at=report_ts,
        as_of=as_of.astimezone(UTC),
        report_direction=report.summary.direction if report.summary else outcome.direction,
        report_price=report_price_raw,
        current_price=current_price,
        price_change_pct=price_chg_pct,
        closed_bars_elapsed=outcome.bars_evaluated,
        outcome_status=outcome.status,
        realized_r=outcome.realized_r,
        unrealized_r=outcome.unrealized_r,
        mfe_r=outcome.mfe_r,
        mae_r=outcome.mae_r,
        entry_price=outcome.entry_price,
        invalidation_level=outcome.invalidation_level,
        tp1_price=outcome.tp1_price,
        tp2_price=outcome.tp2_price,
        distance_to_invalidation_pct=_pct_distance(cur_dec, outcome.invalidation_level),
        distance_to_tp1_pct=_pct_distance(cur_dec, outcome.tp1_price),
        intrabar_breached_structures=breached,
        derivatives_changes=deriv_changes,
        canvas_assets_added_since=added_assets,
        armed_alerts_count=armed_alerts,
        triggered_alerts_count=triggered_alerts,
        user_decision=user_decision,
        data_gaps=data_gaps,
    )
