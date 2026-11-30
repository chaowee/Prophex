"""本地技术指标核对计算服务。

同时支持：
1. 黄金参考向量对账入口 `compute_indicator_series`（26 条基准序列）；
2. 动态 `IndicatorSpec` 核对（默认核对 `PRESET_INDICATOR_SPECS` 8 项正交预设 + 内部止损标尺 `atr14`，
   或按「跟随图表」传入的任意 35 项标准指标与自定义参数逐线核对当前值、前值、极值区间与预热状态）。
"""

from __future__ import annotations

import json
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any, Final

from pydantic import TypeAdapter, ValidationError

from prophex_gateway._utils import safe_float
from prophex_gateway.localization import resolve_error_message
from prophex_gateway.models.technical import (
    PRESET_INDICATOR_SPECS,
    IndicatorMode,
    IndicatorPresetId,
    IndicatorSpec,
    resolve_preset_indicator_specs,
)
from prophex_gateway.services.infra.protocols import IndicatorDebugStoreReader
from prophex_gateway.services.market_store.coverage import TIMEFRAME_MS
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
from prophex_gateway.services.technical.indicators_extended import compute_spec_series
from prophex_gateway.services.technical.technical_analysis_service import TechnicalAnalysisService

MIN_DEBUG_BARS: Final = 100
_SPEC_LIST_ADAPTER: Final = TypeAdapter(list[IndicatorSpec])


@dataclass(frozen=True)
class CheckCoverage:
    """技术输入中单个载荷块在核对表里的覆盖范围与未单独成行的原因。"""

    compared: tuple[str, ...] = ()
    excluded_detail_key: str | None = None


def _preset_line_keys() -> tuple[str, ...]:
    dummy = [100.0] * 10
    keys: list[str] = []
    for spec in PRESET_INDICATOR_SPECS:
        series_map = compute_spec_series(
            spec,
            opens=dummy,
            highs=dummy,
            lows=dummy,
            closes=dummy,
            volumes=dummy,
            taker_buy_volumes=[50.0] * 10,
        )
        for line_key in series_map:
            if line_key not in keys:
                keys.append(line_key)
    return tuple(keys)


DEFAULT_AUDIT_LINE_KEYS: Final[tuple[str, ...]] = ("atr", *_preset_line_keys())

#: 统一 5 块技术输入与默认核对表连续序列行的映射关系（由 `test_technical_appendix_keys.py` 对账）。
CHECK_COVERAGE: Final[Mapping[str, CheckCoverage]] = {
    "price_structure": CheckCoverage(
        compared=("atr",),
        excluded_detail_key="debug_exclude_price_structure",
    ),
    "multi_window_structure": CheckCoverage(
        excluded_detail_key="debug_exclude_multi_window_structure"
    ),
    "indicator_readings": CheckCoverage(
        compared=_preset_line_keys(),
    ),
    "divergence_readings": CheckCoverage(excluded_detail_key="debug_exclude_divergence_readings"),
    "candle_signals": CheckCoverage(excluded_detail_key="debug_exclude_candle_signals"),
}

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


def _summarize_series(series: Sequence[float | None], warmup: int) -> dict[str, Any]:
    latest = safe_float(series[-1]) if series else None
    previous = safe_float(series[-2]) if len(series) >= 2 else None
    valid: list[float] = []
    for raw in series:
        parsed = safe_float(raw)
        if parsed is not None:
            valid.append(parsed)
    return {
        "value": round(latest, 6) if latest is not None else None,
        "previous_value": round(previous, 6) if previous is not None else None,
        "min_value": round(min(valid), 6) if valid else None,
        "max_value": round(max(valid), 6) if valid else None,
        "valid_bars": len(valid),
        "warmup_bars": warmup,
        "status": "ready" if latest is not None else "warming_up",
    }


def audit_indicators(
    highs: list[float],
    lows: list[float],
    closes: list[float],
    volumes: list[float],
    *,
    opens: list[float] | None = None,
    taker_buy_volumes: Sequence[float | None] | None = None,
    specs: Sequence[IndicatorSpec] | None = None,
) -> dict[str, dict[str, Any]]:
    """按给定规格（缺省为默认正交预设）计算全部激活序列与内部止损标尺 ATR(14) 的核对读数。"""
    resolved_specs = PRESET_INDICATOR_SPECS if specs is None else specs
    resolved_opens = opens if opens is not None else closes
    resolved_taker = (
        taker_buy_volumes if taker_buy_volumes is not None else [v * 0.5 for v in volumes]
    )
    out: dict[str, dict[str, Any]] = {
        "atr": _summarize_series(_atr(highs, lows, closes, 14), 14),
    }
    for spec in resolved_specs:
        spec_lines = compute_spec_series(
            spec,
            opens=resolved_opens,
            highs=highs,
            lows=lows,
            closes=closes,
            volumes=volumes,
            taker_buy_volumes=resolved_taker,
        )
        for line_key, (series, warmup) in spec_lines.items():
            # 内部止损标尺固定占 `atr` 一格；自定义 ATR 用带周期的键，避免覆盖它。
            key = f"atr{int(spec.params[0])}" if spec.type == "atr" else line_key
            out[key] = _summarize_series(series, warmup)
    return out


