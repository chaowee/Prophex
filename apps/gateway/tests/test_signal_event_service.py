from __future__ import annotations

import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Literal, cast

from prophex_gateway.models.prompting import (
    DeterministicAnalysisBundle,
    MarketFactsBlock,
    PersonaExecutionResult,
    PersonaKeyPoint,
    PersonaPop,
    PersonaPopAnalysis,
    PersonaType,
    PopValidationResult,
    PromptBuildRequest,
    PromptBuildResult,
    SentimentAssessmentBlock,
    TechnicalAssessmentBlock,
)
from prophex_gateway.models.tasks import TaskCreateRequest, WorkflowConfig
from prophex_gateway.models.technical import (
    DerivativeMarketContext,
    DivergenceReading,
    IndicatorLineReading,
    IndicatorReading,
    MarketAnalysisSnapshot,
    MarketSnapshotCandle,
    MultiWindowStructure,
    NumericIndicator,
    RangeZone,
    StructureContext,
    TechnicalFacts,
)
from prophex_gateway.services.prompt_builder.prompt_builder_service import PromptBuilderService
from prophex_gateway.services.report.report_assembler_service import ReportAssemblerService
from prophex_gateway.services.technical import signal_event_service
from prophex_gateway.services.technical.signal_event_service import build_signal_events


def _num(
    value: str | None,
    direction: Literal["rising", "falling", "flat"] = "flat",
    previous: str | None = None,
) -> NumericIndicator:
    return NumericIndicator(
        value=value,
        previous=previous,
        direction=direction,
        available=value is not None,
    )


def _line(
    name: str,
    value: str | None,
    previous: str | None = None,
    price_vs_line: Literal["above", "below", "at", "unknown"] = "unknown",
) -> IndicatorLineReading:
    return IndicatorLineReading(
        name=name,
        value=value,
        previous=previous if previous is not None else value,
        direction="flat",
        available=value is not None,
        price_vs_line=price_vs_line,
    )


def _snapshot() -> MarketAnalysisSnapshot:
    candle = MarketSnapshotCandle(
        ts=datetime(2026, 8, 13, tzinfo=timezone.utc),
        open="100",
        high="101",
        low="99",
        close="100",
        volume="1000",
    )
    return MarketAnalysisSnapshot(symbol="BTCUSDT", timeframe="1d", candles=[candle])


def _bullish_facts() -> TechnicalFacts:
    zone = RangeZone(lower="95", upper="108")
    structure = MultiWindowStructure(
        window=60,
        role="near",
        support_zone=zone,
        resistance_zone=zone,
        range_position_pct="82.5",
        volatility_buffer="1.0",
        breakout_state="range_bound",
    )
    readings = [
        IndicatorReading(
            type="ema",
            params=[20, 50, 144, 169, 200],
            label="EMA(20,50,144,169,200)",
            group="trend",
            pane="main",
            available=True,
            lines=[
                _line("ema20", "99", price_vs_line="above"),
                _line("ema200", "96", price_vs_line="above"),
            ],
            state="stacked_up",
            bias="bullish",
            summary="EMA 多头排列",
        ),
        IndicatorReading(
            type="macd",
            params=[12, 26, 9],
            label="MACD(12,26,9)",
            group="oscillator",
            pane="sub",
            available=True,
            lines=[
                _line("macd_line", "1.2"),
                _line("macd_signal", "1.0"),
                _line("macd_histogram", "0.2"),
            ],
            bias="bullish",
            macd_zero_axis="above_zero",
            macd_cross_signal="bullish_cross",
            macd_histogram_state="expanding",
            summary="MACD 零上金叉",
        ),
        IndicatorReading(
            type="dmi",
            params=[14, 6],
            label="DMI(14,6)",
            group="trend",
            pane="sub",
            available=True,
            lines=[_line("adx", "28"), _line("plus_di", "30"), _line("minus_di", "15")],
            bias="bullish",
            adx_strength_state="strong",
            summary="ADX 趋势强",
        ),
        IndicatorReading(
            type="rsi",
            params=[14],
            label="RSI(14)",
            group="oscillator",
            pane="sub",
            available=True,
            lines=[_line("rsi", "72")],
            bias="bullish",
            rsi_zone_state="overbought",
            rsi_regime="bull_range",
            summary="RSI(14) 72 超买",
        ),
        IndicatorReading(
            type="kdj",
            params=[9, 3, 3],
            label="KDJ(9,3,3)",
            group="oscillator",
            pane="sub",
            available=True,
            lines=[_line("kdj_k", "85"), _line("kdj_d", "70"), _line("kdj_j", "95")],
            bias="bullish",
            summary="K>D",
        ),
        IndicatorReading(
            type="cci",
            params=[20],
            label="CCI(20)",
            group="oscillator",
            pane="sub",
            available=True,
            lines=[_line("cci", "140")],
            bias="bullish",
            summary="CCI>100",
        ),
        IndicatorReading(
            type="obv",
            params=[30],
            label="OBV(30)",
            group="volume",
            pane="sub",
            available=True,
            lines=[_line("obv", "1200", previous="1100"), _line("obv_window_ratio", "0.25")],
            bias="bullish",
            summary="OBV 上行",
        ),
    ]
    return TechnicalFacts(
        symbol="BTCUSDT",
        timeframe="1d",
        generated_at=datetime(2026, 8, 13, tzinfo=timezone.utc),
        price="100",
        atr=_num("2"),
        atr_pct=_num("0.02"),
        structure_context=StructureContext(
            state="K线重心逐步抬高，价格结构上升。",
            state_code="rising_structure",
            support_zone=zone,
            resistance_zone=zone,
        ),
        multi_window_structure=[structure],
        indicator_readings=readings,
        candle_signals=[],
    )


