"""当前窗口关键读数信号提取服务。

严格根据本次激活的 `indicator_readings`、客观价格结构与跨周期衍生品数据产出信号，
未选中的指标绝不生成信号；同时对 RSI 极值区分顺势强动量与震荡/背离回归，消除趋势中的矛盾信号。
"""

from __future__ import annotations

from typing import Final, cast

from prophex_gateway.contracts.generated import (
    DirectionalBias,
    SignalStrength,
)
from prophex_gateway.models.prompting import DeterministicAnalysisBundle, TechnicalAssessmentBlock
from prophex_gateway.models.reports import SignalEvent
from prophex_gateway.models.technical import (
    DerivativeMarketContext,
    MarketAnalysisSnapshot,
    TechnicalFacts,
)
from prophex_gateway.services.infra.value_parsing import parse_float
from prophex_gateway.services.market.forming_bar import build_forming_bar_context
from prophex_gateway.services.technical import signal_copy
from prophex_gateway.services.technical.signal_indicator_events import (
    TrendSignalState,
    _signal,
    momentum_reading_signals,
    trend_reading_signals,
)
from prophex_gateway.services.technical.signal_sentiment_events import build_sentiment_signals

_BULLISH_STATE_MARKERS = ("上移", "抬高", "上升", "多头", "rising", "higher", "bullish", "breakout")
_BEARISH_STATE_MARKERS = (
    "下移",
    "压低",
    "下降",
    "空头",
    "falling",
    "lower",
    "bearish",
    "breakdown",
)

SIGNAL_INDICATOR_IDS: Final[tuple[str, ...]] = (
    "ema_stack",
    "price_vs_ema200",
    "vwap",
    "boll",
    "kc",
    "supertrend",
    "ichimoku",
    "sar",
    "trend_bias",
    "macd",
    "adx",
    "rsi",
    "stoch_rsi",
    "mfi",
    "kdj",
    "cci",
    "structure_state",
    "range_position",
    "intrabar_regime_shock",
    "cvd",
    "obv",
    "volume_confirmation",
    "funding_rate",
    "taker_buy_sell_ratio_1h",
    "long_short_ratio",
    "coin_oi_regime",
    "spot_perp_flow",
    "sentiment_direction",
)


def build_signal_events(
    *,
    snapshot: MarketAnalysisSnapshot,
    technical_facts: TechnicalFacts,
    derivatives_context: DerivativeMarketContext | None,
    deterministic_analysis: DeterministicAnalysisBundle,
    language: str = "zh-CN",
) -> list[SignalEvent]:
    events: list[SignalEvent] = []
    timeframe = snapshot.timeframe
    structure = technical_facts.structure_context
    assessment = deterministic_analysis.technical_assessment

    # --- trend ---
    events.extend(_trend_indicator_signals(technical_facts, timeframe, language))
    if assessment.trend_bias in {"bullish", "bearish", "neutral"}:
        strength: SignalStrength = (
            "strong"
            if assessment.trend_bias == assessment.momentum_bias
            and assessment.trend_bias != "neutral"
            else "moderate"
        )
        events.append(
            _signal(
                indicator="trend_bias",
                category="trend",
                direction=assessment.trend_bias,
                strength=strength,
                value=None,
                basis=signal_copy.deterministic_judgement(language),
                timeframe=timeframe,
            )
        )

    # --- momentum ---
    events.extend(_momentum_indicator_signals(technical_facts, assessment, timeframe, language))

    # --- structure ---
    structure_state = structure.state or assessment.structure_state
    if structure_state:
        events.append(
            _signal(
                indicator="structure_state",
                category="structure",
                direction=_state_direction(
                    structure_state, structure.state_code if structure.state else None
                ),
                strength="moderate",
                value=None,
                basis=signal_copy.structure_basis(language, structure.state_code, structure_state),
                timeframe=timeframe,
            )
        )
    events.extend(
        _range_position_signals(snapshot, technical_facts, assessment, timeframe, language)
    )
    forming_ctx = build_forming_bar_context(
        snapshot, technical_facts=technical_facts, language=language
    )
    if forming_ctx is not None and forming_ctx.shock_alert:
        shock_dir: DirectionalBias = (
            "bullish"
            if forming_ctx.shock_direction == "bullish"
            else "bearish"
            if forming_ctx.shock_direction == "bearish"
            else "neutral"
        )
        events.append(
            _signal(
                indicator="intrabar_regime_shock",
                category="structure",
                direction=shock_dir,
                strength="strong",
                value=(
                    f"{forming_ctx.intrabar_change_pct} ({forming_ctx.deviation_from_last_close_atr} ATR)"
                    if forming_ctx.deviation_from_last_close_atr
                    else forming_ctx.intrabar_change_pct
                ),
                basis=forming_ctx.shock_summary or forming_ctx.intrabar_change_pct,
                timeframe=timeframe,
            )
        )

    # --- volume ---
    events.extend(_volume_signals(technical_facts, assessment, timeframe, language))

    # --- sentiment ---
    if derivatives_context is not None:
        events.extend(_sentiment_signals(derivatives_context, timeframe, language))

    return events


