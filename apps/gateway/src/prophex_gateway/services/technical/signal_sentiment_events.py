"""衍生品情绪关键信号事件提取（从 `signal_event_service` 拆分以维持单模块职责清晰）。"""

from __future__ import annotations

from prophex_gateway.models.reports import (
    SignalDirection,
    SignalEvent,
)
from prophex_gateway.models.technical import DerivativeMarketContext
from prophex_gateway.services.market.market_sentiment import (
    CROWDING_HIGH_PCT,
    CROWDING_LOW_PCT,
    FLOW_HIGH_PCT,
    FLOW_LOW_PCT,
    PRICE_DEAD_BAND_PCT,
)
from prophex_gateway.services.technical import signal_copy


def _to_float(value: str | None) -> float | None:
    if value is None:
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def build_sentiment_signals(
    context: DerivativeMarketContext, timeframe: str, language: str
) -> list[SignalEvent]:
    return [
        *_funding_signal(context, timeframe, language),
        *_flow_signal(context, timeframe, language),
        *_crowding_signal(context, timeframe, language),
        *_coin_oi_regime_signal(context, timeframe, language),
        *_spot_perp_flow_signal(context, timeframe, language),
        *_direction_signal(context, timeframe, language),
    ]


def _funding_signal(
    context: DerivativeMarketContext, timeframe: str, language: str
) -> list[SignalEvent]:
    funding = _to_float(context.funding_rate)
    if funding is None or -0.00005 <= funding <= 0.00015:
        return []
    direction: SignalDirection = "bullish" if funding > 0 else "bearish"
    return [
        SignalEvent(
            indicator="funding_rate",
            category="sentiment",
            direction=direction,
            strength="strong" if abs(funding) >= 0.0005 else "moderate",
            value=context.funding_rate,
            basis=signal_copy.funding_basis(language, funding > 0),
            timeframe=timeframe,
        )
    ]


def _flow_signal(
    context: DerivativeMarketContext, timeframe: str, language: str
) -> list[SignalEvent]:
    flow_pct = _to_float(context.taker_buy_sell_ratio_1h_window_percentile)
    if flow_pct is None or (flow_pct < FLOW_HIGH_PCT and flow_pct > FLOW_LOW_PCT):
        return []
    direction: SignalDirection = "bullish" if flow_pct >= FLOW_HIGH_PCT else "bearish"
    return [
        SignalEvent(
            indicator="taker_buy_sell_ratio_1h",
            category="sentiment",
            direction=direction,
            strength="strong",
            value=context.taker_buy_sell_ratio_1h or context.taker_buy_sell_ratio,
            basis=signal_copy.flow_basis(language, flow_pct, direction == "bullish"),
            timeframe=timeframe,
        )
    ]


def _crowding_signal(
    context: DerivativeMarketContext, timeframe: str, language: str
) -> list[SignalEvent]:
    crowding_pct = _to_float(context.global_long_short_ratio_window_percentile)
    high = _to_float(context.crowding_high_pct) or CROWDING_HIGH_PCT
    low = _to_float(context.crowding_low_pct) or CROWDING_LOW_PCT
    crowding_state = context.crowding_state
    if crowding_state is None and crowding_pct is not None:
        if crowding_pct >= high:
            crowding_state = "crowded_longs"
        elif crowding_pct <= low:
            crowding_state = "crowded_shorts"
        else:
            crowding_state = "balanced"
    if crowding_state not in {"crowded_longs", "crowded_shorts"}:
        return []
    crowded_longs = crowding_state == "crowded_longs"
    return [
        SignalEvent(
            indicator="long_short_ratio",
            category="sentiment",
            direction="bearish" if crowded_longs else "bullish",
            strength=None,
            value=context.global_long_short_ratio,
            basis=signal_copy.crowding_basis(
                language,
                context.global_long_short_ratio,
                crowding_pct,
                high,
                low,
                context.crowding_volatility_regime or "",
                crowded_longs,
            ),
            timeframe=timeframe,
        )
    ]


