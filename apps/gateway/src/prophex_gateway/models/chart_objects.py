from __future__ import annotations

from datetime import datetime
from decimal import Decimal, InvalidOperation
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from prophex_gateway.contracts import SHARED_CONSTANTS
from prophex_gateway.models.tasks import SYMBOL_PATTERN

ChartAssetKind = Literal[
    "horizontal_line",
    "vertical_line",
    "trend_line",
    "ray",
    "parallel_channel",
    "anchored_vwap",
    "rectangle",
    "fibonacci_retracement",
    "fibonacci_extension",
    "text",
    "arrow",
    "marker",
    "measure",
    "risk_reward",
    "harmonic",
    "pattern_outline",
    "gann_fan",
    "fibonacci_fan",
    "elliott_impulse",
    "elliott_correction",
]
VisibilityMode = Literal["all", "timeframe_restricted"]

REQUIRED_ASSET_ANCHOR_COUNTS: dict[str, int] = dict(
    SHARED_CONSTANTS["chart_assets"]["required_anchor_counts"]
)
VALID_VISIBILITY_TIMEFRAMES: frozenset[str] = frozenset(SHARED_CONSTANTS["timeframes"]["order"])
MAX_STYLE_ENTRIES: int = 24
MAX_ASSETS_PER_SYMBOL: int = 200

#: 画布读数缺现价基准的原因码：距现价类读数（distance_pct/side/position、fib 的 nearest）
#: 以按下分析那一刻冻结的实时价为基准，取不到就带这条原因省略字段，不拿收盘价补位。
NO_BASIS_PRICE: str = "no_basis_price"


def normalize_chart_symbol(value: str) -> str:
    normalized = value.strip().upper()
    if not SYMBOL_PATTERN.fullmatch(normalized):
        raise ValueError("invalid_symbol")
    return normalized


class ChartAnchor(BaseModel):
    model_config = ConfigDict(extra="forbid")

    time: datetime | None = None
    price: str | None = None


class ChartAssetPayload(BaseModel):
    model_config = ConfigDict(extra="forbid")

    kind: ChartAssetKind
    anchors: list[ChartAnchor] = Field(min_length=1, max_length=8)
    style: dict[str, object] = Field(default_factory=dict)
    note: str | None = Field(default=None, max_length=2000)
    visibility_mode: VisibilityMode = "all"
    visibility_timeframes: list[str] = Field(default_factory=list, max_length=12)
    visibility_start_at: datetime | None = None
    visibility_end_at: datetime | None = None

    @model_validator(mode="after")
    def validate_visibility_range(self) -> "ChartAssetPayload":
        _validate_visibility_range(self.visibility_start_at, self.visibility_end_at)
        return self


class ChartAssetCreateRequest(BaseModel):
    """手画资产入口。"""

    model_config = ConfigDict(extra="forbid")

    symbol: str = Field(min_length=2, max_length=20)
    asset_id: str | None = Field(default=None, max_length=64)
    kind: ChartAssetKind
    anchors: list[ChartAnchor] = Field(min_length=1, max_length=8)
    style: dict[str, object] = Field(default_factory=dict)
    note: str | None = Field(default=None, max_length=2000)
    visibility_mode: VisibilityMode = "all"
    visibility_timeframes: list[str] = Field(default_factory=list, max_length=12)
    visibility_start_at: datetime | None = None
    visibility_end_at: datetime | None = None

    @field_validator("symbol")
    @classmethod
    def validate_symbol(cls, value: str) -> str:
        return normalize_chart_symbol(value)

    @model_validator(mode="after")
    def validate_drawable_anchors(self) -> "ChartAssetCreateRequest":
        _validate_drawable_asset(
            self.kind,
            self.anchors,
            self.visibility_start_at,
            self.visibility_end_at,
            style=self.style,
            visibility_timeframes=self.visibility_timeframes,
        )
        return self


class ChartAssetUpdateRequest(BaseModel):
    """PATCH 载荷。"""

    model_config = ConfigDict(extra="forbid")

    kind: ChartAssetKind
    anchors: list[ChartAnchor] = Field(min_length=1, max_length=8)
    style: dict[str, object] = Field(default_factory=dict)
    note: str | None = Field(default=None, max_length=2000)
    visibility_mode: VisibilityMode = "all"
    visibility_timeframes: list[str] = Field(default_factory=list, max_length=12)
    visibility_start_at: datetime | None = None
    visibility_end_at: datetime | None = None
    version: int | None = Field(default=None, ge=1)

    @model_validator(mode="after")
    def validate_drawable_anchors(self) -> "ChartAssetUpdateRequest":
        _validate_drawable_asset(
            self.kind,
            self.anchors,
            self.visibility_start_at,
            self.visibility_end_at,
            style=self.style,
            visibility_timeframes=self.visibility_timeframes,
        )
        return self


def _validate_drawable_anchors(kind: ChartAssetKind, anchors: list[ChartAnchor]) -> None:
    if len(anchors) != REQUIRED_ASSET_ANCHOR_COUNTS[kind]:
        raise ValueError("chart_asset_invalid_anchors")
    for anchor in anchors:
        if anchor.time is None or anchor.price is None:
            raise ValueError("chart_asset_invalid_anchors")
        try:
            price = Decimal(anchor.price)
        except InvalidOperation as exc:
            raise ValueError("chart_asset_invalid_anchors") from exc
        if not price.is_finite() or price <= 0:
            raise ValueError("chart_asset_invalid_anchors")


def _validate_visibility_range(
    visibility_start_at: datetime | None, visibility_end_at: datetime | None
) -> None:
    """可见区间的唯一判据：起点不许晚于终点（载荷、创建、更新三处模型共用）。"""
    if visibility_start_at and visibility_end_at and visibility_start_at > visibility_end_at:
        raise ValueError("visibility_start_at must not be after visibility_end_at")


def _validate_drawable_asset(
    kind: ChartAssetKind,
    anchors: list[ChartAnchor],
    visibility_start_at: datetime | None,
    visibility_end_at: datetime | None,
    *,
    style: dict[str, object] | None = None,
    visibility_timeframes: list[str] | None = None,
) -> None:
    """创建与更新共用同一套可画校验：锚点数/正价格 + 可见周期枚举 + 样式字典大小 + 可见区间。"""
    _validate_drawable_anchors(kind, anchors)
    _validate_visibility_range(visibility_start_at, visibility_end_at)
    if style is not None and len(style) > MAX_STYLE_ENTRIES:
        raise ValueError("chart_asset_style_too_large")
    if visibility_timeframes is not None and any(
        tf not in VALID_VISIBILITY_TIMEFRAMES for tf in visibility_timeframes
    ):
        raise ValueError("chart_asset_invalid_visibility_timeframe")


class ChartAssetResponse(ChartAssetPayload):
    asset_id: str
    symbol: str
    created_at: datetime
    updated_at: datetime
    deleted_at: datetime | None = None
    version: int = 1


class ChartAssetRestoreResponse(ChartAssetResponse):
    restored_paused_alerts: int = 0


class ChartToolPreferenceRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    style: dict[str, object] = Field(default_factory=dict)


class ChartToolPreferenceResponse(ChartToolPreferenceRequest):
    tool: ChartAssetKind
    updated_at: datetime
