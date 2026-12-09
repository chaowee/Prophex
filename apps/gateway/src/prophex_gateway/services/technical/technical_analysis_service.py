"""统一技术面事实计算服务。

分为两层：
1. **客观价格与风控底座**（恒在、流派中立）：参考收盘价、内部止损标尺 `ATR(14)` 与 `ATR%`、
   抗插针多窗口支撑阻力区间、交替摆动链（`HH/HL/LH/LL`）与末根 9 项 K 线形态。
2. **统一参数化指标层**：严格按本次冻结的 `IndicatorSpec` 列表计算结构化读数与同源参数常规背离；
   传空列表即代表纯裸 K（价格行为）模式，绝不暗地计算未选中的指标。
"""

from __future__ import annotations

from collections.abc import Sequence
from datetime import datetime, timezone

from prophex_gateway._utils import safe_float
from prophex_gateway.models.technical import (
    PRESET_INDICATOR_SPECS,
    CandleSignal,
    IndicatorMode,
    IndicatorSpec,
    MarketAnalysisSnapshot,
    MultiWindowStructure,
    PriceVsAverage,
    RangeZone,
    StructureContext,
    StructureRole,
    StructureState,
    TechnicalFacts,
    _missing_numeric_indicator,
)
from prophex_gateway.services.deterministic.pivots import alternating_chain
from prophex_gateway.services.infra.price_metrics import atr_to_price_ratio, reference_range
from prophex_gateway.services.market.market_levels import volume_profile_zones
from prophex_gateway.services.technical.candle_signals import SIGNAL_NAMES, candle_signals_at
from prophex_gateway.services.technical.divergence import divergence_readings
from prophex_gateway.services.technical.indicator_semantics import evaluate_indicators
from prophex_gateway.services.technical.indicator_semantics_overlays import price_vs_level
from prophex_gateway.services.technical.indicator_summary_copy import (
    structure_insufficient_copy,
    structure_state_copy,
)
from prophex_gateway.services.technical.indicators import (
    _atr,
    _format_number,
    _numeric_indicator,
    _stddev,
)
from prophex_gateway.services.technical.swing_view import window_swings
from prophex_gateway.services.technical.swing_window import (
    DEFAULT_WINDOW,
    window_for_timeframe,
)