def _derivatives_context() -> DerivativeMarketContext:
    return DerivativeMarketContext(
        symbol="BTCUSDT",
        collected_at=datetime(2026, 8, 13, tzinfo=timezone.utc),
        funding_rate="0.0006",
        global_long_short_ratio="1.2",
        taker_buy_sell_ratio="1.1",
        taker_buy_sell_ratio_1h="1.31",
        taker_buy_sell_ratio_1h_window_percentile="92.0",
        global_long_short_ratio_window_percentile="97.0",
        sentiment_direction="bullish",
        sentiment_data_completeness=0.8,
    )


def _deterministic(
    trend_bias: str = "bullish",
    momentum_bias: str = "bullish",
    volume_confirmation: str = "confirmed",
    structure_state: str = "上升趋势结构上移",
) -> DeterministicAnalysisBundle:
    return DeterministicAnalysisBundle(
        technical_assessment=TechnicalAssessmentBlock(
            trend_bias=cast(Literal["bullish", "bearish", "neutral"], trend_bias),
            structure_state=structure_state,
            momentum_bias=cast(Literal["bullish", "bearish", "neutral"], momentum_bias),
            volume_confirmation=cast(
                Literal["confirmed", "unconfirmed", "mixed", "unavailable"], volume_confirmation
            ),
            volatility_regime="normal",
            breakout_validity="range_bound",
            data_quality="high",
        ),
        sentiment_assessment=SentimentAssessmentBlock(
            sentiment_bias="bullish",
            price_oi_state="new_longs",
            crowding_longs_risk="low",
            crowding_shorts_risk="low",
            flow_confirmation="confirmed_buying",
            data_quality="high",
        ),
    )


def test_signal_events_cover_trend_momentum_structure_volume_sentiment() -> None:
    events = build_signal_events(
        snapshot=_snapshot(),
        technical_facts=_bullish_facts(),
        derivatives_context=_derivatives_context(),
        deterministic_analysis=_deterministic(),
    )
    by_indicator = {event.indicator: event for event in events}

    assert by_indicator["ema_stack"].category == "trend"
    assert by_indicator["ema_stack"].direction == "bullish"
    assert by_indicator["price_vs_ema200"].direction == "bullish"
    assert by_indicator["trend_bias"].direction == "bullish"

    assert by_indicator["macd"].direction == "bullish"
    assert by_indicator["macd"].strength == "strong"
    # 多头上升趋势且无顶背离时，RSI >= 70 表示顺势强势延续而非矛盾看空
    assert by_indicator["rsi"].direction == "bullish"
    assert by_indicator["adx"].direction == "bullish"
    assert by_indicator["kdj"].direction == "bullish"
    assert by_indicator["cci"].direction == "bullish"

    assert by_indicator["structure_state"].direction == "bullish"
    assert by_indicator["range_position"].direction == "neutral"
    assert "全样本 1 根" in by_indicator["range_position"].basis

    assert by_indicator["obv"].direction == "bullish"
    assert by_indicator["volume_confirmation"].direction == "bullish"

    assert by_indicator["funding_rate"].direction == "bullish"
    assert by_indicator["taker_buy_sell_ratio_1h"].direction == "bullish"
    assert by_indicator["long_short_ratio"].direction == "bearish"
    assert by_indicator["sentiment_direction"].direction == "bullish"
    assert by_indicator["long_short_ratio"].strength is None
    assert by_indicator["sentiment_direction"].strength is None
    assert by_indicator["funding_rate"].strength == "strong"
    assert by_indicator["taker_buy_sell_ratio_1h"].strength == "strong"


