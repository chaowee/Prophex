"""确定性技术评估的指标聚合与波动分位内核（从 `assessments.py` 拆出以保持职责边界清晰）。"""

from __future__ import annotations

import math
import re
from collections.abc import Sequence
from typing import Final

from prophex_gateway._utils import safe_float
from prophex_gateway.models.technical import MarketSnapshotCandle, TechnicalFacts
from prophex_gateway.services.deterministic.helpers import facts_trend_topology
from prophex_gateway.services.infra.price_metrics import (
    atr_to_price_ratio,
    wilder_atr_series,
)
from prophex_gateway.services.market_store.coverage import TIMEFRAME_MS

MIN_VOLATILITY_PERCENTILE_BARS: Final[int] = 30
_VOL_EXPANDED_PCT: Final[int] = 80
_VOL_COMPRESSED_PCT: Final[int] = 20

_TREND_MOMENTUM_FAMILY: Final[frozenset[str]] = frozenset({"macd", "dmi", "trix", "dma", "ao"})
_OSCILLATOR_FAMILY: Final[frozenset[str]] = frozenset(
    {"rsi", "stochRsi", "kdj", "cci", "wr", "mfi", "roc", "mtm", "psy", "bias", "cr", "brar", "emv"}
)
_ORDERFLOW_VOLUME_FAMILY: Final[frozenset[str]] = frozenset({"cvd", "obv", "vr", "pvt"})
_PERIOD_SUFFIX_RE = re.compile(r"(\d+)$")


def _line_numeric_period(name: str, params: Sequence[int | float], index: int) -> float:
    match = _PERIOD_SUFFIX_RE.search(name)
    if match is not None:
        return float(match.group(1))
    if 0 <= index < len(params):
        return float(params[index])
    return float(index)


def major_anchor_side(facts: TechnicalFacts) -> str:
    """在全部可用主图均线（EMA/MA/SMA）中选取周期最大的慢速趋势锚点；缺席时回退 SuperTrend/云层/SAR。"""
    best_period = -1.0
    best_side: str | None = None
    for reading in facts.indicator_readings:
        if not reading.available or reading.type not in {"ema", "ma", "sma"}:
            continue
        for idx, line in enumerate(reading.lines):
            if not line.available or line.price_vs_line not in {"above", "below", "at"}:
                continue
            period = _line_numeric_period(line.name, reading.params, idx)
            if period > best_period:
                best_period = period
                best_side = line.price_vs_line
    if best_side is not None:
        return best_side

    for reading in facts.indicator_readings:
        if not reading.available:
            continue
        if reading.type in {"superTrend", "ichimoku", "sar"} and reading.bias in {
            "bullish",
            "bearish",
        }:
            return "above" if reading.bias == "bullish" else "below"
    return "unknown"


def trend_bias(facts: TechnicalFacts) -> str:
    """方向票：综合趋势指标拓扑、最大周期慢速锚点与价格摆动结构，顺势贴线回踩（at）不误退中性。"""
    topology = facts_trend_topology(facts)
    anchor_side = major_anchor_side(facts)
    state_code = facts.structure_context.state_code

    if topology == "bullish" and anchor_side in {"above", "at", "unknown"}:
        return "bullish"
    if topology == "bearish" and anchor_side in {"below", "at", "unknown"}:
        return "bearish"
    if state_code in {"rising_structure", "breakout_attempt"} and anchor_side in {"above", "at"}:
        return "bullish"
    if state_code in {"falling_structure", "breakdown_attempt"} and anchor_side in {"below", "at"}:
        return "bearish"
    return "neutral"


