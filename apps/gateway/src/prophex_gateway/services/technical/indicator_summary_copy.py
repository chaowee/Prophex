"""技术结构与指标读数的双语文案。

中文与英文均由 `localization_text` 的统一键表提供，调用方只传输出语言。
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence

from prophex_gateway.localization import localize


def structure_insufficient_copy(output_language: str = "zh-CN") -> str:
    return localize("technical.structure.insufficient", output_language)


def structure_state_copy(
    kind: str,
    *,
    swing_window: int = 5,
    output_language: str = "zh-CN",
) -> str:
    span = localize(
        "technical.structure.swing_span",
        output_language,
        swing_window=swing_window,
    )
    return localize(
        f"technical.structure.state.{kind}",
        output_language,
        span=span,
    )


def rsi_zone_copy(value: float, period: int, output_language: str = "zh-CN") -> str:
    if value >= 80:
        zone = "extreme_high"
    elif value >= 70:
        zone = "high"
    elif value <= 20:
        zone = "extreme_low"
    elif value <= 30:
        zone = "low"
    elif value >= 60:
        zone = "upper_neutral"
    elif value <= 40:
        zone = "lower_neutral"
    else:
        zone = "neutral"
    return localize(
        f"technical.rsi.zone.{zone}",
        output_language,
        period=period,
        value=value,
    )


def adx_strength_copy(value: float, output_language: str = "zh-CN") -> str:
    if value < 20:
        band = "under20"
    elif value < 25:
        band = "20_25"
    elif value < 40:
        band = "25_40"
    elif value < 60:
        band = "40_60"
    else:
        band = "over60"
    return localize(
        f"technical.adx.{band}",
        output_language,
        value=value,
    )


def bollinger_bandwidth_copy(state: str, output_language: str = "zh-CN") -> str:
    if state not in {"squeeze", "contracting", "expanding", "normal"}:
        return localize("technical.boll.bandwidth.unknown", output_language)
    return localize(f"technical.boll.bandwidth.{state}", output_language)


def bollinger_position_copy(pos: str, output_language: str = "zh-CN") -> str:
    if pos not in {"above_upper", "below_lower", "upper_half", "lower_half", "at_mid"}:
        return localize("technical.boll.position.unknown", output_language)
    return localize(f"technical.boll.position.{pos}", output_language)


def ema_ma_summary(
    label: str,
    *,
    avail: bool,
    state: str,
    extra: Mapping[str, object],
    output_language: str = "zh-CN",
) -> str:
    if not avail:
        return localize("technical.ema.unavailable", output_language, label=label)
    order_key = (
        "stacked_up"
        if state == "stacked_up"
        else "stacked_down"
        if state == "stacked_down"
        else "mixed"
    )
    order = localize(f"technical.ema.order.{order_key}", output_language)
    channel = ""
    if "channel_pair" in extra:
        channel_state = extra.get("channel_state")
        pos_key = (
            "above"
            if channel_state == "above_channel"
            else "below"
            if channel_state == "below_channel"
            else "inside"
        )
        channel = localize(
            "technical.ema.channel_suffix",
            output_language,
            pair=extra["channel_pair"],
            pos=localize(f"technical.channel_pos.{pos_key}", output_language),
            bounds=extra.get("channel_bounds"),
        )
    return localize(
        "technical.ema.summary",
        output_language,
        label=label,
        order=order,
        channel=channel,
    )


def channel_summary(
    kind: str,
    label: str,
    *,
    avail: bool,
    pos_pct: float | None = None,
    c_state: str = "",
    c_bias: str = "",
    boll_pos: str | None = None,
    bw_summary: str | None = None,
    output_language: str = "zh-CN",
) -> str:
    if not avail:
        return localize("technical.channel.unavailable", output_language, label=label)
    if kind == "boll":
        return localize(
            "technical.channel.boll",
            output_language,
            label=label,
            boll_pos=boll_pos,
            bw_summary=bw_summary,
        )
    zone_key = (
        "above_upper"
        if c_state == "above_upper"
        else "below_lower"
        if c_state == "below_lower"
        else "bullish"
        if c_bias == "bullish"
        else "bearish"
    )
    return localize(
        "technical.channel.summary",
        output_language,
        label=label,
        pos_pct=pos_pct,
        zone=localize(f"technical.channel.zone.{zone_key}", output_language),
    )


def ichimoku_summary(
    label: str,
    *,
    avail: bool,
    i_state: str,
    p1: int,
    fut_bias: str,
    output_language: str = "zh-CN",
) -> str:
    if not avail:
        return localize("technical.ichimoku.unavailable", output_language, label=label)
    pos_key = (
        "above" if i_state == "above_cloud" else "below" if i_state == "below_cloud" else "inside"
    )
    fut_key = "bullish" if fut_bias == "bullish" else "bearish" if fut_bias == "bearish" else "flat"
    return localize(
        "technical.ichimoku.summary",
        output_language,
        label=label,
        pos=localize(f"technical.ichimoku.cloud_pos.{pos_key}", output_language),
        p1=p1,
        fut=localize(f"technical.ichimoku.future.{fut_key}", output_language),
    )


def trailing_trend_summary(
    label: str,
    *,
    avail: bool,
    cur_dir: int | None,
    flip_bars: int | None,
    output_language: str = "zh-CN",
) -> str:
    if not avail:
        return localize("technical.trailing.unavailable", output_language, label=label)
    base_key = "bullish" if cur_dir == 1 else "bearish"
    suffix = ""
    if flip_bars is not None:
        suffix_key = "singular" if flip_bars == 1 else "plural"
        suffix = localize(
            f"technical.trailing.suffix.{suffix_key}",
            output_language,
            bars=flip_bars,
        )
    return localize(
        "technical.trailing.summary",
        output_language,
        label=label,
        base=localize(f"technical.trailing.base.{base_key}", output_language),
        suffix=suffix,
    )


def macd_summary(
    label: str,
    *,
    avail: bool,
    zero_axis: str,
    bias: str,
    hist_state: str,
    output_language: str = "zh-CN",
) -> str:
    if not avail:
        return localize("technical.macd.unavailable", output_language, label=label)
    axis_key = (
        "above_zero"
        if zero_axis == "above_zero"
        else "below_zero"
        if zero_axis == "below_zero"
        else "near_zero"
    )
    side_key = "bullish" if bias == "bullish" else "bearish" if bias == "bearish" else "neutral"
    return localize(
        "technical.macd.summary",
        output_language,
        label=label,
        axis=localize(f"technical.macd.axis.{axis_key}", output_language),
        side=localize(f"technical.macd.side.{side_key}", output_language),
        hist=hist_state,
    )


def flow_ratio_summary(
    label: str,
    *,
    avail: bool,
    ratio_win: int,
    cur_ratio: float | None,
    bias: str,
    state: str,
    output_language: str = "zh-CN",
) -> str:
    if not avail or cur_ratio is None:
        return localize("technical.flow.unavailable", output_language, label=label)
    side_key = "bullish" if bias == "bullish" else "bearish" if bias == "bearish" else "balanced"
    abs_note = (
        localize("technical.flow.absorption", output_language) if "absorption" in state else ""
    )
    return localize(
        "technical.flow.summary",
        output_language,
        label=label,
        ratio_win=ratio_win,
        cur_ratio=cur_ratio,
        side=localize(f"technical.flow.side.{side_key}", output_language),
        abs_note=abs_note,
    )


def generic_indicator_summary(
    label: str,
    *,
    avail: bool,
    summary_parts: Sequence[str],
    output_language: str = "zh-CN",
) -> str:
    if avail:
        return localize(
            "technical.generic.available",
            output_language,
            label=label,
            parts=", ".join(summary_parts),
        )
    return localize("technical.generic.unavailable", output_language, label=label)


def ttm_squeeze_suffix(*, squeeze_on: bool, output_language: str = "zh-CN") -> str:
    key = "technical.ttm.active" if squeeze_on else "technical.ttm.released"
    return localize(key, output_language)