class TechnicalAnalysisService:
    def compute(
        self,
        snapshot: MarketAnalysisSnapshot,
        swing_window: int | None = None,
        *,
        indicators: Sequence[IndicatorSpec] | None = None,
        indicator_mode: IndicatorMode = "preset",
        output_language: str = "zh-CN",
    ) -> TechnicalFacts:
        structure_window = swing_window or window_for_timeframe(DEFAULT_WINDOW, snapshot.timeframe)
        effective_specs: Sequence[IndicatorSpec] = (
            indicators
            if indicators is not None
            else (() if indicator_mode == "custom" else PRESET_INDICATOR_SPECS)
        )
        if not snapshot.candles:
            empty_zone = RangeZone(lower="0.0000", upper="0.0000")
            return TechnicalFacts(
                symbol=snapshot.symbol,
                timeframe=snapshot.timeframe,
                generated_at=datetime.now(timezone.utc),
                indicator_mode=indicator_mode,
                price="0.0000",
                atr=_missing_numeric_indicator(),
                atr_pct=_missing_numeric_indicator(),
                structure_context=StructureContext(
                    state=structure_insufficient_copy(output_language),
                    state_code="unknown",
                    swing_window=structure_window,
                    support_zone=empty_zone,
                    resistance_zone=empty_zone,
                ),
                multi_window_structure=[],
                indicator_readings=[],
                divergence_readings=[],
                candle_signals=self._candle_signals(snapshot),
            )

        opens = [float(candle.open) for candle in snapshot.candles]
        highs = [float(candle.high) for candle in snapshot.candles]
        lows = [float(candle.low) for candle in snapshot.candles]
        closes = [float(candle.close) for candle in snapshot.candles]
        volumes = [float(candle.volume) for candle in snapshot.candles]
        taker_buys = [safe_float(candle.taker_buy_base_volume) for candle in snapshot.candles]

        atr_series = _atr(highs, lows, closes)
        atr_pct_values = [
            atr_to_price_ratio(atr_val, close_val)
            for atr_val, close_val in zip(atr_series, closes, strict=True)
        ]

        multi_window_structure = self._multi_window_structure(highs, lows, closes, atr_series)
        primary_window = next((item for item in multi_window_structure if item.window == 20), None)
        poc_wall_price = volume_profile_zones(
            snapshot.candles, reference_range(snapshot.candles)
        ).poc_wall_price
        structure_context = self._structure_context(
            highs,
            lows,
            closes,
            atr_series,
            primary_window,
            structure_window,
            poc_wall_price=poc_wall_price,
            output_language=output_language,
        )

        readings, divergence_series = evaluate_indicators(
            effective_specs,
            opens=opens,
            highs=highs,
            lows=lows,
            closes=closes,
            volumes=volumes,
            taker_buy_volumes=taker_buys,
            atr_series=atr_series,
            output_language=output_language,
        )
        divergences = divergence_readings(
            snapshot.candles,
            highs,
            lows,
            divergence_series,
            window=structure_window,
        )

        return TechnicalFacts(
            symbol=snapshot.symbol,
            timeframe=snapshot.timeframe,
            generated_at=snapshot.candles[-1].ts,
            indicator_mode=indicator_mode,
            price=_format_number(closes[-1]) or "0.0000",
            atr=_numeric_indicator(atr_series),
            atr_pct=_numeric_indicator(atr_pct_values),
            structure_context=structure_context,
            multi_window_structure=multi_window_structure,
            indicator_readings=readings,
            divergence_readings=divergences,
            candle_signals=self._candle_signals(snapshot),
        )

    @staticmethod
    def _midpoint(highs: list[float], lows: list[float], period: int) -> list[float | None]:
        result: list[float | None] = []
        for index in range(len(highs)):
            if index + 1 < period:
                result.append(None)
                continue
            window_high = max(highs[index + 1 - period : index + 1])
            window_low = min(lows[index + 1 - period : index + 1])
            result.append((window_high + window_low) / 2)
        return result

    @staticmethod
    def _price_vs_average(
        price: float | None,
        average_value: float | None,
        tolerance_fraction: float = 1e-9,
    ) -> PriceVsAverage:
        return price_vs_level(price, average_value, tolerance_fraction)

    @staticmethod
    def _range_zone(
        window_highs: list[float],
        window_lows: list[float],
        atr: float | None,
        window_closes: list[float] | None = None,
    ) -> tuple[RangeZone, RangeZone]:
        """一段窗口的抗插针支撑/阻力带。

        外沿保留窗口真实影线极值（供止损放在扫损针外侧），内沿在单根清算长影超出常规带宽时向收盘实体簇收敛，
        但将区域最大厚度限制在 `2.0 × ATR` 以内，防止极端插针把观察区拉离真实密集成交带或撑爆止损带。
        """
        period_high = max(window_highs)
        period_low = min(window_lows)
        raw_span = max(period_high - period_low, 1e-9)
        if window_closes and len(window_closes) >= 2:
            close_high = max(window_closes)
            close_low = min(window_closes)
            body_span = max(close_high - close_low, 1e-9)
            effective_span = max(body_span, min(raw_span, body_span * 1.5))
        else:
            close_high = period_high
            close_low = period_low
            effective_span = raw_span

        base_width = max(effective_span * 0.15, (atr or 0.0) * 0.5)
        midpoint = (period_high + period_low) / 2.0
        max_thickness = max(
            base_width, (atr * 2.0) if (atr is not None and atr > 0) else base_width * 2.0
        )

        support_inner = max(period_low + base_width, min(close_low, period_low + max_thickness))
        resistance_inner = min(
            period_high - base_width, max(close_high, period_high - max_thickness)
        )
        if support_inner > resistance_inner:
            support_inner = min(period_high, period_low + base_width)
            resistance_inner = max(period_low, period_high - base_width)
        else:
            support_inner = min(support_inner, midpoint)
            resistance_inner = max(resistance_inner, midpoint)

        return (
            RangeZone(
                lower=_format_number(period_low) or "0.0000",
                upper=_format_number(support_inner) or "0.0000",
            ),
            RangeZone(
                lower=_format_number(resistance_inner) or "0.0000",
                upper=_format_number(period_high) or "0.0000",
            ),
        )

    @staticmethod
    def _structure_context(
        highs: list[float],
        lows: list[float],
        closes: list[float],
        atr_values: list[float | None],
        primary: MultiWindowStructure | None = None,
        swing_window: int = DEFAULT_WINDOW,
        *,
        poc_wall_price: str | None = None,
        output_language: str = "zh-CN",
    ) -> StructureContext:
        window_closes = closes[-20:]
        prev_high = max(highs[:-1][-20:] or [highs[-1]])
        prev_low = min(lows[:-1][-20:] or [lows[-1]])
        current_close = closes[-1]
        atr = atr_values[-1]
        range_size = max(highs[-20:]) - min(lows[-20:])
        close_std = _stddev(window_closes) if len(window_closes) >= 2 else 0.0
        state_code: StructureState
        state: str
        if current_close > prev_high:
            state_code = "breakout_attempt"
            state = structure_state_copy("breakout_attempt", output_language=output_language)
        elif current_close < prev_low:
            state_code = "breakdown_attempt"
            state = structure_state_copy("breakdown_attempt", output_language=output_language)
        elif atr is not None and range_size <= atr * 2 and close_std <= atr * 0.35:
            state_code = "compression"
            state = structure_state_copy("compression", output_language=output_language)
        else:
            state_code, state = TechnicalAnalysisService._swing_structure_state(
                highs, lows, closes, swing_window, output_language=output_language
            )
        if primary is not None:
            support_zone = primary.support_zone
            resistance_zone = primary.resistance_zone
        else:
            support_zone, resistance_zone = TechnicalAnalysisService._range_zone(
                highs[-20:], lows[-20:], atr, window_closes
            )
        return StructureContext(
            state=state,
            state_code=state_code,
            swing_window=swing_window,
            poc_wall_price=poc_wall_price,
            support_zone=support_zone,
            resistance_zone=resistance_zone,
        )

    @staticmethod
    def _swing_structure_state(
        highs: list[float],
        lows: list[float],
        closes: list[float],
        swing_window: int,
        *,
        output_language: str = "zh-CN",
    ) -> tuple[StructureState, str]:
        chain = alternating_chain(highs, lows, window=swing_window, valid_indices=range(len(highs)))
        high_indices = [item.index for item in chain if item.direction == "high"]
        low_indices = [item.index for item in chain if item.direction == "low"]
        if len(high_indices) >= 2 and len(low_indices) >= 2:
            higher_highs = highs[high_indices[-1]] > highs[high_indices[-2]]
            higher_lows = lows[low_indices[-1]] > lows[low_indices[-2]]
            if higher_highs and higher_lows:
                return (
                    "rising_structure",
                    structure_state_copy(
                        "rising_swings",
                        swing_window=swing_window,
                        output_language=output_language,
                    ),
                )
            if not higher_highs and not higher_lows:
                return (
                    "falling_structure",
                    structure_state_copy(
                        "falling_swings",
                        swing_window=swing_window,
                        output_language=output_language,
                    ),
                )
            return (
                "transition",
                structure_state_copy(
                    "transition_swings",
                    swing_window=swing_window,
                    output_language=output_language,
                ),
            )
        if closes[-1] > closes[-20:][0]:
            return (
                "rising_structure",
                structure_state_copy("rising_close_fallback", output_language=output_language),
            )
        return (
            "range",
            structure_state_copy("range_fallback", output_language=output_language),
        )

    @staticmethod
    def _multi_window_structure(
        highs: list[float],
        lows: list[float],
        closes: list[float],
        atr_values: list[float | None],
    ) -> list[MultiWindowStructure]:
        results: list[MultiWindowStructure] = []
        role_by_window: dict[int, StructureRole] = {
            20: "near",
            50: "mid",
            100: "major",
            200: "macro",
        }
        if not highs or not lows or not closes:
            return results
        current_close = closes[-1]
        latest_atr = atr_values[-1] if atr_values else None
        for window in (20, 50, 100, 200):
            if len(closes) < window:
                continue
            window_highs = highs[-window:]
            window_lows = lows[-window:]
            window_closes = closes[-window:]
            period_high = max(window_highs)
            period_low = min(window_lows)
            range_size = max(period_high - period_low, 1e-9)
            buffer = (
                max(latest_atr * 0.3, abs(current_close) * 0.001)
                if latest_atr is not None
                else None
            )
            position_pct = (current_close - period_low) / range_size * 100
            prev_high = max(window_highs[:-1]) if len(window_highs) > 1 else period_high
            prev_low = min(window_lows[:-1]) if len(window_lows) > 1 else period_low
            if current_close > prev_high:
                breakout_state = "breakout"
            elif current_close < prev_low:
                breakout_state = "breakdown"
            elif latest_atr is not None and range_size <= latest_atr * 2:
                breakout_state = "compression"
            else:
                breakout_state = "inside_range"
            zone_support, zone_resistance = TechnicalAnalysisService._range_zone(
                window_highs, window_lows, latest_atr, window_closes
            )
            results.append(
                MultiWindowStructure(
                    window=window,
                    role=role_by_window[window],
                    support_zone=zone_support,
                    resistance_zone=zone_resistance,
                    range_position_pct=_format_number(position_pct, 2) or "0.00",
                    atr=_format_number(latest_atr),
                    volatility_buffer=_format_number(buffer),
                    breakout_state=breakout_state,
                    swing_highs=window_swings(window_highs, "high", with_labels=window == 20),
                    swing_lows=window_swings(window_lows, "low", with_labels=window == 20),
                )
            )
        return results

    @staticmethod
    def _candle_signals(snapshot: MarketAnalysisSnapshot) -> list[CandleSignal]:
        if not snapshot.candles:
            return [CandleSignal(name=name, active=False) for name in SIGNAL_NAMES]
        flags = candle_signals_at(snapshot.candles, len(snapshot.candles) - 1)
        return [CandleSignal(name=name, active=flags[name]) for name in SIGNAL_NAMES]
