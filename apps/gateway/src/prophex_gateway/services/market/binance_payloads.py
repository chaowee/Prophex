"""Binance 响应载荷的无状态归一化助手。"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

import httpx


def long_short_ratio_items(rows: list[dict[str, Any]]) -> list[dict[str, str]]:
    """多空比三端点共用的行形状（全局、大户账户、大户仓位）。"""
    return [
        {
            "longShortRatio": str(row.get("longShortRatio", "0")),
            "longAccount": str(row.get("longAccount", "0")),
            "shortAccount": str(row.get("shortAccount", "0")),
            "timestamp": str(row.get("timestamp", "")),
        }
        for row in rows
    ]


def taker_ratio_items(rows: list[dict[str, Any]]) -> list[dict[str, str]]:
    return [
        {
            "buySellRatio": str(row.get("buySellRatio", "0")),
            "buyVol": str(row.get("buyVol", "0")),
            "sellVol": str(row.get("sellVol", "0")),
            "timestamp": str(row.get("timestamp", "")),
        }
        for row in rows
    ]


def sorted_by_timestamp(items: list[dict[str, str]]) -> list[dict[str, str]]:
    """上游统计表的行序不作契约：按 `timestamp` 排序，缺时间戳的行排在最前。"""
    return sorted(items, key=lambda item: int(item.get("timestamp") or 0))


def retry_after_seconds(response: httpx.Response) -> float | None:
    """429/418 的 `Retry-After`（秒）；缺省或非数值时交给退避的既有口径。"""
    raw = response.headers.get("Retry-After")
    if not raw:
        return None
    try:
        return max(0.0, float(raw))
    except ValueError:
        return None


def kline_point_from_row(item: list[Any]) -> dict[str, Any]:
    return {
        "ts": datetime.fromtimestamp(item[0] / 1000, tz=timezone.utc).isoformat(),
        "open": str(item[1]),
        "high": str(item[2]),
        "low": str(item[3]),
        "close": str(item[4]),
        "volume": str(item[5]),
        "quote_volume": str(item[7]) if len(item) > 7 else None,
        "trade_count": int(item[8]) if len(item) > 8 else None,
        "taker_buy_base_volume": str(item[9]) if len(item) > 9 else None,
        "taker_buy_quote_volume": str(item[10]) if len(item) > 10 else None,
    }
