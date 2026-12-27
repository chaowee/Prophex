"""趋势与动量指标关键信号事件提取（从 `signal_event_service` 拆分以维持单模块职责清晰）。"""

from __future__ import annotations

from dataclasses import dataclass
from typing import cast

from prophex_gateway.contracts.generated import (
    DirectionalBias,
    SignalCategory,
    SignalStrength,
)
from prophex_gateway.models.prompting import TechnicalAssessmentBlock
from prophex_gateway.models.reports import SignalEvent
from prophex_gateway.models.technical import IndicatorReading, TechnicalFacts
from prophex_gateway.services.infra.value_parsing import parse_float
from prophex_gateway.services.technical import signal_copy


def _signal(
    *,
    indicator: str,
    category: SignalCategory,
    direction: DirectionalBias,
    strength: SignalStrength | None,
    value: str | None,
    basis: str,
    timeframe: str,
) -> SignalEvent:
    return SignalEvent(
        indicator=indicator,
        category=category,
        direction=direction,
        strength=strength,
        value=value,
        basis=basis,
        timeframe=timeframe,
    )


@dataclass
class TrendSignalState:
    stack_emitted: bool = False
    anchor_emitted: bool = False


def trend_reading_signals(
    reading: IndicatorReading,
    facts: TechnicalFacts,
    state: TrendSignalState,
    timeframe: str,
    language: str,
) -> list[SignalEvent]:
    if reading.type in {"ema", "ma"}:
        return _ema_reading_signals(reading, facts, state, timeframe, language)
    if reading.type == "vwap" and reading.lines:
        return _vwap_signal(reading, timeframe, language)
    if reading.type in {"boll", "kc"}:
        return _channel_signal(reading, timeframe, language)
    if reading.type in {"superTrend", "ichimoku", "sar"} and reading.bias in {
        "bullish",
        "bearish",
    }:
        return _trailing_trend_signal(reading, timeframe, language)
    return []


def _ema_reading_signals(
    reading: IndicatorReading,
    facts: TechnicalFacts,
    state: TrendSignalState,
    timeframe: str,
    language: str,
) -> list[SignalEvent]:
    events: list[SignalEvent] = []
    stack_order = _ema_stack_order(reading)
    if not state.stack_emitted and stack_order is not None:
        events.append(_ema_stack_signal(reading, stack_order, timeframe, language))
        state.stack_emitted = True
    if not state.anchor_emitted and reading.lines:
        anchor = _ema_anchor_signal(reading, facts, timeframe, language)
        if anchor is not None:
            events.append(anchor)
            state.anchor_emitted = True
    return events


def _ema_stack_order(reading: IndicatorReading) -> str | None:
    state = reading.state
    fan = reading.fan
    if state in {"stacked_up", "bullish_stack"}:
        return "stacked_up"
    if state in {"stacked_down", "bearish_stack"}:
        return "stacked_down"
    if (
        state not in {"mixed", "mixed_stack", "stacked_down", "bearish_stack"}
        and fan is not None
        and fan.available
        and fan.order == "stacked_up"
    ):
        return "stacked_up"
    if (
        state not in {"mixed", "mixed_stack", "stacked_up", "bullish_stack"}
        and fan is not None
        and fan.available
        and fan.order == "stacked_down"
    ):
        return "stacked_down"
    return None


def _ema_stack_signal(
    reading: IndicatorReading, stack_order: str, timeframe: str, language: str
) -> SignalEvent:
    topo = "bullish" if stack_order == "stacked_up" else "bearish"
    return _signal(
        indicator="ema_stack",
        category="trend",
        direction=cast(DirectionalBias, topo),
        strength="strong",
        value=None,
        basis=signal_copy.ema_stack_basis(
            language,
            topo,
            reading.summary,
            label=reading.label,
            params=reading.params,
        ),
        timeframe=timeframe,
    )


