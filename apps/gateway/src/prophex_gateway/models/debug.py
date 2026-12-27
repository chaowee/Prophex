"""技术指标核对端点的响应契约。"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict

from prophex_gateway.contracts.generated import IndicatorMode


class DebugIndicatorEntry(BaseModel):
    model_config = ConfigDict(extra="forbid")

    value: float | None
    previous_value: float | None
    min_value: float | None
    max_value: float | None
    valid_bars: int
    warmup_bars: int
    status: Literal["ready", "warming_up"]


class DebugIndicatorCoverage(BaseModel):
    model_config = ConfigDict(extra="forbid")

    key: str
    compared: list[str]
    excluded_detail: str | None


class DebugIndicatorsResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    symbol: str
    timeframe: str
    indicator_mode: IndicatorMode
    candle_count: int
    last_bar_ts: str | None
    ready_count: int
    warming_up_count: int
    indicators: dict[str, DebugIndicatorEntry]
    coverage: list[DebugIndicatorCoverage]
