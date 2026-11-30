"""MarketDataStore（按交易对分文件的行情库）测试。"""

from __future__ import annotations

import sqlite3
import time
from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from pathlib import Path

import pytest
from _market_store_helpers import _kline, _window_ts, _write

from prophex_gateway.models.market_store import CoverageRecord
from prophex_gateway.models.tasks import SYMBOL_PATTERN
from prophex_gateway.services.market_store.coverage import (
    grid_floor,
    missing_ranges,
)
from prophex_gateway.services.market_store.store import (
    MARKET_STORE_SCHEMA_VERSION,
    TIMEFRAME_MS,
    MarketDataStore,
)
from prophex_gateway.services.market_store.time_utils import (
    datetime_to_epoch_ms,
    iso_to_epoch_ms,
)

HOUR_MS = TIMEFRAME_MS["1h"]
START = iso_to_epoch_ms("2026-01-01T00:00:00+00:00")


class _FakeKlinesProvider:
    """按 `end_time` 往回给出确定性的 K 线；记录每次调用，供"取了几次"类断言使用。

    两个可选的"上游事实"旋钮，都对应真实上游的一个真实限制：

    - `cap`：**一次请求最多返回多少根**（`limit` 的上游上限）。
    - `earliest_ms`：**历史最早到哪一根**（上游只从这里开始有 K 线）。不设它等于一个"无限深"
      的上游——那正是多数用例想要的（缺数据只可能来自库里没取）。
    """

    def __init__(self, *, cap: int | None = None, earliest_ms: int | None = None) -> None:
        self.calls: list[dict[str, object]] = []
        self.cap = cap
        self.earliest_ms = earliest_ms

    def get_klines(
        self,
        symbol: str,
        interval: str = "1h",
        limit: int = 240,
        *,
        start_time: datetime | None = None,
        end_time: datetime | None = None,
    ) -> list[dict[str, object]]:
        self.calls.append({"symbol": symbol, "interval": interval, "limit": limit})
        interval_ms = TIMEFRAME_MS[interval]
        if start_time is not None and end_time is None:
            # "上游最早一根"（`probe_earliest_known` 就是 `start_time=epoch 0, limit=1`）。
            # 无限深的假上游按 `start_time` 所在那一格回答——真实上游正是"从 startTime 起返回"。
            oldest = self.earliest_ms
            if oldest is None:
                oldest = grid_floor(datetime_to_epoch_ms(start_time), interval)
            return [_kline(oldest)]
        end_epoch = (
            datetime_to_epoch_ms(end_time) if end_time is not None else int(time.time() * 1000)
        )
        # 与 store 用**同一个**周期网格：假提供者若自己再写一次取模，1w 上它就会生成一批
        # 周四的"周 K"，把被测的 store 衬托成正确的——假数据必须与真实上游同形。
        base = grid_floor(end_epoch, interval)
        floor_ms = self.earliest_ms
        if start_time is not None:
            start_floor = grid_floor(datetime_to_epoch_ms(start_time), interval)
            floor_ms = max(floor_ms, start_floor) if floor_ms is not None else start_floor
        count = min(limit, self.cap) if self.cap is not None else limit
        if floor_ms is not None:
            depth = (base - floor_ms) // interval_ms + 1
            count = max(0, min(count, depth))
        return [_kline(base - index * interval_ms) for index in range(count - 1, -1, -1)]


@pytest.fixture
def provider() -> _FakeKlinesProvider:
    return _FakeKlinesProvider()


@pytest.fixture
def store(tmp_path: Path, provider: _FakeKlinesProvider) -> Iterator[MarketDataStore]:
    instance = MarketDataStore(tmp_path, provider, max_pages_per_request=2, auto_fill_limit=10_000)
    try:
        yield instance
    finally:
        instance.close()


def _hours(count: int, *, offset: int = 0) -> list[int]:
    return [START + (offset + index) * HOUR_MS for index in range(count)]


def _at(ts_ms: int) -> datetime:
    return datetime.fromtimestamp(ts_ms / 1000, tz=UTC)


