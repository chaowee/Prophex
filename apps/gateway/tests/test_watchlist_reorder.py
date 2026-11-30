"""自选列表的整表排序契约。

顺序是本地事实：不解析上游、行情源不可用时也能排；请求必须与当前列表是同一组
交易对——集合不等说明客户端拿着过期列表，这时要如实报冲突，而不是"能排的排、
其余的照旧"。
"""

from __future__ import annotations

from pathlib import Path
from typing import Any, cast

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from prophex_gateway.models.market import MarketSymbolListItem
from prophex_gateway.runtime import GatewayRuntime
from prophex_gateway.services.infra.storage import SQLiteStorage
from prophex_gateway.services.trading.watchlist_service import (
    WatchlistOrderStaleError,
    WatchlistService,
)


class _MarketStub:
    def resolve_symbol(self, symbol: str) -> str:
        return symbol

    def list_symbol_items(self, symbols: list[str]) -> list[MarketSymbolListItem]:
        return [
            MarketSymbolListItem(
                symbol=symbol,
                price="--",
                change_24h="--",
                analysis_status="idle",
                direction=None,
                last_conclusion_at=None,
            )
            for symbol in symbols
        ]


def _storage(tmp_path: Path) -> SQLiteStorage:
    storage = SQLiteStorage(tmp_path / "prophex.db")
    storage.initialize()
    return storage


def _service(storage: SQLiteStorage) -> WatchlistService:
    return WatchlistService(storage, cast(Any, _MarketStub()))


def _seed(storage: SQLiteStorage, symbols: tuple[str, ...]) -> None:
    for symbol in symbols:
        storage.upsert_watchlist_symbol(symbol)


def _symbols(service: WatchlistService) -> list[str]:
    return [item.symbol for item in service.list_items()]


def test_reorder_persists_the_submitted_order(tmp_path: Path) -> None:
    storage = _storage(tmp_path)
    try:
        _seed(storage, ("BTCUSDT", "ETHUSDT", "SOLUSDT"))
        service = _service(storage)

        items = service.reorder_symbols(["SOLUSDT", "BTCUSDT", "ETHUSDT"])

        assert [item.symbol for item in items] == ["SOLUSDT", "BTCUSDT", "ETHUSDT"]
        assert [
            (str(row["symbol"]), int(row["sort_order"])) for row in storage.list_watchlist_rows()
        ] == [("SOLUSDT", 1), ("BTCUSDT", 2), ("ETHUSDT", 3)]
    finally:
        storage.close()


def test_reorder_rejects_a_set_that_no_longer_matches_without_touching_storage(
    tmp_path: Path,
) -> None:
    storage = _storage(tmp_path)
    try:
        _seed(storage, ("BTCUSDT", "ETHUSDT", "SOLUSDT"))
        service = _service(storage)

        with pytest.raises(WatchlistOrderStaleError):
            service.reorder_symbols(["SOLUSDT", "BTCUSDT"])

        assert _symbols(service) == ["BTCUSDT", "ETHUSDT", "SOLUSDT"]
    finally:
        storage.close()


def test_reorder_rejects_a_duplicate_symbol(tmp_path: Path) -> None:
    storage = _storage(tmp_path)
    try:
        _seed(storage, ("BTCUSDT", "ETHUSDT"))
        service = _service(storage)

        with pytest.raises(WatchlistOrderStaleError):
            service.reorder_symbols(["BTCUSDT", "BTCUSDT"])

        assert _symbols(service) == ["BTCUSDT", "ETHUSDT"]
    finally:
        storage.close()


def test_reorder_on_an_empty_watchlist_is_a_no_op(tmp_path: Path) -> None:
    storage = _storage(tmp_path)
    try:
        assert _service(storage).reorder_symbols([]) == []
    finally:
        storage.close()


def test_a_symbol_added_after_reordering_lands_at_the_end(tmp_path: Path) -> None:
    storage = _storage(tmp_path)
    try:
        _seed(storage, ("BTCUSDT", "ETHUSDT", "SOLUSDT"))
        service = _service(storage)
        service.reorder_symbols(["SOLUSDT", "BTCUSDT", "ETHUSDT"])

        assert [item.symbol for item in service.add_symbol("ADAUSDT")] == [
            "SOLUSDT",
            "BTCUSDT",
            "ETHUSDT",
            "ADAUSDT",
        ]
    finally:
        storage.close()


def test_route_persists_the_submitted_order(
    client: TestClient, auth_headers: dict[str, str]
) -> None:
    runtime = cast(GatewayRuntime, cast(FastAPI, client.app).state.runtime)
    _seed(runtime.storage, ("BTCUSDT", "ETHUSDT", "SOLUSDT"))
    service = _service(runtime.storage)

    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(runtime, "watchlist_service", service)

        response = client.put(
            "/api/v1/watchlist/order",
            headers=auth_headers,
            json={"symbols": ["SOLUSDT", "BTCUSDT", "ETHUSDT"]},
        )

        assert response.status_code == 200
        body = response.json()
        assert [item["symbol"] for item in body["items"]] == [
            "SOLUSDT",
            "BTCUSDT",
            "ETHUSDT",
        ]
        assert [str(row["symbol"]) for row in runtime.storage.list_watchlist_rows()] == [
            "SOLUSDT",
            "BTCUSDT",
            "ETHUSDT",
        ]


def test_route_reports_a_stale_order_as_a_conflict(
    client: TestClient, auth_headers: dict[str, str]
) -> None:
    runtime = cast(GatewayRuntime, cast(FastAPI, client.app).state.runtime)
    _seed(runtime.storage, ("BTCUSDT", "ETHUSDT", "SOLUSDT"))
    service = _service(runtime.storage)

    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(runtime, "watchlist_service", service)

        response = client.put(
            "/api/v1/watchlist/order",
            headers=auth_headers,
            json={"symbols": ["SOLUSDT", "BTCUSDT"]},
        )

        assert response.status_code == 409
        assert response.json()["error"] == "watchlist_order_stale"
        assert [str(row["symbol"]) for row in runtime.storage.list_watchlist_rows()] == [
            "BTCUSDT",
            "ETHUSDT",
            "SOLUSDT",
        ]
