"""`MarketDownloadService`（显式下载）的任务生命周期测试。

装置（假的取数提供者 + `tmp_path` 里**真的** `MarketDataStore` + 假自选）在
`market_download_helpers.py`：两个下载测试文件共用同一套装置，理由见那个模块的 docstring。

本文件覆盖**一次下载从头到尾**该有的形状：新下载、重发续传、覆盖账目、上游失败的原话、深度的三种
解法、未知 id、同一时刻只允许一个下载的闸门（含"线程崩了也必须落到终态"与"淘汰碰不到在跑的任务"）；
另加一条 1w 的终点必须落在**周一**（周期网格，见 `test_timeframe_grid.py`）。

**任务跑起来之后才看得见的东西**（段内读数、取消、段的取数次序）在
`test_market_download_progress.py`：那几件事都要对着一段**正在飞**的取数观察，装置与断言的形状
与这里不同。
"""

from __future__ import annotations

from collections.abc import Iterator
from datetime import UTC, datetime
from pathlib import Path

import pytest
from _market_store_helpers import _kline
from market_download_helpers import (
    DAY_MS,
    HOUR_MS,
    LAST_CLOSED_MS,
    NOW_MS,
    WIDE_BARS,
    _AlwaysFailingProvider,
    _CoverageExplodingStore,
    _FakeKlinesProvider,
    _GatedStore,
    _page_calls,
    _probe_calls,
    _ProbeFailingProvider,
    _StubWatchlist,
    _SymbolFailingProvider,
    _wait_for_terminal,
    live_market_source,
)

from prophex_gateway.error_codes import MARKET_LIVE_UNAVAILABLE
from prophex_gateway.models.market_data import (
    DOWNLOAD_DEPTH_PRESETS,
    MarketDataDepth,
    MarketDataWindowDepth,
)
from prophex_gateway.services.infra.coverage import grid_floor
from prophex_gateway.services.infra.time_utils import epoch_ms_to_iso
from prophex_gateway.services.market.analysis_window import ANALYSIS_WINDOW_BARS
from prophex_gateway.services.market.market_download_service import (
    DownloadAlreadyRunningError,
    MarketDownloadService,
    UnknownDownloadJobError,
)
from prophex_gateway.services.market_store.store import TIMEFRAME_MS, MarketDataStore


@pytest.fixture
def provider() -> _FakeKlinesProvider:
    return _FakeKlinesProvider()


@pytest.fixture
def store(tmp_path: Path, provider: _FakeKlinesProvider) -> Iterator[MarketDataStore]:
    # 页数预算 2 页、自动填充上限 10 根：显式下载两者都不受约束，装置故意把它们拧到最紧，
    # 于是"取满 3,000 根"本身就是在证明 `max_pages=None`。
    yield MarketDataStore(tmp_path, provider, max_pages_per_request=2, auto_fill_limit=10)


@pytest.fixture
def watchlist() -> _StubWatchlist:
    return _StubWatchlist(["BTCUSDT", "ETHUSDT"])


@pytest.fixture
def service(store: MarketDataStore, watchlist: _StubWatchlist) -> Iterator[MarketDownloadService]:
    download_service = MarketDownloadService(
        store,
        watchlist,
        market_source_state=live_market_source,
        pace_seconds=0.0,
        now=lambda: NOW_MS,
    )
    yield download_service
    download_service.shutdown()


