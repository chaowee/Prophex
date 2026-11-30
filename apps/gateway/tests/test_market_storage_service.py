"""行情库容量读数与清理的行为测试（服务层，真实 store + 假自选/在飞表）。"""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path
from types import SimpleNamespace

import pytest
from market_download_helpers import _StubWatchlist

from prophex_gateway.services.market.market_storage_service import (
    LOW_DISK_FREE_BYTES,
    MarketStorageService,
    StoreInUseError,
)
from prophex_gateway.services.market_store.store import MarketDataStore
from prophex_gateway.services.market_store.store_support import (
    InvalidSymbolError,
    StoreFileBusyError,
    UnknownStoreError,
)


class _NeverCalledProvider:
    """容量读数与删除都不该碰上游：谁调用它，谁就当场失败。"""

    def get_klines(
        self,
        symbol: str,
        interval: str = "1h",
        limit: int = 240,
        *,
        start_time: object | None = None,
        end_time: object | None = None,
    ) -> list[dict[str, object]]:
        raise AssertionError(f"storage tests must not fetch klines: {symbol} {interval}")


@pytest.fixture
def store(tmp_path: Path) -> Iterator[MarketDataStore]:
    created = MarketDataStore(
        tmp_path / "market-data",
        _NeverCalledProvider(),
        max_pages_per_request=2,
        auto_fill_limit=10,
    )
    yield created
    created.close()


@pytest.fixture
def in_flight() -> dict[str, str]:
    return {}


@pytest.fixture
def service(store: MarketDataStore, in_flight: dict[str, str]) -> MarketStorageService:
    return MarketStorageService(
        store,
        _StubWatchlist(["BTCUSDT"]),
        in_flight_symbols=lambda: in_flight,
    )


def _write_store(root: Path, symbol: str, *, main: int, wal: int = 0, shm: int = 0) -> int:
    """直接摆三个文件：清理与计量只认文件，不需要真的建一个 SQLite 库。"""
    root.mkdir(parents=True, exist_ok=True)
    total = 0
    for name, size in (
        (f"{symbol}.db", main),
        (f"{symbol}.db-wal", wal),
        (f"{symbol}.db-shm", shm),
    ):
        if size:
            (root / name).write_bytes(b"x" * size)
            total += size
    return total


def _patch_free_space(monkeypatch: pytest.MonkeyPatch, free: int | None) -> None:
    def disk_usage(_path: Path) -> SimpleNamespace:
        if free is None:
            raise OSError("disk usage unavailable")
        return SimpleNamespace(free=free)

    monkeypatch.setattr("prophex_gateway.services.market_store.store.shutil.disk_usage", disk_usage)