def test_rsi_overbought_flips_to_bearish_mean_reversion_in_range_or_with_bearish_divergence() -> (
    None
):
    ranging_facts = _bullish_facts()
    ranging_facts.structure_context = ranging_facts.structure_context.model_copy(
        update={"state_code": "range", "state": "区间震荡"}
    )
    range_events = {
        ev.indicator: ev
        for ev in build_signal_events(
            snapshot=_snapshot(),
            technical_facts=ranging_facts,
            derivatives_context=_derivatives_context(),
            deterministic_analysis=_deterministic(),
        )
    }
    assert range_events["rsi"].direction == "bearish"

    diverging_facts = _bullish_facts()
    diverging_facts.divergence_readings = [
        DivergenceReading(
            kind="bearish_regular",
            indicator="rsi",
            pairing_mode="adjacent",
            swing_window=5,
            left_index=5,
            right_index=10,
            left_time=datetime(2026, 8, 12, tzinfo=timezone.utc),
            right_time=datetime(2026, 8, 13, tzinfo=timezone.utc),
            left_price="99",
            right_price="101",
            left_indicator="76",
            right_indicator="72",
            bars_since_right=2,
        )
    ]
    div_events = {
        ev.indicator: ev
        for ev in build_signal_events(
            snapshot=_snapshot(),
            technical_facts=diverging_facts,
            derivatives_context=_derivatives_context(),
            deterministic_analysis=_deterministic(),
        )
    }
    assert div_events["rsi"].direction == "bearish"


def test_english_signal_events_carry_english_basis_only() -> None:
    facts = _bullish_facts()
    facts.indicator_readings.extend(
        [
            IndicatorReading(
                type="superTrend",
                params=[10, 3],
                label="SUPERTREND(10,3)",
                group="trend",
                pane="main",
                available=True,
                lines=[_line("supertrend", "97", price_vs_line="above")],
                state="uptrend",
                bias="bullish",
                summary="SuperTrend uptrend",
            ),
            IndicatorReading(
                type="ichimoku",
                params=[9, 26, 52],
                label="ICHIMOKU(9,26,52)",
                group="trend",
                pane="main",
                available=True,
                lines=[_line("kijun", "98", price_vs_line="above")],
                state="above_bullish_cloud",
                bias="bullish",
                summary="Price above bullish cloud",
            ),
            IndicatorReading(
                type="cvd",
                params=[],
                label="CVD",
                group="volume",
                pane="sub",
                available=True,
                lines=[_line("cvd", "1200", previous="900")],
                state="bullish_divergence",
                bias="bullish",
                summary="CVD bullish divergence",
            ),
        ]
    )
    events = build_signal_events(
        snapshot=_snapshot(),
        technical_facts=facts,
        derivatives_context=_derivatives_context(),
        deterministic_analysis=_deterministic(),
        language="en-US",
    )

    leaked = [event.basis for event in events if re.search(r"[\u4e00-\u9fff]", event.basis)]
    assert leaked == []
    assert all(event.basis.strip() for event in events)
    by_indicator = {event.indicator: event.basis for event in events}
    assert by_indicator["price_vs_ema200"] == "Price above EMA200"
    assert "20>50>144>169>200" in by_indicator["ema_stack"]
    assert "12>144>169>200" not in by_indicator["ema_stack"]
    assert "_" not in by_indicator["supertrend"]
    assert "_" not in by_indicator["ichimoku"]
    assert "_" not in by_indicator["cvd"]


def _ema_stack_events(state: str) -> list[str]:
    facts = _bullish_facts()
    facts.indicator_readings = [
        item.model_copy(update={"state": state}) if item.type == "ema" else item
        for item in facts.indicator_readings
    ]
    events = build_signal_events(
        snapshot=_snapshot(),
        technical_facts=facts,
        derivatives_context=_derivatives_context(),
        deterministic_analysis=_deterministic(),
    )
    return [event.direction for event in events if event.indicator == "ema_stack"]