def momentum_bias(facts: TechnicalFacts) -> str:
    """三族去共线性动量投票（趋势动量 / 振荡器 / 量能流各至多 1 票）；0 指标裸 K 诚实返回 neutral。"""
    family_scores: dict[str, int] = {
        "trend_momentum": 0,
        "oscillator": 0,
        "orderflow": 0,
    }
    for reading in facts.indicator_readings:
        if not reading.available:
            continue
        vote = 0
        if reading.type == "macd":
            if reading.macd_zero_axis == "above_zero" or (
                reading.macd_zero_axis == "at_zero" and reading.bias == "bullish"
            ):
                vote = 1
            elif reading.macd_zero_axis == "below_zero" or (
                reading.macd_zero_axis == "at_zero" and reading.bias == "bearish"
            ):
                vote = -1
        elif reading.type == "rsi":
            if reading.rsi_regime == "bull_range":
                vote = 1
            elif reading.rsi_regime == "bear_range":
                vote = -1
        elif (
            reading.type in _TREND_MOMENTUM_FAMILY
            or reading.type in _OSCILLATOR_FAMILY
            or (reading.type in _ORDERFLOW_VOLUME_FAMILY)
        ):
            if reading.bias == "bullish":
                vote = 1
            elif reading.bias == "bearish":
                vote = -1

        if vote == 0:
            continue
        if reading.type in _TREND_MOMENTUM_FAMILY:
            family_scores["trend_momentum"] += vote
        elif reading.type in _OSCILLATOR_FAMILY:
            family_scores["oscillator"] += vote
        elif reading.type in _ORDERFLOW_VOLUME_FAMILY:
            family_scores["orderflow"] += vote

    net_families = sum(
        1 if score > 0 else -1 if score < 0 else 0 for score in family_scores.values()
    )
    if net_families > 0:
        return "bullish"
    if net_families < 0:
        return "bearish"
    return "neutral"


def _rolling_atr_pct_series(candles: Sequence[MarketSnapshotCandle]) -> list[float]:
    highs: list[float] = []
    lows: list[float] = []
    closes: list[float] = []
    for candle in candles:
        h = safe_float(candle.high)
        lo = safe_float(candle.low)
        c = safe_float(candle.close)
        if (
            h is None
            or lo is None
            or c is None
            or not (math.isfinite(h) and math.isfinite(lo) and math.isfinite(c))
            or c <= 0
        ):
            continue
        highs.append(h)
        lows.append(lo)
        closes.append(c)
    if len(closes) < 15:
        return []
    atrs = wilder_atr_series(highs, lows, closes, 14)
    ratios: list[float] = []
    for atr_v, close_v in zip(atrs, closes, strict=True):
        if atr_v is not None and math.isfinite(atr_v) and atr_v > 0 and close_v > 0:
            ratios.append(atr_v / close_v)
    return ratios


def volatility_regime_with_meta(
    candles: Sequence[MarketSnapshotCandle],
    *,
    state_code: str,
    bandwidth_state: str,
    squeeze_on: bool,
    atr_value: float | None,
    price_value: float | None,
    timeframe: str = "1h",
) -> tuple[str, dict[str, object]]:
    """波动档位：挤压/扩张通道优先；其余在样本 ≥30 根时走自身滚动 ATR% 分位，<30 根回退固定阈值并明示口径。"""
    if state_code == "compression" or squeeze_on or bandwidth_state == "squeeze":
        return "compressed", {
            "volatility_basis": "channel_squeeze",
            "volatility_sample_bars": len(candles),
        }
    if bandwidth_state == "expanding":
        return "expanded", {
            "volatility_basis": "channel_expansion",
            "volatility_sample_bars": len(candles),
        }

    atr_pcts = _rolling_atr_pct_series(candles)
    sample_count = len(atr_pcts)
    if sample_count >= MIN_VOLATILITY_PERCENTILE_BARS:
        current = atr_pcts[-1]
        pct = round(sum(1 for val in atr_pcts if val <= current) / sample_count * 100)
        regime = (
            "expanded"
            if pct >= _VOL_EXPANDED_PCT
            else "compressed"
            if pct <= _VOL_COMPRESSED_PCT
            else "normal"
        )
        return regime, {
            "volatility_basis": "rolling_percentile",
            "volatility_percentile": pct,
            "volatility_sample_bars": sample_count,
        }

    atr_ratio = atr_to_price_ratio(atr_value, price_value)
    if atr_ratio is None:
        return "unknown", {
            "volatility_basis": "unavailable",
            "volatility_sample_bars": sample_count,
        }
    period_ms = TIMEFRAME_MS.get(timeframe, 3_600_000)
    scale = min(max(math.sqrt(period_ms / 3_600_000.0), 0.35), 6.5)
    regime = (
        "expanded"
        if atr_ratio >= 0.012 * scale
        else "compressed"
        if atr_ratio <= 0.0035 * scale
        else "normal"
    )
    return regime, {
        "volatility_basis": "fixed_threshold_fallback",
        "volatility_sample_bars": sample_count,
    }