def _ema_anchor_signal(
    reading: IndicatorReading,
    facts: TechnicalFacts,
    timeframe: str,
    language: str,
) -> SignalEvent | None:
    anchor_line = reading.line("ema200") or reading.lines[-1]
    pos = anchor_line.price_vs_line
    if pos not in {"above", "below", "at"} or not anchor_line.available:
        return None
    direction = cast(
        DirectionalBias,
        {"above": "bullish", "below": "bearish", "at": "neutral"}[pos],
    )
    dist_val = (
        f"{float(anchor_line.distance_pct):+.2f}%"
        if anchor_line.distance_pct is not None
        else facts.price
    )
    return _signal(
        indicator="price_vs_ema200",
        category="trend",
        direction=direction,
        strength="moderate",
        value=dist_val,
        basis=signal_copy.price_vs_ema_basis(language, pos, anchor_line.name.upper()),
        timeframe=timeframe,
    )


def _vwap_signal(reading: IndicatorReading, timeframe: str, language: str) -> list[SignalEvent]:
    mid = reading.line("vwap_mid")
    if mid is None or mid.distance_pct is None or reading.bias not in {"bullish", "bearish"}:
        return []
    return [
        _signal(
            indicator="vwap",
            category="trend",
            direction=cast(DirectionalBias, reading.bias),
            strength="moderate",
            value=f"{float(mid.distance_pct):+.2f}%",
            basis=signal_copy.indicator_reading_basis(
                language,
                "technical.signal.vwap.above"
                if reading.bias == "bullish"
                else "technical.signal.vwap.below",
            ),
            timeframe=timeframe,
        )
    ]


def _channel_signal(reading: IndicatorReading, timeframe: str, language: str) -> list[SignalEvent]:
    if reading.squeeze_on:
        is_ttm = reading.extra.get("ttm_squeeze") is True
        return [
            _signal(
                indicator=reading.type,
                category="trend",
                direction="neutral",
                strength="strong" if is_ttm else "moderate",
                value=str(reading.extra.get("bandwidth_ratio") or "") or None,
                basis=signal_copy.indicator_reading_basis(
                    language,
                    "technical.signal.channel.ttm_squeeze"
                    if is_ttm
                    else "technical.signal.channel.squeeze",
                ),
                timeframe=timeframe,
            )
        ]
    if reading.state in {"above_upper", "below_lower"}:
        up_break = reading.state == "above_upper"
        return [
            _signal(
                indicator=reading.type,
                category="trend",
                direction="bullish" if up_break else "bearish",
                strength="moderate",
                value=None,
                basis=signal_copy.indicator_reading_basis(
                    language,
                    "technical.signal.channel.above_upper"
                    if up_break
                    else "technical.signal.channel.below_lower",
                ),
                timeframe=timeframe,
            )
        ]
    return []


def _trailing_trend_signal(
    reading: IndicatorReading, timeframe: str, language: str
) -> list[SignalEvent]:
    ind_id = "supertrend" if reading.type == "superTrend" else reading.type
    return [
        _signal(
            indicator=ind_id,
            category="trend",
            direction=cast(DirectionalBias, reading.bias),
            strength="strong" if reading.type == "superTrend" else "moderate",
            value=reading.lines[0].value if reading.lines else None,
            basis=signal_copy.trailing_trend_signal_basis(language, reading),
            timeframe=timeframe,
        )
    ]


def momentum_reading_signals(
    reading: IndicatorReading,
    facts: TechnicalFacts,
    assessment: TechnicalAssessmentBlock,
    timeframe: str,
    language: str,
) -> list[SignalEvent]:
    if reading.type == "macd":
        return _macd_signal(reading, timeframe, language)
    if reading.type == "dmi":
        return _adx_signal(reading, timeframe, language)
    if reading.type == "rsi":
        return _rsi_signal(reading, facts, assessment, timeframe, language)
    if reading.type == "stochRsi" and len(reading.lines) >= 2:
        return _stoch_rsi_signal(reading, timeframe, language)
    if reading.type == "mfi" and reading.lines:
        return _mfi_signal(reading, timeframe, language)
    if reading.type == "kdj" and len(reading.lines) >= 2:
        return _kdj_signal(reading, timeframe, language)
    if reading.type == "cci" and reading.lines:
        return _cci_signal(reading, timeframe, language)
    return []