def test_schema_creates_both_tables_and_records_its_version(
    store: MarketDataStore, tmp_path: Path
) -> None:
    _write(store, "BTCUSDT", _hours(1))

    with sqlite3.connect(tmp_path / "BTCUSDT.db") as connection:
        tables = {
            str(row[0])
            for row in connection.execute(
                "SELECT name FROM sqlite_master WHERE type = 'table'"
            ).fetchall()
        }
        version = int(connection.execute("PRAGMA user_version").fetchone()[0])

    assert {"candles", "coverage"} <= tables
    assert version == MARKET_STORE_SCHEMA_VERSION


def test_write_range_is_idempotent_and_the_last_write_wins(store: MarketDataStore) -> None:
    hours = _hours(3)
    _write(store, "BTCUSDT", hours)
    store.write_range(
        "BTCUSDT", "1h", hours[0], hours[-1], [_kline(ts, close="101") for ts in hours]
    )

    rows = store.read_window("BTCUSDT", "1h", hours[0], hours[-1])
    assert len(rows) == 3
    assert [row["close"] for row in rows] == ["101", "101", "101"]


def test_a_partial_row_does_not_erase_stored_optional_columns(store: MarketDataStore) -> None:
    """实时流只带 6 个字段；它不能把 REST 取回来的真实值抹成 NULL。"""
    ts = START
    store.write_range(
        "BTCUSDT",
        "1h",
        ts,
        ts,
        [
            _kline(
                ts,
                quote_volume="555",
                trade_count=7,
                taker_buy_base_volume="1.5",
                taker_buy_quote_volume="150",
            )
        ],
    )
    store.write_range("BTCUSDT", "1h", ts, ts, [_kline(ts, close="101")])

    row = store.read_window("BTCUSDT", "1h", ts, ts)[0]
    assert row["close"] == "101"
    assert row["quote_volume"] == "555"
    assert row["trade_count"] == 7
    assert row["taker_buy_base_volume"] == "1.5"
    assert row["taker_buy_quote_volume"] == "150"


def test_a_full_row_updates_stale_optional_columns(store: MarketDataStore) -> None:
    """当后续完整回补带来新的非空成交额/笔数时，必须更新旧值（修正反向 COALESCE 锁死旧值缺陷）。"""
    ts = START
    store.write_range(
        "BTCUSDT",
        "1h",
        ts,
        ts,
        [_kline(ts, quote_volume="100", trade_count=2)],
    )
    store.write_range(
        "BTCUSDT",
        "1h",
        ts,
        ts,
        [
            _kline(
                ts,
                close="105",
                quote_volume="888",
                trade_count=42,
                taker_buy_base_volume="4.2",
                taker_buy_quote_volume="440",
            )
        ],
    )

    row = store.read_window("BTCUSDT", "1h", ts, ts)[0]
    assert row["close"] == "105"
    assert row["quote_volume"] == "888"
    assert row["trade_count"] == 42
    assert row["taker_buy_base_volume"] == "4.2"
    assert row["taker_buy_quote_volume"] == "440"


def test_explicit_end_time_in_forming_bar_never_persists_unclosed_bar(
    store: MarketDataStore, monkeypatch: pytest.MonkeyPatch
) -> None:
    """显式传入当前未收盘格内的 end_time 时，自动补数不得把未收盘 K 线写入不可变表。"""
    now_ms = START + 5 * HOUR_MS + 15 * 60 * 1000
    monkeypatch.setattr(store, "now", lambda: now_ms)

    rows = store.get_window("BTCUSDT", "1h", 3, end_time=_at(now_ms))
    persisted = store.read_window("BTCUSDT", "1h", START, START + 6 * HOUR_MS)

    assert all(iso_to_epoch_ms(str(r["ts"])) <= START + 4 * HOUR_MS for r in persisted)
    assert all(iso_to_epoch_ms(str(r["ts"])) <= START + 4 * HOUR_MS for r in rows)
    record = store.coverage("BTCUSDT", "1h")
    assert record is not None
    assert record.covered_to == START + 4 * HOUR_MS


