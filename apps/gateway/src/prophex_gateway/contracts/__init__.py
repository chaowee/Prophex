"""跨端共享业务常量真源加载器。

`shared_constants.json` 是网关计算层与前端画布/工作台共用的单一真源；
后端运行时从此模块读取强类型结构，`scripts/contracts/generate-contracts.mjs`
从此文件与 FastAPI OpenAPI 一并生成 `apps/web/src/generated/gateway-contracts.ts`。
"""

from __future__ import annotations

import json
from decimal import Decimal
from pathlib import Path
from typing import Final, TypedDict


class _FibonacciSpec(TypedDict):
    retracement_levels: list[str]
    extension_levels: list[str]


class _GannMultiplierSpec(TypedDict):
    label: str
    multiplier: str


class _FansSpec(TypedDict):
    gann_slope_multipliers: list[_GannMultiplierSpec]
    fib_fan_levels: list[str]


class _ChartAssetsSpec(TypedDict):
    required_anchor_counts: dict[str, int]


class _TimeframesSpec(TypedDict):
    order: list[str]
    reference_map: dict[str, list[str]]
    objective_map: dict[str, str | None]
    milliseconds: dict[str, int]
    grid_origin_ms: dict[str, int]


class _TradingSpec(TypedDict):
    min_plan_rr: float


class _IndicatorCatalogItemSpec(TypedDict):
    id: str
    label: str
    group: str
    pane: str
    min_params: int
    max_params: int
    float_slots: list[int]
    max_float: float | None
    default_params: list[int | float]
    supports_divergence: bool


class _IndicatorPresetSpec(TypedDict):
    type: str
    params: list[int | float]


class _IndicatorsSpec(TypedDict):
    max_param: int
    catalog: list[_IndicatorCatalogItemSpec]
    presets: dict[str, list[_IndicatorPresetSpec]]


class _TechnicalInputSpec(TypedDict):
    key: str
    section: str
    family: str
    label: str
    members: str


class _TechnicalInputAudienceSpec(TypedDict):
    technical_appendix: str
    market_facts: str


class _WatchlistSpec(TypedDict):
    max_symbols: int


class _ProviderSpec(TypedDict):
    deepseek_base_url: str


class _SentinelsSpec(TypedDict):
    digest_uncovered: str
    observation_zone_plan_basis: str
    invalidation_level_plan_basis: str


class _HarmonicsSpec(TypedDict):
    band_tolerance: float
    bands: dict[str, dict[str, list[float]]]


class SharedConstants(TypedDict):
    fibonacci: _FibonacciSpec
    fans: _FansSpec
    chart_assets: _ChartAssetsSpec
    timeframes: _TimeframesSpec
    price_scales: list[str]
    trading: _TradingSpec
    indicators: _IndicatorsSpec
    technical_inputs: list[_TechnicalInputSpec]
    technical_input_audience: _TechnicalInputAudienceSpec
    watchlist: _WatchlistSpec
    provider: _ProviderSpec
    sentinels: _SentinelsSpec
    market_stream_connection_reasons: list[str]
    vocabularies: dict[str, list[str]]
    harmonics: _HarmonicsSpec


SHARED_CONSTANTS_PATH: Final[Path] = Path(__file__).with_name("shared_constants.json")
SHARED_CONSTANTS: Final[SharedConstants] = json.loads(
    SHARED_CONSTANTS_PATH.read_text(encoding="utf-8")
)


def decimal_tuple(values: list[str]) -> tuple[Decimal, ...]:
    return tuple(Decimal(item) for item in values)