def test_report_counts_main_and_sidecar_files_and_flags_orphans(
    store: MarketDataStore,
    service: MarketStorageService,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    root = store._database_dir
    _write_store(root, "BTCUSDT", main=10, wal=5, shm=1)
    _write_store(root, "ETHUSDT", main=7)
    _patch_free_space(monkeypatch, LOW_DISK_FREE_BYTES * 10)

    report = service.report()

    # 16 + 7：WAL/SHM 必须计入（写满盘的是全部文件），顺序按占用降序。
    assert [item.symbol for item in report.stores] == ["BTCUSDT", "ETHUSDT"]
    assert [item.bytes for item in report.stores] == [16, 7]
    assert report.total_bytes == 23
    assert report.stores[0].in_watchlist is True
    # ETHUSDT 不在自选里：它照样占盘、照样出现在列表里，只是标记为孤儿。
    assert report.stores[1].in_watchlist is False
    assert report.free_bytes == LOW_DISK_FREE_BYTES * 10
    assert report.low_space is False
    assert report.threshold_bytes == LOW_DISK_FREE_BYTES


@pytest.mark.parametrize(
    ("free", "expected"),
    [
        (LOW_DISK_FREE_BYTES, False),
        (LOW_DISK_FREE_BYTES - 1, True),
    ],
)
def test_low_space_boundary(
    store: MarketDataStore,
    service: MarketStorageService,
    monkeypatch: pytest.MonkeyPatch,
    free: int,
    expected: bool,
) -> None:
    _write_store(store._database_dir, "BTCUSDT", main=1)
    _patch_free_space(monkeypatch, free)

    assert service.report().low_space is expected


def test_unknown_free_space_is_not_zero_and_not_a_warning(
    store: MarketDataStore,
    service: MarketStorageService,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _write_store(store._database_dir, "BTCUSDT", main=1)
    _patch_free_space(monkeypatch, None)

    report = service.report()

    assert report.free_bytes is None
    # 不知道就不下结论：既不是"空间够"，也不是"空间不足"。
    assert report.low_space is None


def test_a_missing_directory_is_an_empty_report_not_an_error(
    service: MarketStorageService, monkeypatch: pytest.MonkeyPatch
) -> None:
    _patch_free_space(monkeypatch, LOW_DISK_FREE_BYTES * 2)

    report = service.report()

    assert report.stores == []
    assert report.total_bytes == 0
    assert report.low_space is False


def test_free_bytes_walks_to_an_existing_ancestor(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """首次运行时行情数据目录还不存在：问它最近的祖先，而不是编一个 0 出来。"""
    store = MarketDataStore(
        tmp_path / "missing" / "market-data",
        _NeverCalledProvider(),
        max_pages_per_request=2,
        auto_fill_limit=10,
    )
    seen: list[Path] = []

    def disk_usage(path: Path) -> SimpleNamespace:
        seen.append(path)
        return SimpleNamespace(free=123)

    monkeypatch.setattr("prophex_gateway.services.market_store.store.shutil.disk_usage", disk_usage)

    assert store.free_bytes() == 123
    assert seen and seen[0].exists()


def test_delete_removes_every_file_and_reports_reclaimed_bytes(
    store: MarketDataStore, service: MarketStorageService
) -> None:
    root = store._database_dir
    reclaimed = _write_store(root, "BTCUSDT", main=10, wal=5, shm=1)
    _write_store(root, "ETHUSDT", main=7)

    result = service.delete(" btcusdt ")

    assert result.symbol == "BTCUSDT"
    assert result.reclaimed_bytes == reclaimed
    assert not any(root.glob("BTCUSDT.db*"))
    # 只删了被点名的那一个。
    assert (root / "ETHUSDT.db").exists()


def test_delete_removes_an_orphan_that_only_has_sidecar_files(
    store: MarketDataStore, service: MarketStorageService
) -> None:
    root = store._database_dir
    _write_store(root, "ORPHANUSDT", main=0, wal=9)

    result = service.delete("ORPHANUSDT")

    assert result.reclaimed_bytes == 9
    assert not any(root.glob("ORPHANUSDT.db*"))


def test_delete_twice_is_unknown_the_second_time(
    store: MarketDataStore, service: MarketStorageService
) -> None:
    _write_store(store._database_dir, "BTCUSDT", main=10)
    service.delete("BTCUSDT")

    with pytest.raises(UnknownStoreError):
        service.delete("BTCUSDT")


def test_delete_rejects_an_invalid_symbol(
    store: MarketDataStore, service: MarketStorageService
) -> None:
    with pytest.raises(InvalidSymbolError):
        service.delete("BTC-USDT")


def test_delete_is_refused_while_a_download_uses_the_symbol(
    store: MarketDataStore,
    service: MarketStorageService,
    in_flight: dict[str, str],
) -> None:
    _write_store(store._database_dir, "BTCUSDT", main=10)
    in_flight["BTCUSDT"] = "dl_running"

    with pytest.raises(StoreInUseError) as caught:
        service.delete("BTCUSDT")

    assert caught.value.job_id == "dl_running"
    # 拒绝时一个字节都不该动。
    assert (store._database_dir / "BTCUSDT.db").exists()


def test_delete_maps_an_unlink_failure_to_store_busy(
    store: MarketDataStore,
    service: MarketStorageService,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _write_store(store._database_dir, "BTCUSDT", main=10)

    def denied(_path: Path) -> None:
        raise PermissionError("file is open")

    monkeypatch.setattr(Path, "unlink", denied)

    with pytest.raises(StoreFileBusyError):
        service.delete("BTCUSDT")


def test_delete_clears_the_hot_tail(store: MarketDataStore, service: MarketStorageService) -> None:
    """删库后内存热尾不能把数据"并"回一个已经不存在的库。"""
    _write_store(store._database_dir, "BTCUSDT", main=10)
    store.apply_realtime_kline(
        "BTCUSDT",
        "1h",
        {
            "ts": "2026-01-01T00:00:00+00:00",
            "open": "1",
            "high": "2",
            "low": "1",
            "close": "2",
            "volume": "3",
        },
        False,
    )
    assert ("BTCUSDT", "1h") in store._tail

    service.delete("BTCUSDT")

    assert ("BTCUSDT", "1h") not in store._tail
