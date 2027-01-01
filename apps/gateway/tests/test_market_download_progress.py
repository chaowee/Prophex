"""`MarketDownloadService` 的**段内**观测测试：任务跑起来之后才看得见的东西。

装置（假的取数提供者 + `tmp_path` 里**真的** `MarketDataStore` + 假自选）在
`market_download_helpers.py`；任务生命周期那一批（深度、闸门、崩溃、淘汰）在
`test_market_download_service.py`。

**为什么单独一个文件**：这里的每一条都要对着一段**正在飞**的取数观察——读数是不是活的、取消在哪
一格生效、哪一段先跑——而"正在飞"必须被摆成可确定观察的瞬间（一道门），而不是赌调度。装置因此比
生命周期那批多一层：除了卡在段门口的 `_GatedStore`，还需要一个把门装在**提供者**上、卡在**页与页
之间**的假上游（`_PageGatedProvider`），才能看见"段内"。

一个共同的前提：**台账是进度唯一的账**（见 `market_download_service` 的模块 docstring）。所以段内
读数、取消之后的账、端到端的落库都问同一份台账，而不是第二个计数器。
"""

from __future__ import annotations

import threading
from datetime import datetime
from pathlib import Path

import pytest
from _market_store_helpers import _kline
from market_download_helpers import (
    DAY_MS,
    HOUR_MS,
    LAST_CLOSED_MS,
    NOW_MS,
    _AlwaysFailingProvider,
    _FakeKlinesProvider,
    _GatedStore,
    _progress,
    _StubWatchlist,
    _wait_for_terminal,
    live_market_source,
)

from prophex_gateway.models.market_data import MarketDataDepth
from prophex_gateway.services.market.market_download_service import MarketDownloadService
from prophex_gateway.services.market_store.store import MarketDataStore

#: 一段"好几页"的缺口：假上游一页给 1,000 根（上游页上限就是取数循环算出来的那个上界），
#: 于是 2,500 根 = 三页（1,000 + 1,000 + 500）。
MULTI_PAGE_BARS = 2_500
PAGE_BARS = 1_000


class _PageGatedProvider(_FakeKlinesProvider):
    """按请求的根数给**一整页**，并在**第二页**的请求上卡一道门。

    门装在**提供者**上（而不是像 `_GatedStore` 那样装在 `ensure_range` 的门口）才能把"段内"摆成
    可确定观察的瞬间：第一页这时**已经落库并记账**（取数循环是"取回来就写"），第二页的请求正卡在
    门里。于是"页边界"是一个可观测的时刻，而不是赌调度。

    要多少给多少：给少了会被当成"上游历史到头了"（见 `ReportUpstreamEnd`），那是另一个语义，会把
    这里想测的东西换掉。
    """

    def __init__(self) -> None:
        super().__init__()
        #: 每一页被要了多少根（页数就是取数循环真的发出去的请求数）。
        self.pages: list[int] = []
        #: 第二页的请求已发出（第一页已落库）——用例靠它确定地等到"段内的那一格"。
        self.second_page = threading.Semaphore(0)
        self.gate = threading.Semaphore(0)

    def get_klines(
        self,
        symbol: str,
        interval: str = "1h",
        limit: int = 240,
        *,
        start_time: datetime | None = None,
        end_time: datetime | None = None,
    ) -> list[dict[str, object]]:
        rows = super().get_klines(symbol, interval, limit, start_time=start_time, end_time=end_time)
        self.pages.append(limit)
        if len(self.pages) == 2:
            self.second_page.release()
            if not self.gate.acquire(timeout=5):
                raise RuntimeError("test gate timed out")
        return rows

    def open_gate(self) -> None:
        """放行所有还在等门的页（用例收尾用，别让线程空等满 5 秒）。"""
        self.gate.release(16)


@pytest.fixture
def provider() -> _FakeKlinesProvider:
    return _FakeKlinesProvider()


@pytest.fixture
def watchlist() -> _StubWatchlist:
    return _StubWatchlist(["ETHUSDT", "BTCUSDT"])


