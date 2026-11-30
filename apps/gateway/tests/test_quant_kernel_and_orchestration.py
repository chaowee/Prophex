"""量化信号、确定性交易内核与分析编排的回归契约测试。"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

from _canvas_prompt_sample import _derivatives, _deterministic, _snapshot, _technical_facts
from _golden_candles import golden_candles
from test_plan_candidates import _assessments, _facts

from prophex_gateway.models.reports import ExecutionPlan, ExecutionPlans
from prophex_gateway.models.technical import (
    DerivativeMarketContext,
    IndicatorLineReading,
    IndicatorReading,
    IndicatorSpec,
    MaFan,
    MarketAnalysisSnapshot,
    MarketSnapshotCandle,
    MultiWindowStructure,
    RangeZone,
    SwingPoint,
)
from prophex_gateway.services.deterministic import assessments
from prophex_gateway.services.deterministic.constants import MIN_PLAN_RR
from prophex_gateway.services.deterministic.data_profile import list_available_sentiment_sources
from prophex_gateway.services.deterministic.helpers import structured_levels
from prophex_gateway.services.deterministic.plan_map import attach_default_plan_map, build_plan_map
from prophex_gateway.services.deterministic.plan_target import with_execution_target
from prophex_gateway.services.deterministic.plan_triggers import (
    evaluate_breakout_retest,
    evaluate_failure_reversal,
)
from prophex_gateway.services.deterministic.plans import _with_current_pricing
from prophex_gateway.services.deterministic.prior_box import prior_reference_box
from prophex_gateway.services.deterministic.segment_context import build_segment_context
from prophex_gateway.services.deterministic.wide_plans import build_failure_reversal_plan
from prophex_gateway.services.deterministic.wide_targets import TargetCandidate
from prophex_gateway.services.infra.price_metrics import price_decimals
from prophex_gateway.services.market.market_sentiment_collector import (
    SentimentCollectionResult,
    SentimentValues,
    build_derivatives_context,
)
from prophex_gateway.services.technical.signal_event_service import build_signal_events
from prophex_gateway.services.technical.technical_analysis_service import (
    TechnicalAnalysisService,
)
from prophex_gateway.services.trading.position_service import PositionService


def _candle(
    high: float | str,
    low: float | str,
    close: float | str,
    index: int = 0,
    *,
    volume: str = "10",
) -> MarketSnapshotCandle:
    return MarketSnapshotCandle(
        ts=datetime(2026, 2, 1, tzinfo=UTC) + timedelta(hours=index),
        open=str(close),
        high=str(high),
        low=str(low),
        close=str(close),
        volume=volume,
    )


def test_breakout_retest_scans_full_window_and_matches_segment_departure() -> None:
    inside = [_candle(109.5, 100.5, 105.0, idx) for idx in range(30)]
    failed_after_touch = [
        *inside,
        _candle(112.0, 110.3, 111.2, 30),
        _candle(111.0, 109.8, 110.5, 31),
        _candle(110.4, 108.9, 109.4, 32),
    ]
    eval_failed = evaluate_breakout_retest(
        failed_after_touch, direction="long", edge=110.0, atr=2.0
    )
    seg_failed = build_segment_context(
        technical_facts=_facts(),
        snapshot=MarketAnalysisSnapshot(
            symbol="BTCUSDT", timeframe="1d", candles=failed_after_touch
        ),
    )
    assert eval_failed.state == "failed"
    assert seg_failed.departure is not None
    assert seg_failed.departure.retest == "failed"

    deeper_hold = [
        *inside,
        _candle(112.0, 110.3, 111.2, 30),
        _candle(111.0, 109.9, 110.5, 31),
        _candle(111.4, 109.5, 110.8, 32),
    ]
    eval_held = evaluate_breakout_retest(deeper_hold, direction="long", edge=110.0, atr=2.0)
    seg_held = build_segment_context(
        technical_facts=_facts(),
        snapshot=MarketAnalysisSnapshot(symbol="BTCUSDT", timeframe="1d", candles=deeper_hold),
    )
    assert eval_held.state == "triggered"
    assert eval_held.extreme == 109.5
    assert seg_held.departure is not None
    assert seg_held.departure.retest == "held"


def test_failure_reversal_tracks_contiguous_excursion_and_post_reclaim_invalidation() -> None:
    # 中间一根仍收在边界外侧但未再次刺穿 trigger（99.4），回溯必须拿到更早那一根的真实极值 98.3。
    excursion = [
        _candle(99.8, 98.3, 99.6, 0),
        _candle(99.9, 99.5, 99.7, 1),
        _candle(100.6, 99.1, 100.4, 2),
    ]
    triggered = evaluate_failure_reversal(excursion, direction="long", edge=100.0, atr=2.0)
    assert triggered.state == "triggered"
    assert triggered.extreme == 98.3
    assert triggered.bars_since == 2

    # 收回之后后续 K 线再次收出边界（尚未构成新一轮刺穿），当前收回判为 failed。
    relapsed_close = [*excursion, _candle(100.2, 99.6, 99.7, 3)]
    assert (
        evaluate_failure_reversal(relapsed_close, direction="long", edge=100.0, atr=2.0).state
        == "failed"
    )
    short_excursion = [
        _candle(101.7, 100.2, 100.4, 0),
        _candle(100.5, 100.1, 100.3, 1),
        _candle(100.9, 99.4, 99.6, 2),
        _candle(100.4, 99.8, 100.3, 3),
    ]
    assert (
        evaluate_failure_reversal(short_excursion, direction="short", edge=100.0, atr=2.0).state
        == "failed"
    )


def test_current_pricing_and_execution_target_clear_stale_live_fields() -> None:
    technical, sentiment = _assessments()
    facts = _facts()
    seeded = ExecutionPlan(
        direction="long",
        plan_id="long_range",
        setup="range_reversion",
        entry_zone="100.0000 - 101.5000",
        entry_price_hint="101.5000",
        stop_loss="99.4000",
        invalidation_level="99.4000",
        targets=["108.5000"],
        rr="3.33",
        grade="A",
        status="actionable",
        current_price="102.0000",
        current_rr="2.50",
        current_grade="B",
    )
    cleared_none = _with_current_pricing(
        seeded,
        price=None,
        technical_facts=facts,
        technical_assessment=technical,
        sentiment_assessment=sentiment,
        windows=facts.multi_window_structure,
    )
    assert (cleared_none.current_price, cleared_none.current_rr, cleared_none.current_grade) == (
        None,
        None,
        None,
    )

    crossed_tp = _with_current_pricing(
        seeded,
        price=109.0,
        technical_facts=facts,
        technical_assessment=technical,
        sentiment_assessment=sentiment,
        windows=facts.multi_window_structure,
    )
    assert crossed_tp.current_price == "109.0000"
    assert crossed_tp.current_rr is None
    assert crossed_tp.current_grade is None

    low_quality = technical.model_copy(update={"data_quality": "low"})
    downgraded = with_execution_target(
        seeded,
        "108.5000",
        technical_facts=facts,
        technical_assessment=low_quality,
        sentiment_assessment=sentiment,
        current_price=102.0,
    )
    assert downgraded.status == "watch_only"
    assert downgraded.watch_only_reason == "grade downgraded to watch"
    assert (downgraded.current_price, downgraded.current_rr, downgraded.current_grade) == (
        None,
        None,
        None,
    )


def test_plan_map_respects_min_rr_when_available_and_syncs_direction_on_flip() -> None:
    technical, sentiment = _assessments()
    facts = _facts()
    trend_plan = ExecutionPlan(
        direction="long",
        plan_id="long_trend",
        setup="trend_continuation",
        entry_zone="100.0000 - 101.5000",
        entry_price_hint="101.5000",
        stop_loss="97.5000",
        invalidation_level="97.5000",
        targets=["112.0000", "103.0000"],
        rr="2.63",
        grade="B",
        status="actionable",
    )
    narrow_primary = MultiWindowStructure(
        window=20,
        role="near",
        support_zone=RangeZone(lower="100.0000", upper="101.5000"),
        resistance_zone=RangeZone(lower="103.0000", upper="104.0000"),
        range_position_pct="20.0",
        atr="2.0",
        volatility_buffer="0.6",
        breakout_state="inside_range",
    )
    facts_narrow = facts.model_copy(update={"multi_window_structure": [narrow_primary]})
    mapped = build_plan_map(
        plan=trend_plan,
        technical_facts=facts_narrow,
        ladder=[TargetCandidate(112.0, "wide_structure", "high", "1d")],
        objective_timeframe=None,
        objective_technical_facts=None,
    )
    tp1 = mapped.target_for("tp1")
    assert tp1 is not None
    assert tp1.price == "112.0000"
    assert float(tp1.rr or "0") >= MIN_PLAN_RR

    # long 方案在 TP1 重算后降为 watch_only，short 方案胜出，plan_map 必须同步切换到 short；
    # 若两侧均变为 watch_only，selected_direction 为 neutral 且 plan_map 清为 None。
    long_fragile = trend_plan.model_copy(
        update={"plan_id": "long_range", "setup": "range_reversion", "targets": ["103.0000"]}
    )
    short_solid = ExecutionPlan(
        direction="short",
        plan_id="short_range",
        setup="range_reversion",
        entry_zone="108.5000 - 110.0000",
        entry_price_hint="108.5000",
        stop_loss="110.5000",
        invalidation_level="110.5000",
        targets=["101.5000"],
        rr="3.50",
        grade="B",
        status="actionable",
    )
    flipped = attach_default_plan_map(
        ExecutionPlans(
            long_plan=long_fragile,
            short_plan=short_solid,
            selected_direction="long",
            candidates=[long_fragile, short_solid],
        ),
        snapshot=MarketAnalysisSnapshot(
            symbol="BTCUSDT", timeframe="1d", candles=[_candle(105, 100, 102)]
        ),
        technical_facts=facts_narrow,
        technical_assessment=technical,
        sentiment_assessment=sentiment,
    )
    assert flipped.selected_direction == "short"
    assert flipped.plan_map is not None
    assert flipped.plan_map.direction == "short"

    both_watch = attach_default_plan_map(
        ExecutionPlans(
            long_plan=long_fragile,
            short_plan=None,
            selected_direction="long",
            candidates=[long_fragile],
        ),
        snapshot=MarketAnalysisSnapshot(
            symbol="BTCUSDT", timeframe="1d", candles=[_candle(105, 100, 102)]
        ),
        technical_facts=facts_narrow,
        technical_assessment=technical.model_copy(update={"data_quality": "low"}),
        sentiment_assessment=sentiment,
    )
    assert both_watch.selected_direction == "neutral"
    assert both_watch.plan_map is None


def test_empty_sentiment_strings_stay_none_and_crowding_reaches_sentiment_context() -> None:
    empty_dict = {
        "funding_rate": "",
        "open_interest": "   ",
        "global_long_short_ratio": "",
        "top_trader_long_short_position_ratio": "",
        "taker_buy_sell_ratio": "",
        "taker_buy_sell_ratio_1h": "",
        "mark_price": "",
        "index_price": "",
        "premium_index": "",
        "sentiment_data_completeness": "",
    }
    empty_values = SentimentValues.from_dict(empty_dict)
    empty_ctx = build_derivatives_context(
        "BTCUSDT",
        SentimentCollectionResult(
            values=empty_values,
            status="unavailable",
            missing_sources=["funding", "oi"],
            wait_ms=10,
        ),
    )
    assert list_available_sentiment_sources(empty_ctx) == []
    empty_assessment = assessments.sentiment_assessment(derivatives_context=empty_ctx)
    assert empty_assessment.data_profile is not None
    assert empty_assessment.data_profile["completeness"] == "0/6"

    populated_ctx = DerivativeMarketContext(
        symbol="BTCUSDT",
        collected_at=datetime(2026, 2, 1, tzinfo=UTC),
        funding_rate="0.0001",
        global_long_short_ratio="2.10",
        global_long_short_ratio_window_percentile="93",
        realized_vol_percentile="88",
        crowding_volatility_regime="high",
        crowding_high_pct="90",
        crowding_low_pct="10",
        crowding_state="crowded_longs",
    )
    assessed = assessments.sentiment_assessment(derivatives_context=populated_ctx)
    assert assessed.sentiment_context is not None
    assert assessed.sentiment_context["realized_vol_percentile"] == 88.0
    assert assessed.sentiment_context["crowding_volatility_regime"] == "high"
    assert assessed.sentiment_context["crowding_high_pct"] == 90.0
    assert assessed.sentiment_context["crowding_low_pct"] == 10.0
    assert assessed.sentiment_context["crowding_state"] == "crowded_longs"


def test_mixed_reference_ema_topology_casts_neutral_alignment_vote() -> None:
    bullish_ema = IndicatorReading(
        type="ema",
        params=[12, 144, 169, 200],
        label="EMA(12,144,169,200)",
        group="trend",
        pane="main",
        available=True,
        bias="bullish",
        state="stacked_up",
        summary="EMA(12,144,169,200) 多头排列",
        lines=[
            IndicatorLineReading(name="ema12", value="99", price_vs_line="above"),
            IndicatorLineReading(name="ema144", value="98", price_vs_line="above"),
            IndicatorLineReading(name="ema169", value="97", price_vs_line="above"),
            IndicatorLineReading(name="ema200", value="96", price_vs_line="above"),
        ],
        fan=MaFan(order="stacked_up", available=True),
    )
    mixed_ema = bullish_ema.model_copy(
        update={
            "bias": "neutral",
            "state": "mixed",
            "summary": "EMA(12,144,169,200) 均线交织或回调测试",
            "lines": [
                IndicatorLineReading(name="ema12", value="99", price_vs_line="above"),
                IndicatorLineReading(name="ema144", value="96", price_vs_line="above"),
                IndicatorLineReading(name="ema169", value="98", price_vs_line="above"),
                IndicatorLineReading(name="ema200", value="97", price_vs_line="above"),
            ],
            "fan": MaFan(order="mixed", available=True),
        }
    )
    insufficient_ema = bullish_ema.model_copy(
        update={
            "available": False,
            "bias": "unknown",
            "state": "warming_up",
            "summary": "EMA(12,144,169,200) 数据不足，尚处预热期",
            "fan": MaFan(order="unknown", available=False),
        }
    )

    main_facts = _technical_facts().model_copy(
        update={"timeframe": "4h", "indicator_readings": [bullish_ema]}
    )
    ref_mixed = main_facts.model_copy(update={"timeframe": "1d", "indicator_readings": [mixed_ema]})
    ref_insufficient = main_facts.model_copy(
        update={"timeframe": "1w", "indicator_readings": [insufficient_ema]}
    )
    result = assessments.technical_assessment(
        snapshot=_snapshot().model_copy(update={"timeframe": "4h"}),
        technical_facts=main_facts,
        reference_technical_facts=[ref_mixed, ref_insufficient],
        reference_snapshots=[
            _snapshot().model_copy(update={"timeframe": "1d"}),
            _snapshot().model_copy(update={"timeframe": "1w"}),
        ],
    )
    assert [item.alignment_vs_main for item in result.timeframe_alignment.higher.detail] == [
        "neutral",
        "neutral",
    ]
    assert result.timeframe_alignment.higher.score is None


def test_prior_reference_box_unwinds_sub_dollar_breakout_without_rounding_lock() -> None:
    candles = [_candle("0.000120", "0.000100", "0.000110", idx) for idx in range(25)]
    candles.append(_candle("0.000189", "0.000118", "0.000185", 25))
    # 4 位小数格式化把 0.000100 与 0.000189 分别写成 0.0001 与 0.0002。
    lower, upper = prior_reference_box(
        candles,
        primary_lower=0.0001,
        primary_upper=0.0002,
        window=20,
        lookback_bars=6,
    )
    assert lower == 0.000100
    assert upper == 0.000120


def test_failure_reversal_ignores_internal_micro_swings_and_reports_low_rr_reason() -> None:
    technical, sentiment = _assessments()
    base_facts = _facts()
    primary_with_micro_swing = base_facts.multi_window_structure[0].model_copy(
        update={
            "swing_highs": [SwingPoint(price="100.3000", index_offset=10, label="HH")],
        }
    )
    facts = base_facts.model_copy(update={"multi_window_structure": [primary_with_micro_swing]})

    # 刺穿幅度小：对侧区间边界 109.0 给出合格盈亏比，绝不被 100.3 的箱内微摆动劫持。
    clean_reclaim = MarketAnalysisSnapshot(
        symbol="BTCUSDT",
        timeframe="1d",
        candles=[_candle(100.2, 98.9, 99.2, 0), _candle(101.0, 99.4, 100.8, 1)],
    )
    actionable = build_failure_reversal_plan(
        direction="long",
        technical_facts=facts,
        technical_assessment=technical,
        sentiment_assessment=sentiment,
        atr=2.0,
        snapshot=clean_reclaim,
    )
    assert actionable.status == "actionable"
    assert actionable.targets[0] == "109.0000"
    assert "100.3000" not in actionable.targets

    # 刺穿极深（low=90.0）：即使到对侧区间上沿 110.0，盈亏比仍低于 1.5，原因码必须报 RR below 1.5。
    deep_wick_reclaim = MarketAnalysisSnapshot(
        symbol="BTCUSDT",
        timeframe="1d",
        candles=[_candle(100.2, 90.0, 99.2, 0), _candle(101.0, 99.4, 100.8, 1)],
    )
    low_rr_plan = build_failure_reversal_plan(
        direction="long",
        technical_facts=facts,
        technical_assessment=technical,
        sentiment_assessment=sentiment,
        atr=2.0,
        snapshot=deep_wick_reclaim,
    )
    assert low_rr_plan.status == "watch_only"
    assert low_rr_plan.watch_only_reason == f"RR below {MIN_PLAN_RR}"


def test_obv_change_indicator_uses_exact_twenty_bar_boundary_deltas() -> None:
    service = TechnicalAnalysisService()
    short_snap = MarketAnalysisSnapshot(
        symbol="BTCUSDT",
        timeframe="1h",
        candles=[_candle(101.0, 99.0, 100.0, idx, volume="10") for idx in range(40)],
    )
    short_obv = service.compute(
        short_snap, indicators=[IndicatorSpec(type="obv", params=[30])]
    ).find_reading("obv")
    assert short_obv is not None
    short_line = short_obv.line("obv_window_ratio")
    assert short_line is not None
    assert short_line.available is False

    # 41 根：仅第 21 根（即 recent 20 根窗口的第一根 `-20`）上涨，其余全平，每根成交量 10。
    # recent_delta 应精确等于 +10，recent_volume = 200 -> recent_ratio = 0.0500。
    closes = [100.0] * 21 + [101.0] * 20
    boundary_snap = MarketAnalysisSnapshot(
        symbol="BTCUSDT",
        timeframe="1h",
        candles=[_candle(c + 1.0, c - 1.0, c, idx, volume="10") for idx, c in enumerate(closes)],
    )
    obv_reading = service.compute(
        boundary_snap, indicators=[IndicatorSpec(type="obv", params=[30])]
    ).find_reading("obv")
    assert obv_reading is not None
    assert obv_reading.available is True
    ratio_line = obv_reading.line("obv_window_ratio")
    assert ratio_line is not None
    assert ratio_line.value == "0.0500"
    assert ratio_line.previous == "0.0000"
    assert ratio_line.direction == "rising"


def test_position_service_preserves_sub_cent_price_gap_and_bearish_fallback_levels() -> None:
    sized = PositionService().estimate(
        symbol="DOGEUSDT",
        price="0.0500",
        direction="long",
        account_capital="1000",
        risk_per_trade="1",
        entry_price_hint="0.0500",
        stop_loss_hint="0.0449",
        target_price_hint="0.0653",
    )
    assert sized is not None
    assert sized.risk_per_unit == "0.0051"
    assert sized.account_capital == "1000"
    assert sized.max_loss_amount == "10"

    bearish_ema = IndicatorReading(
        type="ema",
        params=[12, 144, 169, 200],
        label="EMA(12,144,169,200)",
        group="trend",
        pane="main",
        available=True,
        bias="bearish",
        state="stacked_down",
        summary="EMA(12,144,169,200) 空头排列",
        lines=[
            IndicatorLineReading(name="ema12", value="102", price_vs_line="below"),
            IndicatorLineReading(name="ema144", value="105", price_vs_line="below"),
            IndicatorLineReading(name="ema169", value="107", price_vs_line="below"),
            IndicatorLineReading(name="ema200", value="110", price_vs_line="below"),
        ],
        fan=MaFan(order="stacked_down", available=True),
    )
    bearish_facts = _technical_facts().model_copy(
        update={
            "indicator_readings": [bearish_ema],
            "structure_context": _technical_facts().structure_context.model_copy(
                update={
                    "support_zone": RangeZone(lower="90.0000", upper="92.0000"),
                    "resistance_zone": RangeZone(lower="108.0000", upper="110.0000"),
                }
            ),
        }
    )
    tech_block = assessments.technical_assessment(
        snapshot=_snapshot(),
        technical_facts=bearish_facts,
        reference_technical_facts=[],
    )
    assert tech_block.trend_bias == "bearish"
    assert tech_block.key_levels.observation_zone == "108.0000 - 110.0000"

    fallback_levels = structured_levels(bearish_facts, None, trend_bias="bearish")
    assert fallback_levels.observation_zone == "108.0000 - 110.0000"
    assert fallback_levels.invalidation_level == "110.0000"
    assert fallback_levels.invalidation_level_role == "如果价格站上此位，则当前分析结构失效"


def test_kdj_copy_divergence_structure_window_and_scientific_price_decimals() -> None:
    facts = _technical_facts()
    equal_kdj_facts = facts.model_copy(
        update={
            "indicator_readings": [
                IndicatorReading(
                    type="kdj",
                    params=[9, 3, 3],
                    label="KDJ(9,3,3)",
                    group="oscillator",
                    pane="sub",
                    available=True,
                    bias="neutral",
                    state="overbought",
                    lines=[
                        IndicatorLineReading(name="kdj_k", value="85.0"),
                        IndicatorLineReading(name="kdj_d", value="85.0"),
                        IndicatorLineReading(name="kdj_j", value="85.0"),
                    ],
                )
            ]
        }
    )
    equal_events = build_signal_events(
        snapshot=_snapshot(),
        technical_facts=equal_kdj_facts,
        derivatives_context=_derivatives(),
        deterministic_analysis=_deterministic(),
    )
    kdj_equal = next(item for item in equal_events if item.indicator == "kdj")
    assert kdj_equal.direction == "neutral"
    assert kdj_equal.strength == "moderate"
    assert kdj_equal.basis == "K/D 关系：K=D"

    above_kdj_facts = facts.model_copy(
        update={
            "indicator_readings": [
                IndicatorReading(
                    type="kdj",
                    params=[9, 3, 3],
                    label="KDJ(9,3,3)",
                    group="oscillator",
                    pane="sub",
                    available=True,
                    bias="bullish",
                    state="overbought",
                    lines=[
                        IndicatorLineReading(name="kdj_k", value="85.0"),
                        IndicatorLineReading(name="kdj_d", value="70.0"),
                        IndicatorLineReading(name="kdj_j", value="115.0"),
                    ],
                )
            ]
        }
    )
    zh_above = next(
        item
        for item in build_signal_events(
            snapshot=_snapshot(),
            technical_facts=above_kdj_facts,
            derivatives_context=_derivatives(),
            deterministic_analysis=_deterministic(),
            language="zh-CN",
        )
        if item.indicator == "kdj"
    )
    en_above = next(
        item
        for item in build_signal_events(
            snapshot=_snapshot(),
            technical_facts=above_kdj_facts,
            derivatives_context=_derivatives(),
            deterministic_analysis=_deterministic(),
            language="en-US",
        )
        if item.indicator == "kdj"
    )
    assert zh_above.basis == "K/D 关系：K 高于 D"
    assert en_above.basis == "K/D: K above D"

    service = TechnicalAnalysisService()
    facts_1d = service.compute(
        _snapshot().model_copy(update={"timeframe": "1d", "candles": golden_candles()})
    )
    facts_4h = service.compute(
        _snapshot().model_copy(update={"timeframe": "4h", "candles": golden_candles()})
    )
    assert facts_1d.divergence_readings
    assert {item.swing_window for item in facts_1d.divergence_readings} == {3}
    assert {item.swing_window for item in facts_4h.divergence_readings} == {5}

    micro_candles = [_candle("1.25e-7", "9e-8", "1e-7", 0)]
    assert price_decimals(micro_candles) == 9