def test_data_lands_before_the_ledger_so_an_interruption_under_claims(
    store: MarketDataStore, monkeypatch: pytest.MonkeyPatch
) -> None:
    """记账失败时留下的是"数据在、账上没有"——宁可下次重取，也不能账上说有、实际没有。

    打断点是**存储层的 `upsert_coverage`**（记账现在是它的事，`store.write_range` 只负责
    按"先落数据、再记账"的顺序调它们）——所以这条用例必须钉在那一层，钉在 `store` 上就
    变成在测一个已经不存在的私有方法。
    """
    hours = _hours(2)

    def _interrupt(*args: object, **kwargs: object) -> None:
        raise RuntimeError("interrupted")

    monkeypatch.setattr(store._database, "upsert_coverage", _interrupt)
    with pytest.raises(RuntimeError):
        _write(store, "BTCUSDT", hours)

    assert len(store.read_window("BTCUSDT", "1h", hours[0], hours[-1])) == 2
    assert store.coverage("BTCUSDT", "1h") is None


def test_coverage_without_any_write_is_none_not_zero(store: MarketDataStore) -> None:
    assert store.coverage("BTCUSDT", "1h") is None


def test_coverage_merges_a_batch_that_ends_one_bar_before_the_stored_span(
    store: MarketDataStore,
) -> None:
    """图表的往前补一屏正是这个形状：新批的最后一根紧挨着已有的最旧那根。"""
    _write(store, "BTCUSDT", _hours(3))
    _write(store, "BTCUSDT", _hours(3, offset=-3))

    record = store.coverage("BTCUSDT", "1h")
    assert record is not None
    assert record.covered_from == START - 3 * HOUR_MS
    assert record.covered_to == START + 2 * HOUR_MS
    assert record.holes == ()
    assert record.updated_at != ""


def test_coverage_records_the_gap_between_two_disjoint_downloads(store: MarketDataStore) -> None:
    """先下 2026-01 再下更远的一段：中间那段确实没有，台账必须如实说缺。"""
    _write(store, "BTCUSDT", _hours(3))
    _write(store, "BTCUSDT", _hours(3, offset=10))

    record = store.coverage("BTCUSDT", "1h")
    assert record is not None
    assert record.covered_from == START
    assert record.covered_to == START + 12 * HOUR_MS
    assert record.holes == ((START + 3 * HOUR_MS, START + 9 * HOUR_MS),)


def test_missing_ranges_covers_none_partial_and_no_ledger() -> None:
    full = CoverageRecord("1h", START, START + 5 * HOUR_MS, (), "2026-01-01T00:00:00+00:00")

    # 没有台账 = 整段都缺（不是"覆盖为零"）。
    assert missing_ranges(None, START, START + 5 * HOUR_MS) == [(START, START + 5 * HOUR_MS)]
    # 完全覆盖。
    assert missing_ranges(full, START, START + 5 * HOUR_MS) == []
    # 左右单边缺。
    assert missing_ranges(full, START - 2 * HOUR_MS, START + 5 * HOUR_MS) == [
        (START - 2 * HOUR_MS, START - 1)
    ]
    assert missing_ranges(full, START, START + 8 * HOUR_MS) == [
        (START + 5 * HOUR_MS + 1, START + 8 * HOUR_MS)
    ]
    # 空区间与倒置区间都不算缺。
    assert missing_ranges(full, START + HOUR_MS, START + HOUR_MS - 1) == []


def test_missing_ranges_reports_the_hole_inside_the_span() -> None:
    holed = CoverageRecord(
        "1h",
        START,
        START + 5 * HOUR_MS,
        ((START + HOUR_MS, START + 3 * HOUR_MS),),
        "2026-01-01T00:00:00+00:00",
    )
    assert missing_ranges(holed, START, START + 5 * HOUR_MS) == [
        (START + HOUR_MS, START + 3 * HOUR_MS)
    ]


def test_an_unsafe_symbol_is_rejected_before_any_file_is_created(
    store: MarketDataStore, tmp_path: Path
) -> None:
    for unsafe in ("../evil", "btc/usdt", "", "btcusdt"):
        with pytest.raises(ValueError):
            _write(store, unsafe, _hours(1))

    assert list(tmp_path.iterdir()) == []


