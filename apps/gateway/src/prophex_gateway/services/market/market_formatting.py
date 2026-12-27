from __future__ import annotations

import math
from collections.abc import Sequence
from datetime import datetime, timezone

from prophex_gateway._utils import safe_float
from prophex_gateway.contracts.generated import (
    MarketDataSource,
    StatusCode,
)
from prophex_gateway.localization import resolve_error_message
from prophex_gateway.models.market import (
    MarketChartPoint,
    MarketChartResponse,
)
from prophex_gateway.models.symbols import parse_symbol
from prophex_gateway.models.technical import MarketSnapshotCandle
from prophex_gateway.services.market.constants import (
    IDLE_STATUS_TEXT,
    READY_STATUS_TEXT,
    RUNNING_STATUS_TEXT,
)


def validate_symbol(symbol: str) -> str:
    """归一化并校验交易对；返回规范化后的代码，非法输入抛 ValueError。"""
    return parse_symbol(symbol)


def format_pct_change(current: float | None, previous: float | None) -> str | None:
    if current is None or previous is None or previous == 0:
        return None
    change = ((current - previous) / previous) * 100
    return f"{change:+.2f}%"


def snapshot_candles(points: Sequence[MarketChartPoint]) -> list[MarketSnapshotCandle]:
    """图表点 → 分析/识别共用的 K 线模型；两处同一份搬运，避免字段各长一半。"""
    return [
        MarketSnapshotCandle(
            ts=point.ts,
            open=point.open,
            high=point.high,
            low=point.low,
            close=point.close,
            volume=point.volume,
            quote_volume=point.quote_volume,
            trade_count=point.trade_count,
            taker_buy_base_volume=point.taker_buy_base_volume,
            taker_buy_quote_volume=point.taker_buy_quote_volume,
        )
        for point in points
    ]


def price_is_usable(value: float) -> bool:
    """`"0"` 占位、负数与无穷大都不是价格；NaN 交由下游有限数守卫处理。"""
    return math.isnan(value) or (math.isfinite(value) and value > 0)


def ohlc_is_usable(values: tuple[str, str, str, str]) -> bool:
    """一行 K 线的 OHLC 能不能当价格证据。

    解析不出来也算"不是价格"（库里那格本来是数字文本，读不出就是那行坏了）；
    成交量可以为 0，所以不在这里判。
    """
    for raw in values:
        try:
            parsed = float(raw)
        except (TypeError, ValueError):
            return False
        if not price_is_usable(parsed):
            return False
    return True


def usable_live_price(raw: object) -> str | None:
    """ticker 的 price 格 → 可用的实时价串；缺失、`"0"` 占位、非有限数都算没有价。

    现价观察（方案现价复核、距现价读数）以它为唯一基准；取不到时上层如实说
    "现价不可用"，不拿 K 线收盘价补位。
    """
    value = safe_float(raw)
    if value is None or not math.isfinite(value) or value <= 0:
        return None
    return raw if isinstance(raw, str) else None


def format_bps_change(current: float | None, previous: float | None) -> str | None:
    if current is None or previous is None:
        return None
    return f"{(current - previous) * 10000:+.1f}bps"


def status_message_for_source(
    source: MarketDataSource, refresh_error: str | None = None, language: str | None = None
) -> str | None:
    """`status_message` 那三句话只有一个住处，句子按 `language` 从语言表取。

    与 `status_code_for_source` 是同一组事实的代码侧与文案侧。带不带原话是信息多寡：
    调用方能拿到最近一次刷新失败原话时可经 `refresh_error` 传入，否则用通用那句
    （原话是上游的机器文本，两种语言同形）。
    """
    if source == "live":
        return resolve_error_message("market_status_live", language)
    if source == "cached":
        return resolve_error_message("market_status_cached", language)
    return refresh_error or resolve_error_message("market_live_unavailable", language)


def status_code_for_source(source: MarketDataSource) -> StatusCode:
    if source == "live":
        return StatusCode.MARKET_LIVE
    if source == "cached":
        return StatusCode.MARKET_CACHED
    return StatusCode.MARKET_UNAVAILABLE


def derive_chart_window_metrics(chart: MarketChartResponse) -> dict[str, str | None]:
    """窗口三率：算不出就是 `None`，**不是空串**。

    空串会通过下游"这个数据来源具备吗"的 `is not None` 判据，于是量价与成交活跃度被报成
    "已具备"——那是占位值冒充结论（AGENTS §2）。
    """
    points = chart.points[-6:]
    if len(points) < 2:
        return {}
    first = points[0]
    last = points[-1]
    price_change = format_pct_change(safe_float(last.close), safe_float(first.close))
    volume_change = format_pct_change(safe_float(last.volume), safe_float(first.volume))
    trade_change = format_pct_change(safe_float(last.trade_count), safe_float(first.trade_count))
    return {
        "price_change_pct_window": price_change,
        "volume_change_pct_window": volume_change,
        "trade_count_change_pct_window": trade_change,
    }


def format_change_pct(raw_value: object) -> str:
    if not isinstance(raw_value, (str, int, float)):
        return "--"
    try:
        change_pct = float(raw_value)
    except (TypeError, ValueError):
        return "--"
    return f"{change_pct:+.2f}%"


def build_header_meta(
    *, price: str, change_24h: str, analysis_status: str, last_conclusion_at: datetime | None
) -> str:
    if analysis_status == "running":
        status_text = RUNNING_STATUS_TEXT
    elif analysis_status == "ready" and last_conclusion_at is not None:
        status_text = READY_STATUS_TEXT
    else:
        status_text = IDLE_STATUS_TEXT
    conclusion_text = (
        last_conclusion_at.astimezone(timezone.utc).strftime("%H:%M")
        if last_conclusion_at
        else "--"
    )
    return f"{price} | 24h {change_24h} | {status_text} | {conclusion_text}"
