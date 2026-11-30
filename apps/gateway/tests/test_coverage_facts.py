from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path

from _market_store_helpers import _kline, _window_ts

from prophex_gateway.services.market_store.coverage import TIMEFRAME_MS
from prophex_gateway.services.market_store.coverage_facts import CoverageFacts
from prophex_gateway.services.market_store.reconcile import reconcile_market_coverage
from prophex_gateway.services.market_store.store import MarketDataStore
from prophex_gateway.services.market_store.time_utils import (
    datetime_to_epoch_ms,
    iso_to_epoch_ms,
)

HOUR_MS = TIMEFRAME_MS["1h"]
START = iso_to_epoch_ms("2026-01-01T00:00:00+00:00")


def _at(epoch_ms: int) -> datetime:
    return datetime.fromtimestamp(epoch_ms / 1000, tz=UTC)


class _Provider:
    """按请求窗口返回确定的 1h K 线；`empty` 时一律空页（模拟上游没有这段数据）。"""

    def __init__(self, *, empty: bool = False) -> None:
        self.empty = empty
        self.calls = 0

    def get_klines(
        self,
        symbol: str,
        interval: str = "1h",
        limit: int = 240,
        *,
        start_time: datetime | None = None,
        end_time: datetime | None = None,
    ) -> list[dict[str, object]]:
        _ = (symbol, interval)
        self.calls += 1
        if self.empty:
            return []
        end = (
            (datetime_to_epoch_ms(end_time) if end_time is not None else START + 5 * HOUR_MS)
            // HOUR_MS
            * HOUR_MS
        )
        start = (
            datetime_to_epoch_ms(start_time) // HOUR_MS * HOUR_MS
            if start_time is not None
            else end - (limit - 1) * HOUR_MS
        )
        first = max(start, end - (limit - 1) * HOUR_MS)
        return [_kline(ts) for ts in range(first, end + HOUR_MS, HOUR_MS)]


def _store(tmp_path: Path, provider: _Provider) -> MarketDataStore:
    store = MarketDataStore(
        tmp_path / "market-data", provider, max_pages_per_request=2, auto_fill_limit=1_000
    )
    store.now = lambda: START + 5 * HOUR_MS
    return store


def test_a_data_only_hole_is_declared_and_refilled(tmp_path: Path) -> None:
    """台账说连续、数据缺一根：声明从实际 K 线发现它，读路径去补回来。"""
    provider = _Provider()
    store = _store(tmp_path, provider)
    stamps = _window_ts(START + 4 * HOUR_MS, 6)
    store.write_range("BTCUSDT", "1h", stamps[0], stamps[-1], [_kline(ts) for ts in stamps])
    with store.database.write_session("BTCUSDT") as connection:
        connection.execute(
            "DELETE FROM candles WHERE timeframe = '1h' AND ts = ?", (START + 2 * HOUR_MS,)
        )
        connection.commit()

    gaps = store.window_gaps("BTCUSDT", "1h", 5, _at(START + 4 * HOUR_MS))
    assert [(gap.start, gap.end, gap.reason) for gap in gaps] == [
        (START + 2 * HOUR_MS, START + 2 * HOUR_MS, "pending_fill")
    ]

    rows = store.get_window("BTCUSDT", "1h", 5, _at(START + 4 * HOUR_MS))

    assert provider.calls > 0
    assert START + 2 * HOUR_MS in [iso_to_epoch_ms(str(row["ts"])) for row in rows]


def test_an_empty_page_records_upstream_empty_but_does_not_erase_the_local_hole(
    tmp_path: Path,
) -> None:
    provider = _Provider(empty=True)
    store = _store(tmp_path, provider)
    stamps = [ts for ts in _window_ts(START + 4 * HOUR_MS, 6) if ts != START + 2 * HOUR_MS]
    store.write_range("BTCUSDT", "1h", stamps[0], stamps[-1], [_kline(ts) for ts in stamps])

    store.get_window("BTCUSDT", "1h", 5, _at(START + 4 * HOUR_MS))

    record = store.coverage("BTCUSDT", "1h")
    assert record is not None
    assert record.holes == ((START + 2 * HOUR_MS, START + 2 * HOUR_MS),), "本地洞不销"
    assert record.empty_spans == ((START + 2 * HOUR_MS, START + 2 * HOUR_MS),)
    gaps = store.window_gaps("BTCUSDT", "1h", 5, _at(START + 4 * HOUR_MS))
    assert [(gap.start, gap.end, gap.reason) for gap in gaps] == [
        (START + 2 * HOUR_MS, START + 2 * HOUR_MS, "upstream_empty")
    ]


def test_upstream_empty_facts_are_recorded_and_trimmed_by_real_candles(tmp_path: Path) -> None:
    provider = _Provider()
    store = _store(tmp_path, provider)
    store.write_range("BTCUSDT", "1h", START, START, [_kline(START)])

    facts = CoverageFacts(store.database)
    assert facts.record_upstream_empty("BTCUSDT", "1h", START + 10 * HOUR_MS, START + 11 * HOUR_MS)
    record = store.coverage("BTCUSDT", "1h")
    assert record is not None
    assert record.empty_spans == ((START + 10 * HOUR_MS, START + 11 * HOUR_MS),)

    store.write_range(
        "BTCUSDT", "1h", START + 10 * HOUR_MS, START + 10 * HOUR_MS, [_kline(START + 10 * HOUR_MS)]
    )
    record = store.coverage("BTCUSDT", "1h")
    assert record is not None
    assert record.empty_spans == ((START + 11 * HOUR_MS, START + 11 * HOUR_MS),)
    assert not facts.record_upstream_empty(
        "BTCUSDT", "1h", START + 10 * HOUR_MS, START + 10 * HOUR_MS
    )


def test_market_store_schema_has_the_upstream_empty_table(tmp_path: Path) -> None:
    store = _store(tmp_path, _Provider())
    store.write_range("BTCUSDT", "1h", START, START, [_kline(START)])

    with store.database.read_session("BTCUSDT") as connection:
        assert connection is not None
        row = connection.execute(
            "SELECT name FROM sqlite_master WHERE type = 'table' AND name = 'coverage_upstream_empty'"
        ).fetchone()
    assert row is not None


def test_reconcile_rebuilds_the_ledger_cache_from_candles(tmp_path: Path) -> None:
    store = _store(tmp_path, _Provider())
    stamps = [START, START + HOUR_MS, START + 3 * HOUR_MS]
    store.write_range("BTCUSDT", "1h", stamps[0], stamps[-1], [_kline(ts) for ts in stamps])
    CoverageFacts(store.database).replace_coverage_spans(
        "BTCUSDT", "1h", START, START + 3 * HOUR_MS, (), "2026-01-01T00:00:00+00:00"
    )
    corrupted = store.coverage("BTCUSDT", "1h")
    assert corrupted is not None
    assert corrupted.holes == ()

    dry = reconcile_market_coverage(tmp_path, apply=False)
    assert any(
        result.symbol == "BTCUSDT" and result.changed and not result.applied for result in dry
    )
    still_corrupted = store.coverage("BTCUSDT", "1h")
    assert still_corrupted is not None and still_corrupted.holes == ()

    applied = reconcile_market_coverage(tmp_path, apply=True)
    assert any(
        result.symbol == "BTCUSDT" and result.changed and result.applied for result in applied
    )
    repaired = store.coverage("BTCUSDT", "1h")
    assert repaired is not None
    assert repaired.holes == ((START + 2 * HOUR_MS, START + 2 * HOUR_MS),)