def test_the_store_never_rejects_a_symbol_the_canonical_grammar_accepts(
    store: MarketDataStore,
) -> None:
    """本层的 symbol 校验是**规范正则的超集**，不能比它更严。

    这里回答的是"这串字符能不能安全当文件名"，与"它是不是合法交易对"是两个问题；
    放宽一档（允许 `_`、放到 32 位）换来一条性质：**本层永不拒绝上游与自选链路接受的交易对**。

    那条性质不是装饰：`diagnostics_service` 的覆盖检查直接调本层，一旦这里比别处更严，
    一个合法交易对就会让它抛 `ValueError`，整个 `/diagnostics/summary` 变成 503。
    所以这条关系要钉住，而不是"靠巧合成立"。
    """
    accepted = ("BTCUSDT", "1000PEPEUSDT", "AB", "A" * 20)
    for symbol in accepted:
        assert SYMBOL_PATTERN.match(symbol), f"前提：{symbol} 是规范语法接受的交易对"
        store._validate_symbol(symbol)

    # 规范语法拒绝、本层接受的两种：**这正是"超集"的意思**，不是漏网。
    # 写出来是为了让放宽的那一档可见——将来有人想收紧时，会先看到这里。
    only_the_store_accepts = ("A" * 21, "BTC_USDT")
    for symbol in only_the_store_accepts:
        assert not SYMBOL_PATTERN.match(symbol), f"前提：{symbol} 不该通过规范语法"
        store._validate_symbol(symbol)

    # 反向：放宽不等于放弃文件名安全，该拒的仍然拒。
    for rejected in ("../evil", "btc/usdt", "", "btcusdt", "A"):
        with pytest.raises(ValueError):
            store._validate_symbol(rejected)


def test_each_symbol_gets_its_own_file(store: MarketDataStore, tmp_path: Path) -> None:
    _write(store, "BTCUSDT", _hours(2))
    _write(store, "ETHUSDT", _hours(1, offset=5))

    assert sorted(path.name for path in tmp_path.glob("*.db")) == ["BTCUSDT.db", "ETHUSDT.db"]
    assert len(store.read_window("BTCUSDT", "1h", START, START + 5 * HOUR_MS)) == 2
    assert len(store.read_window("ETHUSDT", "1h", START, START + 5 * HOUR_MS)) == 1
    store.close()
    assert sorted(path.name for path in tmp_path.iterdir()) == ["BTCUSDT.db", "ETHUSDT.db"]


def test_a_filled_hole_is_written_off_from_the_ledger(store: MarketDataStore) -> None:
    """洞被补上之后必须销账：不销的话，下载流程会照着这个已经不存在的洞反复重取同一段。"""
    _write(store, "BTCUSDT", _hours(3))
    _write(store, "BTCUSDT", _hours(3, offset=10))
    opened = store.coverage("BTCUSDT", "1h")
    assert opened is not None
    assert opened.holes == ((START + 3 * HOUR_MS, START + 9 * HOUR_MS),)

    # 补上洞的前半：洞要收缩（且边界贴齐到 K 线），而不是原样留着。
    _write(store, "BTCUSDT", _hours(3, offset=3))
    half_filled = store.coverage("BTCUSDT", "1h")
    assert half_filled is not None
    assert half_filled.holes == ((START + 6 * HOUR_MS, START + 9 * HOUR_MS),)

    # 补齐剩下的那根（洞是 3h–9h 共 7 根，前两笔只补到 8h）：彻底销账。
    _write(store, "BTCUSDT", _hours(4, offset=6))
    filled = store.coverage("BTCUSDT", "1h")
    assert filled is not None
    assert filled.holes == ()


def test_an_unsupported_timeframe_is_rejected_before_anything_is_written(
    store: MarketDataStore, tmp_path: Path
) -> None:
    """周期要在这里就拦住：晚一步会先把行写进去再报错，留下"账上没有、库里有的"孤儿行。"""
    ts = START
    with pytest.raises(ValueError):
        store.write_range("BTCUSDT", "5m", ts, ts, [_kline(ts)])

    assert store.coverage("BTCUSDT", "1h") is None
    assert list(tmp_path.iterdir()) == []


