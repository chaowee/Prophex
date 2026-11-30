"""上游边界这一族：取数判据认边界、重探纠正假边界、而它只解释"上游有没有"。

单独成文件是行数预算（`test_market_store.py` 那 750 行装不下了，与 `test_market_store_read_path.py`
的拆法同一个理由）：这里问的是**边界这一个事实**怎么被学到、被信任、被纠正，与写路径、
翻页取数、缺口几何各是一件事。假提供者按本仓惯例留在本文件（各文件的旋钮不同，不强行合并，
见 `_market_store_helpers` 的说明）。
"""

from __future__ import annotations

from collections.abc import Iterator
from datetime import UTC, datetime
from pathlib import Path

import pytest
from _market_store_helpers import _kline, _window_ts, _write

from prophex_gateway.services.market.binance_client import BinanceClientError
from prophex_gateway.services.market_store.coverage import grid_floor
from prophex_gateway.services.market_store.store import TIMEFRAME_MS, MarketDataStore
from prophex_gateway.services.market_store.time_utils import iso_to_epoch_ms

HOUR_MS = TIMEFRAME_MS["1h"]
START = iso_to_epoch_ms("2026-01-01T00:00:00+00:00")


class _FakeKlinesProvider:
    """一台可以"只有这么多历史"的假上游：`earliest_ms` 是历史最早那一根，`fail` 让它报错。

    探测（带 `start_time` 的调用）答"最早在 `earliest_ms` 那一格"；取数按 `end_time` 往回给，
    并**最多给到 `earliest_ms` 为止**——这正是"上游就这么多"的形态。
    """

    def __init__(self, *, earliest_ms: int | None = None) -> None:
        self.calls: list[dict[str, object]] = []
        self.earliest_ms = earliest_ms
        self.fail = False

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
        if self.fail:
            raise BinanceClientError("http_429")
        interval_ms = TIMEFRAME_MS[interval]
        if start_time is not None and end_time is None:
            oldest = self.earliest_ms
            if oldest is None:
                oldest = grid_floor(int(start_time.timestamp() * 1000), interval)
            return [_kline(oldest)]
        end_epoch = (
            int(end_time.timestamp() * 1000)
            if end_time is not None
            else int(datetime.now(UTC).timestamp() * 1000)
        )
        base = grid_floor(end_epoch, interval)
        floor_ms = self.earliest_ms
        if start_time is not None:
            start_floor = grid_floor(int(start_time.timestamp() * 1000), interval)
            floor_ms = max(floor_ms, start_floor) if floor_ms is not None else start_floor
        count = limit
        if floor_ms is not None:
            depth = (base - floor_ms) // interval_ms + 1
            count = max(0, min(count, depth))
        return [_kline(base - index * interval_ms) for index in range(count - 1, -1, -1)]


@pytest.fixture
def provider() -> _FakeKlinesProvider:
    """默认：无限深的上游（缺数据只可能来自库里没取）。"""
    return _FakeKlinesProvider()


@pytest.fixture
def store(tmp_path: Path, provider: _FakeKlinesProvider) -> Iterator[MarketDataStore]:
    yield MarketDataStore(tmp_path, provider, max_pages_per_request=2, auto_fill_limit=10_000)


def _hours(count: int, *, offset: int = 0) -> list[int]:
    return [START + (offset + index) * HOUR_MS for index in range(count)]


def _at(ts_ms: int) -> datetime:
    return datetime.fromtimestamp(ts_ms / 1000, tz=UTC)


def _shortfall_now(store: MarketDataStore, monkeypatch: pytest.MonkeyPatch, ms: int) -> None:
    """把 "现在" 钉在用例自己的时间轴上（窗口右端锚在现在，真实时钟会漂）。"""
    monkeypatch.setattr(store, "now", lambda: ms)


