"""触价提醒越界判定纯函数与已收盘 K 线样本结构。"""

from __future__ import annotations

import sqlite3
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime, timezone
from decimal import Decimal
from typing import cast

from prophex_gateway.contracts.generated import (
    AnalysisTimeframe,
    PriceAlertCondition,
    PriceAlertSourceKind,
    PriceAlertStatus,
    PriceAlertTriggerMode,
)
from prophex_gateway.models.alerts import PriceAlertResponse
from prophex_gateway.models.chart_objects import ChartAssetResponse
from prophex_gateway.services.infra.price_decimal import finite_decimal, plain_decimal_str


@dataclass(frozen=True)
class ClosedCandleSample:
    """离线复核 `close` / `touch` 模式提醒所需的单根已收盘 K 线价格摘要。"""

    low: Decimal
    high: Decimal
    close: Decimal
    opened_before_since: bool = False


def parse_closed_candle_samples(
    rows: Sequence[Mapping[str, object]],
    *,
    interval_ms: int,
    since_ms: int,
    last_closed: int,
) -> list[ClosedCandleSample]:
    """将行情库行（`ts` ISO 字符串或 `ts_ms` 整数）转换为离线越界核查用的已收盘 K 线样本。"""
    samples: list[ClosedCandleSample] = []
    for row in rows:
        ts_val = row.get("ts_ms")
        if not isinstance(ts_val, int) or isinstance(ts_val, bool):
            raw_ts = row.get("ts")
            if not isinstance(raw_ts, str):
                continue
            try:
                parsed_dt = datetime.fromisoformat(raw_ts.replace("Z", "+00:00"))
                if parsed_dt.tzinfo is None:
                    parsed_dt = parsed_dt.replace(tzinfo=timezone.utc)
                ts_val = int(parsed_dt.timestamp() * 1000)
            except ValueError:
                continue
        if ts_val > last_closed or ts_val + interval_ms <= since_ms:
            continue
        low_d = finite_decimal(row.get("low"))
        high_d = finite_decimal(row.get("high"))
        close_d = finite_decimal(row.get("close"))
        if low_d is not None and high_d is not None and close_d is not None:
            samples.append(
                ClosedCandleSample(
                    low=low_d,
                    high=high_d,
                    close=close_d,
                    opened_before_since=ts_val < since_ms,
                )
            )
    return samples


def _enter_zone_match(
    *,
    low: Decimal,
    high: Decimal,
    prev: Decimal | None,
    probe_low: Decimal,
    probe_high: Decimal,
    close: Decimal,
) -> tuple[bool, Decimal]:
    if prev is not None and low <= prev <= high:
        return False, close
    eff_low = min(probe_low, prev, close) if prev is not None else probe_low
    eff_high = max(probe_high, prev, close) if prev is not None else probe_high
    if not (eff_low <= high and eff_high >= low):
        return False, close
    matched = close if low <= close <= high else (low if close < low else high)
    return True, matched


def _cross_up_match(
    *,
    high: Decimal,
    prev: Decimal | None,
    probe_high: Decimal,
    close: Decimal,
    close_only: bool,
) -> tuple[bool, Decimal]:
    crossed = probe_high >= high if prev is None else (prev < high and probe_high >= high)
    if not crossed:
        return False, close
    return True, max(close, high) if not close_only else close


def _cross_down_match(
    *,
    low: Decimal,
    prev: Decimal | None,
    probe_low: Decimal,
    close: Decimal,
    close_only: bool,
) -> tuple[bool, Decimal]:
    crossed = probe_low <= low if prev is None else (prev > low and probe_low <= low)
    if not crossed:
        return False, close
    return True, min(close, low) if not close_only else close


