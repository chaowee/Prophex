"""读路径的取数判据：窗口里的一根洞、以及热尾的相邻性。

单独成文件是因为 `test_market_store.py` 顶到了 750 行预算，而这两条讲的是**读窗口该不该去上游**
与**热尾该不该拼上去**——与 `test_market_store_fetch.py` 那两个文件的分工不重叠、也不适合塞进
任何一个（前者管台账几何与写路径，后者管翻页取数与错误路径）。
"""

from __future__ import annotations

from collections.abc import Iterator
from datetime import UTC, datetime
from pathlib import Path

import pytest
from _market_store_helpers import _kline

from prophex_gateway.services.market_store.store import (
    TIMEFRAME_MS,
    MarketDataStore,
)
from prophex_gateway.services.market_store.time_utils import iso_to_epoch_ms

HOUR_MS = TIMEFRAME_MS["1h"]
START = iso_to_epoch_ms("2026-01-01T00:00:00+00:00")


class _FakeKlinesProvider:
    """无限深的上游：`start_time` 那一问答"最早在 epoch 那一格"，其余按 `end_time` 往回给。"""

    def __init__(self) -> None:
        self.calls: list[dict[str, object]] = []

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
            return [_kline(0)]
        end_epoch = (
            int(datetime.fromtimestamp(end_time.timestamp(), tz=UTC).timestamp() * 1000)
            if end_time is not None
            else int(datetime.now(UTC).timestamp() * 1000)
        )
        base = end_epoch - (end_epoch % interval_ms)
        count = limit
        if start_time is not None:
            start_epoch = int(
                datetime.fromtimestamp(start_time.timestamp(), tz=UTC).timestamp() * 1000
            )
            start_floor = start_epoch - (start_epoch % interval_ms)
            count = max(0, min(count, (base - start_floor) // interval_ms + 1))
        return [_kline(base - index * interval_ms) for index in range(count - 1, -1, -1)]


@pytest.fixture
def provider() -> _FakeKlinesProvider:
    return _FakeKlinesProvider()


@pytest.fixture
def store(tmp_path: Path, provider: _FakeKlinesProvider) -> Iterator[MarketDataStore]:
    yield MarketDataStore(tmp_path, provider, max_pages_per_request=2, auto_fill_limit=10_000)


def _at(ts_ms: int) -> datetime:
    return datetime.fromtimestamp(ts_ms / 1000, tz=UTC)


def _write(store: MarketDataStore, ts_ms_list: list[int]) -> None:
    """按升序时间戳写入一段——必须走 `write_range`：只有它会记账，而台账只按**跨度**记。"""
    store.write_range(
        "BTCUSDT", "1h", ts_ms_list[0], ts_ms_list[-1], [_kline(ts) for ts in ts_ms_list]
    )


def _freeze_now(store: MarketDataStore, now_ms: int) -> None:
    """冻住库的时钟：判定窗口的右端（`closed_boundary`）与自动补数上限都要读它。"""
    store.now = lambda: now_ms


def test_a_single_interior_hole_fetches_even_when_the_read_window_looks_full(
    store: MarketDataStore, provider: _FakeKlinesProvider, monkeypatch: pytest.MonkeyPatch
) -> None:
    """一根内部的洞就要补：两个计数混用会让"正好少一格"读成"已取满"。

    判据 2 原来拿**读窗口**（含端点，limit+1 格）的行数去比 `possible`（**取数窗口**
    `[fill_start, fill_end]`，limit 格的上限）：`row_count == limit` 时直接 return False，
    判据 4 永远够不着——台账里记着洞、读路径再也不补。上游无限深（边界已知为 epoch），
    判据 2 是唯一可能挡住取数的那条路，所以这一条能把它钉住。
    """
    monkeypatch.setattr(store, "now", lambda: START + 12 * HOUR_MS)
    # 读窗口 = [START-1h, START+10h] 共 12 格。台账只按**跨度**记账，所以洞要写成"两段不邻的写入"
    # （真实路径正是这个形状：分两次下到两段、或流中断之后又收到一根关盘的）。
    hole = START + 5 * HOUR_MS
    _write(store, [START - HOUR_MS, *[START + i * HOUR_MS for i in range(5)]])
    _write(store, [START + i * HOUR_MS for i in range(6, 11)])
    assert store.probe_earliest_known("BTCUSDT", "1h") == 0  # 边界已知：上游要到 epoch
    calls_before = len(provider.calls)

    rows = store.get_window("BTCUSDT", "1h", 11, _at(START + 10 * HOUR_MS))

    assert len(provider.calls) == calls_before + 1, "一根内部的洞就该去上游补，不是「已经取满」"
    assert any(iso_to_epoch_ms(str(row["ts"])) == hole for row in rows), "补回来的那一根要在载荷里"


def test_the_tail_is_only_stitched_when_it_is_adjacent(store: MarketDataStore) -> None:
    """热尾与库内容隔了一格以上时**不接**：接上去在图上就是一段编出来的连续（窗口侧）。

    "不许接出不存在的连续"只在实时并入那一侧有守卫（`realtimeMergeVerdict`），窗口侧没有。
    补不回来的那一格（上游没有）应当如实留成洞，而不是让载荷看起来连续。
    """
    _write(store, [START, START + HOUR_MS])  # 库：START、START+1h
    window = store.read_window("BTCUSDT", "1h", START, START + HOUR_MS)

    store.apply_realtime_kline("BTCUSDT", "1h", _kline(START + 6 * HOUR_MS), False)
    assert len(store._merge_tail("BTCUSDT", "1h", window)) == 2, "隔了 5 格的热尾不许拼上去"

    # 同一条规则的另一半：相邻的那一格照接。
    store.apply_realtime_kline("BTCUSDT", "1h", _kline(START + 2 * HOUR_MS), False)
    merged = store._merge_tail("BTCUSDT", "1h", window)
    assert len(merged) == 3
    assert iso_to_epoch_ms(str(merged[-1]["ts"])) == START + 2 * HOUR_MS


def test_an_interior_hole_fetches_even_when_an_upstream_boundary_shortens_the_window(
    store: MarketDataStore, provider: _FakeKlinesProvider, monkeypatch: pytest.MonkeyPatch
) -> None:
    """** 修的就是这一格**：边界把窗口截短时，行数会"凑够"——而洞还在窗口里。

    窗口伸到"上游最早一根"之外时，`possible` 只数**边界以内**的格数；库里比边界更早的那几根
    （边界是探测来的，可能比库里实有的更晚——一段被截短的上游回答就能造出这种账）照样计进
    `fill_row_count`，于是"行数 ≥ possible"成立、读路径判"已取满"直接收工：中间那个洞此后没有
    任何路径去补，每一次读窗口都把带洞的载荷原样交出去（前端看到的永久断层就是这么来的）。
    判据采用先看台账的洞之后，这一条必须去取数。
    """
    monkeypatch.setattr(store, "now", lambda: START + 12 * HOUR_MS)
    boundary = START + 6 * HOUR_MS
    hole = START + 7 * HOUR_MS
    # 库：比"边界"更早的一段（下游此前下过的深历史）+ 更晚的一段，中间缺 [START+7h, START+8h]。
    _write(store, [START + 2 * HOUR_MS, START + 3 * HOUR_MS])
    _write(store, [START + 9 * HOUR_MS, START + 10 * HOUR_MS, START + 11 * HOUR_MS])
    monkeypatch.setattr(store, "_ask_earliest_known", lambda *_args, **_kwargs: boundary)
    assert store.probe_earliest_known("BTCUSDT", "1h") == boundary
    calls_before = len(provider.calls)

    rows = store.get_window("BTCUSDT", "1h", 11, _at(START + 11 * HOUR_MS))

    assert len(provider.calls) > calls_before, "洞还在窗口里，就不许判成「已取满」"
    assert any(iso_to_epoch_ms(str(row["ts"])) == hole for row in rows), "补回来的那一根要在载荷里"


def test_the_declaration_names_what_is_missing_and_why(store: MarketDataStore) -> None:
    """完整性声明的形状：缺在哪、为什么缺——每一段一个理由，边界贴 K 线开盘时间。

    这一份声明就是交给前端的那份（`MarketChartCoverage.missing`），所以它必须**与读路径答的
    那个窗口同源**（同一个 `window_bounds`）、右端收在已收盘那一格，且边缘是**格点**——前端要按
    它数根数、显示时刻。
    """
    _freeze_now(store, START + 5 * HOUR_MS + 20 * 60 * 1000)  # 落在 START+5h 这一格中间
    _write(store, [START, START + HOUR_MS])  # 库：START、START+1h
    _write(store, [START + 3 * HOUR_MS, START + 4 * HOUR_MS])  # 再写一段 ⇒ 台账记下 [START+2h] 的洞

    gaps = store.window_gaps("BTCUSDT", "1h", 5)

    assert [(gap.start, gap.end, gap.reason) for gap in gaps] == [
        (START + 2 * HOUR_MS, START + 2 * HOUR_MS, "pending_fill")
    ]


def test_the_declaration_never_reports_the_forming_bar_as_missing(store: MarketDataStore) -> None:
    """正在形成的那一根不算缺口：它可以来自实时热尾、也可以暂时没有——两种都不是"缺一根"。"""
    _freeze_now(store, START + 5 * HOUR_MS + 20 * 60 * 1000)
    _write(store, [START + i * HOUR_MS for i in range(5)])  # 库：START..START+4h（已收盘的都齐）

    assert store.window_gaps("BTCUSDT", "1h", 5) == []
