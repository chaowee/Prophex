"""报告全链路精修回归单测：确定性算账、观察预案遴选、趋势体制信号、周期波动率、数值审计与存量读时净化。"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from typing import cast

from test_plan_candidates import _assessments, _facts, _window

from prophex_gateway.models.prompting import AnalysisExecutionContext, DeterministicAnalysisBundle
from prophex_gateway.models.report_provenance import (
    ReportCanvasEvidence,
    ReportCanvasEvidenceEntry,
    ReportInputProvenance,
)
from prophex_gateway.models.reports import (
    AnalysisReport,
    ExecutionPlan,
    ExecutionPlans,
    PlanTargetRef,
    PriceLadderItem,
    QualityIssue,
    ReportDigest,
    ReportSummary,
    SegmentBox,
    SegmentContext,
    StructuredLevels,
)
from prophex_gateway.models.technical import (
    IndicatorReading,
    MarketAnalysisSnapshot,
    MarketSnapshotCandle,
    NumericIndicator,
    RangeZone,
    StructureContext,
)
from prophex_gateway.services.analysis.plan_selection import apply_judge_neutral_ruling
from prophex_gateway.services.deterministic.assessments import technical_assessment
from prophex_gateway.services.deterministic.plan_levels import structured_levels
from prophex_gateway.services.deterministic.plan_map import build_plan_map
from prophex_gateway.services.deterministic.plans import (
    apply_structure_penalty,
    plan_structure_penalty_for,
)
from prophex_gateway.services.deterministic.segment_context import build_segment_context
from prophex_gateway.services.deterministic.wide_plans import build_trend_plan
from prophex_gateway.services.deterministic.wide_targets import TargetCandidate, measured_moves
from prophex_gateway.services.prompt_builder.output_contract import _build_schema_for_persona
from prophex_gateway.services.report.report_number_audit import audit_report_numbers
from prophex_gateway.services.report.report_read_sanitizer import sanitize_loaded_report
from prophex_gateway.services.technical.signal_event_service import build_signal_events


def _candle(
    idx: int,
    open_p: float,
    high_p: float,
    low_p: float,
    close_p: float,
    *,
    volume: float = 100.0,
) -> MarketSnapshotCandle:
    ts = datetime(2026, 10, 1, tzinfo=UTC) + timedelta(days=idx)
    return MarketSnapshotCandle(
        ts=ts,
        open=f"{open_p:.2f}",
        high=f"{high_p:.2f}",
        low=f"{low_p:.2f}",
        close=f"{close_p:.2f}",
        volume=f"{volume:.2f}",
    )


def test_segment_box_touches_requires_two_sided_band_intersection_and_populates_va() -> None:
    candles: list[MarketSnapshotCandle] = [
        _candle(0, 110, 120.0, 109.0, 115.0, volume=200.0),
        _candle(1, 115, 111.0, 100.0, 108.0, volume=200.0),
    ]
    for idx in range(2, 20):
        candles.append(_candle(idx, 109.5, 111.0, 109.0, 110.0, volume=150.0))

    snap = MarketAnalysisSnapshot(symbol="BTCUSDT", timeframe="1d", candles=candles)
    facts = _facts().model_copy(
        update={
            "price": "110.0",
            "atr": NumericIndicator.model_construct(
                value="2.0", previous="2.0", direction="flat", available=True
            ),
            "multi_window_structure": [_window(20, ("100.0", "101.0"), ("119.0", "120.0"))],
        }
    )
    seg = build_segment_context(technical_facts=facts, snapshot=snap)
    assert seg.box is not None
    assert seg.box.touches == 2
    assert seg.val_price is not None
    assert seg.vah_price is not None
    assert float(seg.val_price) <= float(seg.vah_price)


def test_measured_moves_reject_wide_crash_legs_and_runner_caps_upside_reach() -> None:
    crash_candles = [
        _candle(
            idx,
            85000.0 - idx * 500.0,
            85300.0 - idx * 500.0,
            84300.0 - idx * 500.0,
            84700.0 - idx * 500.0,
        )
        for idx in range(60)
    ]
    crash_snap = MarketAnalysisSnapshot(symbol="BTCUSDT", timeframe="1d", candles=crash_candles)
    moves = measured_moves(crash_snap, (), source="measured_move")
    assert all(item.note != "50-bar box" and item.price < 80000.0 for item in moves)

    plan = ExecutionPlan(
        plan_id="long_watch",
        direction="long",
        setup="trend_continuation",
        entry_zone="55126.70 - 58915.00",
        entry_price_hint="58915.00",
        stop_loss="57840.08",
        invalidation_level="57840.08",
        targets=["64572.80", "114623.70"],
        target_refs=[
            PlanTargetRef(price="64572.80", source="range_structure", timeframe="1d"),
            PlanTargetRef(price="114623.70", source="measured_move", timeframe="1d"),
        ],
        grade="C",
        status="actionable",
    )
    facts = _facts().model_copy(
        update={
            "price": "59571.90",
            "atr": NumericIndicator.model_construct(
                value="3480.0", previous="3480.0", direction="flat", available=True
            ),
            "multi_window_structure": [
                _window(20, ("55126.70", "58915.00"), ("64572.80", "65000.00"))
            ],
        }
    )
    ladder = [TargetCandidate(114623.70, "measured_move", "high", "1d", "50-bar box")]
    pmap = build_plan_map(
        plan=plan,
        technical_facts=facts,
        ladder=ladder,
        objective_timeframe=None,
        objective_technical_facts=None,
    )
    assert all(float(t.price) < 95000.0 for t in pmap.targets)


def test_neutral_ruling_filters_chased_plans_and_recomputes_resting_tp1_rr() -> None:
    chased_short = ExecutionPlan(
        plan_id="short_chased",
        direction="short",
        setup="breakout_retest",
        entry_zone="61956.30",
        entry_price_hint="61956.30",
        stop_loss="64000.00",
        invalidation_level="64000.00",
        targets=["55000.00"],
        rr="3.40",
        grade="A",
        status="actionable",
        trigger_state="triggered",
    )
    distant_short = ExecutionPlan(
        plan_id="short_far",
        direction="short",
        setup="range_reversion",
        entry_zone="73012.49 - 76168.80",
        entry_price_hint="73012.49",
        stop_loss="77074.82",
        invalidation_level="77074.82",
        targets=["61956.30"],
        rr="2.72",
        grade="B",
        status="actionable",
    )
    near_resting = ExecutionPlan(
        plan_id="short_near",
        direction="short",
        setup="trend_continuation",
        entry_zone="61074.86 - 62081.60",
        entry_price_hint="61500.00",
        stop_loss="63200.00",
        invalidation_level="63200.00",
        targets=["30000.00"],
        selected_target="30000.00",
        rr="18.53",
        grade="C",
        status="actionable",
    )
    plans = ExecutionPlans(
        selected_direction="short",
        selected_plan="short_chased",
        short_plan=chased_short,
        candidates=[chased_short, distant_short, near_resting],
    )
    tech_assess, sent_assess = _assessments()
    tech_assess = tech_assess.model_copy(update={"trend_bias": "bearish"})
    candles = [_candle(i, 60000.0, 60500.0, 59000.0, 59571.90) for i in range(60)]
    snap = MarketAnalysisSnapshot(
        symbol="BTCUSDT", timeframe="1d", candles=candles, live_price="59571.90"
    )
    facts = _facts().model_copy(
        update={
            "price": "59571.90",
            "atr": NumericIndicator.model_construct(
                value="1800.0", previous="1800.0", direction="flat", available=True
            ),
            "multi_window_structure": [
                _window(20, ("58000.00", "58500.00"), ("64000.00", "65000.00"))
            ],
        }
    )
    bundle = DeterministicAnalysisBundle(
        technical_assessment=tech_assess,
        sentiment_assessment=sent_assess,
        structured_levels=structured_levels(facts, plans),
        execution_plans=plans,
    )
    ctx = cast(
        AnalysisExecutionContext,
        SimpleNamespace(
            task=SimpleNamespace(objective_timeframe=None),
            output_language="zh-CN",
            snapshot=snap,
            technical_facts=facts,
            deterministic_analysis=bundle,
            reference_snapshots=[],
            objective_snapshot=None,
            objective_technical_facts=None,
        ),
    )
    apply_judge_neutral_ruling(ctx)
    assert plans.ruling_state == "resting_watch"
    assert plans.resting_plan_id == "short_near"
    assert plans.resting_plan is not None
    assert plans.resting_plan.selected_target == "58500.0000"
    assert float(plans.resting_plan.rr or "0") < 5.0


def test_counter_trend_continuation_downgrades_to_watch_and_c_grade_uses_caution() -> None:
    tech_assess, sent_assess = _assessments()
    bear_assess = tech_assess.model_copy(
        update={"trend_bias": "bearish", "breakout_validity": "confirmed_breakdown"}
    )
    facts = _facts()
    ladder = [
        TargetCandidate(98.0, "wide_structure", "low", "1d"),
        TargetCandidate(140.0, "wide_structure", "high", "1d"),
    ]
    counter_long = build_trend_plan(
        direction="long",
        technical_facts=facts,
        technical_assessment=bear_assess,
        sentiment_assessment=sent_assess,
        ladder=ladder,
        atr=2.0,
    )
    assert counter_long.status == "watch_only"
    assert counter_long.watch_only_reason == "grade downgraded to watch"

    facts_with_poc = facts.model_copy(
        update={
            "structure_context": StructureContext.model_construct(
                state_code="falling_structure",
                support_zone=RangeZone(lower="100", upper="101"),
                resistance_zone=RangeZone(lower="109", upper="110"),
                poc_wall_price="105.0000",
            )
        }
    )
    base_c = ExecutionPlan(
        plan_id="long_c",
        direction="long",
        setup="range_reversion",
        entry_zone="100 - 101",
        entry_price_hint="101.0000",
        stop_loss="99.0000",
        invalidation_level="99.0000",
        targets=["109.0000"],
        selected_target="109.0000",
        rr="4.00",
        grade="C",
        status="actionable",
        rationale="Range setup.",
    )
    penalty = plan_structure_penalty_for(plan=base_c, technical_facts=facts_with_poc)
    penalized = apply_structure_penalty(base_c, penalty)
    assert penalized.rationale is not None
    assert "Structure caution C:" in penalized.rationale
    assert "C->C" not in penalized.rationale


def test_signal_events_respect_trend_regime_and_volatility_scales_by_timeframe() -> None:
    candles = [_candle(i, 60000.0, 60800.0, 59200.0, 59500.0) for i in range(30)]
    snap_1d = MarketAnalysisSnapshot(symbol="BTCUSDT", timeframe="1d", candles=candles)
    snap_1h = MarketAnalysisSnapshot(symbol="BTCUSDT", timeframe="1h", candles=candles)

    macd_below = IndicatorReading(
        type="macd",
        params=[12, 26, 9],
        label="MACD(12,26,9)",
        group="oscillator",
        pane="sub",
        available=True,
        state="golden_cross",
        bias="bullish",
        macd_cross_signal="bullish_cross",
        macd_zero_axis="below_zero",
    )
    win = _window(20, ("58000.0", "59000.0"), ("74000.0", "76000.0")).model_copy(
        update={"range_position_pct": "6.70"}
    )
    facts_1d = _facts().model_copy(
        update={
            "timeframe": "1d",
            "price": "60000.0",
            "atr": NumericIndicator.model_construct(
                value="1800.0", previous="1800.0", direction="flat", available=True
            ),
            "indicator_readings": [macd_below],
            "multi_window_structure": [win],
            "structure_context": StructureContext.model_construct(
                state_code="falling_structure",
                state="高点与低点同步下移",
                support_zone=RangeZone(lower="58000", upper="59000"),
                resistance_zone=RangeZone(lower="74000", upper="76000"),
                range_position_pct="6.70",
            ),
        }
    )
    facts_1h = facts_1d.model_copy(update={"timeframe": "1h"})

    daily_assess = technical_assessment(
        snapshot=snap_1d, technical_facts=facts_1d, reference_technical_facts=[]
    )
    hourly_assess = technical_assessment(
        snapshot=snap_1h, technical_facts=facts_1h, reference_technical_facts=[]
    )
    assert daily_assess.volatility_regime == "normal"
    assert hourly_assess.volatility_regime == "expanded"

    _, sent_assess = _assessments()
    bear_bundle = DeterministicAnalysisBundle(
        technical_assessment=daily_assess.model_copy(
            update={"trend_bias": "bearish", "breakout_validity": "confirmed_breakdown"}
        ),
        sentiment_assessment=sent_assess,
        structured_levels=StructuredLevels(),
        execution_plans=ExecutionPlans(),
    )
    events = build_signal_events(
        snapshot=snap_1d,
        technical_facts=facts_1d,
        derivatives_context=None,
        deterministic_analysis=bear_bundle,
    )
    by_ind = {ev.indicator: ev for ev in events}
    assert by_ind["range_position"].direction == "neutral"
    assert by_ind["macd"].strength == "weak"


def test_number_audit_supports_percent_and_bps_and_schema_gates_historical_comparison() -> None:
    schema_no_ref = _build_schema_for_persona(
        "FinalReporter", {"technical_facts", "derivatives_context"}
    )
    assert "historical_comparison_summary" not in schema_no_ref["report_digest"]
    schema_with_ref = _build_schema_for_persona(
        "FinalReporter", {"technical_facts", "reference_context"}
    )
    assert "historical_comparison_summary" in schema_with_ref["report_digest"]
    sent_schema = _build_schema_for_persona("Sentiment", {"derivatives_context"})
    assert "cited_asset_ids" not in sent_schema["analysis"]

    findings = audit_report_numbers(
        payload={
            "report_summary_thesis": "现价维持观察。",
            "report_digest": {
                "market_structure": ["主动买盘占比 8.98%，费率 3.17bps，未记载微幅小数 0.000437。"]
            },
        },
        source_text="share_ratio=0.0898 funding=0.000317",
    )
    numbers = {f.number: f.severity for f in findings}
    assert "8.98" not in numbers
    assert "3.17" not in numbers
    assert numbers.get("0.000437") == "info"


def test_report_read_sanitizer_heals_replacement_chars_false_history_and_corrupt_canvas_ladder() -> (
    None
):
    legacy = AnalysisReport(
        report_id="rpt_legacy",
        task_id="task_legacy",
        symbol="BTCUSDT",
        status="completed",
        created_at=datetime(2026, 11, 28, tzinfo=UTC),
        updated_at=datetime(2026, 11, 28, tzinfo=UTC),
        live_price="59571.90",
        summary=ReportSummary(
            direction="neutral", confidence="45%", thesis="1 小时筹码峰 59,817\ufffd\ufffd住现价。"
        ),
        digest=ReportDigest(
            market_structure=["筹码峰 59,817\ufffd\ufffd形成争夺。"],
            historical_comparison_summary="本轮上游四方无分歧（实际无被引用报告）。",
        ),
        reference=None,
        structured_levels=StructuredLevels(invalidation_level="76168.80"),
        segment_context=SegmentContext(
            timeframe="1d",
            box=SegmentBox(window=20, lower="73333.00", upper="76168.80"),
            poc_wall_price="64105.90",
        ),
        provenance=ReportInputProvenance(
            primary_timeframe="1d",
            canvas_evidence=ReportCanvasEvidence(
                entries=[
                    ReportCanvasEvidenceEntry(
                        asset_id="ray_1",
                        kind="ray",
                        readout="geometry",
                        readout_status="ok",
                        note="[1h 识别] MACD_HISTOGRAM(12,26,9) 常规底背离",
                        readout_summary="线价 58321.40 · 距现价 2.14% · 上方",
                        range_text="2.14 - 58321.40",
                    )
                ]
            ),
        ),
        price_ladder=[
            PriceLadderItem(price="59571.90", roles=["live_price"], distance_pct=0.0, side="at"),
            PriceLadderItem(
                price="29161.77",
                range_text="2.14 - 58321.40",
                roles=["canvas_level"],
                distance_pct=-51.05,
                side="below",
            ),
        ],
        quality_issues=[
            QualityIssue(
                type="text",
                severity="warning",
                detail="原文含 \ufffd 字符",
                location="final_report",
            )
        ],
    )

    healed = sanitize_loaded_report(legacy)
    assert healed.summary is not None and "\ufffd" not in healed.summary.thesis
    assert healed.digest is not None and healed.digest.market_structure is not None
    assert "\ufffd" not in healed.digest.market_structure[0]
    assert healed.digest.historical_comparison_summary is None
    assert "\ufffd" not in healed.quality_issues[0].detail
    assert healed.provenance is not None
    entry = healed.provenance.canvas_evidence.entries[0]
    assert entry.range_text is None
    assert entry.reference_price == "58321.4000"
    assert entry.readout_summary == "线价 58321.40 · 距现价 2.14% · 现价在线上方"
    assert entry.note == "[1h 识别] MACD 柱体(12,26,9) 常规底背离"
    canvas_rung = next(item for item in healed.price_ladder if "canvas_level" in item.roles)
    assert canvas_rung.range_text is None
    assert float(canvas_rung.price) == 58321.40


def test_resting_plan_for_report_prefers_recalculated_resting_plan_over_stale_candidate() -> None:
    from prophex_gateway.services.report.reference_card import resting_plan_for_report

    stale = ExecutionPlan(
        direction="long",
        plan_id="long_range",
        entry_price_hint="100",
        stop_loss="95",
        targets=["107.5"],
        rr="1.50",
        grade="B",
        status="actionable",
    )
    recalculated = stale.model_copy(
        update={"selected_target": "115.85", "rr": "3.17", "grade": "A"}
    )
    report = AnalysisReport(
        report_id="rpt_rest_1",
        task_id="tsk_rest_1",
        symbol="BTCUSDT",
        status="completed",
        execution_plans=ExecutionPlans(
            selected_direction="neutral",
            selected_plan=None,
            ruling_state="resting_watch",
            resting_plan_id="long_range",
            resting_plan=recalculated,
            candidates=[stale],
        ),
    )

    plan, _ = resting_plan_for_report(report)
    assert plan is not None
    assert plan.rr == "3.17"
    assert plan.grade == "A"


def test_price_ladder_parses_commas_scientific_notation_and_keeps_all_fallback_targets() -> None:
    from prophex_gateway.services.report.price_ladder import _parse_range, build_price_ladder

    assert _parse_range("64,500") == (64500.0, None)
    mid_comma, text_comma = _parse_range("64,000 - 65,000")
    assert mid_comma == 64500.0 and text_comma == "64000.0000 - 65000.0000"
    sci_val, sci_range = _parse_range("1.2e-5")
    assert sci_val == 1.2e-5 and sci_range is None
    sci_mid, sci_text = _parse_range("1.2e-5 - 1.5e-5")
    assert sci_mid is not None and abs(sci_mid - 1.35e-5) < 1e-12 and sci_text is not None

    plan = ExecutionPlan(
        direction="long",
        plan_id="long_range",
        entry_price_hint="100",
        stop_loss="95",
        targets=["110", "120", "135"],
        rr="2.00",
        grade="A",
        status="actionable",
    )
    ladder = build_price_ladder(
        live_price="100",
        execution_plans=ExecutionPlans(
            selected_direction="long",
            selected_plan="long_range",
            ruling_state="actionable_selected",
            long_plan=plan,
            candidates=[plan],
        ),
        structured_levels=None,
        segment_context=None,
        provenance=None,
    )
    roles = {role for item in ladder for role in item.roles}
    assert {"plan_tp1", "plan_tp2", "plan_runner"} <= roles


def test_sanitizer_fixes_micro_coin_canvas_range_indicator_tokens_and_persona_views() -> None:
    from prophex_gateway.models.reports import PersonaView, PersonaViewPoint

    legacy = AnalysisReport(
        report_id="rpt_micro_1",
        task_id="tsk_micro_1",
        symbol="PEPEUSDT",
        status="completed",
        live_price="0.00001200",
        price_ladder=[
            PriceLadderItem(
                price="1.25",
                range_text="2.50 - 0.00001180",
                roles=["canvas_level"],
                label_hint="macd_histogram 关键位",
                distance_pct=0.0,
                side="above",
            )
        ],
        persona_views=[
            PersonaView(
                persona="Judge",
                direction="neutral",
                summary_short="短评\ufffd内容",
                key_points=[PersonaViewPoint(point="要点\ufffd", evidence="证据\ufffd")],
                risks=["风险\ufffd"],
                reasoning="理由\ufffd",
            )
        ],
    )

    healed = sanitize_loaded_report(legacy)
    rung = healed.price_ladder[0]
    assert rung.range_text is None
    assert abs(float(rung.price) - 0.0000118) < 1e-10
    assert rung.label_hint is not None and "macd_histogram" not in rung.label_hint
    view = healed.persona_views[0]
    assert view.summary_short == "短评内容"
    assert view.key_points[0].point == "要点"
    assert view.key_points[0].evidence == "证据"
    assert view.risks == ["风险"]
    assert view.reasoning == "理由"
