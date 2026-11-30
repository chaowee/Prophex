from __future__ import annotations

from pathlib import Path
from typing import Any, cast

from prophex_gateway.services.infra.storage import SQLiteStorage
from prophex_gateway.services.trading.watchlist_service import WatchlistService


class _MarketStub:
    def resolve_symbol(self, symbol: str) -> str:
        return symbol

    def list_symbol_items(self, symbols: list[str]) -> list[Any]:
        return [type("Item", (), {"symbol": symbol})() for symbol in symbols]


def _service(tmp_path: Path) -> tuple[SQLiteStorage, WatchlistService]:
    storage = SQLiteStorage(tmp_path / "prophex.db")
    storage.initialize()
    return storage, WatchlistService(storage, cast(Any, _MarketStub()))


def _symbols(service: WatchlistService) -> list[str]:
    return [item.symbol for item in service.list_items()]


def test_fresh_workspace_seeds_defaults_once(tmp_path: Path) -> None:
    storage, service = _service(tmp_path)
    try:
        service.initialize(True)
        service.initialize(True)

        assert _symbols(service) == ["BTCUSDT", "ETHUSDT", "SOLUSDT"]
    finally:
        storage.close()


def test_existing_workspace_gets_a_marker_without_reseeding(tmp_path: Path) -> None:
    storage, service = _service(tmp_path)
    try:
        service.initialize(False)

        assert _symbols(service) == []
        assert storage.get_settings_payload("watchlist_defaults") is not None
    finally:
        storage.close()


def test_deleting_the_last_symbol_keeps_the_watchlist_empty(tmp_path: Path) -> None:
    storage, service = _service(tmp_path)
    try:
        service.initialize(True)
        for symbol in ("BTCUSDT", "ETHUSDT", "SOLUSDT"):
            service.remove_symbol(symbol)

        assert _symbols(service) == []

        assert [item.symbol for item in service.add_symbol("ADAUSDT")] == ["ADAUSDT"]
    finally:
        storage.close()
