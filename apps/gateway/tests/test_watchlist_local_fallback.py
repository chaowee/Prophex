"""自选列表的本地兜底：行情源不可用只影响报价，不影响列表本身。

此前 `WatchlistService.list_items` 让 `resolve_symbols` 在源 `unavailable` 时抛错，整张列表
503——于是没开代理时前端拿不到任何标的，工作台与研究坞都挂载不起来。这里钉住新的契约：

- 列表是**本地事实**：源不可用时仍按存储顺序逐项返回，报价字段如实标注 `unavailable`；
- 报价是**远端事实**：某一项没有快照/ticker 时退到无报价行，不让整张列表失败；
- 新增（POST）仍需要上游目录能解析代码，所以它仍可能 503；
- 删除是本地操作，离线也能用。
"""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path
from typing import Any, cast

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from prophex_gateway.contracts.generated import (
    MarketDataSource,
)
from prophex_gateway.error_codes import MARKET_LIVE_UNAVAILABLE
from prophex_gateway.models.market import MarketSymbolListItem
from prophex_gateway.runtime import GatewayRuntime
from prophex_gateway.services.infra.storage import SQLiteStorage
from prophex_gateway.services.market.market_symbol_service import MarketSymbolService
from prophex_gateway.services.report.report_service import ReportService
from prophex_gateway.services.trading.watchlist_service import WatchlistService

_NOW = datetime(2026, 11, 12, 3, 0, tzinfo=UTC)
_SNAPSHOT: dict[str, Any] = {
    "symbols": [{"symbol": "BTCUSDT"}],
    "tickers": {"BTCUSDT": {"price": "100", "change_pct": 1.5}},
}


class _Tasks:
    def __init__(self, status: str = "idle") -> None:
        self._status = status

    def get_symbol_status(self, symbol: str) -> str:
        return self._status


class _Reports:
    def latest_for_symbol(self, symbol: str, statuses: set[str] | None = None) -> object:
        return None


def _symbol_service(source: MarketDataSource, *, task_status: str = "idle") -> MarketSymbolService:
    return MarketSymbolService(
        log_service=None,
        task_service=_Tasks(task_status),
        report_service=cast(ReportService, _Reports()),
        source_state=lambda: source,
        read_snapshot=lambda: _SNAPSHOT,
        last_live_refresh_at=lambda: _NOW,
    )


class _RecordingMarket:
    """只记录 `list_symbol_items` 的入参，并按入参造行。"""

    def __init__(self) -> None:
        self.calls: list[list[str]] = []

    def list_symbol_items(self, symbols: list[str]) -> list[MarketSymbolListItem]:
        self.calls.append(list(symbols))
        return [
            MarketSymbolListItem(
                symbol=symbol,
                price="--",
                change_24h="--",
                analysis_status="idle",
                direction=None,
                last_conclusion_at=None,
                data_source="unavailable",
                market_available=False,
                status_code=None,
            )
            for symbol in symbols
        ]


class _UnavailableMarket:
    """路由用例的最小替身：列表走真实降级构建，新增仍严格拒答。"""

    def __init__(self, symbol_service: MarketSymbolService) -> None:
        self._symbol_service = symbol_service

    def list_symbol_items(self, symbols: list[str]) -> list[MarketSymbolListItem]:
        return self._symbol_service.list_symbol_items(symbols)

    def resolve_symbol(self, symbol: str) -> MarketSymbolListItem:
        raise ValueError(MARKET_LIVE_UNAVAILABLE)


def test_unavailable_source_returns_local_rows_in_order_instead_of_refusing() -> None:
    service = _symbol_service("unavailable", task_status="running")

    items = service.list_symbol_items(["SOLUSDT", "BTCUSDT"])

    assert [item.symbol for item in items] == ["SOLUSDT", "BTCUSDT"]
    for item in items:
        assert item.price == "--"
        assert item.change_24h == "--"
        assert item.data_source == "unavailable"
        assert item.market_available is False
        assert item.status_code is not None and item.status_code.value == "market_unavailable"
        # 本地任务/报告状态照常叠加：没有报价不等于没有分析状态。
        assert item.analysis_status == "running"


def test_a_symbol_missing_from_the_snapshot_degrades_to_a_no_quote_row() -> None:
    """快照只含 BTCUSDT：ETHUSDT 退到无报价行，整张列表不该因此失败（此前是 500）。"""
    service = _symbol_service("cached")

    btc, eth = service.list_symbol_items(["BTCUSDT", "ETHUSDT"])

    assert btc.data_source == "cached"
    assert btc.price == "100"
    assert btc.market_available is False
    assert eth.symbol == "ETHUSDT"
    assert eth.price == "--"
    assert eth.data_source == "unavailable"
    assert eth.market_available is False
    assert eth.status_code is not None and eth.status_code.value == "market_unavailable"


def test_watchlist_service_passes_stored_symbols_to_the_degrading_builder(tmp_path: Path) -> None:
    storage = SQLiteStorage(tmp_path / "prophex.db")
    try:
        storage.initialize()
        storage.upsert_watchlist_symbol("ETHUSDT")
        storage.upsert_watchlist_symbol("BTCUSDT")
        market = _RecordingMarket()
        service = WatchlistService(storage, cast(Any, market))

        items = service.list_items()

        assert market.calls == [["ETHUSDT", "BTCUSDT"]]
        assert [item.symbol for item in items] == ["ETHUSDT", "BTCUSDT"]
    finally:
        storage.close()


def test_watchlist_route_serves_local_rows_when_the_market_source_is_unavailable(
    client: TestClient, auth_headers: dict[str, str]
) -> None:
    runtime = cast(GatewayRuntime, cast(FastAPI, client.app).state.runtime)
    watchlist = WatchlistService(
        runtime.storage,
        cast(Any, _UnavailableMarket(_symbol_service("unavailable"))),
    )
    # 用例隔离会清空业务表（包括首次运行播种的行）；这里显式准备本地自选。
    for symbol in ("BTCUSDT", "ETHUSDT", "SOLUSDT"):
        runtime.storage.upsert_watchlist_symbol(symbol)

    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(runtime, "watchlist_service", watchlist)

        response = client.get("/api/v1/watchlist", headers=auth_headers)
        assert response.status_code == 200
        body = response.json()
        assert [item["symbol"] for item in body["items"]] == ["BTCUSDT", "ETHUSDT", "SOLUSDT"]
        assert body["total"] == 3
        for item in body["items"]:
            assert item["price"] == "--"
            assert item["change_24h"] == "--"
            assert item["data_source"] == "unavailable"
            assert item["market_available"] is False
            assert item["status_code"] == "market_unavailable"

        # 新增仍要上游目录校验：这一档必须继续是可处置的 503，不能假装添加成功。
        added = client.post("/api/v1/watchlist", headers=auth_headers, json={"symbol": "ADAUSDT"})
        assert added.status_code == 503

        # 删除是本地操作：离线也能删，返回剩下的本地行。
        removed = client.delete("/api/v1/watchlist/ETHUSDT", headers=auth_headers)
        assert removed.status_code == 200
        assert [item["symbol"] for item in removed.json()["items"]] == ["BTCUSDT", "SOLUSDT"]
