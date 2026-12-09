"""跨端唯一指标目录真源解析、参数校验与预热根数推导。"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any, Final, cast

from pydantic import ValidationError

from prophex_gateway.contracts import SHARED_CONSTANTS
from prophex_gateway.models.technical import (
    MAX_ANALYSIS_CUSTOM_INDICATORS,
    PRESET_INDICATOR_SPECS,
    IndicatorGroup,
    IndicatorId,
    IndicatorMode,
    IndicatorPane,
    IndicatorPresetId,
    IndicatorSpec,
    format_indicator_spec,
    resolve_preset_indicator_specs,
)


@dataclass(frozen=True)
class IndicatorCatalogMeta:
    id: IndicatorId
    label: str
    group: IndicatorGroup
    pane: IndicatorPane
    min_params: int
    max_params: int
    float_slots: frozenset[int]
    max_float: float | None
    default_params: tuple[int | float, ...]
    supports_divergence: bool


def _load_catalog() -> tuple[IndicatorCatalogMeta, ...]:
    items: list[IndicatorCatalogMeta] = []
    raw_entries: Sequence[Mapping[str, Any]] = SHARED_CONSTANTS["indicators"]["catalog"]
    for entry in raw_entries:
        items.append(
            IndicatorCatalogMeta(
                id=cast(IndicatorId, entry["id"]),
                label=str(entry["label"]),
                group=cast(IndicatorGroup, entry["group"]),
                pane=cast(IndicatorPane, entry["pane"]),
                min_params=int(entry["min_params"]),
                max_params=int(entry["max_params"]),
                float_slots=frozenset(int(slot) for slot in entry["float_slots"]),
                max_float=float(entry["max_float"]) if entry["max_float"] is not None else None,
                default_params=tuple(
                    int(val) if isinstance(val, float) and val.is_integer() else val
                    for val in entry["default_params"]
                ),
                supports_divergence=bool(entry["supports_divergence"]),
            )
        )
    return tuple(items)


INDICATOR_CATALOG: Final[tuple[IndicatorCatalogMeta, ...]] = _load_catalog()
INDICATOR_CATALOG_BY_ID: Final[dict[IndicatorId, IndicatorCatalogMeta]] = {
    item.id: item for item in INDICATOR_CATALOG
}


def get_indicator_meta(indicator_id: IndicatorId) -> IndicatorCatalogMeta:
    return INDICATOR_CATALOG_BY_ID[indicator_id]


def validate_indicator_spec(type_id: str, params: Sequence[int | float]) -> IndicatorSpec:
    """按跨端目录规则校验并归一化指标规格。"""
    return IndicatorSpec.model_validate({"type": type_id, "params": list(params)})


_VALID_PRESET_IDS: Final = frozenset(
    {"balanced", "trend_breakout", "range_reversion", "orderflow_pa"}
)


def resolve_indicator_preferences(
    raw_mode: object,
    raw_preset: object,
    raw_custom: object,
) -> tuple[IndicatorMode, list[IndicatorSpec], str | None]:
    """将界面偏好快照归一化为 `(mode, specs, warning_message)`。"""
    if raw_mode != "custom":
        preset_id: IndicatorPresetId = (
            cast(IndicatorPresetId, raw_preset) if raw_preset in _VALID_PRESET_IDS else "balanced"
        )
        return "preset", list(resolve_preset_indicator_specs(preset_id)), None
    if raw_custom is None or not isinstance(raw_custom, list):
        return (
            "custom",
            list(resolve_preset_indicator_specs("balanced")),
            "analysis_custom_indicators is missing or unreadable; falling back to balanced",
        )
    if not raw_custom:
        return "custom", [], None
    specs: list[IndicatorSpec] = []
    seen: set[str] = set()
    for item in raw_custom:
        if not isinstance(item, dict):
            continue
        raw_type = item.get("type")
        raw_params = item.get("params")
        if not isinstance(raw_type, str) or raw_type in seen or not isinstance(raw_params, list):
            continue
        try:
            spec = IndicatorSpec.model_validate({"type": raw_type, "params": raw_params})
        except ValidationError:
            continue
        seen.add(spec.type)
        specs.append(spec)
    if not specs:
        return (
            "custom",
            list(resolve_preset_indicator_specs("balanced")),
            "analysis_custom_indicators has no valid spec; falling back to balanced",
        )
    return "custom", specs[:MAX_ANALYSIS_CUSTOM_INDICATORS], None


__all__ = [
    "INDICATOR_CATALOG",
    "INDICATOR_CATALOG_BY_ID",
    "PRESET_INDICATOR_SPECS",
    "IndicatorCatalogMeta",
    "format_indicator_spec",
    "get_indicator_meta",
    "resolve_indicator_preferences",
    "validate_indicator_spec",
]
