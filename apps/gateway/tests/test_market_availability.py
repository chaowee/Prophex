"""`market_available` 必须表达「live 行情源是否可用」，而不是恒为 true。

背景：该字段曾在三处生产者硬编码 True、在三个模型上默认 True，于是显示层的
「实时行情暂不可用」对 cached / unavailable 都不可达，空状态永远只会说
「暂无 K 线数据」——一个系统从未验证过的结论。这些用例锁定 cached → False、
live → True，以及 `get_symbol_detail` 在源 unavailable 时仍在生产者之前抛错
（所以**详情**的生产者见不到它）。自选**列表**是另一条契约：它是本地事实，
源不可用时逐项产出 unavailable 行（见 `test_watchlist_local_fallback.py`）。
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, cast

import pytest

from prophex_gateway.contracts.generated import (
    MarketDataSource,
)
from prophex_gateway.models.market import MarketChartResponse
from prophex_gateway.services.market.market_symbol_service import MarketSymbolService
from prophex_gateway.services.report.report_service import ReportService

_NOW = datetime(2026, 9, 12, 3, 0, tzinfo=timezone.utc)
_SNAPSHOT: dict[str, Any] = {
    "symbols": [{"symbol": "BTCUSDT"}],
    "tickers": {"BTCUSDT": {"price": "100", "change_pct": 0.0}},
}


class _Tasks:
    def get_symbol_status(self, symbol: str) -> str:
        return "idle"


def _service(source: MarketDataSource) -> MarketSymbolService:
    class Reports:
        def latest_for_symbol(self, symbol: str, statuses: set[str] | None = None) -> object:
            return None

    return MarketSymbolService(
        log_service=None,
        task_service=_Tasks(),
        report_service=cast(ReportService, Reports()),
        source_state=lambda: source,
        read_snapshot=lambda: _SNAPSHOT,
        last_live_refresh_at=lambda: _NOW,
    )


def test_cached_source_is_not_reported_as_an_available_live_feed() -> None:
    service = _service("cached")

    items = service._build_live_symbol_items("cached")
    detail = service._build_live_detail("BTCUSDT", "cached")

    assert items[0].data_source == "cached"
    assert items[0].market_available is False, "cached 快照不等于 live 源可用"
    assert detail.market_available is False


def test_live_source_is_reported_as_available() -> None:
    service = _service("live")

    items = service._build_live_symbol_items("live")
    detail = service._build_live_detail("BTCUSDT", "live")

    assert items[0].market_available is True
    assert detail.market_available is True


def test_unavailable_source_raises_before_any_producer_runs() -> None:
    service = _service("unavailable")

    with pytest.raises(ValueError):
        service.get_symbol_detail("BTCUSDT")


def test_chart_response_defaults_to_unavailable_until_a_producer_proves_otherwise() -> None:
    """默认 False 是防线：生产者忘记赋值时显式表现为不可用，而不是默默撒谎。"""
    chart = MarketChartResponse(
        symbol="BTCUSDT",
        timeframe="1h",
        points=[],
    )

    assert chart.market_available is False
    assert chart.coverage is None, "没有声明就是没有声明，不伪造一个空的"


def test_status_message_sentences_follow_the_request_language() -> None:
    """`status_message` 的三句话按请求语言取：源与缓存两态出各自的句子，
    unavailable 带上游原话时两语言同形，不带时用语言表那句。"""
    from prophex_gateway.services.market.market_formatting import status_message_for_source

    assert status_message_for_source("live", language="zh-CN") == "实时行情连接正常。"
    assert status_message_for_source("live", language="en-US") == "Live market data is connected."
    assert (
        status_message_for_source("cached", language="zh-CN")
        == "实时行情暂不可用，当前显示最近一次快照。"
    )
    assert (
        status_message_for_source("cached", language="en-US")
        == "Live market data is unavailable; showing the most recent snapshot."
    )
    assert (
        status_message_for_source("unavailable", "upstream said something", language="en-US")
        == "upstream said something"
    )
    assert (
        status_message_for_source("unavailable", None, language="en-US")
        == "Live market data is unavailable; check Binance connectivity first."
    )