def test_progress_never_goes_backwards(tmp_path: Path, provider: _FakeKlinesProvider) -> None:
    """进度只有一个方向：取到手的根数只增、还缺的根数只减。

    逐段观察（每段开工与收工时各拍一张），而不是只看终态：回退只会出现在中间态，
    而中间态正是前端轮询要显示的东西。
    """
    store = _GatedStore(tmp_path, provider, max_pages_per_request=2, auto_fill_limit=10)
    service = MarketDownloadService(
        store,
        _StubWatchlist(["BTCUSDT", "ETHUSDT"]),
        market_source_state=live_market_source,
        pace_seconds=0.0,
        now=lambda: NOW_MS,
    )
    try:
        job = service.start_download(["BTCUSDT", "ETHUSDT"], ["1h"], MarketDataDepth(bars=24))
        snapshots = [_progress(service.job_progress(job.job_id))]
        for _ in range(2):
            assert store.entered.acquire(timeout=5)
            snapshots.append(_progress(service.job_progress(job.job_id)))
            store.gate.release()
        snapshots.append(_progress(_wait_for_terminal(service, job.job_id)))
    finally:
        store.open_gate()
        service.shutdown()

    for earlier, later in zip(snapshots, snapshots[1:], strict=False):
        for key, (fetched, missing) in earlier.items():
            assert later[key][0] >= fetched, f"{key} 的取数根数回退：{earlier[key]} -> {later[key]}"
            assert later[key][1] <= missing, f"{key} 的缺口回退：{earlier[key]} -> {later[key]}"
    # 而且它确实在前移（否则上面的单调性对一串相等的快照也成立，等于没测）。
    assert snapshots[0]["BTCUSDT"] == (0, 24)
    assert snapshots[-1]["BTCUSDT"] == (24, 0)
    assert snapshots[-1]["ETHUSDT"] == (24, 0)


def test_a_running_segment_reports_live_progress_from_the_ledger(
    tmp_path: Path, provider: _FakeKlinesProvider
) -> None:
    """段跑到一半时，读数必须跟着**台账**走，而不是冻在段起点。

    一次 `all` 深度是几百页上游请求（分钟级），而段的字段只在段的**两端**写——期间每一格计数器
    都不动，于是"正在推进"与"卡死"在读数上完全没有区别（用户看到的就是 0 根 / 0/22）。台账本身是
    逐页在涨的（`_fill_gaps` 每取一页就 `write_range`），所以读数只该顺着它走：取到多少根 =
    账上推进了多少根，本仓为它一个**新计数器都不加**。它同时钉住段末结算与段内读数是**同一个
    定义**：段内刷到 12 根，收工时必须是 24 而不是 12 + 24（`+=` 会把同一份账算两次）。
    """
    store = _GatedStore(tmp_path, provider, max_pages_per_request=2, auto_fill_limit=10)
    service = MarketDownloadService(
        store,
        _StubWatchlist(["BTCUSDT"]),
        market_source_state=live_market_source,
        pace_seconds=0.0,
        now=lambda: NOW_MS,
    )
    try:
        job = service.start_download(["BTCUSDT"], ["1h"], MarketDataDepth(bars=24))
        assert store.entered.acquire(timeout=5)  # 段在飞，账还没动
        started = service.job_progress(job.job_id)
        assert _progress(started)["BTCUSDT"] == (0, 24)

        # 段内的台账推进：取数正卡在门口，用例自己把"这一页"记进真库（真实的长段是边取边落库的）。
        half = [started.entries[0].start_epoch + index * HOUR_MS for index in range(12)]
        store.write_range("BTCUSDT", "1h", half[0], half[-1], [_kline(ts) for ts in half])

        # 区分力：服务里存的那一份**仍冻在段起点**（变更前读到的就是它），下一次读数才推进它。
        stored = service._registry._slots[job.job_id].job.entries[0]
        assert (stored.fetched_bars, stored.missing_bars) == (0, 24)

        live = service.job_progress(job.job_id)  # 段仍在飞，这一次读数跟着台账走
        assert live.entries[0].fetched_bars > 0, "段内取到多少根必须已经动起来"
        assert live.entries[0].missing_bars < started.entries[0].missing_bars, "缺口要跟着账缩小"
        assert _progress(live)["BTCUSDT"] == (12, 12)

        store.gate.release()  # 放它把剩下的取完
        finished = _wait_for_terminal(service, job.job_id)
    finally:
        store.open_gate()
        service.shutdown()

    assert finished.status == "done"
    assert finished.entries[0].fetched_bars == 24  # 不是 12 + 24
    assert finished.entries[0].missing_bars == 0