def _trend_indicator_signals(
    facts: TechnicalFacts, timeframe: str, language: str
) -> list[SignalEvent]:
    state = TrendSignalState()
    events: list[SignalEvent] = []
    for reading in facts.indicator_readings:
        if not reading.available:
            continue
        events.extend(trend_reading_signals(reading, facts, state, timeframe, language))
    return events


def _momentum_indicator_signals(
    facts: TechnicalFacts,
    assessment: TechnicalAssessmentBlock,
    timeframe: str,
    language: str,
) -> list[SignalEvent]:
    events: list[SignalEvent] = []
    for reading in facts.indicator_readings:
        if not reading.available:
            continue
        events.extend(momentum_reading_signals(reading, facts, assessment, timeframe, language))
    return events


def _state_direction(state: str, state_code: str | None = None) -> DirectionalBias:
    if state_code in {"rising_structure", "breakout_attempt"}:
        return "bullish"
    if state_code in {"falling_structure", "breakdown_attempt"}:
        return "bearish"
    if state_code in {"range", "compression", "transition"}:
        return "neutral"
    sanitized = (
        state.lower()
        .replace("未抬高", "")
        .replace("未上移", "")
        .replace("未下移", "")
        .replace("未降低", "")
        .replace("not rising", "")
        .replace("not falling", "")
    )
    if any(marker in sanitized for marker in _BULLISH_STATE_MARKERS):
        return "bullish"
    if any(marker in sanitized for marker in _BEARISH_STATE_MARKERS):
        return "bearish"
    return "neutral"


def _range_position_signals(
    snapshot: MarketAnalysisSnapshot,
    facts: TechnicalFacts,
    assessment: TechnicalAssessmentBlock,
    timeframe: str,
    language: str,
) -> list[SignalEvent]:
    events: list[SignalEvent] = []
    if not snapshot.candles:
        return events
    highs = [parse_float(candle.high) for candle in snapshot.candles]
    lows = [parse_float(candle.low) for candle in snapshot.candles]
    close = parse_float(snapshot.candles[-1].close)
    usable_highs = [value for value in highs if value is not None]
    usable_lows = [value for value in lows if value is not None]
    if close is None or not usable_highs or not usable_lows:
        return events
    period_high = max(usable_highs)
    period_low = min(usable_lows)
    range_size = period_high - period_low
    if range_size <= 0:
        return events
    pct = (close - period_low) / range_size * 100
    in_range_regime = facts.structure_context.state_code in {"range", "compression"}
    trending = not in_range_regime and assessment.trend_bias in {"bullish", "bearish"}
    if pct >= 70:
        direction: DirectionalBias = "neutral" if trending else "bearish"
        position = "high_trend" if trending else "high"
        strength: SignalStrength = "moderate" if trending else "strong"
    elif pct <= 30:
        direction = "neutral" if trending else "bullish"
        position = "low_trend" if trending else "low"
        strength = "moderate" if trending else "strong"
    else:
        direction = "neutral"
        position = "middle"
        strength = "moderate"
    events.append(
        _signal(
            indicator="range_position",
            category="structure",
            direction=direction,
            strength=strength,
            value=f"{pct:.1f}%",
            basis=signal_copy.range_position_basis(language, len(snapshot.candles), position),
            timeframe=timeframe,
        )
    )
    return events


def _volume_signals(
    facts: TechnicalFacts,
    assessment: TechnicalAssessmentBlock,
    timeframe: str,
    language: str,
) -> list[SignalEvent]:
    events: list[SignalEvent] = []
    cvd_r = facts.find_reading("cvd")
    if cvd_r is not None and cvd_r.available and cvd_r.bias in {"bullish", "bearish"}:
        ratio_line = cvd_r.line("cvd_window_ratio")
        events.append(
            _signal(
                indicator="cvd",
                category="volume",
                direction=cast(DirectionalBias, cvd_r.bias),
                strength="strong" if "absorption" in cvd_r.state else "moderate",
                value=ratio_line.value if ratio_line else None,
                basis=signal_copy.cvd_signal_basis(
                    language,
                    cvd_r,
                    ratio_line.value if ratio_line else None,
                ),
                timeframe=timeframe,
            )
        )
    obv_r = facts.find_reading("obv")
    if obv_r is not None and obv_r.available and obv_r.lines:
        obv_line = obv_r.lines[0]
        cur_v = parse_float(obv_line.value)
        prev_v = parse_float(obv_line.previous)
        if cur_v is not None and prev_v is not None and cur_v != prev_v:
            events.append(
                _signal(
                    indicator="obv",
                    category="volume",
                    direction="bullish" if cur_v > prev_v else "bearish",
                    strength="moderate",
                    value=obv_line.value,
                    basis=signal_copy.obv_basis(language, cur_v > prev_v),
                    timeframe=timeframe,
                )
            )
    if assessment.volume_confirmation == "confirmed" and assessment.trend_bias in {
        "bullish",
        "bearish",
    }:
        events.append(
            _signal(
                indicator="volume_confirmation",
                category="volume",
                direction=assessment.trend_bias,
                strength="strong",
                value=None,
                basis=signal_copy.volume_confirmation_basis(
                    language, assessment.trend_bias == "bullish"
                ),
                timeframe=timeframe,
            )
        )
    return events


def _sentiment_signals(
    context: DerivativeMarketContext, timeframe: str, language: str
) -> list[SignalEvent]:
    return build_sentiment_signals(context, timeframe, language)