def test_reading_an_unsupported_timeframe_raises_instead_of_returning_empty(
    store: MarketDataStore,
) -> None:
    """空数组读起来是"这一段没有数据"，而真相是"这个周期不支持"——两个结论不能混成一个。"""
    _write(store, "BTCUSDT", _hours(1))

    with pytest.raises(ValueError):
        store.read_window("BTCUSDT", "5m", START, START + HOUR_MS)
    with pytest.raises(ValueError):
        store.coverage("BTCUSDT", "5m")


ANCHOR = START + 24 * HOUR_MS


def test_cold_start_fetches_once_and_then_serves_from_local(
    store: MarketDataStore, provider: _FakeKlinesProvider
) -> None:
    assert len(store.get_window("BTCUSDT", "1h", 5, _at(ANCHOR))) == 5
    assert len(provider.calls) == 1

    assert len(store.get_window("BTCUSDT", "1h", 5, _at(ANCHOR))) == 5
    assert len(provider.calls) == 1  # 本地命中：零额外请求


def test_an_older_window_is_paged_in_and_merges_into_the_same_ledger(
    store: MarketDataStore, provider: _FakeKlinesProvider
) -> None:
    store.get_window("BTCUSDT", "1h", 5, _at(ANCHOR))

    assert len(store.get_window("BTCUSDT", "1h", 5, _at(ANCHOR - 5 * HOUR_MS))) == 5
    assert len(provider.calls) == 2

    record = store.coverage("BTCUSDT", "1h")
    assert record is not None
    # 两段正好相差一个周期 ⇒ 连续：跨度合并、且不记洞（旧实现只看毫秒相接会在这里误记一个洞）。
    assert record.covered_from == ANCHOR - 9 * HOUR_MS
    assert record.covered_to == ANCHOR
    assert record.holes == ()


def test_the_auto_fill_limit_anchors_to_now_so_an_old_window_is_not_fetched(
    tmp_path: Path, provider: _FakeKlinesProvider
) -> None:
    store = MarketDataStore(tmp_path, provider, max_pages_per_request=2, auto_fill_limit=3)
    store.get_window("BTCUSDT", "1h", 3)

    assert len(provider.calls) == 1
    # 上限的锚点是"现在"而不是窗口终点：给一个久远的 end_time 不能绕开它。
    assert store.get_window("BTCUSDT", "1h", 3, _at(START)) == []
    assert len(provider.calls) == 1


def test_concurrent_downloads_of_the_same_range_fetch_once(
    store: MarketDataStore, provider: _FakeKlinesProvider
) -> None:
    range_start = START - 20 * HOUR_MS
    with ThreadPoolExecutor(max_workers=2) as pool:
        futures = [
            pool.submit(store.ensure_range, "BTCUSDT", "1h", range_start, START) for _ in range(2)
        ]
        for future in futures:
            future.result()

    assert len(provider.calls) == 1


def test_a_closed_stream_bar_that_touches_the_stored_span_extends_the_ledger(
    store: MarketDataStore,
) -> None:
    _write(store, "BTCUSDT", _hours(2))

    store.apply_realtime_kline("BTCUSDT", "1h", _kline(START + 2 * HOUR_MS), True)

    record = store.coverage("BTCUSDT", "1h")
    assert record is not None
    assert record.covered_to == START + 2 * HOUR_MS
    assert record.holes == ()


def test_a_closed_stream_bar_far_ahead_is_recorded_as_a_hole_not_hidden(
    store: MarketDataStore,
) -> None:
    """网关重启后库里为空、流推来第一根关盘 K 线——旧实现会在它前面留一个谁都看不见的洞。"""
    _write(store, "BTCUSDT", _hours(2))

    store.apply_realtime_kline("BTCUSDT", "1h", _kline(START + 10 * HOUR_MS), True)

    record = store.coverage("BTCUSDT", "1h")
    assert record is not None
    assert record.covered_to == START + 10 * HOUR_MS
    assert record.holes == ((START + 2 * HOUR_MS, START + 9 * HOUR_MS),)