def test_a_parked_segment_shows_a_ledger_that_already_advanced_one_page(tmp_path: Path) -> None:
    """**真库 + 假上游**：段停在页与页之间时，读数与台账**都已经**动了。

    上一条用一个**测试自己在写台账**的假库，钉的是"读数按台账重算"这一步；而"台账确实会逐页涨"
    这个前提它没有钉——把 `fetch_and_store` 里的 `write_range` 删掉，那条用例照样绿。这条补上那个
    前提：提供者是真被问的、库是自己写账的、门卡在**第二页**的请求上。于是两件事都是**端到端**的：

    ① 读数（`job_progress`）：取到手的根数 > 0，缺口比段起点小——段还在跑，数字已经在动；
    ② 台账本身（直接问 `store.coverage` / `read_window`）：它已经记下了**第一页**，正好一页那么多根。

    所以"整段取完才落库 / 才记账"的任何实现都过不了这一条——那不是假想的反面：段的字段原本就只在
    段的两端写，接口的读数曾因此在整个长段里冻住。
    """
    provider = _PageGatedProvider()
    store = MarketDataStore(tmp_path, provider, max_pages_per_request=2, auto_fill_limit=10)
    store.now = lambda: NOW_MS  # 库与服务同一个瞬间
    service = MarketDownloadService(
        store,
        _StubWatchlist(["BTCUSDT"]),
        market_source_state=live_market_source,
        pace_seconds=0.0,
        now=lambda: NOW_MS,
    )
    try:
        job = service.start_download(["BTCUSDT"], ["1h"], MarketDataDepth(bars=MULTI_PAGE_BARS))
        assert job.entries[0].missing_bars == MULTI_PAGE_BARS  # 空库：这一段整段都缺
        # 第一页已落库并记账、第二页的请求正卡在门里 —— 这就是"段内"那一格。
        assert provider.second_page.acquire(timeout=5)
        parked_pages = list(provider.pages)

        live = service.job_progress(job.job_id)
        ledger = store.coverage("BTCUSDT", "1h")
        stored_rows = store.read_window(
            "BTCUSDT", "1h", job.entries[0].start_epoch, job.entries[0].end_epoch
        )

        provider.open_gate()
        finished = _wait_for_terminal(service, job.job_id)
    finally:
        provider.open_gate()
        service.shutdown()

    entry = live.entries[0]
    assert entry.status == "running", "这一段还在跑——否则下面量的是终态"
    assert entry.fetched_bars > 0, "段内取到多少根必须已经动起来"
    assert entry.fetched_bars < MULTI_PAGE_BARS
    assert entry.missing_bars < MULTI_PAGE_BARS, "缺口跟着账缩小"
    assert (entry.fetched_bars, entry.missing_bars) == (
        PAGE_BARS,
        MULTI_PAGE_BARS - PAGE_BARS,
    )

    # 台账自己：正好一页（第二页还在门里，一行都没落）。
    assert parked_pages == [PAGE_BARS, PAGE_BARS], "停在段内时只发过两页请求"
    assert ledger is not None, "第一页必须已经记账——否则下面那句是空话"
    assert (ledger.covered_from, ledger.covered_to) == (
        entry.end_epoch - (PAGE_BARS - 1) * HOUR_MS,
        entry.end_epoch,
    ), "账上的跨度正好是**第一页**：逐页记账，不是段末一次性写"
    assert len(stored_rows) == PAGE_BARS, "第一页的行真的在库里（账与行是同一页的两半）"

    # 放开之后这一段照常跑完：门只是用例的观察工具，不是取消。
    assert finished.status == "done"
    assert finished.entries[0].fetched_bars == MULTI_PAGE_BARS
    assert finished.entries[0].missing_bars == 0


