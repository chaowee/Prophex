"""标的目录的片段搜索：输入 `doge` 要能找到 `DOGEUSDT`。

实机反馈：用户输入 `doge`（而不是完整代码），网关如实回了「未找到交易对 DOGE」——
要求用户背出完整代码并不是"找不到"的理由，所以目录接口支持按片段筛选。
"""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any, cast

import pytest
from fastapi import HTTPException

from prophex_gateway.api.routers.market import get_symbol, list_symbols
from prophex_gateway.runtime import GatewayRuntime
from prophex_gateway.services.market.binance_client import BinanceClient
from prophex_gateway.services.market.market_service import MarketService


class _FakeBinanceClient:
    egress_fingerprint = "direct"

    def __init__(self, symbols: list[dict[str, Any]]) -> None:
        self._symbols = symbols
        # ticker 不能为空：快照只在"标的与 ticker 都非空"时才写入缓存
        # （`MarketService._refresh_binance_cache` 的 `if symbols and tickers`）。
        self._tickers = {item["symbol"]: {"price": "1", "change_pct": "0"} for item in symbols}

    def get_usdtm_symbols(self) -> list[dict[str, Any]]:
        return self._symbols

    def get_ticker_24h(self) -> dict[str, Any]:
        return self._tickers


def _service() -> MarketService:
    class Tasks:
        def get_symbol_status(self, symbol: str) -> str:
            return "idle"

    binance = _FakeBinanceClient(
        symbols=[
            {"symbol": "BTCUSDT"},
            {"symbol": "DOGEUSDT"},
            {"symbol": "ETHUSDT"},
            {"symbol": "PEPEUSDT"},
            {"symbol": "1000PEPEUSDT"},
        ]
    )
    service = MarketService(task_service=Tasks(), binance_client=cast(BinanceClient, binance))
    # 目录来自缓存快照：先预热一次，否则读到的状态是 unavailable。
    service.refresh_readiness(force=True)
    return service


def test_search_matches_a_lowercase_fragment() -> None:
    items, total = _service().list_symbols(query="doge")

    assert [item.symbol for item in items] == ["DOGEUSDT"]
    assert total == 1


def test_search_prefers_prefix_matches_and_keeps_contained_matches_after_them() -> None:
    # PEPE 既是 PEPEUSDT 的前缀、也是 1000PEPEUSDT 的子串：前缀排在前面。
    items, total = _service().list_symbols(query="pepe")

    assert [item.symbol for item in items] == ["PEPEUSDT", "1000PEPEUSDT"]
    assert total == 2


def test_search_without_a_query_keeps_the_full_catalogue_behaviour() -> None:
    items, total = _service().list_symbols()

    assert total == 5
    assert [item.symbol for item in items][:1] == ["BTCUSDT"]


def test_search_reports_zero_matches_instead_of_the_whole_catalogue() -> None:
    items, total = _service().list_symbols(query="nope")

    assert items == []
    assert total == 0


def test_search_paginates_the_matched_set() -> None:
    items, total = _service().list_symbols(query="usdt", limit=2)

    assert [item.symbol for item in items] == ["BTCUSDT", "ETHUSDT"]
    assert total == 5


def test_symbol_routes_normalize_a_lowercase_path_segment() -> None:
    # 曾经同一个代码在 POST /watchlist 里合法、在 GET /market/symbol/{symbol} 里却 422：
    # 三条路由三种行为。现在统一"先 strip + upper 再校验"。
    seen: list[str] = []

    class RecordingMarketService:
        def get_symbol_detail(self, symbol: str) -> object:
            seen.append(symbol)
            raise KeyError(symbol)

    runtime = SimpleNamespace(market_service=RecordingMarketService())
    with pytest.raises(HTTPException):
        get_symbol("  btcusdt  ", runtime=cast(GatewayRuntime, runtime))

    assert seen == ["BTCUSDT"]


def test_symbol_routes_reject_a_truly_invalid_symbol_in_chinese() -> None:
    runtime = SimpleNamespace(market_service=SimpleNamespace())
    with pytest.raises(HTTPException) as excinfo:
        get_symbol("btc/usdt", runtime=cast(GatewayRuntime, runtime))

    assert excinfo.value.status_code == 422
    detail = excinfo.value.detail
    # `HTTPException.detail` 的标注是 `str`，实际装的是 ApiError 的信封；先收窄再取键。
    assert isinstance(detail, dict)
    assert detail["error"] == "invalid_symbol"
    # 面向用户的消息统一中文（code 仍是英文的机器契约）。
    assert "交易对格式无效" in detail["message"]


def test_symbols_route_passes_the_query_through() -> None:
    # 参数没接上就等于"搜了没搜"：这条锁住路由把 q 传到服务层。
    calls: list[dict[str, Any]] = []

    class RecordingMarketService:
        def list_symbols(
            self, *, limit: int = 50, offset: int = 0, query: str | None = None
        ) -> tuple[list[Any], int]:
            calls.append({"limit": limit, "offset": offset, "query": query})
            return [], 0

    runtime = SimpleNamespace(market_service=RecordingMarketService())
    response = list_symbols(limit=5, offset=0, q="doge", runtime=cast(GatewayRuntime, runtime))

    assert calls == [{"limit": 5, "offset": 0, "query": "doge"}]
    assert response.total == 0
