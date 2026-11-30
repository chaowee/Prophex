"""Chat K 线区间读取与参数校验辅助。

从 `tools.py` 拆出以保持单文件职责紧凑：直接按闭区间与根数上限走本地库倒序查询，
在工具入口完成交易对格式、时间先后与布尔整数混淆校验，避免把非法输入伪装成 `no_data`。
"""

from __future__ import annotations

import json
from collections.abc import Callable
from datetime import UTC, datetime
from typing import Any

from prophex_gateway.models.chart_objects import normalize_chart_symbol
from prophex_gateway.models.chat import ChatToolOutcome
from prophex_gateway.models.tasks import SYMBOL_PATTERN
from prophex_gateway.services.chat.contracts import ChatKlineReader
from prophex_gateway.services.chat.tool_limits import (
    KLINE_MAX_BYTES as _KLINE_MAX_BYTES,
)
from prophex_gateway.services.chat.tool_limits import (
    KLINE_MAX_ROWS as _KLINE_MAX_ROWS,
)
from prophex_gateway.services.market_store.coverage import TIMEFRAME_MS, closed_boundary
from prophex_gateway.services.market_store.time_utils import epoch_ms_to_iso, iso_to_epoch_ms

JsonDict = dict[str, Any]


def require_str(args: JsonDict, field: str) -> str:
    value = args.get(field)
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"缺少参数 {field}")
    return value.strip()


def require_valid_symbol(args: JsonDict, field: str = "symbol") -> str:
    symbol = normalize_chart_symbol(require_str(args, field))
    if not SYMBOL_PATTERN.fullmatch(symbol):
        raise ValueError(f"交易对格式无效：{symbol}")
    return symbol


def optional_strict_int(args: JsonDict, field: str, *, default: int | None = None) -> int | None:
    value: object = args.get(field, default)
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, int):
        raise ValueError(f"{field} 必须是整数")
    return value


def parse_epoch_ms(value: object, field: str) -> int | None:
    if value is None:
        return None
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{field} 不是合法的 ISO 时间：{value}")
    try:
        moment = datetime.fromisoformat(value.strip().replace("Z", "+00:00"))
    except ValueError as exc:
        raise ValueError(f"{field} 不是合法的 ISO 时间：{value}") from exc
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=UTC)
    return int(moment.timestamp() * 1000)


def read_kline_range_outcome(
    store: ChatKlineReader,
    args: JsonDict,
    *,
    ok_outcome: Callable[[JsonDict, JsonDict], ChatToolOutcome],
    error_outcome: Callable[[str, str], ChatToolOutcome],
) -> ChatToolOutcome:
    symbol = require_valid_symbol(args)
    timeframe = require_str(args, "timeframe")
    if timeframe not in TIMEFRAME_MS:
        raise ValueError(f"不支持的周期：{timeframe}")
    now_ms = int(datetime.now(tz=UTC).timestamp() * 1000)
    end_arg = parse_epoch_ms(args.get("end"), "end")
    end_ms = now_ms if end_arg is None else end_arg
    start_arg = parse_epoch_ms(args.get("start"), "start")
    if start_arg is not None and start_arg > end_ms:
        raise ValueError("start 不能晚于 end")
    include_unclosed = bool(args.get("include_unclosed"))
    limit_arg = optional_strict_int(args, "limit")
    if limit_arg is not None and limit_arg < 1:
        raise ValueError("limit 必须是正整数")
    row_cap = _KLINE_MAX_ROWS if limit_arg is None else min(_KLINE_MAX_ROWS, limit_arg)
    fetch_cap = row_cap + 2
    range_reader = getattr(store, "read_range_local", None)
    if callable(range_reader):
        lower_ms = 0 if start_arg is None else start_arg
        rows = list(range_reader(symbol, timeframe, lower_ms, end_ms, fetch_cap))
    else:
        window_start_ms = (
            end_ms - (_KLINE_MAX_ROWS + 2) * TIMEFRAME_MS[timeframe]
            if start_arg is None
            else start_arg
        )
        window_rows = store.read_window(symbol, timeframe, window_start_ms, end_ms)
        rows = [
            row
            for row in window_rows
            if (start_arg is None or iso_to_epoch_ms(str(row["ts"])) >= start_arg)
            and iso_to_epoch_ms(str(row["ts"])) <= end_ms
        ]
        if len(rows) > fetch_cap:
            rows = rows[-fetch_cap:]
    boundary = closed_boundary(timeframe, now_ms, ends_now=True)
    closed_rows = [row for row in rows if iso_to_epoch_ms(str(row["ts"])) <= boundary]
    forming_rows = [row for row in rows if iso_to_epoch_ms(str(row["ts"])) > boundary]
    kept = list(closed_rows)
    if include_unclosed:
        kept.extend(forming_rows)
    truncated = False
    if len(kept) > row_cap:
        kept = kept[-row_cap:]
        truncated = True
    kept, truncated = _cap_kline_bytes(kept, truncated)
    if not kept:
        if closed_rows or forming_rows:
            return error_outcome(
                "payload_too_large",
                "单根 K 线超过 1MB 上限，无法返回；请缩小到更小的时间粒度或区间。",
            )
        return error_outcome(
            "no_data",
            "本地行情库在该区间没有数据；需要更早的区间请先在行情页加载。",
        )
    next_end: str | None = None
    if truncated:
        next_end = epoch_ms_to_iso(iso_to_epoch_ms(str(kept[0]["ts"])) - 1)
    as_of = str(kept[-1]["ts"])
    payload: JsonDict = {
        "symbol": symbol,
        "timeframe": timeframe,
        "rows": [_kline_row(row, boundary) for row in kept],
        "truncated": truncated,
        "count": len(kept),
    }
    if next_end is not None:
        payload["next_end"] = next_end
    return ok_outcome(payload, {"as_of": as_of, "source": "market_store", "truncated": truncated})


def _kline_row(row: dict[str, object], closed_boundary_ms: int) -> JsonDict:
    return {
        "ts": row.get("ts"),
        "open": row.get("open"),
        "high": row.get("high"),
        "low": row.get("low"),
        "close": row.get("close"),
        "volume": row.get("volume"),
        "quote_volume": row.get("quote_volume"),
        "trade_count": row.get("trade_count"),
        "is_closed": iso_to_epoch_ms(str(row["ts"])) <= closed_boundary_ms,
    }


def _cap_kline_bytes(
    rows: list[dict[str, object]], truncated: bool
) -> tuple[list[dict[str, object]], bool]:
    kept_newest_first: list[dict[str, object]] = []
    used = 2
    for row in reversed(rows):
        size = len(json.dumps(_kline_row(row, 0), ensure_ascii=False).encode("utf-8"))
        if kept_newest_first:
            size += 1
        if used + size > _KLINE_MAX_BYTES:
            truncated = True
            break
        kept_newest_first.append(row)
        used += size
    return list(reversed(kept_newest_first)), truncated