def _stoch_rsi_signal(
    reading: IndicatorReading, timeframe: str, language: str
) -> list[SignalEvent]:
    k_val = parse_float(reading.lines[0].value)
    d_val = parse_float(reading.lines[1].value)
    if k_val is None or d_val is None or k_val == d_val:
        return []
    bull = k_val > d_val
    return [
        _signal(
            indicator="stoch_rsi",
            category="momentum",
            direction="bullish" if bull else "bearish",
            strength="strong" if (k_val >= 80 or k_val <= 20) else "moderate",
            value=reading.lines[0].value,
            basis=signal_copy.indicator_reading_basis(
                language,
                "technical.signal.stoch_rsi.above" if bull else "technical.signal.stoch_rsi.below",
            ),
            timeframe=timeframe,
        )
    ]


def _mfi_signal(reading: IndicatorReading, timeframe: str, language: str) -> list[SignalEvent]:
    mfi_val = parse_float(reading.lines[0].value)
    if mfi_val is None:
        return []
    m_dir: DirectionalBias = (
        "bullish" if mfi_val >= 55 else "bearish" if mfi_val <= 45 else "neutral"
    )
    return [
        _signal(
            indicator="mfi",
            category="momentum",
            direction=m_dir,
            strength="strong" if (mfi_val >= 80 or mfi_val <= 20) else "moderate",
            value=reading.lines[0].value,
            basis=signal_copy.indicator_reading_basis(
                language,
                "technical.signal.mfi",
                value=reading.lines[0].value,
            ),
            timeframe=timeframe,
        )
    ]


def _kdj_signal(reading: IndicatorReading, timeframe: str, language: str) -> list[SignalEvent]:
    k = parse_float(reading.lines[0].value)
    d = parse_float(reading.lines[1].value)
    if k is None or d is None:
        return []
    direction: DirectionalBias = "bullish" if k > d else "bearish" if k < d else "neutral"
    strength: SignalStrength = "strong" if k != d and (k >= 80 or k <= 20) else "moderate"
    return [
        _signal(
            indicator="kdj",
            category="momentum",
            direction=direction,
            strength=strength,
            value=reading.lines[0].value,
            basis=signal_copy.kdj_basis(
                language,
                "above" if k > d else "below" if k < d else "equal",
            ),
            timeframe=timeframe,
        )
    ]


def _cci_signal(reading: IndicatorReading, timeframe: str, language: str) -> list[SignalEvent]:
    cci = parse_float(reading.lines[0].value)
    if cci is None:
        return []
    c_dir: DirectionalBias = "bullish" if cci > 100 else "bearish" if cci < -100 else "neutral"
    c_str: SignalStrength = "strong" if abs(cci) > 100 else "moderate"
    return [
        _signal(
            indicator="cci",
            category="momentum",
            direction=c_dir,
            strength=c_str,
            value=reading.lines[0].value,
            basis=signal_copy.cci_basis(
                language,
                "above" if cci > 100 else "below" if cci < -100 else "inside",
            ),
            timeframe=timeframe,
        )
    ]


def _has_recent_opposing_divergence(facts: TechnicalFacts, trend_bias: str) -> bool:
    opposed_kind = "bearish_regular" if trend_bias == "bullish" else "bullish_regular"
    return any(
        item.kind == opposed_kind and item.bars_since_right <= 15
        for item in facts.divergence_readings
    )