def test_a_fresh_download_fills_the_range_and_reports_done(
    service: MarketDownloadService,
    store: MarketDataStore,
    provider: _FakeKlinesProvider,
) -> None:
    """3,000 根 > 装置的两页预算：只有 `max_pages=None` 才取得到，所以这条同时钉住"不限页"。"""
    job = service.start_download(["BTCUSDT"], ["1h"], MarketDataDepth(bars=WIDE_BARS))
    assert job.job_id.startswith("dl_")
    assert len(job.entries) == 1

    finished = _wait_for_terminal(service, job.job_id)

    assert finished.status == "done"
    entry = finished.entries[0]
    assert entry.status == "done"
    assert entry.fetched_bars == WIDE_BARS
    assert entry.missing_bars == 0
    assert entry.error is None
    # 终点是最后一根**已关盘** K 线，起点按根数往回数（闭区间）。
    assert entry.end_epoch == LAST_CLOSED_MS
    assert entry.start_epoch == LAST_CLOSED_MS - (WIDE_BARS - 1) * HOUR_MS
    assert (entry.covered_from, entry.covered_to) == (entry.start_epoch, entry.end_epoch)

    record = store.coverage("BTCUSDT", "1h")
    assert record is not None
    assert (record.covered_from, record.covered_to) == (entry.start_epoch, entry.end_epoch)
    assert len(provider.calls) == WIDE_BARS // 1000  # 每页 1,000 根，正好三页


def test_weekly_download_ends_on_a_monday_not_on_the_epoch_grid(store: MarketDataStore) -> None:
    """1w 的"最后一根已关盘"必须是**周一**，不能是 epoch 取模给出的周四。

    `_last_closed_epoch` 曾经写 `now - now % interval - interval`：那套算术把每个周期都当作
    锚在 epoch（1970-01-01 是**周四**），于是 1w 的终点落在周四——一个上游根本不存在的开盘时间。
    它会被当成取数上界送给 `ensure_range`，也会被拿去算"还缺几根"。
    """
    download_service = MarketDownloadService(
        store,
        _StubWatchlist(["BTCUSDT"]),
        market_source_state=live_market_source,
        pace_seconds=0.0,
        now=lambda: NOW_MS,
    )
    try:
        end_epoch = download_service._last_closed_epoch("1w")
    finally:
        download_service.shutdown()

    assert datetime.fromtimestamp(end_epoch / 1000, tz=UTC).weekday() == 0, (
        f"1w 的终点应是周一，得到 {epoch_ms_to_iso(end_epoch)}"
    )
    assert end_epoch % DAY_MS == 0, "且落在零点"

    # 区分力：旧的 epoch 取模写法给出的是周四，两者必须不同——否则这条用例证明不了任何事。
    # 方向也要钉住：正确值是**同一个周的周一之前的那个周一**，比旧的周四晚 4 天。
    # 2026-06-01（周一）按周开在周一算，最后一根已关盘的是 2026-05-25 那一根。
    week_ms = TIMEFRAME_MS["1w"]
    epoch_grid = NOW_MS - (NOW_MS % week_ms) - week_ms
    assert datetime.fromtimestamp(epoch_grid / 1000, tz=UTC).weekday() == 3, "旧写法确实是周四"
    assert end_epoch != epoch_grid
    assert end_epoch == epoch_grid + 4 * DAY_MS
    assert epoch_ms_to_iso(end_epoch).startswith("2026-05-25T00:00:00")


def test_reissuing_a_download_for_an_already_covered_range_fetches_nothing(
    service: MarketDownloadService, provider: _FakeKlinesProvider
) -> None:
    """**续传就是重发一次**：第二次照着台账一个字节都不取，但仍如实报 done（数据确实齐了）。

    这条是"任务状态不必落库"的全部理由：进程重启后重发同样的请求，行为与这里一致。
    """
    first = service.start_download(["BTCUSDT"], ["1h"], MarketDataDepth(bars=WIDE_BARS))
    first_done = _wait_for_terminal(service, first.job_id)
    assert first_done.entries[0].fetched_bars == WIDE_BARS
    calls_after_first = len(provider.calls)

    second = service.start_download(["BTCUSDT"], ["1h"], MarketDataDepth(bars=WIDE_BARS))
    second_done = _wait_for_terminal(service, second.job_id)

    assert second_done.status == "done"
    assert second_done.entries[0].status == "done"
    assert second_done.entries[0].fetched_bars == 0  # 定义没变：起点缺口就是 0，不是特判出来的
    assert second_done.entries[0].missing_bars == 0
    assert second_done.entries[0].covered_from == first_done.entries[0].covered_from
    assert len(provider.calls) == calls_after_first
    assert service._entry_baselines == {}  # 段起点的基线随段收工一起消失，两段跑完不留任何基线