def _cross_any_match(
    *,
    low: Decimal,
    high: Decimal,
    prev: Decimal | None,
    probe_low: Decimal,
    probe_high: Decimal,
    close: Decimal,
    close_only: bool,
) -> tuple[bool, Decimal]:
    if prev is None:
        return (probe_low <= high and probe_high >= low), close
    if prev < low and probe_high >= low:
        return True, low if not close_only and close < low else close
    if prev > high and probe_low <= high:
        return True, high if not close_only and close > high else close
    if not (low <= prev <= high) and probe_low <= high and probe_high >= low:
        return True, close
    return False, close


def evaluate_crossing(
    *,
    condition: PriceAlertCondition,
    low: Decimal,
    high: Decimal,
    prev: Decimal | None,
    bar_low: Decimal,
    bar_high: Decimal,
    close: Decimal,
    close_only: bool,
) -> tuple[bool, Decimal]:
    """判定本次观测是否满足触发条件，返回 `(triggered, matched_price)`。"""
    probe_low = close if close_only else bar_low
    probe_high = close if close_only else bar_high
    if condition == "enter_zone":
        return _enter_zone_match(
            low=low,
            high=high,
            prev=prev,
            probe_low=probe_low,
            probe_high=probe_high,
            close=close,
        )
    if condition == "cross_up":
        return _cross_up_match(
            high=high,
            prev=prev,
            probe_high=probe_high,
            close=close,
            close_only=close_only,
        )
    if condition == "cross_down":
        return _cross_down_match(
            low=low,
            prev=prev,
            probe_low=probe_low,
            close=close,
            close_only=close_only,
        )
    return _cross_any_match(
        low=low,
        high=high,
        prev=prev,
        probe_low=probe_low,
        probe_high=probe_high,
        close=close,
        close_only=close_only,
    )


def extract_asset_bounds(asset: ChartAssetResponse) -> tuple[str, str] | None:
    if asset.kind == "horizontal_line" and asset.anchors:
        dec = finite_decimal(asset.anchors[0].price)
        if dec is not None and dec > 0:
            s = plain_decimal_str(dec)
            return s, s
    if asset.kind == "rectangle" and len(asset.anchors) >= 2:
        d0 = finite_decimal(asset.anchors[0].price)
        d1 = finite_decimal(asset.anchors[1].price)
        if d0 is not None and d1 is not None and d0 > 0 and d1 > 0:
            return plain_decimal_str(min(d0, d1)), plain_decimal_str(max(d0, d1))
    return None


def row_to_alert_model(row: sqlite3.Row) -> PriceAlertResponse:
    return PriceAlertResponse(
        alert_id=str(row["alert_id"]),
        symbol=str(row["symbol"]),
        timeframe=cast(AnalysisTimeframe, str(row["timeframe"])),
        source_kind=cast(PriceAlertSourceKind, str(row["source_kind"])),
        asset_id=str(row["asset_id"]) if row["asset_id"] is not None else None,
        report_id=str(row["report_id"]) if row["report_id"] is not None else None,
        plan_id=str(row["plan_id"]) if row["plan_id"] is not None else None,
        target_role=str(row["target_role"]) if row["target_role"] is not None else None,
        label=str(row["label"]),
        trigger_mode=cast(PriceAlertTriggerMode, str(row["trigger_mode"])),
        condition=cast(PriceAlertCondition, str(row["condition"])),
        price_low=str(row["price_low"]),
        price_high=str(row["price_high"]),
        status=cast(PriceAlertStatus, str(row["status"])),
        acknowledged=bool(int(row["acknowledged"])),
        last_seen_price=(
            str(row["last_seen_price"]) if row["last_seen_price"] is not None else None
        ),
        triggered_price=(
            str(row["triggered_price"]) if row["triggered_price"] is not None else None
        ),
        triggered_at=(
            datetime.fromisoformat(str(row["triggered_at"]))
            if row["triggered_at"] is not None
            else None
        ),
        created_at=datetime.fromisoformat(str(row["created_at"])),
        updated_at=datetime.fromisoformat(str(row["updated_at"])),
    )