def coverage_payload(
    language: str, compared_indicator_keys: Sequence[str] | None = None
) -> list[dict[str, object]]:
    """按请求语言与当前激活序列渲染全部 5 块技术输入的覆盖说明。"""
    payload: list[dict[str, object]] = []
    for key, item in CHECK_COVERAGE.items():
        if key == "indicator_readings" and compared_indicator_keys is not None:
            comp = list(compared_indicator_keys)
            detail_key = "debug_exclude_indicator_readings" if not comp else None
        else:
            comp = list(item.compared)
            detail_key = item.excluded_detail_key
        payload.append(
            {
                "key": key,
                "compared": comp,
                "excluded_detail": resolve_error_message(detail_key, language)
                if detail_key is not None
                else None,
            }
        )
    return payload


class DebugSymbolInvalidError(ValueError):
    """交易对格式非法。"""


class DebugInvalidSpecsError(ValueError):
    """查询参数传入的指标规格列表格式或范围非法。"""


class DebugDataUnavailableError(RuntimeError):
    """本地行情库缺少足够 K 线完成指标核对。"""

    def __init__(self, message_key: str, *, params: dict[str, Any]) -> None:
        super().__init__(message_key)
        self.message_key = message_key
        self.params = params


def parse_debug_specs(
    mode: IndicatorMode = "preset",
    raw_specs: str | None = None,
    *,
    preset: IndicatorPresetId = "balanced",
) -> tuple[IndicatorSpec, ...]:
    """解析查询参数中的模式、流派预设与自定义指标 JSON，返回去重后的 `IndicatorSpec` 元组。"""
    if raw_specs is None:
        return () if mode == "custom" else resolve_preset_indicator_specs(preset)
    try:
        decoded = json.loads(raw_specs)
        validated = _SPEC_LIST_ADAPTER.validate_python(decoded)
    except (json.JSONDecodeError, ValidationError) as exc:
        raise DebugInvalidSpecsError(str(exc)) from exc
    seen: set[str] = set()
    deduped: list[IndicatorSpec] = []
    for spec in validated:
        if spec.type in seen:
            continue
        seen.add(spec.type)
        deduped.append(spec)
    return tuple(deduped)


def inspect_symbol_indicators(
    store: IndicatorDebugStoreReader,
    *,
    symbol: str,
    timeframe: str,
    limit: int,
    language: str,
    mode: IndicatorMode = "preset",
    preset: IndicatorPresetId = "balanced",
    specs: Sequence[IndicatorSpec] | None = None,
) -> dict[str, Any]:
    """从本地行情库右端取窗口并计算当前生效指标的核对读数与预热状态。"""
    try:
        coverage = store.coverage(symbol, timeframe)
    except ValueError as exc:
        raise DebugSymbolInvalidError(symbol) from exc

    if coverage is None or coverage.covered_from is None or coverage.covered_to is None:
        raise DebugDataUnavailableError(
            "debug_data_unavailable",
            params={"symbol": symbol, "timeframe": timeframe},
        )

    end_epoch = coverage.covered_to
    interval_ms = TIMEFRAME_MS[timeframe]
    rows = store.read_window(symbol, timeframe, end_epoch - limit * interval_ms, end_epoch)
    if len(rows) < MIN_DEBUG_BARS:
        raise DebugDataUnavailableError(
            "debug_not_enough_bars",
            params={
                "symbol": symbol,
                "timeframe": timeframe,
                "count": len(rows),
                "min_bars": MIN_DEBUG_BARS,
            },
        )

    opens: list[float] = []
    highs: list[float] = []
    lows: list[float] = []
    closes: list[float] = []
    volumes: list[float] = []
    taker_buys: list[float | None] = []
    for row in rows:
        c_val = safe_float(row.get("close"))
        h_val = safe_float(row.get("high"))
        l_val = safe_float(row.get("low"))
        v_val = safe_float(row.get("volume"))
        if c_val is None or h_val is None or l_val is None or v_val is None:
            continue
        o_val = safe_float(row.get("open"))
        opens.append(float(o_val if o_val is not None else c_val))
        highs.append(float(h_val))
        lows.append(float(l_val))
        closes.append(float(c_val))
        volumes.append(float(v_val))
        taker_buys.append(safe_float(row.get("taker_buy_base_volume")))

    resolved_specs: Sequence[IndicatorSpec] = (
        specs
        if specs is not None
        else (() if mode == "custom" else resolve_preset_indicator_specs(preset))
    )
    indicators = audit_indicators(
        highs,
        lows,
        closes,
        volumes,
        opens=opens,
        taker_buy_volumes=taker_buys,
        specs=resolved_specs,
    )
    compared_ind_keys = [key for key in indicators if key != "atr"]
    ready_count = sum(1 for item in indicators.values() if item["status"] == "ready")
    warming_up_count = len(indicators) - ready_count
    return {
        "symbol": symbol,
        "timeframe": timeframe,
        "indicator_mode": mode,
        "candle_count": len(closes),
        "last_bar_ts": str(rows[-1]["ts"]) if rows else None,
        "ready_count": ready_count,
        "warming_up_count": warming_up_count,
        "indicators": indicators,
        "coverage": coverage_payload(language, compared_ind_keys),
    }