def test_a_window_inside_the_upstream_boundary_stops_asking_for_more(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """上游只有这么多时，读窗口**不再每轮白跑一趟**取数（1w 的等价场景）。

    这一条钉的是一处长期浪费：上游历史比所需窗口短（1w 上游约 365 根 < 所需 600 根）时，
    `_needs_fill` 的 `row_count < limit` **恒为真**，于是每次读窗口（看图、分析都在读）都去
    上游跑一趟，而那一趟注定什么都取不回来。台账里记下"上游最早一根"之后，"库里已经有
    边界以内能有的全部"就成了一个可判定的结论。
    """
    now = grid_floor(START + 600 * HOUR_MS, "1h")
    # 边界按**已收盘**的那几格算：此刻压在格点上，"当前那一格"还在形成，取数上界在它前面一格。
    provider = _FakeKlinesProvider(earliest_ms=now - 300 * HOUR_MS)
    store = MarketDataStore(tmp_path, provider, max_pages_per_request=2, auto_fill_limit=10_000)
    _shortfall_now(store, monkeypatch, now)

    # 第一次：库里什么都没有 → 取一趟，把上游能给的全取回来（300 根）。
    assert len(store.get_window("BTCUSDT", "1h", 600)) == 300
    assert store.probe_earliest_known("BTCUSDT", "1h") == now - 300 * HOUR_MS
    before = store.coverage("BTCUSDT", "1h")
    calls_before = len(provider.calls)

    rows = store.get_window("BTCUSDT", "1h", 600)

    assert len(rows) == 300
    assert len(provider.calls) == calls_before, "边界以内已经取满，不该再问上游"
    assert store.coverage("BTCUSDT", "1h") == before, "不取数就该连台账都不动一个字"


def test_reprobing_asks_again_and_only_moves_the_boundary_earlier(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """重探：台账非空也**再问一次**，而写库仍只往更早写——问到的更晚不会改坏事实。

    三件事一起钉：`probe_earliest_known` 的短路照旧（一辈子一次），`reprobe_earliest_known`
    每次都问；问到的更早 → 台账跟过去；问到的更晚 → 台账保留更早的那个（返回值如实说"这次
    问到的是哪一根"，两者是两个事实）。
    """
    now = grid_floor(START + 600 * HOUR_MS, "1h")
    provider = _FakeKlinesProvider(earliest_ms=now - 500 * HOUR_MS)
    store = MarketDataStore(tmp_path, provider, max_pages_per_request=2, auto_fill_limit=10_000)
    _shortfall_now(store, monkeypatch, now)
    assert store.probe_earliest_known("BTCUSDT", "1h") == now - 500 * HOUR_MS
    calls_after_first = len(provider.calls)

    # 1) 台账非空：`probe_earliest_known` 照旧短路，一个请求都不发。
    assert store.probe_earliest_known("BTCUSDT", "1h") == now - 500 * HOUR_MS
    assert len(provider.calls) == calls_after_first, "一辈子一次：那条路不再问"

    # 2) 重探每次都问，且问到更早就把台账改早（这正是"假边界"的唯一纠正路径）。
    provider.earliest_ms = now - 900 * HOUR_MS
    assert store.reprobe_earliest_known("BTCUSDT", "1h") == now - 900 * HOUR_MS
    assert len(provider.calls) == calls_after_first + 1
    record = store.coverage("BTCUSDT", "1h")
    assert record is not None and record.earliest_known_epoch == now - 900 * HOUR_MS

    # 3) 问到更晚（上游这次只答到 100 小时前）：返回值如实是它，台账保留更早的 900。
    provider.earliest_ms = now - 100 * HOUR_MS
    assert store.reprobe_earliest_known("BTCUSDT", "1h") == now - 100 * HOUR_MS
    kept = store.coverage("BTCUSDT", "1h")
    assert kept is not None and kept.earliest_known_epoch == now - 900 * HOUR_MS, (
        "更晚的答案不许覆盖更早的事实"
    )


def test_reprobing_that_gets_no_answer_leaves_the_boundary_alone(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """问不出来（上游报错）= "没有结论"：返回 `None`，台账一个字都不动，也不落成 0。"""
    now = grid_floor(START + 600 * HOUR_MS, "1h")
    provider = _FakeKlinesProvider(earliest_ms=now - 500 * HOUR_MS)
    store = MarketDataStore(tmp_path, provider, max_pages_per_request=2, auto_fill_limit=10_000)
    _shortfall_now(store, monkeypatch, now)
    assert store.probe_earliest_known("BTCUSDT", "1h") == now - 500 * HOUR_MS

    provider.fail = True

    assert store.reprobe_earliest_known("BTCUSDT", "1h") is None
    record = store.coverage("BTCUSDT", "1h")
    assert record is not None and record.earliest_known_epoch == now - 500 * HOUR_MS


def test_the_same_short_window_keeps_fetching_while_upstream_history_is_unknown(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """对照：**边界未知**时窗口不满就去取——不知道就不许假定"上游没有了"。

    与上一条同形的库（同样是"窗口里只有 300 根"）、同一台假上游，只差**边界有没有被
    学到**：上一条的 300 根是一次短页取回来的（短页就是边界，见 `ReportUpstreamEnd`），
    这一条的 300 根是本地写进去的（`write_range` 刻意不写那一列），所以"上游还有没有
    更旧的"仍然未知。窗口比一页宽（1600 根）：空页复核只确认最右一页，更早的剩余段
    仍然是 pending。
    """
    now = grid_floor(START + 600 * HOUR_MS, "1h")
    provider = _FakeKlinesProvider(earliest_ms=now - 299 * HOUR_MS)
    store = MarketDataStore(tmp_path, provider, max_pages_per_request=2, auto_fill_limit=10_000)
    _shortfall_now(store, monkeypatch, now)
    _write(store, "BTCUSDT", _window_ts(now, 300))
    calls_before = len(provider.calls)

    assert len(store.get_window("BTCUSDT", "1h", 1600)) == 300
    after_first = len(provider.calls)
    assert after_first >= calls_before + 1, "边界未知时窗口不满就去取，不许白省"
    # 边界仍未学到；这一页空页被复核后只记成"上游空段"，不是边界。
    unknown = store.coverage("BTCUSDT", "1h")
    assert unknown is not None
    assert unknown.earliest_known_epoch is None
    assert unknown.empty_spans, "两次空页确认后记的是 upstream_empty 事实"

    store.get_window("BTCUSDT", "1h", 1600)

    assert len(provider.calls) > after_first, "还有更早的未知区间，下一次读窗口仍然去要"


def test_an_interior_hole_still_fetches_even_when_the_boundary_is_known(
    store: MarketDataStore, provider: _FakeKlinesProvider
) -> None:
    """防收窄过头：边界只说"窗口左端之外上游没有"，中间的空洞它一个字都没解释。"""
    _write(store, "BTCUSDT", _hours(2))
    store.apply_realtime_kline("BTCUSDT", "1h", _kline(START + 10 * HOUR_MS), True)
    assert store.probe_earliest_known("BTCUSDT", "1h") == 0  # 无限深的上游：起点在 epoch 那一格
    calls_before = len(provider.calls)

    rows = store.get_window("BTCUSDT", "1h", 11, _at(START + 10 * HOUR_MS))

    assert len(rows) == 11
    assert len(provider.calls) == calls_before + 1
