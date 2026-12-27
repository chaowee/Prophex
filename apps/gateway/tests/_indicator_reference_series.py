"""离线黄金参考向量对账使用的 26 项基准序列（测试专用参考实现）。"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Final

from prophex_gateway.services.technical.indicators import (
    _adx,
    _atr,
    _ema,
    _kdj,
    _macd,
    _obv,
    _rolling_std,
    _rsi,
    _sma,
)
from prophex_gateway.services.technical.technical_analysis_service import TechnicalAnalysisService

#: 离线黄金参考向量 26 条序列的最小预热根数（供 `compute_indicator_series` 使用）。
WARMUP_BARS: Final[Mapping[str, int]] = {
    "ema12": 12,
    "ema144": 144,
    "ema169": 169,
    "ema200": 200,
    "macd_line": 26,
    "macd_signal": 34,
    "macd_histogram": 34,
    "rsi": 15,
    "atr": 14,
    "adx": 14,
    "plus_di": 14,
    "minus_di": 14,
    "bb_mid": 20,
    "bb_upper": 20,
    "bb_lower": 20,
    "ma60": 60,
    "ma120": 120,
    "ma200": 200,
    "ma360": 360,
    "ma540": 540,
    "ichimoku_tenkan": 9,
    "ichimoku_kijun": 26,
    "kdj_k": 11,
    "kdj_d": 13,
    "kdj_j": 13,
    "obv": 1,
}


def compute_indicator_series(
    highs: list[float],
    lows: list[float],
    closes: list[float],
    volumes: list[float],
) -> dict[str, Sequence[float | None]]:
    """计算黄金参考向量对账的全部 26 项基准连续序列。"""
    ema12 = _ema(closes, 12)
    ema144 = _ema(closes, 144)
    ema169 = _ema(closes, 169)
    ema200 = _ema(closes, 200)
    macd_line, macd_signal, macd_hist = _macd(closes)
    rsi = _rsi(closes)
    atr = _atr(highs, lows, closes)
    adx, plus_di, minus_di = _adx(highs, lows, closes)
    bb_mid = _sma(closes, 20)
    bb_std = _rolling_std(closes, 20, ddof=0)
    bb_upper = [
        None if mid is None or dev is None else mid + dev * 2
        for mid, dev in zip(bb_mid, bb_std, strict=False)
    ]
    bb_lower = [
        None if mid is None or dev is None else mid - dev * 2
        for mid, dev in zip(bb_mid, bb_std, strict=False)
    ]
    ma60 = _sma(closes, 60)
    ma120 = _sma(closes, 120)
    ma200 = _sma(closes, 200)
    ma360 = _sma(closes, 360)
    ma540 = _sma(closes, 540)
    k, d, j = _kdj(highs, lows, closes)
    obv = _obv(closes, volumes)
    return {
        "ema12": ema12,
        "ema144": ema144,
        "ema169": ema169,
        "ema200": ema200,
        "macd_line": macd_line,
        "macd_signal": macd_signal,
        "macd_histogram": macd_hist,
        "rsi": rsi,
        "atr": atr,
        "adx": adx,
        "plus_di": plus_di,
        "minus_di": minus_di,
        "bb_mid": bb_mid,
        "bb_upper": bb_upper,
        "bb_lower": bb_lower,
        "ma60": ma60,
        "ma120": ma120,
        "ma200": ma200,
        "ma360": ma360,
        "ma540": ma540,
        "ichimoku_tenkan": TechnicalAnalysisService._midpoint(highs, lows, 9),
        "ichimoku_kijun": TechnicalAnalysisService._midpoint(highs, lows, 26),
        "kdj_k": k,
        "kdj_d": d,
        "kdj_j": j,
        "obv": obv,
    }
