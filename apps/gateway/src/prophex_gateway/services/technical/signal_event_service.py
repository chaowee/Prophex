"""当前窗口关键读数信号提取服务。

严格根据本次激活的 `indicator_readings`、客观价格结构与跨周期衍生品数据产出信号，
未选中的指标绝不生成信号；同时对 RSI 极值区分顺势强动量与震荡/背离回归，消除趋势中的矛盾信号。
"""

from __future__ import annotations

from typing import Final, cast

from prophex_gateway.models.prompting import DeterministicAnalysisBundle, TechnicalAssessmentBlock
from prophex_gateway.models.reports import (
    SignalCategory,
    SignalDirection,
    SignalEvent,
    SignalStrength,
)
from prophex_gateway.models.technical import (
    DerivativeMarketContext,
    IndicatorReading,
    MarketAnalysisSnapshot,
    TechnicalFacts,
)
from prophex_gateway.services.market.forming_bar import build_forming_bar_context
from prophex_gateway.services.technical import signal_copy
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


def _to_float(value: str | None) -> float | None:
    if value is None:
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _signal(
    *,
    indicator: str,
    category: SignalCategory,
    direction: SignalDirection,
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
        shock_dir: SignalDirection = (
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
    events: list[SignalEvent] = []
    stack_emitted = False
    anchor_emitted = False

    for reading in facts.indicator_readings:
        if not reading.available:
            continue
        if reading.type in {"ema", "ma"}:
            stack_order = (
                "stacked_up"
                if reading.state in {"stacked_up", "bullish_stack"}
                or (
                    reading.state not in {"mixed", "mixed_stack", "stacked_down", "bearish_stack"}
                    and reading.fan is not None
                    and reading.fan.available
                    and reading.fan.order == "stacked_up"
                )
                else "stacked_down"
                if reading.state in {"stacked_down", "bearish_stack"}
                or (
                    reading.state not in {"mixed", "mixed_stack", "stacked_up", "bullish_stack"}
                    and reading.fan is not None
                    and reading.fan.available
                    and reading.fan.order == "stacked_down"
                )
                else None
            )
            if not stack_emitted and stack_order is not None:
                topo = "bullish" if stack_order == "stacked_up" else "bearish"
                events.append(
                    _signal(
                        indicator="ema_stack",
                        category="trend",
                        direction=cast(SignalDirection, topo),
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
                )
                stack_emitted = True
            if not anchor_emitted and reading.lines:
                anchor_line = reading.line("ema200") or reading.lines[-1]
                pos = anchor_line.price_vs_line
                if pos in {"above", "below", "at"} and anchor_line.available:
                    direction = cast(
                        SignalDirection,
                        {"above": "bullish", "below": "bearish", "at": "neutral"}[pos],
                    )
                    dist_val = (
                        f"{float(anchor_line.distance_pct):+.2f}%"
                        if anchor_line.distance_pct is not None
                        else facts.price
                    )
                    events.append(
                        _signal(
                            indicator="price_vs_ema200",
                            category="trend",
                            direction=direction,
                            strength="moderate",
                            value=dist_val,
                            basis=signal_copy.price_vs_ema_basis(
                                language, pos, anchor_line.name.upper()
                            ),
                            timeframe=timeframe,
                        )
                    )
                    anchor_emitted = True
        elif reading.type == "vwap" and reading.lines:
            mid = reading.line("vwap_mid")
            if mid and mid.distance_pct is not None and reading.bias in {"bullish", "bearish"}:
                events.append(
                    _signal(
                        indicator="vwap",
                        category="trend",
                        direction=cast(SignalDirection, reading.bias),
                        strength="moderate",
                        value=f"{float(mid.distance_pct):+.2f}%",
                        basis=signal_copy.indicator_reading_basis(
                            language,
                            "现价位于滚动 VWAP 上方"
                            if reading.bias == "bullish"
                            else "现价位于滚动 VWAP 下方",
                            "Price sits above rolling VWAP"
                            if reading.bias == "bullish"
                            else "Price sits below rolling VWAP",
                        ),
                        timeframe=timeframe,
                    )
                )
        elif reading.type in {"boll", "kc"}:
            if reading.squeeze_on:
                is_ttm = reading.extra.get("ttm_squeeze") is True
                events.append(
                    _signal(
                        indicator=reading.type,
                        category="trend",
                        direction="neutral",
                        strength="strong" if is_ttm else "moderate",
                        value=str(reading.extra.get("bandwidth_ratio") or "") or None,
                        basis=signal_copy.indicator_reading_basis(
                            language,
                            "TTM 挤压蓄势（BOLL 收进 KC 通道内）"
                            if is_ttm
                            else "通道带宽极窄挤压蓄势",
                            "TTM squeeze active (Bollinger inside Keltner)"
                            if is_ttm
                            else "Channel bandwidth compressed in a squeeze",
                        ),
                        timeframe=timeframe,
                    )
                )
            elif reading.state in {"above_upper", "below_lower"}:
                up_break = reading.state == "above_upper"
                events.append(
                    _signal(
                        indicator=reading.type,
                        category="trend",
                        direction="bullish" if up_break else "bearish",
                        strength="moderate",
                        value=None,
                        basis=signal_copy.indicator_reading_basis(
                            language,
                            "突破通道上轨" if up_break else "跌破通道下轨",
                            "Price broke above upper band"
                            if up_break
                            else "Price broke below lower band",
                        ),
                        timeframe=timeframe,
                    )
                )
        elif reading.type in {"superTrend", "ichimoku", "sar"} and reading.bias in {
            "bullish",
            "bearish",
        }:
            ind_id = "supertrend" if reading.type == "superTrend" else reading.type
            events.append(
                _signal(
                    indicator=ind_id,
                    category="trend",
                    direction=cast(SignalDirection, reading.bias),
                    strength="strong" if reading.type == "superTrend" else "moderate",
                    value=reading.lines[0].value if reading.lines else None,
                    basis=signal_copy.trailing_trend_signal_basis(language, reading),
                    timeframe=timeframe,
                )
            )
    return events


def _has_recent_opposing_divergence(facts: TechnicalFacts, trend_bias: str) -> bool:
    opposed_kind = "bearish_regular" if trend_bias == "bullish" else "bullish_regular"
    return any(
        item.kind == opposed_kind and item.bars_since_right <= 15
        for item in facts.divergence_readings
    )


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
        if reading.type == "macd":
            events.extend(_macd_signal(reading, timeframe, language))
        elif reading.type == "dmi":
            events.extend(_adx_signal(reading, timeframe, language))
        elif reading.type == "rsi":
            events.extend(_rsi_signal(reading, facts, assessment, timeframe, language))
        elif reading.type == "stochRsi" and len(reading.lines) >= 2:
            k_val = _to_float(reading.lines[0].value)
            d_val = _to_float(reading.lines[1].value)
            if k_val is not None and d_val is not None and k_val != d_val:
                bull = k_val > d_val
                events.append(
                    _signal(
                        indicator="stoch_rsi",
                        category="momentum",
                        direction="bullish" if bull else "bearish",
                        strength="strong" if (k_val >= 80 or k_val <= 20) else "moderate",
                        value=reading.lines[0].value,
                        basis=signal_copy.indicator_reading_basis(
                            language,
                            "StochRSI K 高于 D" if bull else "StochRSI K 低于 D",
                            "StochRSI K above D" if bull else "StochRSI K below D",
                        ),
                        timeframe=timeframe,
                    )
                )
        elif reading.type == "mfi" and reading.lines:
            mfi_val = _to_float(reading.lines[0].value)
            if mfi_val is not None:
                m_dir: SignalDirection = (
                    "bullish" if mfi_val >= 55 else "bearish" if mfi_val <= 45 else "neutral"
                )
                events.append(
                    _signal(
                        indicator="mfi",
                        category="momentum",
                        direction=m_dir,
                        strength="strong" if (mfi_val >= 80 or mfi_val <= 20) else "moderate",
                        value=reading.lines[0].value,
                        basis=signal_copy.indicator_reading_basis(
                            language,
                            f"资金流量 MFI={reading.lines[0].value}",
                            f"Money Flow Index MFI={reading.lines[0].value}",
                        ),
                        timeframe=timeframe,
                    )
                )
        elif reading.type == "kdj" and len(reading.lines) >= 2:
            k = _to_float(reading.lines[0].value)
            d = _to_float(reading.lines[1].value)
            if k is not None and d is not None:
                direction: SignalDirection = (
                    "bullish" if k > d else "bearish" if k < d else "neutral"
                )
                strength: SignalStrength = (
                    "strong" if k != d and (k >= 80 or k <= 20) else "moderate"
                )
                events.append(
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
                )
        elif reading.type == "cci" and reading.lines:
            cci = _to_float(reading.lines[0].value)
            if cci is not None:
                c_dir: SignalDirection = (
                    "bullish" if cci > 100 else "bearish" if cci < -100 else "neutral"
                )
                c_str: SignalStrength = "strong" if abs(cci) > 100 else "moderate"
                events.append(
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
                )
    return events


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
    histogram = _to_float(hist_line.value)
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
                direction=cast(SignalDirection, reading.bias),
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
            direction: SignalDirection = "bullish"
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


def _state_direction(state: str, state_code: str | None = None) -> SignalDirection:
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
    highs = [_to_float(candle.high) for candle in snapshot.candles]
    lows = [_to_float(candle.low) for candle in snapshot.candles]
    close = _to_float(snapshot.candles[-1].close)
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
        direction: SignalDirection = "neutral" if trending else "bearish"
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
                direction=cast(SignalDirection, cvd_r.bias),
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
        cur_v = _to_float(obv_line.value)
        prev_v = _to_float(obv_line.previous)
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