def test_cancel_stops_the_running_segment_at_the_next_page_boundary(tmp_path: Path) -> None:
    """取消在**页边界**上生效：正在飞的那一页取完就收工，已经取到的整页留在账上。

    一段 `all` 深度是几百页上游请求（分钟级），"等这一段跑完才响应取消"是不可接受的延迟。旗标以
    `should_stop` 传进取数循环，循环**每页开头**问一次，于是：正在飞的那一页照常取完并落库（本地
    叫不停一个已经发出去的请求），下一页不再发。这条把四件事一起钉住：

    ① 停点落在**页边界**上：取到的根数是页大小的整数倍，且下一页的请求数为零；
    ② 被叫停的那一段是 `pending`——没做完、也没失败（报 `done` 是谎话，报 `failed` 是诬赖上游）；
    ③ 任务整体是 `cancelled`（`_terminal_status` 的判据没变：有未完成的段 + 旗标已置）；
    ④ 台账只按**整页**前移，段上的四个数是从台账现算出来的（取到多少 / 还缺多少）。
    """
    provider = _PageGatedProvider()
    store = MarketDataStore(tmp_path, provider, max_pages_per_request=2, auto_fill_limit=10)
    service = MarketDownloadService(
        store,
        _StubWatchlist(["BTCUSDT"]),
        market_source_state=live_market_source,
        pace_seconds=0.0,
        now=lambda: NOW_MS,
    )
    try:
        job = service.start_download(["BTCUSDT"], ["1h"], MarketDataDepth(bars=MULTI_PAGE_BARS))
        assert provider.second_page.acquire(timeout=5)  # 第一页已落库，第二页正在飞

        service.cancel_download(job.job_id)  # 取消按下时，第二页的那次请求已经在路上
        provider.open_gate()  # 它不会被中断：放它回来落库，循环才在下一页的门槛上收工
        finished = _wait_for_terminal(service, job.job_id)
    finally:
        provider.open_gate()
        service.shutdown()

    landed = 2 * PAGE_BARS  # 两整页：取消之前的那一页 + 已经在飞的那一页
    assert provider.pages == [PAGE_BARS, PAGE_BARS], "第三页连请求都没发——判据问在页边界上"
    assert finished.status == "cancelled"

    stopped = finished.entries[0]
    assert stopped.status == "pending", "没做完也没失败：done 与 failed 都会把事实说错"
    assert stopped.error is None, "取消不是失败，段上没有错误原话可记"
    assert stopped.fetched_bars == landed
    assert stopped.missing_bars == MULTI_PAGE_BARS - landed

    entry = job.entries[0]
    record = store.coverage("BTCUSDT", "1h")
    assert record is not None
    assert (record.covered_from, record.covered_to) == (
        entry.end_epoch - (landed - 1) * HOUR_MS,
        entry.end_epoch,
    ), "账只按整页前移：记下的正是已经落库的那两页"
    assert len(store.read_window("BTCUSDT", "1h", entry.start_epoch, entry.end_epoch)) == landed


def test_cancel_keeps_a_segment_that_has_not_taken_a_page_yet_pending(
    tmp_path: Path, provider: _FakeKlinesProvider
) -> None:
    """取消也在**段的门口**生效：一段一页都还没取就被叫停时，它是 `pending`，不是 `done`。

    它取代了 `test_cancel_stops_the_job_between_ranges_and_reports_cancelled`（名字里的"段与段
    之间"已经不成立，所以换了名字）：那时旗标只在**段与段之间**被看到，卡在门口的第一段照常把 24 根
    取完，于是旧断言 `["done", "pending"]` 在当时是真的。旗标现在在取数循环的**每页开头**也被问
    一次，第一段在页边界上——这里是它的第一页**之前**——就收工，一根都没取，如实是 `pending`。

    另一半没变：后面那些段连门口都到不了（`store.calls` 里只有第一段），它们同样是 `pending`。
    """
    store = _GatedStore(tmp_path, provider, max_pages_per_request=2, auto_fill_limit=10)
    service = MarketDownloadService(
        store,
        _StubWatchlist(["BTCUSDT", "ETHUSDT"]),
        market_source_state=live_market_source,
        pace_seconds=0.0,
        now=lambda: NOW_MS,
    )
    try:
        job = service.start_download(["BTCUSDT", "ETHUSDT"], ["1h"], MarketDataDepth(bars=24))
        assert store.entered.acquire(timeout=5)  # 第一段卡在门口：一页都还没取
        service.cancel_download(job.job_id)
        store.gate.release()  # 放它进去：它会在第一页之前看到旗标
        finished = _wait_for_terminal(service, job.job_id)
    finally:
        store.open_gate()
        service.shutdown()

    assert finished.status == "cancelled"
    assert [entry.status for entry in finished.entries] == ["pending", "pending"]
    assert store.calls == [("BTCUSDT", "1h")], "第二段一次都没取（它连门口都没到）"
    stopped, never_started = finished.entries
    assert (stopped.timeframe, stopped.fetched_bars, stopped.missing_bars) == ("1h", 0, 24)
    assert stopped.error is None
    assert (never_started.timeframe, never_started.fetched_bars) == ("1h", 0)
    assert store.coverage("BTCUSDT", "1h") is None, "一根都没取，账上什么都没记"


