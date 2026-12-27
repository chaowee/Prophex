"""自研技术指标引擎与离线黄金参考向量的逐根数值校验。

产线运行只使用 `services/technical/indicators.py` 的纯 Python 实现，不在运行时携带第三方科学计算栈；
600 根确定性合成序列上的参考向量固化于 `tests/fixtures/indicator_reference_vectors.json`，
用于逐根锁定全部 26 项核对序列与 EMA26 的数学口径：

- 25 项对齐端点序列与 `ema26` 从第一根有效值起逐根误差不超过 `1e-9`（实测最大差 `3.09e-11`）。
- `rsi` 保持教科书 / TA-Lib 的前 14 个涨跌幅算术均值种子，与无 SMA 种子的纯指数平滑参考序列在首根上
  保持显著种子差（实测 `12.95`），并在第 250 根预热后收敛至 `1e-6` 以内。
"""

from __future__ import annotations

import json
import math
from collections.abc import Sequence
from functools import lru_cache
from pathlib import Path
from typing import Final, cast

from _indicator_reference_series import compute_indicator_series

from prophex_gateway.contracts import SHARED_CONSTANTS
from prophex_gateway.models.technical import IndicatorSpec
from prophex_gateway.services.technical.indicator_spec_series import compute_spec_series
from prophex_gateway.services.technical.indicators import _ema, _rsi

BARS: Final = 600
TOLERANCE: Final = 1e-9
RSI_TOLERANCE: Final = 1e-6
RSI_WARMUP: Final = 250
RSI_FIRST_BAR_DIFFERENCE_FLOOR: Final = 1.0

_FIXTURE_PATH: Final = Path(__file__).parent / "fixtures" / "indicator_reference_vectors.json"

_ALIGNED_ENDPOINT_SERIES: Final = frozenset(
    {
        "ema12",
        "ema144",
        "ema169",
        "ema200",
        "ma60",
        "ma120",
        "ma200",
        "ma360",
        "ma540",
        "macd_line",
        "macd_signal",
        "macd_histogram",
        "atr",
        "adx",
        "plus_di",
        "minus_di",
        "bb_mid",
        "bb_upper",
        "bb_lower",
        "ichimoku_tenkan",
        "ichimoku_kijun",
        "kdj_k",
        "kdj_d",
        "kdj_j",
        "obv",
    }
)

_REFERENCE_UNALIGNED: Final = frozenset({"rsi"})


def _series(bars: int = BARS) -> tuple[list[float], list[float], list[float], list[float]]:
    """确定性合成 K 线：趋势 + 双频波动 + 交替实体 + 确定性成交量，避免动量指标落在平凡饱和值上。"""
    highs: list[float] = []
    lows: list[float] = []
    closes: list[float] = []
    volumes: list[float] = []
    for index in range(bars):
        middle = 1000.0 + index * 0.35 + 12.0 * math.sin(index / 7.0) + 4.0 * math.sin(index / 2.3)
        spread = 6.0 + 3.0 * ((index % 5) - 2)
        highs.append(round(middle + abs(spread), 4))
        lows.append(round(middle - abs(spread) * 0.8, 4))
        closes.append(round(middle + (spread if index % 2 else -spread) * 0.2, 4))
        volumes.append(round(1000.0 + index * 13.7 + 120.0 * abs(math.sin(index / 5.0)), 4))
    return highs, lows, closes, volumes


@lru_cache(maxsize=1)
def _golden_vectors() -> dict[str, list[float | None]]:
    payload = json.loads(_FIXTURE_PATH.read_text(encoding="utf-8"))
    assert payload["bars"] == BARS
    raw_series: dict[str, list[float | None]] = payload["series"]
    return {
        name: [None if item is None else float(item) for item in values]
        for name, values in raw_series.items()
    }


