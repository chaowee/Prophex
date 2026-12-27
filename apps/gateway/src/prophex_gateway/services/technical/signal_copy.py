"""Signal basis copy in the task's output language.

Static copy lives in `localization_text`; dynamic Chinese readings keep their
existing source-language summary as fallback while English uses the key table.
"""

from __future__ import annotations

import re
from collections.abc import Sequence
from typing import Any

from prophex_gateway.localization import localize, localize_or_fallback
from prophex_gateway.models.technical import IndicatorReading

_CJK_RE = re.compile(r"[\u3400-\u9fff]")


def ema_stack_basis(
    language: str,
    topology: str,
    fallback: str,
    *,
    label: str | None = None,
    params: Sequence[int | float] | None = None,
) -> str:
    name = label or "EMA"
    ordered = sorted(int(val) for val in params) if params else []
    if topology == "bullish":
        order_part = f" ({'>'.join(str(p) for p in ordered)})" if len(ordered) >= 2 else ""
        key = "technical.signal.ema_stack.bullish"
    elif topology == "bearish":
        order_part = f" ({'<'.join(str(p) for p in ordered)})" if len(ordered) >= 2 else ""
        key = "technical.signal.ema_stack.bearish"
    else:
        order_part = ""
        key = "technical.signal.ema_stack.mixed"
    return localize_or_fallback(
        key,
        language,
        fallback=fallback,
        name=name,
        order_part=order_part,
    )


def structure_basis(language: str, state_code: str, fallback: str) -> str:
    key = f"technical.signal.structure.{state_code}"
    return localize_or_fallback(key, language, fallback=fallback)


def deterministic_judgement(language: str) -> str:
    return localize("technical.signal.deterministic_judgement", language)


def price_vs_ema_basis(language: str, position: str, anchor_label: str = "EMA200") -> str:
    return localize(
        "technical.signal.price_vs_ema",
        language,
        pos=localize(f"technical.signal.pos.{position}", language),
        anchor=anchor_label,
    )


def macd_cross_basis(language: str, cross: str, *, counter_zero_axis: bool = False) -> str:
    if counter_zero_axis:
        key = (
            "technical.signal.macd.counter_golden"
            if cross == "bullish_cross"
            else "technical.signal.macd.counter_death"
        )
    else:
        key = (
            "technical.signal.macd.golden"
            if cross == "bullish_cross"
            else "technical.signal.macd.death"
        )
    return localize(key, language)


def macd_histogram_basis(language: str, positive: bool) -> str:
    key = (
        "technical.signal.macd.hist_positive" if positive else "technical.signal.macd.hist_negative"
    )
    return localize(key, language)


def adx_basis(language: str, very_strong: bool, bullish: bool) -> str:
    return localize(
        "technical.signal.adx.basis",
        language,
        strength=localize(
            "technical.signal.adx.strength_high"
            if very_strong
            else "technical.signal.adx.strength_moderate",
            language,
        ),
        direction=localize(
            "technical.signal.adx.direction_bullish"
            if bullish
            else "technical.signal.adx.direction_bearish",
            language,
        ),
    )


def adx_weak_basis(language: str) -> str:
    return localize("technical.signal.adx.weak", language)


def rsi_zone_basis(language: str, zone: str) -> str:
    return localize(f"technical.signal.rsi.{zone}", language)


def indicator_reading_basis(
    language: str,
    key: str,
    **params: Any,
) -> str:
    return localize(key, language, **params)


def trailing_trend_signal_basis(language: str, reading: IndicatorReading) -> str:
    if reading.summary and not _CJK_RE.search(reading.summary):
        return reading.summary
    state_labels = {
        "bullish_trend",
        "bearish_trend",
        "above_cloud",
        "below_cloud",
        "inside_cloud",
    }
    if reading.state in state_labels:
        desc = localize(f"technical.signal.trailing.state.{reading.state}", language)
    else:
        desc = localize(
            "technical.signal.trailing.state.default",
            language,
            bias=reading.bias,
        )
    if reading.bars_since_event is not None:
        unit_key = "singular" if reading.bars_since_event == 1 else "plural"
        return localize_or_fallback(
            "technical.signal.trailing.summary_duration",
            language,
            fallback=reading.summary or "",
            label=reading.label,
            desc=desc,
            bars=reading.bars_since_event,
            unit=localize(f"technical.signal.duration_unit.{unit_key}", language),
        )
    return localize_or_fallback(
        "technical.signal.trailing.summary",
        language,
        fallback=reading.summary or "",
        label=reading.label,
        desc=desc,
    )