def test_ema_stack_signal_reads_the_structured_state_not_wording() -> None:
    assert _ema_stack_events("bullish_stack") == ["bullish"]
    assert _ema_stack_events("bearish_stack") == ["bearish"]
    assert _ema_stack_events("mixed_stack") == []


def test_signal_event_service_has_no_second_ema_stack_wording_parser() -> None:
    wording_parser = re.compile(r"[\"']多[头空]排列[\"']\s+in\s")
    services_root = Path(signal_event_service.__file__).parents[1]

    own_source = Path(signal_event_service.__file__).read_text(encoding="utf-8")
    assert not wording_parser.search(own_source)

    parsers = [
        path.relative_to(services_root).as_posix()
        for path in sorted(services_root.rglob("*.py"))
        if wording_parser.search(path.read_text(encoding="utf-8"))
    ]
    assert parsers == ["deterministic/trend_readings.py"]


def test_signal_events_skip_unactivated_and_missing_indicators_without_fabricating_neutral() -> (
    None
):
    facts = _bullish_facts()
    facts.indicator_readings = []
    context = DerivativeMarketContext(
        symbol="BTCUSDT",
        collected_at=datetime(2026, 8, 13, tzinfo=timezone.utc),
    )
    events = build_signal_events(
        snapshot=_snapshot(),
        technical_facts=facts,
        derivatives_context=context,
        deterministic_analysis=_deterministic(),
    )
    indicators = {event.indicator for event in events}
    assert indicators.isdisjoint(
        {"ema_stack", "price_vs_ema200", "macd", "rsi", "adx", "kdj", "cci", "obv"}
    )
    assert all(
        event.direction != "neutral" or event.indicator in {"structure_state", "range_position"}
        for event in events
    )


def _persona_result(
    persona: PersonaType,
    *,
    direction: Literal["long", "short", "neutral"] = "long",
    confidence: float = 0.6,
    key_points: list[tuple[str, str]] | None = None,
    risks: list[str] | None = None,
    summary_short: str | None = None,
    cited_asset_ids: list[str] | None = None,
    winner: Literal["long", "short", "neutral"] | None = None,
    selected_plan: str | None = None,
    reasoning: str | None = None,
) -> PersonaExecutionResult:
    points = [
        PersonaKeyPoint(point=point, evidence=evidence) for point, evidence in (key_points or [])
    ]
    pop = PersonaPop(
        persona=persona,
        analysis=PersonaPopAnalysis(
            direction=direction,
            confidence=confidence,
            key_points=points,
            risks=risks or [],
            cited_asset_ids=cited_asset_ids or [],
        ),
        summary_short=summary_short,
        winner=winner,
        selected_plan=selected_plan,
        reasoning=reasoning,
        generated_at=datetime(2026, 8, 13, tzinfo=timezone.utc),
    )
    validation = PopValidationResult(pop=pop)
    prompt = PromptBuildResult(
        persona=persona,
        market_facts=MarketFactsBlock(symbol="BTCUSDT", timeframe="1d", live_price="100"),
        deterministic_analysis=_deterministic(),
    )
    return PersonaExecutionResult(persona=persona, prompt=prompt, validation=validation)