def test_active_job_reports_the_running_download_and_nothing_once_it_is_terminal(
    tmp_path: Path, provider: _FakeKlinesProvider
) -> None:
    """在跑的那个任务必须能被发现，跑到终态之后就不再出现。

    这是"面板重挂后重新接上进度"的全部前提：`job_id` 只经 409 的响应体到过客户端，重挂的调用方
    （本地刷新、切页）没有别的路能找到它。
    """
    store = _GatedStore(tmp_path, provider, max_pages_per_request=2, auto_fill_limit=10)
    service = MarketDownloadService(
        store,
        _StubWatchlist(["BTCUSDT", "ETHUSDT"]),
        market_source_state=live_market_source,
        pace_seconds=0.0,
        now=lambda: NOW_MS,
    )
    try:
        assert service.active_job() is None
        job = service.start_download(["BTCUSDT", "ETHUSDT"], ["1h"], MarketDataDepth(bars=24))
        assert store.entered.acquire(timeout=5)  # 第一段正在飞 = 这个任务确实非终态

        running = service.active_job()

        assert running is not None
        assert (running.job_id, running.status) == (job.job_id, "running")
        # 深拷贝快照：改它动不到服务里的那一份。
        running.entries[0].status = "done"
        assert service.job_progress(job.job_id).entries[0].status == "running"

        store.gate.release(2)
        assert _wait_for_terminal(service, job.job_id).status == "done"
        assert service.active_job() is None
    finally:
        store.open_gate()
        service.shutdown()


def test_segments_are_ordered_by_estimated_work_and_equal_work_keeps_client_order(
    tmp_path: Path, watchlist: _StubWatchlist
) -> None:
    """段的次序按**估计工作量**（缺口根数）升序，同工作量的段保持客户端给的相对次序。

    客户端给的是最深先行（`["15m", "1w", "1h"]`），而段是串行跑的：最贵的那一段（`all` 深度上的
    15m）原本排在最前面，它的失败 / 被限流 / 被取消的代价最大——一发生，后面那些便宜段一根都拿不到。
    排序同时把"次序"从一个隐式契约（客户端发来什么顺序就是什么顺序，前端列表换个排法就变）变成一
    个确定性的契约（按工作量）。断言分两半，缺一不可：

    ① 缺口严格升序，且客户端的第一项（15m，最贵的那个）**不是**第一项——否则这条在"没排序"的
       实现下也绿；
    ② 同工作量的那些段（每个周期各两个交易对）保持客户端给的次序（ETHUSDT 在 BTCUSDT 之前）：
       排序必须是**稳定**的，否则同一份请求换一个解释器就可能排出另一个次序。

    取数用"立刻失败"的提供者：本条钉的是**次序**，不该真的去取（15m 那段要取几百根）。
    """
    store = MarketDataStore(
        tmp_path, _AlwaysFailingProvider(), max_pages_per_request=2, auto_fill_limit=10
    )
    service = MarketDownloadService(
        store,
        watchlist,
        market_source_state=live_market_source,
        pace_seconds=0.0,
        now=lambda: NOW_MS,
    )
    try:
        job = service.start_download(
            ["ETHUSDT", "BTCUSDT"],
            ["15m", "1w", "1h"],
            MarketDataDepth(start_epoch=LAST_CLOSED_MS - 7 * DAY_MS),
        )
        started = [(entry.symbol, entry.timeframe) for entry in job.entries]
        finished = _wait_for_terminal(service, job.job_id)
    finally:
        service.shutdown()

    expected = [
        ("ETHUSDT", "1w"),
        ("BTCUSDT", "1w"),
        ("ETHUSDT", "1h"),
        ("BTCUSDT", "1h"),
        ("ETHUSDT", "15m"),
        ("BTCUSDT", "15m"),
    ]
    assert started == expected, "客户端发来的是 15m 打头，这里必须已经是按工作量排好的次序"
    assert [(entry.symbol, entry.timeframe) for entry in finished.entries] == expected

    missing = [entry.missing_bars for entry in finished.entries]
    # 工作量：7 天的窗口在 1w 上只装得下一根（`start` 被钳到与 `end` 同一格），1h 是 169 根，
    # 15m 是 676 根——同一段墙钟时间，周期越细根数越多，这就是"深度不等价"的来源。
    assert missing == [1, 1, 169, 169, 676, 676], "缺口升序，同工作量成对"
    assert job.entries[0].timeframe != "15m", "客户端的第一项（最深的那段）必须跑到最后"