def _compare(
    name: str,
    ours: Sequence[float | None],
    theirs: Sequence[float | None],
    *,
    start: int = 0,
    allow_leading_zero_vs_none: bool = False,
) -> float:
    """从 `start` 起校验空值边界并逐根比对最大绝对误差。"""
    assert len(ours) == len(theirs) == BARS, f"{name} 序列长度失配"
    worst = 0.0
    compared = 0
    for index in range(start, BARS):
        left, right = ours[index], theirs[index]
        if left is None or right is None:
            if start == 0 and not (allow_leading_zero_vs_none and index == 0):
                assert (left is None) == (right is None), (
                    f"{name} 在第 {index} 根的空值位置与黄金真值不一致：{left!r} vs {right!r}"
                )
            continue
        compared += 1
        worst = max(worst, abs(float(left) - float(right)))
    assert compared > 0, f"{name} 从第 {start} 根起没有任何可比读数"
    return worst


def test_every_aligned_indicator_matches_golden_reference_row_by_row() -> None:
    """全部 25 项对齐端点序列与 `ema26` 在 600 根窗口上从首个有效值起逐根对齐黄金向量。"""
    highs, lows, closes, volumes = _series()
    ours = dict(compute_indicator_series(highs, lows, closes, volumes))
    ours["ema26"] = _ema(closes, 26)
    golden = _golden_vectors()

    for name in sorted(_ALIGNED_ENDPOINT_SERIES | {"ema26"}):
        worst = _compare(
            name,
            ours[name],
            golden[name],
            allow_leading_zero_vs_none=(name == "obv"),
        )
        assert worst <= TOLERANCE, f"{name} 最大绝对差 {worst:.3e} 超过 {TOLERANCE:.1e}"


def test_every_endpoint_series_has_a_decided_parity_story() -> None:
    """黄金参考序列辅助函数产出的每一条序列都必须在黄金向量校验名单中有明确归属。"""
    endpoint_series = set(compute_indicator_series(*_series(40)).keys())

    covered = _ALIGNED_ENDPOINT_SERIES | _REFERENCE_UNALIGNED
    assert covered == endpoint_series, (
        f"端点行表与黄金校验名单不一致：多出 {sorted(endpoint_series - covered)}，"
        f"缺失 {sorted(covered - endpoint_series)}"
    )
    assert covered.issubset(_golden_vectors().keys())


def test_rsi_converges_to_the_reference_after_its_documented_warmup() -> None:
    """RSI 在第 250 根预热完成后与参考向量收敛到 `1e-6` 以内。"""
    _, _, closes, _ = _series()
    theirs = _golden_vectors()["rsi"]
    worst = _compare("rsi", _rsi(closes), theirs, start=RSI_WARMUP)
    assert worst <= RSI_TOLERANCE, f"第 {RSI_WARMUP} 根之后实测最大差 {worst:.3e}"


def test_rsi_still_carries_its_seed_gap_at_the_front() -> None:
    """RSI 首根有效值保留教科书 SMA 种子口径（与无 SMA 种子的指数平滑保持显著初值差）。"""
    _, _, closes, _ = _series()
    theirs = _golden_vectors()["rsi"]
    ours = _rsi(closes)
    first_gap = next(
        abs(float(left) - float(right))
        for left, right in zip(ours, theirs, strict=True)
        if left is not None and right is not None
    )
    assert first_gap >= RSI_FIRST_BAR_DIFFERENCE_FLOOR, (
        f"RSI 首根差仅剩 {first_gap:.4f}，教科书 SMA 种子口径被意外改动"
    )


@lru_cache(maxsize=1)
def _reference_payload() -> dict[str, object]:
    return cast(dict[str, object], json.loads(_FIXTURE_PATH.read_text(encoding="utf-8")))


def _extended_series(
    bars: int = BARS,
) -> tuple[list[float], list[float], list[float], list[float], list[float], list[float]]:
    """从同一份 fixture 读取 600 根完整序列（含 open 与 takerBuyVolume），前后端共用输入。"""
    assert bars == BARS
    input_data = _reference_payload()["input"]
    assert isinstance(input_data, dict)
    return (
        [float(value) for value in input_data["open"]],
        [float(value) for value in input_data["high"]],
        [float(value) for value in input_data["low"]],
        [float(value) for value in input_data["close"]],
        [float(value) for value in input_data["volume"]],
        [float(value) for value in input_data["taker_buy_volume"]],
    )