def test_the_read_path_fills_an_interior_hole(
    store: MarketDataStore, provider: _FakeKlinesProvider
) -> None:
    """新机制的核心见证：旧实现只补两端，内部空洞永远补不上。"""
    _write(store, "BTCUSDT", _hours(2))
    store.apply_realtime_kline("BTCUSDT", "1h", _kline(START + 10 * HOUR_MS), True)
    calls_before = len(provider.calls)

    rows = store.get_window("BTCUSDT", "1h", 11, _at(START + 10 * HOUR_MS))

    assert len(rows) == 11
    assert len(provider.calls) == calls_before + 1
    filled = store.coverage("BTCUSDT", "1h")
    assert filled is not None
    assert filled.holes == ()


def test_a_gap_fill_does_not_refetch_the_newest_bar_again(
    store: MarketDataStore, provider: _FakeKlinesProvider, monkeypatch: pytest.MonkeyPatch
) -> None:
    """缺口与 refresh_newest 同时成立时只取一次——否则 WS 断连期间每轮白跑一次小请求。"""

    def _frozen_now() -> int:
        return ANCHOR

    monkeypatch.setattr(store, "now", _frozen_now)
    store.get_window("BTCUSDT", "1h", 3, refresh_newest=True)

    assert len(provider.calls) == 1


def test_refresh_newest_still_fires_when_the_ledger_shows_no_gap(
    store: MarketDataStore, provider: _FakeKlinesProvider, monkeypatch: pytest.MonkeyPatch
) -> None:
    """那条路径不能被关掉：库里看着"齐了"，可最新那根可能已经过时（WS 断连）。"""

    def _frozen_now() -> int:
        return ANCHOR

    monkeypatch.setattr(store, "now", _frozen_now)
    store.get_window("BTCUSDT", "1h", 3)
    assert len(provider.calls) == 1

    store.get_window("BTCUSDT", "1h", 3, refresh_newest=True)
    assert len(provider.calls) == 2  # 无缺口，但显式刷新仍取一次


# --- 上游边界以内不再取数：边界只解释"上游有没有"，不解释内部空洞 ----------------
# 这一族（含重探）住在 `test_market_store_boundary.py`：本文件顶到 750 行预算，按同一
# 先例拆出去（见 `test_market_store_read_path.py` 的说明）。


def test_ensure_range_reports_whether_it_actually_fetched(
    store: MarketDataStore, provider: _FakeKlinesProvider
) -> None:
    assert store.ensure_range("BTCUSDT", "1h", START - 2 * HOUR_MS, START) is True
    assert store.ensure_range("BTCUSDT", "1h", START - 2 * HOUR_MS, START) is False


def test_the_forming_bar_is_merged_from_memory_but_never_persisted(
    store: MarketDataStore, provider: _FakeKlinesProvider, monkeypatch: pytest.MonkeyPatch
) -> None:
    forming_ts = ANCHOR + HOUR_MS

    def _frozen_now() -> int:
        return forming_ts

    monkeypatch.setattr(store, "now", _frozen_now)
    store.get_window("BTCUSDT", "1h", 3, _at(ANCHOR))
    store.apply_realtime_kline("BTCUSDT", "1h", _kline(forming_ts, close="777"), False)

    # 流的行为：未关盘那根绝不落库（关盘才不可变）。
    assert store.read_window("BTCUSDT", "1h", forming_ts, forming_ts) == []
    # 读路径会去上游补上这一格（那是 REST 取回的临时值，旧行为如此），而热尾覆盖它的值。
    latest = store.get_window("BTCUSDT", "1h", 3)
    assert latest[-1]["close"] == "777"

    store.close()
    assert store.coverage("BTCUSDT", "1h") is not None  # 关的是内存热尾，不是库


def _shortfall_now(store: MarketDataStore, monkeypatch: pytest.MonkeyPatch, ms: int) -> None:
    """把 "现在" 钉在用例自己的时间轴上（窗口右端锚在现在，真实时钟会漂）。"""
    monkeypatch.setattr(store, "now", lambda: ms)