def test_coverage_reports_the_span_missing_bars_and_file_size(
    service: MarketDownloadService,
    store: MarketDataStore,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """覆盖账目：已下的那一段之内缺几根是结论；没有台账时是"无法判定"（None），不是 0。"""
    # 分析窗口口径走的是**行情库的时钟**（`coverage_shortfall` 读它），所以这里把它冻在
    # 装置的 NOW_MS 上——否则窗口会跟着真实日期滑走，那三个数就没有可预期的值。
    monkeypatch.setattr(store, "now", lambda: NOW_MS)
    # 三段 1h，终点离"最后一根已关盘"还差 2 根 —— 于是账上如实缺 2 根（落后，不是空洞）。
    stamps = [LAST_CLOSED_MS - (4 - index) * HOUR_MS for index in range(3)]
    store.write_range("BTCUSDT", "1h", stamps[0], stamps[-1], [_kline(ts) for ts in stamps])

    items = service.coverage()

    assert [item.symbol for item in items] == ["BTCUSDT", "ETHUSDT"]
    btc, eth = items
    assert [entry.timeframe for entry in btc.timeframes] == list(TIMEFRAME_MS)
    hourly = {entry.timeframe: entry for entry in btc.timeframes}["1h"]
    assert hourly.covered_from == stamps[0]
    assert hourly.covered_to == stamps[-1]
    assert hourly.missing_bars == 2
    # 上游起点：从没探测过就是"尚未确认"，不是"上游没有更旧的"（两件事，两列）。
    assert hourly.earliest_known_epoch is None
    # 分析窗口口径是**另一个窗口**：跨度之内缺 2 根，而这次分析要 600 根、
    # 库里实得 3 根——两句话各说各的事实，谁都不冒充谁。
    assert hourly.window_depth == MarketDataWindowDepth(
        requested_bars=ANALYSIS_WINDOW_BARS, available_bars=3, unreachable_bars=0
    )
    # 其它周期从没写过：无法判定缺多少，且跨度是"没有结论"。
    assert {entry.timeframe: entry for entry in btc.timeframes}["4h"].missing_bars is None
    assert {entry.timeframe: entry for entry in btc.timeframes}["4h"].covered_from is None
    assert {entry.timeframe: entry for entry in btc.timeframes}["4h"].window_depth is None
    assert btc.file_bytes is not None and btc.file_bytes > 0
    assert (tmp_path / "BTCUSDT.db").stat().st_size == btc.file_bytes

    # 从没下载过的交易对：文件不存在（"还没下过"不是"0 字节"），各周期都无法判定。
    assert eth.file_bytes is None
    assert {entry.timeframe: entry for entry in eth.timeframes}["1h"].missing_bars is None
    assert not (tmp_path / "ETHUSDT.db").exists()


def test_an_upstream_failure_marks_only_that_pair_failed_and_keeps_the_error_text(
    tmp_path: Path,
) -> None:
    """上游失败只记在那一段上，且错误是**原话**；其余各段照跑（任务整体如实报 failed）。"""
    provider = _SymbolFailingProvider("ETHUSDT")
    store = MarketDataStore(tmp_path, provider, max_pages_per_request=2, auto_fill_limit=10)
    service = MarketDownloadService(
        store,
        _StubWatchlist(["ETHUSDT", "BTCUSDT"]),
        market_source_state=live_market_source,
        pace_seconds=0.0,
        now=lambda: NOW_MS,
    )
    try:
        job = service.start_download(["ETHUSDT", "BTCUSDT"], ["1h"], MarketDataDepth(bars=24))
        finished = _wait_for_terminal(service, job.job_id)
    finally:
        service.shutdown()

    assert finished.status == "failed"
    failed, ok = finished.entries
    assert (failed.symbol, failed.timeframe) == ("ETHUSDT", "1h")
    assert failed.status == "failed"
    assert failed.error == "http_418"  # 上游原话，未改写
    assert failed.fetched_bars == 0
    assert failed.missing_bars == 24  # 一根都没补上，账上照实说缺
    # 前一段失败没有把后一段带走。
    assert (ok.symbol, ok.status) == ("BTCUSDT", "done")
    assert ok.fetched_bars == 24
    assert ok.error is None


def test_a_library_that_already_starts_at_the_upstream_start_still_fills_its_real_hole(
    tmp_path: Path, watchlist: _StubWatchlist
) -> None:
    """库正好从上游最早一根开始、中间有个真洞：「全部」下载必须把洞补上。

    这是这次事故的形状：`全部` 的起点是 0，库里最早的缺口就是"上市之前"那一段，那一页诚实地是
    空的。旧实现里空数组在客户端被判成 `empty_payload` ⇒ 段立刻失败，**同一段里真实的洞一根都没
    取到**（"完成段数 0/33、本次取到 0 根"）。

    修法两半，这条一起钉住：① 起点未知、又要够到库之前 ⇒ 问上游一次，学到的边界落台账；
    ② 取数左端夹到那个边界上 ⇒ 请求不再落在虚空里（页请求恰好只有洞里那一次）。账也如实：
    「账上仍缺」按可及的账算，补完就归零；「本次取到」是那 3 根，不是上市之前的虚空。
    """
    library_from = NOW_MS - 300 * HOUR_MS
    left_to = LAST_CLOSED_MS - 5 * HOUR_MS
    right_from = LAST_CLOSED_MS - 1 * HOUR_MS
    provider = _FakeKlinesProvider(earliest_ms=library_from)
    store = MarketDataStore(tmp_path, provider, max_pages_per_request=2, auto_fill_limit=10)
    service = MarketDownloadService(
        store,
        watchlist,
        market_source_state=live_market_source,
        pace_seconds=0.0,
        now=lambda: NOW_MS,
    )
    try:
        # 两段非相邻：中间那 3 根（−4/−3/−2 小时）是真洞。
        left = list(range(library_from, left_to + HOUR_MS, HOUR_MS))
        store.write_range("BTCUSDT", "1h", library_from, left_to, [_kline(ts) for ts in left])
        store.write_range(
            "BTCUSDT",
            "1h",
            right_from,
            LAST_CLOSED_MS,
            [_kline(right_from), _kline(LAST_CLOSED_MS)],
        )

        job = service.start_download(["BTCUSDT"], ["1h"], MarketDataDepth(preset="all"))
        finished = _wait_for_terminal(service, job.job_id)
        entry = finished.entries[0]

        assert finished.status == "done"
        assert entry.status == "done" and entry.error is None
        assert len(_probe_calls(provider)) == 1, "起点未知且要够到库之前：该问上游一次"
        assert len(_page_calls(provider)) == 1, "页请求只该有洞里那一次——虚空不该被请求"
        assert entry.fetched_bars == 3
        assert entry.missing_bars == 0, "补完就该归零（这个数以前是一笔还不了的账）"
        assert entry.covered_from == library_from

        hourly = {item.timeframe: item for item in service.coverage()[0].timeframes}["1h"]
        assert hourly.earliest_known_epoch == library_from, "学到的上游起点要随覆盖视图透出"
        assert hourly.missing_bars == 0

        # 第二个「全部」：边界已进台账、账已齐 ⇒ 一条上游请求都不该有（不再问上市之前）。
        before = len(provider.calls)
        again = service.start_download(["BTCUSDT"], ["1h"], MarketDataDepth(preset="all"))
        again_entry = _wait_for_terminal(service, again.job_id).entries[0]
        assert again_entry.status == "done"
        assert again_entry.fetched_bars == 0
        assert again_entry.missing_bars == 0
        assert len(provider.calls) == before, "台账已知边界：连探测都不该再问一次"
    finally:
        service.shutdown()


def test_a_failed_earliest_probe_still_fills_the_hole_and_keeps_the_segment_done(
    tmp_path: Path, watchlist: _StubWatchlist
) -> None:
    """探测那一问失败不等于这一段失败：左端不夹、虚空那一页空手收尾，真洞照补。

    "问不出来就不编"：台账学不到边界，账就只算库内（从 `covered_from` 起）——于是它照样能归零，
    而上游起点在覆盖视图里如实留成"尚未确认"，不拿一个猜出来的数顶上去（探测自己从不抛，见
    `probe_earliest_known`）。
    """
    library_from = NOW_MS - 300 * HOUR_MS
    left_to = LAST_CLOSED_MS - 5 * HOUR_MS
    right_from = LAST_CLOSED_MS - 1 * HOUR_MS
    provider = _ProbeFailingProvider(earliest_ms=library_from)
    store = MarketDataStore(tmp_path, provider, max_pages_per_request=2, auto_fill_limit=10)
    service = MarketDownloadService(
        store,
        watchlist,
        market_source_state=live_market_source,
        pace_seconds=0.0,
        now=lambda: NOW_MS,
    )
    try:
        left = list(range(library_from, left_to + HOUR_MS, HOUR_MS))
        store.write_range("BTCUSDT", "1h", library_from, left_to, [_kline(ts) for ts in left])
        store.write_range(
            "BTCUSDT",
            "1h",
            right_from,
            LAST_CLOSED_MS,
            [_kline(right_from), _kline(LAST_CLOSED_MS)],
        )

        job = service.start_download(["BTCUSDT"], ["1h"], MarketDataDepth(preset="all"))
        entry = _wait_for_terminal(service, job.job_id).entries[0]

        assert entry.status == "done"
        assert entry.error is None, "上游没答上探测那一问，不是这一段的失败"
        assert len(_probe_calls(provider)) == 1
        assert entry.fetched_bars == 3, "洞照补"
        # 起点问不出来 ⇒ 区间换不掉，「账上仍缺」的分母仍是请求范围（里面含一段上游不存在的历史）。
        # 这是**诚实**的一种"不知道"，不是可归零的"账齐了"——覆盖视图那边同时留着"尚未确认"。
        assert entry.missing_bars > 0
        record = store.coverage("BTCUSDT", "1h")
        assert record is not None and record.earliest_known_epoch is None
        hourly = {item.timeframe: item for item in service.coverage()[0].timeframes}["1h"]
        assert hourly.missing_bars == 0, "库内那段是真的齐了——它按 covered_from 起算"
        assert hourly.earliest_known_epoch is None
    finally:
        service.shutdown()


def test_a_depth_range_never_starts_between_two_bars(
    tmp_path: Path, watchlist: _StubWatchlist
) -> None:
    """请求区间要能用"根"表达。

    起点落在两格之间时，`[起点, 第一根真实 K 线开盘)` 那段上游永远给不出来，而台账必须跨过它
    才算覆盖 ⇒ 这"缺一根"销不掉，每一轮下载都再去取同一段。右端一直是对齐的
    （`_last_closed_epoch` 走 `grid_floor`），此前缺的是左端。
    `1w` 锚在周一、`3y = 3×365 天` 也不落在 1w/3d 的格点上，所以这两档是唯一会露出来的。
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
        for depth in (
            MarketDataDepth(preset="1y"),
            MarketDataDepth(preset="3y"),
            MarketDataDepth(start_epoch=NOW_MS - 40 * DAY_MS),
        ):
            job = _wait_for_terminal(
                service,
                service.start_download(["BTCUSDT"], ["1w", "3d", "1h"], depth).job_id,
            )
            for entry in job.entries:
                assert entry.start_epoch == grid_floor(entry.start_epoch, entry.timeframe), (
                    entry.timeframe,
                    depth,
                )
                assert entry.end_epoch == grid_floor(entry.end_epoch, entry.timeframe)
            # 反方向：`all` 的 0 是"从头"的哨兵，贴网格会算出负 epoch（下游日期换算不成立）。
            everything = _wait_for_terminal(
                service,
                service.start_download(["BTCUSDT"], ["1w"], MarketDataDepth(preset="all")).job_id,
            )
            assert everything.entries[0].start_epoch == 0
    finally:
        service.shutdown()


def test_depth_resolves_presets_and_bar_counts_against_each_timeframe(
    tmp_path: Path, watchlist: _StubWatchlist
) -> None:
    """深度三选一的算法：`all` 从 0 起，`1y`/`3y` 是固定毫秒，`bars` 按**各周期自己的**间隔。

    取数用"立刻失败"的提供者：本条只钉区间怎么算，不该真的去取（`all` 若真取会一路取到 epoch 0）。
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
        everything = _wait_for_terminal(
            service,
            service.start_download(["BTCUSDT"], ["1d"], MarketDataDepth(preset="all")).job_id,
        )
        assert (everything.entries[0].start_epoch, everything.entries[0].end_epoch) == (
            0,
            NOW_MS - (NOW_MS % DAY_MS) - DAY_MS,
        )

        one_year = _wait_for_terminal(
            service,
            service.start_download(["BTCUSDT"], ["1d"], MarketDataDepth(preset="1y")).job_id,
        )
        entry = one_year.entries[0]
        assert entry.end_epoch - entry.start_epoch == DOWNLOAD_DEPTH_PRESETS["1y"]

        three_years = _wait_for_terminal(
            service,
            service.start_download(["BTCUSDT"], ["1d"], MarketDataDepth(preset="3y")).job_id,
        )
        entry = three_years.entries[0]
        assert entry.end_epoch - entry.start_epoch == DOWNLOAD_DEPTH_PRESETS["3y"]

        bars = _wait_for_terminal(
            service,
            service.start_download(["BTCUSDT"], ["1h", "1d"], MarketDataDepth(bars=24)).job_id,
        )
        by_timeframe = {entry.timeframe: entry for entry in bars.entries}
        assert by_timeframe["1h"].end_epoch - by_timeframe["1h"].start_epoch == 23 * HOUR_MS
        assert by_timeframe["1d"].end_epoch - by_timeframe["1d"].start_epoch == 23 * DAY_MS

        explicit = _wait_for_terminal(
            service,
            service.start_download(
                ["BTCUSDT"], ["1h"], MarketDataDepth(start_epoch=LAST_CLOSED_MS - 5 * HOUR_MS)
            ).job_id,
        )
        assert explicit.entries[0].start_epoch == LAST_CLOSED_MS - 5 * HOUR_MS
    finally:
        service.shutdown()


def test_an_unknown_job_id_raises_instead_of_returning_an_empty_progress(
    service: MarketDownloadService,
) -> None:
    """未知 id 是明确的"没有这个任务"（路由据此回 404），不是一份空进度。"""
    with pytest.raises(UnknownDownloadJobError):
        service.job_progress("dl_never_existed")
    with pytest.raises(UnknownDownloadJobError):
        service.cancel_download("dl_never_existed")


def test_start_download_is_refused_while_the_market_source_is_unavailable(
    store: MarketDataStore,
) -> None:
    """自选列表离线仍可读，所以下载闸门必须由服务自己显式问一次行情源。

    此前这个 503 是"自选解析不出来"的副作用；列表改成逐项降级之后，闸门不能再靠那个副作用。
    """
    watchlist = _StubWatchlist(["BTCUSDT", "ETHUSDT"])
    service = MarketDownloadService(
        store,
        watchlist,
        market_source_state=lambda: "unavailable",
        pace_seconds=0.0,
        now=lambda: NOW_MS,
    )
    try:
        with pytest.raises(ValueError, match=MARKET_LIVE_UNAVAILABLE):
            service.start_download(["BTCUSDT"], ["1h"], MarketDataDepth(bars=24))
        # 闸门只拦"开始下载"：列表与本地覆盖读数不跟着 503。
        assert [item.symbol for item in watchlist.list_items()] == ["BTCUSDT", "ETHUSDT"]
        assert [entry.symbol for entry in service.coverage()] == ["BTCUSDT", "ETHUSDT"]
    finally:
        service.shutdown()


def test_a_second_download_while_one_is_running_raises_with_the_active_job_id(
    tmp_path: Path, provider: _FakeKlinesProvider
) -> None:
    """同一时刻只允许一个下载：再发一次要被挡下，且必须**带上在跑的那个 id**。

    不带 id 的"已有任务在跑"没法用：调用方只能猜是谁在跑，也就无法接管它的进度——
    而接管正是前端唯一该做的事（409 不是失败）。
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
        first = service.start_download(["BTCUSDT", "ETHUSDT"], ["1h"], MarketDataDepth(bars=24))
        assert store.entered.acquire(timeout=5)  # 第一段正在飞 = 这个任务确实非终态

        with pytest.raises(DownloadAlreadyRunningError) as raised:
            service.start_download(["BTCUSDT"], ["1h"], MarketDataDepth(bars=24))

        assert raised.value.job_id == first.job_id
        assert first.job_id in str(raised.value)  # 消息自解释：一行日志就说清是谁在跑
        # 被挡下的那次**什么都没登记**（检查与登记在同一段临界区里）：任务表里仍只有在跑的那个。
        assert list(service._registry._slots) == [first.job_id]
        assert service.job_progress(first.job_id).job_id == first.job_id
    finally:
        store.open_gate()
        service.shutdown()


def test_a_new_download_is_allowed_once_the_running_one_reaches_a_terminal_state(
    tmp_path: Path, provider: _FakeKlinesProvider
) -> None:
    """闸门的判据是"有没有**非终态**任务"，不是"这个工作站在跑过下载"：跑到终态就该放行。"""
    store = _GatedStore(tmp_path, provider, max_pages_per_request=2, auto_fill_limit=10)
    service = MarketDownloadService(
        store,
        _StubWatchlist(["BTCUSDT"]),
        market_source_state=live_market_source,
        pace_seconds=0.0,
        now=lambda: NOW_MS,
    )
    try:
        first = service.start_download(["BTCUSDT"], ["1h"], MarketDataDepth(bars=24))
        assert store.entered.acquire(timeout=5)
        store.gate.release()  # 放它跑完这一段
        assert _wait_for_terminal(service, first.job_id).status == "done"

        second = service.start_download(["BTCUSDT"], ["1h"], MarketDataDepth(bars=24))

        assert second.job_id != first.job_id
    finally:
        store.open_gate()
        service.shutdown()


# 线程崩掉**正是**这条用例要复现的事（见下），所以它带来的线程异常警告在这里是预期的，
# 不该污染门禁输出——异常本身仍会被 pytest 之外的通道（结构化日志与段上的 error）留住。
@pytest.mark.filterwarnings("ignore::pytest.PytestUnhandledThreadExceptionWarning")
def test_a_crashed_download_thread_still_ends_in_a_terminal_state(
    tmp_path: Path, provider: _FakeKlinesProvider
) -> None:
    """线程崩了也必须落到终态，并留下理由。

    任务停在非终态 = 之后每一次 `start_download` 都被 409 挡住，而且**永远不会自愈**（任务态只在
    内存里，重启前没有别的路能清掉它）——这是闸门新引入的失败模式，所以它必须被钉住。
    """
    store = _CoverageExplodingStore(tmp_path, provider, max_pages_per_request=2, auto_fill_limit=10)
    service = MarketDownloadService(
        store,
        _StubWatchlist(["BTCUSDT"]),
        market_source_state=live_market_source,
        pace_seconds=0.0,
        now=lambda: NOW_MS,
    )
    try:
        job = service.start_download(["BTCUSDT"], ["1h"], MarketDataDepth(bars=24))
        finished = _wait_for_terminal(service, job.job_id)

        assert finished.status == "failed"
        faulted = finished.entries[0]
        assert faulted.status == "failed"
        assert faulted.error == "coverage exploded"  # 异常原话，不换一句话
        # 闸门确实释放了：崩过的任务不再挡路（这就是"死锁"的反面）。
        again = service.start_download(["BTCUSDT"], ["1h"], MarketDataDepth(bars=24))
        assert again.job_id != job.job_id
    finally:
        service.shutdown()


def test_the_retention_prune_only_evicts_terminal_jobs(
    tmp_path: Path, provider: _FakeKlinesProvider
) -> None:
    """淘汰只吃**终态**任务：名额占满时，在跑的那个必须留下。

    淘汰若能删掉在跑的任务，闸门就会在"名额满了"的瞬间失效（下一次 POST 被放行，并发下载又回来了），
    所以这条与闸门是同一件事的两半：**两者共用同一份终态定义**。
    """
    store = _GatedStore(tmp_path, provider, max_pages_per_request=2, auto_fill_limit=10)
    # 名额拧到 1：任何一个终态任务都会立刻撞上淘汰，压力最大。
    service = MarketDownloadService(
        store,
        _StubWatchlist(["BTCUSDT", "ETHUSDT"]),
        market_source_state=live_market_source,
        pace_seconds=0.0,
        now=lambda: NOW_MS,
        max_retained_jobs=1,
    )
    try:
        first = service.start_download(["BTCUSDT", "ETHUSDT"], ["1h"], MarketDataDepth(bars=24))
        assert store.entered.acquire(timeout=5)
        store.gate.release(2)  # 两段都放行
        assert _wait_for_terminal(service, first.job_id).status == "done"

        running = service.start_download(["BTCUSDT", "ETHUSDT"], ["1h"], MarketDataDepth(bars=24))

        # 这次启动就是一次淘汰：唯一的终态任务（上一条）被回收了。
        with pytest.raises(UnknownDownloadJobError):
            service.job_progress(first.job_id)
        # 再淘汰一次。公开路径在任务在跑时不允许再起任务，所以没有别的办法把淘汰压到名额之上；
        # 名额已被在跑的任务占满，留下它是唯一正确的结论。
        with service._registry.lock:
            service._registry._prune_old_locked()
        assert service.job_progress(running.job_id).job_id == running.job_id
        with pytest.raises(DownloadAlreadyRunningError):
            service.start_download(["BTCUSDT"], ["1h"], MarketDataDepth(bars=24))
    finally:
        store.open_gate()
        service.shutdown()


def test_a_job_that_has_not_started_yet_still_blocks_a_second_download(
    service: MarketDownloadService, monkeypatch: pytest.MonkeyPatch
) -> None:
    """`pending` 也算在跑：闸门的判据是"非终态"，不是"线程已经开工"。

    线程体在这里被换成空操作，任务才会**确定性地**停在 `pending`——否则那是毫秒级的窗口，
    这类用例只能靠赌调度（也正是"待配置 ≠ 探测失败"那种把两件事混成一件的源头）。
    """
    monkeypatch.setattr(service, "_run", lambda job_id: None)

    first = service.start_download(["BTCUSDT"], ["1h"], MarketDataDepth(bars=24))
    assert first.status == "pending"
    # 这一格同样是"在跑"：`active_job` 必须找得到它（判据与闸门同源）——否则"刚发出下载、
    # 面板就重挂"的那段时间里，调用方查不到自己的任务。
    not_started = service.active_job()
    assert not_started is not None
    assert (not_started.job_id, not_started.status) == (first.job_id, "pending")

    with pytest.raises(DownloadAlreadyRunningError) as raised:
        service.start_download(["BTCUSDT"], ["1h"], MarketDataDepth(bars=24))

    assert raised.value.job_id == first.job_id