def cvd_signal_basis(language: str, reading: IndicatorReading, ratio_value: str | None) -> str:
    if reading.summary and not _CJK_RE.search(reading.summary):
        return reading.summary
    state_labels = {
        "aggressive_buying",
        "aggressive_selling",
        "bullish_absorption",
        "bearish_absorption",
        "balanced",
    }
    desc = (
        localize(f"technical.signal.cvd.state.{reading.state}", language)
        if reading.state in state_labels
        else reading.bias
    )
    if ratio_value:
        return localize_or_fallback(
            "technical.signal.cvd.summary_ratio",
            language,
            fallback=reading.summary or "",
            ratio=ratio_value,
            desc=desc,
        )
    return localize_or_fallback(
        "technical.signal.cvd.summary",
        language,
        fallback=reading.summary or "",
        desc=desc,
    )


def kdj_basis(language: str, relation: str) -> str:
    return localize(f"technical.signal.kdj.{relation}", language)


def cci_basis(language: str, zone: str) -> str:
    return localize(f"technical.signal.cci.{zone}", language)


def range_position_basis(language: str, count: int, position: str) -> str:
    return localize("technical.signal.range.prefix", language, count=count) + localize(
        f"technical.signal.range.pos.{position}", language
    )


def obv_basis(language: str, rising: bool) -> str:
    key = "technical.signal.obv.rising" if rising else "technical.signal.obv.falling"
    return localize(key, language)


def volume_confirmation_basis(language: str, bullish: bool) -> str:
    direction = localize(
        "technical.signal.direction.bullish" if bullish else "technical.signal.direction.bearish",
        language,
    )
    return localize(
        "technical.signal.volume_confirmation",
        language,
        direction=direction,
    )


def funding_basis(language: str, positive: bool) -> str:
    key = (
        "technical.signal.funding.longs_pay" if positive else "technical.signal.funding.shorts_pay"
    )
    return localize(key, language)


def flow_basis(language: str, percentile: float, bullish: bool) -> str:
    side = localize(
        "technical.signal.flow.side_buy" if bullish else "technical.signal.flow.side_sell",
        language,
    )
    return localize(
        "technical.signal.flow.basis",
        language,
        percentile=percentile,
        side=side,
    )


def crowding_basis(
    language: str,
    ratio: str | None,
    percentile: float | None,
    high: float,
    low: float,
    regime: str,
    crowded_longs: bool,
) -> str:
    percentile_text = "?" if percentile is None else f"{percentile:.0f}"
    regime_key = regime if regime in {"high", "normal", "low"} else "unknown"
    side = localize(
        "technical.signal.crowding.side_longs"
        if crowded_longs
        else "technical.signal.crowding.side_shorts",
        language,
    )
    return localize(
        "technical.signal.crowding.basis",
        language,
        ratio=ratio,
        percentile=percentile_text,
        regime=localize(f"technical.signal.crowding.regime.{regime_key}", language),
        high=high,
        low=low,
        side=side,
    )


def direction_label(language: str, direction: str) -> str:
    return localize(f"technical.signal.direction.{direction}", language, fallback=direction)


def sentiment_direction_basis(language: str, direction: str, capped: bool) -> str:
    suffix = localize("technical.signal.sentiment_direction_cap", language) if capped else ""
    return localize(
        "technical.signal.sentiment_direction",
        language,
        direction=direction_label(language, direction),
        suffix=suffix,
    )


def coin_oi_regime_basis(
    language: str, state: str, horizon: str, price_chg: float, coin_chg: float
) -> str:
    label = localize(f"technical.signal.oi.state.{state}", language, fallback=state)
    return localize(
        "technical.signal.oi.basis",
        language,
        horizon=horizon,
        coin_chg=coin_chg,
        price_chg=price_chg,
        label=label,
    )


def spot_perp_flow_basis(
    language: str,
    state: str,
    spot_ratio: str | None,
    perp_ratio: str | None,
    vol_ratio: str | None,
) -> str:
    vol_note = (
        localize("technical.signal.spot_perp.vol_note", language, vol=vol_ratio)
        if vol_ratio
        else ""
    )
    desc = localize(f"technical.signal.spot_perp.state.{state}", language, fallback=state)
    return localize(
        "technical.signal.spot_perp.basis",
        language,
        spot=spot_ratio or "--",
        perp=perp_ratio or "--",
        vol_note=vol_note,
        desc=desc,
    )
