from __future__ import annotations

from datetime import datetime
from decimal import Decimal, InvalidOperation
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from prophex_gateway.models.chart_objects import normalize_chart_symbol
from prophex_gateway.models.tasks import AnalysisTimeframe

PriceAlertSourceKind = Literal["canvas_asset", "report_plan", "manual"]
PriceAlertTriggerMode = Literal["touch", "close"]
PriceAlertCondition = Literal["cross_any", "cross_up", "cross_down", "enter_zone"]
PriceAlertStatus = Literal["armed", "paused", "triggered", "triggered_offline"]

MAX_ALERTS_TOTAL = 200


def _parse_positive_price(raw: str) -> Decimal:
    try:
        dec = Decimal(raw.strip())
    except InvalidOperation as exc:
        raise ValueError("alert_invalid_price") from exc
    if not dec.is_finite() or dec <= 0:
        raise ValueError("alert_invalid_price")
    return dec


class PriceAlertCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    symbol: str = Field(min_length=2, max_length=20)
    timeframe: AnalysisTimeframe = "1h"
    source_kind: PriceAlertSourceKind = "manual"
    asset_id: str | None = Field(default=None, max_length=64)
    report_id: str | None = Field(default=None, max_length=64)
    plan_id: str | None = Field(default=None, max_length=64)
    target_role: str | None = Field(default=None, max_length=32)
    label: str = Field(min_length=1, max_length=120)
    trigger_mode: PriceAlertTriggerMode = "touch"
    condition: PriceAlertCondition = "cross_any"
    price_low: str = Field(min_length=1, max_length=40)
    price_high: str | None = Field(default=None, max_length=40)

    @field_validator("symbol")
    @classmethod
    def validate_symbol(cls, value: str) -> str:
        return normalize_chart_symbol(value)

    @model_validator(mode="after")
    def validate_prices(self) -> "PriceAlertCreateRequest":
        low = _parse_positive_price(self.price_low)
        high = _parse_positive_price(self.price_high) if self.price_high is not None else low
        if low > high:
            low, high = high, low
        self.price_low = format(low.normalize(), "f")
        self.price_high = format(high.normalize(), "f")
        return self


class PriceAlertResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    alert_id: str
    symbol: str
    timeframe: AnalysisTimeframe
    source_kind: PriceAlertSourceKind
    asset_id: str | None = None
    report_id: str | None = None
    plan_id: str | None = None
    target_role: str | None = None
    label: str
    trigger_mode: PriceAlertTriggerMode
    condition: PriceAlertCondition
    price_low: str
    price_high: str
    status: PriceAlertStatus
    acknowledged: bool = False
    last_seen_price: str | None = None
    triggered_price: str | None = None
    triggered_at: datetime | None = None
    created_at: datetime
    updated_at: datetime


class PriceAlertAcknowledgeAllResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    acknowledged_count: int