def _parse_pct(raw: str | None) -> float | None:
    if raw is None:
        return None
    return _to_float(raw.strip().removesuffix("%"))


def _coin_oi_regime_signal(
    context: DerivativeMarketContext, timeframe: str, language: str
) -> list[SignalEvent]:
    regimes: list[tuple[str, str, float, float]] = []
    for horizon in ("1h", "4h"):
        coin_raw = context.coin_open_interest_horizons.get(horizon)
        price_raw = context.price_change_horizons.get(horizon)
        coin_chg = _parse_pct(coin_raw)
        price_chg = _parse_pct(price_raw)
        if (
            coin_chg is None
            or price_chg is None
            or abs(price_chg) < PRICE_DEAD_BAND_PCT
            or coin_chg == 0
        ):
            continue
        if price_chg > 0 and coin_chg > 0:
            state = "long_buildup"
        elif price_chg < 0 and coin_chg > 0:
            state = "short_buildup"
        elif price_chg > 0 and coin_chg < 0:
            state = "short_covering"
        else:
            state = "long_liquidation"
        regimes.append((horizon, state, price_chg, coin_chg))

    if not regimes:
        return []
    distinct_states = {item[1] for item in regimes}
    if len(distinct_states) != 1:
        return []
    horizon, state, price_chg, coin_chg = regimes[-1]
    bullish = state in {"long_buildup", "short_covering"}
    active_buildup = state in {"long_buildup", "short_buildup"}
    return [
        SignalEvent(
            indicator="coin_oi_regime",
            category="sentiment",
            direction="bullish" if bullish else "bearish",
            strength="strong" if active_buildup else "moderate",
            value=f"{coin_chg:+.2f}%",
            basis=signal_copy.coin_oi_regime_basis(language, state, horizon, price_chg, coin_chg),
            timeframe=timeframe,
        )
    ]


def _spot_perp_flow_signal(
    context: DerivativeMarketContext, timeframe: str, language: str
) -> list[SignalEvent]:
    spot_ctx = context.spot_perp_context
    if spot_ctx is None or not spot_ctx.spot_available:
        return []
    state = spot_ctx.flow_divergence_state
    mapping: dict[str, tuple[SignalDirection, str]] = {
        "spot_leading_buy": ("bullish", "strong"),
        "aligned_buy": ("bullish", "strong"),
        "spot_leading_sell": ("bearish", "strong"),
        "aligned_sell": ("bearish", "strong"),
        "perp_leverage_buy": ("bearish", "moderate"),
        "perp_leverage_sell": ("bullish", "moderate"),
    }
    if state not in mapping:
        return []
    direction, strength = mapping[state]
    return [
        SignalEvent(
            indicator="spot_perp_flow",
            category="sentiment",
            direction=direction,
            strength="strong" if strength == "strong" else "moderate",
            value=spot_ctx.taker_buy_spread,
            basis=signal_copy.spot_perp_flow_basis(
                language,
                state,
                spot_ctx.spot_taker_buy_ratio,
                spot_ctx.perp_taker_buy_ratio,
                spot_ctx.spot_to_perp_volume_ratio,
            ),
            timeframe=timeframe,
        )
    ]


def _direction_signal(
    context: DerivativeMarketContext, timeframe: str, language: str
) -> list[SignalEvent]:
    if context.sentiment_direction not in {"bullish", "bearish", "neutral"}:
        return []
    completeness = context.sentiment_data_completeness
    if completeness is None or completeness <= 0:
        return []
    return [
        SignalEvent(
            indicator="sentiment_direction",
            category="sentiment",
            direction=context.sentiment_direction,
            strength=None,
            value=None,
            basis=signal_copy.sentiment_direction_basis(
                language,
                context.sentiment_direction,
                context.sentiment_direction_capped,
            ),
            timeframe=timeframe,
        )
    ]