# 判据的几何（与 `get_window` 的取数窗口逐格对齐，写错一格 `covered` 就永远为假）：
#
# 窗口 = [closed_end - (limit - 1) * 1h, closed_end] ← 两端都算，恰好 limit 格
# closed_end = `coverage.closed_boundary` = 这个窗口里最后一根**已收盘**的开盘时间
#
# 右端取 `closed_end` 而不是 `now`：形成中的那一格关盘才落库，把它算进"该有"会造出一个
# **永远补不上的缺口**（每次分析都白跑一趟上游）。左端取 limit-1 而不是 limit：
# `get_window` 读的是 `[end - limit*interval, end]`（比 limit 多一格），但取数只覆盖
# limit-1 格——用读窗口的左端同样会多出一格假缺口。
_SHORTFALL_NOW = START + 200 * HOUR_MS  # 恰好落在整点上
#: 此刻正好压在格点上时，"当前那一格"就是还在形成的那一格，已收盘的最后一根在它前面一格。
#: 下面那些"库里写满窗口"的用例都以这一格为右端；`test_shortfall_is_zero_when_now_is_mid_bar`
#: 走的是另一支（now 已经越过格点，当前格那根恰好关盘了），两条各自钉住 `ends_now` 的一侧。
_NEWEST_CLOSED = _SHORTFALL_NOW - HOUR_MS