def _macd_signal(reading: IndicatorReading, timeframe: str, language: str) -> list[SignalEvent]:
    cross = reading.macd_cross_signal
    if cross in {"bullish_cross", "bearish_cross"}:
        counter_zero_axis = (
            cross == "bullish_cross" and reading.macd_zero_axis == "below_zero"
        ) or (cross == "bearish_cross" and reading.macd_zero_axis == "above_zero")
        return [
            _signal(
                indicator="macd",
                category="momentum",
                direction="bullish" if cross == "bullish_cross" else "bearish",
                strength="weak" if counter_zero_axis else "strong",
                value=None,
                basis=signal_copy.macd_cross_basis(
                    language, cross, counter_zero_axis=counter_zero_axis
                ),
                timeframe=timeframe,
            )
        ]
    hist_line = reading.line("macd_histogram")
    if hist_line is None or not hist_line.value:
        return []
    histogram = parse_float(hist_line.value)
    if histogram is None or histogram == 0:
        return []
    return [
        _signal(
            indicator="macd",
            category="momentum",
            direction="bullish" if histogram > 0 else "bearish",
            strength="moderate",
            value=hist_line.value,
            basis=signal_copy.macd_histogram_basis(language, histogram > 0),
            timeframe=timeframe,
        )
    ]


def _adx_signal(reading: IndicatorReading, timeframe: str, language: str) -> list[SignalEvent]:
    adx_line = reading.line("adx")
    adx_val = adx_line.value if adx_line else None
    if reading.adx_strength_state in {"strong", "very_strong"} and reading.bias in {
        "bullish",
        "bearish",
    }:
        return [
            _signal(
                indicator="adx",
                category="momentum",
                direction=cast(DirectionalBias, reading.bias),
                strength="strong",
                value=adx_val,
                basis=signal_copy.adx_basis(
                    language,
                    reading.adx_strength_state == "very_strong",
                    reading.bias == "bullish",
                ),
                timeframe=timeframe,
            )
        ]
    if reading.adx_strength_state in {"range_like", "building"}:
        return [
            _signal(
                indicator="adx",
                category="momentum",
                direction="neutral",
                strength="weak",
                value=adx_val,
                basis=signal_copy.adx_weak_basis(language),
                timeframe=timeframe,
            )
        ]
    return []


def _rsi_signal(
    reading: IndicatorReading,
    facts: TechnicalFacts,
    assessment: TechnicalAssessmentBlock,
    timeframe: str,
    language: str,
) -> list[SignalEvent]:
    if not reading.lines or not reading.lines[0].value:
        return []
    rsi_zone = reading.rsi_zone_state or "unknown"
    in_range_regime = facts.structure_context.state_code in {"range", "compression"}

    if rsi_zone == "overbought":
        if (
            assessment.trend_bias == "bullish"
            and not in_range_regime
            and not _has_recent_opposing_divergence(facts, "bullish")
        ):
            direction: DirectionalBias = "bullish"
            basis_key = "overbought_trend"
        else:
            direction = "bearish"
            basis_key = "overbought"
        strength: SignalStrength = "strong"
    elif rsi_zone == "oversold":
        if (
            assessment.trend_bias == "bearish"
            and not in_range_regime
            and not _has_recent_opposing_divergence(facts, "bearish")
        ):
            direction = "bearish"
            basis_key = "oversold_trend"
        else:
            direction = "bullish"
            basis_key = "oversold"
        strength = "strong"
    elif rsi_zone in {"upper_neutral", "lower_neutral", "mid_neutral"}:
        direction = (
            "bullish"
            if rsi_zone == "upper_neutral"
            else "bearish"
            if rsi_zone == "lower_neutral"
            else "neutral"
        )
        basis_key = rsi_zone
        strength = "moderate"
    else:
        return []

    return [
        _signal(
            indicator="rsi",
            category="momentum",
            direction=direction,
            strength=strength,
            value=reading.lines[0].value,
            basis=signal_copy.rsi_zone_basis(language, basis_key),
            timeframe=timeframe,
        )
    ]