def test_every_catalog_indicator_computes_aligned_spot_values_across_35_specs() -> None:
    """全部 35 项标准目录指标在 600 根序列上都能产出有限序列，并与前端跨语言黄金抽检值一致。"""
    opens, highs, lows, closes, volumes, taker_buy_volumes = _extended_series()
    catalog = SHARED_CONSTANTS["indicators"]["catalog"]
    assert len(catalog) == 35

    computed_by_id: dict[str, dict[str, list[float | None]]] = {}
    for entry in catalog:
        spec = IndicatorSpec.model_validate(
            {"type": entry["id"], "params": list(entry["default_params"])}
        )
        series_map = compute_spec_series(
            spec,
            opens=opens,
            highs=highs,
            lows=lows,
            closes=closes,
            volumes=volumes,
            taker_buy_volumes=taker_buy_volumes,
        )
        assert series_map, f"指标 {spec.type} 未产出任何子序列"
        computed_by_id[spec.type] = {key: vals for key, (vals, _warmup) in series_map.items()}
        for key, (vals, _warmup) in series_map.items():
            assert len(vals) == BARS, f"{spec.type}.{key} 序列长度不为 {BARS}"
            tail = vals[599]
            assert tail is not None and math.isfinite(tail), f"{spec.type}.{key}@599 不是有限值"

    # 抽检新扩展与内置指标在 [100, 300, 599] 处与前端 TS / KLineCharts 同源对齐
    spot_checks = {
        ("superTrend", "supertrend"): (1011.4086258913724, 1079.6855467851797, 1188.1345736765625),
        ("vwap", "vwap_mid"): (1034.4288453150089, 1096.3941471597402, 1212.2786988135356),
        ("kc", "kc_mid"): (1035.9279506490025, 1095.0890099102817, 1208.2688034708035),
        ("dc", "dc_mid"): (1032.54455, 1095.6, 1211.72875),
        ("cvd", "cvd"): (-14303.4651, -90236.0403, -308930.3573),
    }
    for (ind_id, series_key), expected in spot_checks.items():
        actual = computed_by_id[ind_id][series_key]
        for idx, want in zip((100, 300, 599), expected, strict=True):
            got = actual[idx]
            assert got is not None
            assert abs(got - want) <= 1e-6, f"{ind_id}.{series_key}@{idx}: {got} != {want}"


def test_every_catalog_indicator_matches_fixture_row_by_row() -> None:
    opens, highs, lows, closes, volumes, taker_buy_volumes = _extended_series()
    catalog = cast(dict[str, dict[str, object]], _reference_payload()["catalog"])
    assert len(catalog) == 35
    for indicator_id, expected in catalog.items():
        params = [float(value) for value in cast(list[int | float], expected["params"])]
        spec = IndicatorSpec.model_validate({"type": indicator_id, "params": params})
        computed = compute_spec_series(
            spec,
            opens=opens,
            highs=highs,
            lows=lows,
            closes=closes,
            volumes=volumes,
            taker_buy_volumes=taker_buy_volumes,
        )
        expected_series = cast(dict[str, list[float | None]], expected["series"])
        assert set(computed) == set(expected_series), f"{indicator_id} 子序列集合与 fixture 不一致"
        for key, expected_values in expected_series.items():
            actual_values = computed[key][0]
            assert len(actual_values) == len(expected_values) == BARS
            for index, (actual, expected_value) in enumerate(
                zip(actual_values, expected_values, strict=True)
            ):
                if expected_value is None:
                    assert actual is None, f"{indicator_id}.{key}@{index} 应为空值"
                else:
                    assert actual is not None
                    assert abs(actual - expected_value) <= TOLERANCE, (
                        f"{indicator_id}.{key}@{index}: {actual} != {expected_value}"
                    )