def test_shortfall_reports_the_whole_window_when_nothing_was_ever_downloaded(
    store: MarketDataStore,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """从没记过账 = 整段都缺，而不是"覆盖为零"（`coverage` 返回 `None` 就是这个语义）。"""
    _shortfall_now(store, monkeypatch, _SHORTFALL_NOW)

    report = store.coverage_shortfall("BTCUSDT", "1h", 10)

    assert report.requested_bars == 10
    assert report.missing_bars == 10
    assert report.available_bars == 0
    assert report.covered is False


def test_shortfall_is_zero_when_the_window_is_fully_covered(
    store: MarketDataStore, monkeypatch: pytest.MonkeyPatch
) -> None:
    """窗口全在台账里 → 不缺。这里刻意让库里的根数**多于**窗口，证明判据看的是台账而不是行数。"""
    _shortfall_now(store, monkeypatch, _SHORTFALL_NOW)
    _write(store, "BTCUSDT", _window_ts(_NEWEST_CLOSED, 30))

    report = store.coverage_shortfall("BTCUSDT", "1h", 10)

    assert report.missing_bars == 0
    assert report.available_bars == 10
    assert report.covered is True


def test_shortfall_is_zero_when_now_is_mid_bar(
    store: MarketDataStore, monkeypatch: pytest.MonkeyPatch
) -> None:
    """**回归**：`now` 落在整点之间时，右端必须贴齐到最后一个整点，否则永远判"缺"。

    这是 2C 接线时踩到的真实缺陷：`coverage_shortfall` 起初直接用 `now` 作右端，而
    `get_window` 的取数上界是 `floor(now, 1h)`——形成中的那一格关盘才落库，谁也取不回来。
    于是库明明完整，判据仍报"缺 1 根"，每次分析都白跑一趟上游。
    """
    mid_bar = _SHORTFALL_NOW + HOUR_MS // 2
    _shortfall_now(store, monkeypatch, mid_bar)
    _write(store, "BTCUSDT", _window_ts(_SHORTFALL_NOW, 30))

    report = store.coverage_shortfall("BTCUSDT", "1h", 10)

    assert report.covered is True, "形成中的那一格不该被算成缺口"
    assert report.missing_bars == 0


def test_shortfall_can_judge_a_window_that_ends_in_the_past(
    store: MarketDataStore, monkeypatch: pytest.MonkeyPatch
) -> None:
    """`end_time` 让判据回答「**那段历史窗口**够不够」，而不是永远回答「现在那个窗口」。

    补这条的理由：这条分支此前没有任何调用方传过非 None 值，因此**没有被测过**——
    而一条没人走的分支等于没有实现（判历史窗口是真实需求：回看某一段图、核对一次下载结果）。
    语义上它必须与 `get_window(end_time=...)` 同源：右端同样贴到周期的**网格**上，
    而不是直接采信给定时刻（那正是 1w 上会落在没有 K 线的周四上的那种错）。
    """
    _shortfall_now(store, monkeypatch, _SHORTFALL_NOW)
    _write(store, "BTCUSDT", _window_ts(_SHORTFALL_NOW, 60))

    past_end = _SHORTFALL_NOW - 10 * HOUR_MS
    report = store.coverage_shortfall("BTCUSDT", "1h", 10, _at(past_end))

    assert report.covered is True
    assert report.window_end == past_end, "右端应是给定时刻所在的那一格"
    assert report.window_start == past_end - 9 * HOUR_MS

    # 反向：同一个库，把窗口挪到台账还没覆盖的地方 → 必须如实报缺。
    # 没有这一条，上面那句可以靠"永远 covered"通过——那是用假绿换真绿。
    beyond = store.coverage_shortfall("BTCUSDT", "1h", 10, _at(_SHORTFALL_NOW + 100 * HOUR_MS))
    assert beyond.covered is False
    assert beyond.missing_bars == 10


def test_shortfall_counts_only_the_uncovered_part_of_a_window(
    store: MarketDataStore, monkeypatch: pytest.MonkeyPatch
) -> None:
    """窗口一部分被覆盖时，缺的**只是**没覆盖的那一段——多算一根就会误判成"不完整"。

    `limit=10` 的窗口恰好跨 10 格（`closed_end - 9h` … `closed_end`，`closed_end` 见上面那段
    几何说明）。只写最右 4 根时，未覆盖的是 `closed_end - 9h` … `closed_end - 4h` 共 **6** 根。
    """
    _shortfall_now(store, monkeypatch, _SHORTFALL_NOW)
    covered = [(_NEWEST_CLOSED - index * HOUR_MS) for index in range(4)][::-1]
    _write(store, "BTCUSDT", covered)

    report = store.coverage_shortfall("BTCUSDT", "1h", 10)

    assert report.requested_bars == 10
    assert report.missing_bars == 6
    assert report.available_bars == 10 - 6
    assert report.covered is False


def test_shortfall_sees_an_interior_hole_not_just_the_edges(
    store: MarketDataStore, monkeypatch: pytest.MonkeyPatch
) -> None:
    """内部空洞必须被算成缺口——只看两端的话，这类洞在判据里根本不存在。

    空洞只能由**两次不相邻的写入**造出来：`write_range` 记的是它拿到的那个跨度
    （`[start, end]`），一次调用里跳过中间几根只会被记成"整段都有"。

    做法：在判据窗口内先写最旧那一根、再写除了它以外的一段，中间留出 3 根不写。
    """
    _shortfall_now(store, monkeypatch, _SHORTFALL_NOW)
    window = _window_ts(_NEWEST_CLOSED, 10)
    _write(store, "BTCUSDT", window[:1])  # 最旧一根
    _write(store, "BTCUSDT", window[4:])  # 跳过 window[1..3]，两段不相邻 → 记成空洞

    report = store.coverage_shortfall("BTCUSDT", "1h", 10)

    assert report.missing_bars == 3, "中间那 3 根必须被算成缺口"
    assert report.covered is False


def test_shortfall_never_exceeds_the_requested_bars(
    store: MarketDataStore, monkeypatch: pytest.MonkeyPatch
) -> None:
    """缺口按台账整段算、窗口只有 limit 根，所以必须钳到 limit——
    否则一个空库会报出比请求还大的数字，读起来像出了别的问题。"""
    _shortfall_now(store, monkeypatch, _SHORTFALL_NOW)

    report = store.coverage_shortfall("BTCUSDT", "1h", 5)

    assert report.missing_bars == 5
    assert report.available_bars == 0


def test_shortfall_does_not_create_a_database_file(
    store: MarketDataStore, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """读路径不得建库：否则"检查 50 个交易对的覆盖"会凭空造出 50 个空库。"""
    _shortfall_now(store, monkeypatch, _SHORTFALL_NOW)

    store.coverage_shortfall("NEVERSEEN", "1h", 10)

    assert not (tmp_path / "NEVERSEEN.db").exists()


def test_shortfall_rejects_an_unknown_timeframe(store: MarketDataStore) -> None:
    """未知周期抛错而不是返回"缺 0 根"——那会把"这个周期不支持"说成"数据齐全"。"""
    with pytest.raises(ValueError):
        store.coverage_shortfall("BTCUSDT", "7m", 10)