def test_report_assembly_persona_views_collapse_debate_and_truncate() -> None:
    results = [
        _persona_result("Long", direction="short", confidence=0.4, summary_short="第一轮"),
        _persona_result("Technical", direction="long", confidence=0.8, summary_short="技术面多头"),
        _persona_result("Sentiment", direction="neutral", confidence=0.5, summary_short="情绪中性"),
        _persona_result(
            "Long",
            direction="long",
            confidence=0.9,
            summary_short="终局",
            key_points=[("p1", "e1"), ("p2", "e2"), ("p3", "e3"), ("p4", "e4")],
            risks=["r1", "r2", "r3", "r4"],
            cited_asset_ids=["a1", "a2"],
        ),
        _persona_result(
            "Short",
            direction="short",
            confidence=0.7,
            summary_short="短线偏空",
            key_points=[("s1", "e1")],
            risks=["r1"],
        ),
        _persona_result(
            "Judge",
            direction="long",
            confidence=0.6,
            summary_short="判决多头",
            winner="long",
            selected_plan="long_trend_continuation",
            reasoning="日线结构多头承接完整，空头反驳缺乏现货抛压配合。",
        ),
        _persona_result(
            "FinalReporter", direction="long", confidence=0.7, summary_short="最终报告"
        ),
        _persona_result("Evaluator", direction="neutral", confidence=0.0, summary_short="评估"),
    ]
    report = ReportAssemblerService().assemble(
        task_id="t1",
        symbol="BTCUSDT",
        persona_results=results,
        status="completed",
    )
    views = report.persona_views
    assert [view.persona for view in views] == [
        "Technical",
        "Sentiment",
        "Long",
        "Short",
        "Judge",
    ]
    long_view = next(view for view in views if view.persona == "Long")
    assert long_view.direction == "long"
    assert long_view.summary_short == "终局"
    assert len(long_view.key_points) == 3
    assert len(long_view.risks) == 3
    assert long_view.cited_asset_ids == ["a1", "a2"]
    short_view = next(view for view in views if view.persona == "Short")
    assert short_view.direction == "short"
    assert short_view.key_points[0].point == "s1"
    assert short_view.winner is None
    judge_view = next(view for view in views if view.persona == "Judge")
    assert judge_view.winner == "long"
    assert judge_view.selected_plan == "long_trend_continuation"
    assert judge_view.reasoning == "日线结构多头承接完整，空头反驳缺乏现货抛压配合。"


def test_prompt_metadata_reference_report_enabled_tracks_task_reference_report_id() -> None:
    service = PromptBuilderService()

    def build_with_reference(reference_report_id: str | None) -> PromptBuildResult:
        return service.build(
            PromptBuildRequest(
                persona="Technical",
                output_language="zh-CN",
                task=TaskCreateRequest(
                    symbol="BTCUSDT",
                    workflow=WorkflowConfig(core_steps=[]),
                    reference_report_id=reference_report_id,
                ),
                snapshot=_snapshot(),
                technical_facts=_bullish_facts(),
                deterministic_analysis=_deterministic(),
                derivatives_context=_derivatives_context(),
            )
        )

    bare = build_with_reference(None)
    assert bare.metadata["reference_report_enabled"] is False
    referenced = build_with_reference("rpt_prior_deal")
    assert referenced.metadata["reference_report_enabled"] is True


def test_prompt_states_how_many_closed_candles_the_analysis_used() -> None:
    service = PromptBuilderService()
    base = _snapshot()

    def render(candle_count: int, output_language: Literal["zh-CN", "en-US"] = "zh-CN") -> str:
        snapshot = base.model_copy(
            update={"candles": [base.candles[0].model_copy() for _ in range(candle_count)]}
        )
        result = service.build(
            PromptBuildRequest(
                persona="Technical",
                output_language=output_language,
                task=TaskCreateRequest(
                    symbol="BTCUSDT", workflow=WorkflowConfig(core_steps=["technical"])
                ),
                snapshot=snapshot,
                technical_facts=_bullish_facts(),
                deterministic_analysis=_deterministic(),
                derivatives_context=_derivatives_context(),
            )
        )
        return result.full_prompt

    three = render(3)
    assert "本次分析基于 3 根已收盘 K 线。" in three
    assert "本次分析基于 1 根已收盘 K 线。" not in three
    assert "本次分析基于 1 根已收盘 K 线。" in render(1)
    assert "This analysis is based on 2 closed candles." in render(2, output_language="en-US")


def test_range_unraised_structure_and_upper_neutral_rsi_are_not_inverted() -> None:
    facts = _bullish_facts()
    facts.structure_context = facts.structure_context.model_copy(
        update={
            "state_code": "range",
            "state": "摆动点不足且收盘重心未抬高，价格在区间内震荡。",
        }
    )
    facts.indicator_readings = [
        item.model_copy(
            update={
                "lines": [_line("rsi", "65")],
                "rsi_zone_state": "upper_neutral",
            }
        )
        if item.type == "rsi"
        else item
        for item in facts.indicator_readings
    ]
    events = build_signal_events(
        snapshot=_snapshot(),
        technical_facts=facts,
        derivatives_context=_derivatives_context(),
        deterministic_analysis=_deterministic(structure_state="摆动点不足且收盘重心未抬高"),
    )
    by_indicator = {event.indicator: event for event in events}
    assert by_indicator["structure_state"].direction == "neutral"
    assert by_indicator["rsi"].direction == "bullish"
