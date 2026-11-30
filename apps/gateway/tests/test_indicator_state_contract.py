"""指标状态的机器可读契约：判定只认结构化枚举状态，不认展示文案。"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

from prophex_gateway.models.prompting import TechnicalAssessmentBlock
from prophex_gateway.models.technical import (
    AdxStrength,
    BollingerBandwidthState,
    IndicatorLineReading,
    IndicatorReading,
    MarketAnalysisSnapshot,
    MarketSnapshotCandle,
    NumericIndicator,
    RangeZone,
    RsiZone,
    StructureContext,
    StructureState,
    TechnicalFacts,
)
from prophex_gateway.services.deterministic.assessments import technical_assessment
from prophex_gateway.services.technical.signal_event_service import (
    _momentum_indicator_signals,  # noqa: SLF001
)
from prophex_gateway.services.technical.technical_analysis_service import TechnicalAnalysisService

_TS = datetime(2026, 8, 13, tzinfo=timezone.utc)
_PROSE = "同一段文案，与任何判定无关"


def _missing() -> NumericIndicator:
    return NumericIndicator(value=None, previous=None, direction="flat", available=False)


def _zone() -> RangeZone:
    return RangeZone(lower="95", upper="105")


def _line(name: str, value: str | None) -> IndicatorLineReading:
    return IndicatorLineReading(
        name=name,
        value=value,
        previous=value,
        direction="flat",
        available=value is not None,
    )


def _momentum_readings(
    *,
    rsi_zone_state: RsiZone = "mid_neutral",
    adx_strength_state: AdxStrength = "unknown",
    prose: str = _PROSE,
) -> list[IndicatorReading]:
    return [
        IndicatorReading(
            type="macd",
            params=[12, 26, 9],
            label="MACD(12,26,9)",
            group="oscillator",
            pane="sub",
            available=True,
            lines=[
                _line("macd_line", "0"),
                _line("macd_signal", "0"),
                _line("macd_histogram", "0"),
            ],
            macd_zero_axis="unknown",
            macd_cross_signal="none",
            macd_histogram_state="flat",
            summary=prose,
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
            adx_strength_state=adx_strength_state,
            summary=prose,
        ),
        IndicatorReading(
            type="rsi",
            params=[14],
            label="RSI(14)",
            group="oscillator",
            pane="sub",
            available=True,
            lines=[_line("rsi", "72")],
            rsi_zone_state=rsi_zone_state,
            rsi_regime="neutral_range",
            summary=prose,
        ),
    ]


def _facts(
    *,
    state_code: StructureState = "range",
    bandwidth_state: BollingerBandwidthState = "unknown",
    squeeze_on: bool | None = None,
    momentum: list[IndicatorReading] | None = None,
    prose: str = _PROSE,
) -> TechnicalFacts:
    ema_r = IndicatorReading(
        type="ema",
        params=[20, 50, 144, 169, 200],
        label="EMA(20,50,144,169,200)",
        group="trend",
        pane="main",
        available=True,
        lines=[_line("ema20", "100"), _line("ema200", "98")],
        state="stacked_up",
        bias="bullish",
        summary=prose,
    )
    boll_r = IndicatorReading(
        type="boll",
        params=[20, 2],
        label="BOLL(20,2)",
        group="trend",
        pane="main",
        available=bandwidth_state != "unknown" or squeeze_on is not None,
        lines=[_line("bb_mid", "100"), _line("bb_upper", "105"), _line("bb_lower", "95")],
        bandwidth_state=bandwidth_state,
        squeeze_on=squeeze_on,
        summary=prose,
    )
    return TechnicalFacts(
        symbol="BTCUSDT",
        timeframe="1h",
        generated_at=_TS,
        price="100",
        atr=_missing(),
        atr_pct=_missing(),
        structure_context=StructureContext(
            state=prose, state_code=state_code, support_zone=_zone(), resistance_zone=_zone()
        ),
        indicator_readings=[
            ema_r,
            boll_r,
            *(momentum if momentum is not None else _momentum_readings(prose=prose)),
        ],
        candle_signals=[],
    )


def _snapshot(closes: list[float] | None = None) -> MarketAnalysisSnapshot:
    values = closes if closes is not None else [100.0, 101.0, 102.0]
    return MarketAnalysisSnapshot(
        symbol="BTCUSDT",
        timeframe="1h",
        candles=[
            MarketSnapshotCandle(
                ts=_TS + timedelta(hours=index),
                open=str(price),
                high=str(price + 1),
                low=str(price - 1),
                close=str(price),
                volume="1000",
            )
            for index, price in enumerate(values)
        ],
    )


def _assessment(facts: TechnicalFacts) -> TechnicalAssessmentBlock:
    return technical_assessment(
        snapshot=_snapshot(), technical_facts=facts, reference_technical_facts=[]
    )


def test_breakout_validity_follows_the_state_code_not_the_display() -> None:
    assessment = _assessment(_facts(state_code="breakout_attempt"))

    assert assessment.breakout_validity in {"attempt_only", "confirmed_breakout"}
    assert assessment.breakout_validity != "unclear"


def test_a_ranging_market_is_now_range_bound_rather_than_unclear() -> None:
    assessment = _assessment(_facts(state_code="range"))

    assert assessment.breakout_validity == "range_bound"


def test_compression_state_and_ttm_squeeze_reach_volatility_regime() -> None:
    assert _assessment(_facts(state_code="compression")).volatility_regime == "compressed"
    assert (
        _assessment(_facts(state_code="range", squeeze_on=True)).volatility_regime == "compressed"
    )


def test_expanding_bandwidth_is_read_from_the_structured_indicator_reading() -> None:
    assessment = _assessment(_facts(state_code="range", bandwidth_state="expanding"))

    assert assessment.volatility_regime == "expanded"


def test_rewording_the_display_changes_no_conclusion() -> None:
    def judgment(facts: TechnicalFacts) -> dict[str, object]:
        dumped = _assessment(facts).model_dump()
        dumped.pop("structure_state")
        tc = dumped.get("trend_context")
        if isinstance(tc, dict):
            tc.pop("active_indicators", None)
            ema_block = tc.get("ema_stack")
            if isinstance(ema_block, dict):
                ema_block.pop("description", None)
            mom_block = tc.get("momentum_indicators")
            if isinstance(mom_block, dict) and isinstance(mom_block.get("adx"), dict):
                mom_block["adx"].pop("description", None)
        return dumped

    range_bound = _facts(state_code="range")
    assert judgment(_facts(state_code="range", prose="另一套措辞，同样只说震荡。")) == judgment(
        range_bound
    )
    assert judgment(_facts(state_code="compression")) != judgment(range_bound)


def test_adx_and_rsi_events_are_emitted_from_production_shaped_facts() -> None:
    facts = _facts(
        momentum=_momentum_readings(rsi_zone_state="overbought", adx_strength_state="strong")
    )
    assessment = _assessment(facts)
    indicators = {
        event.indicator for event in _momentum_indicator_signals(facts, assessment, "1h", "zh-CN")
    }

    assert {"adx", "rsi"} <= indicators


def test_a_range_like_adx_emits_the_weak_event_instead_of_silence() -> None:
    facts = _facts(momentum=_momentum_readings(adx_strength_state="range_like"))
    assessment = _assessment(facts)
    events = [
        event
        for event in _momentum_indicator_signals(facts, assessment, "1h", "zh-CN")
        if event.indicator == "adx"
    ]

    assert [event.strength for event in events] == ["weak"]
    assert all(_PROSE not in event.basis for event in events)


def test_a_neutral_rsi_zone_still_produces_no_fabricated_signal() -> None:
    facts = _facts(
        momentum=_momentum_readings(rsi_zone_state="unknown", adx_strength_state="unknown")
    )
    assessment = _assessment(facts)
    rsi_events = [
        event
        for event in _momentum_indicator_signals(facts, assessment, "1h", "zh-CN")
        if event.indicator == "rsi"
    ]

    assert rsi_events == []


def test_macd_zero_axis_describes_the_line_not_the_histogram() -> None:
    facts = TechnicalAnalysisService().compute(
        _snapshot([float(100 - index) for index in range(60)])
    )
    macd_r = facts.find_reading("macd")

    assert macd_r is not None
    macd_line = macd_r.line("macd_line")
    assert macd_line is not None and macd_line.value is not None
    assert float(macd_line.value) < 0.0
    assert macd_r.macd_zero_axis == "below_zero"
