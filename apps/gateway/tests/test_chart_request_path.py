# 私有字段访问为受控回归护栏：`_refresher_thread` / `_last_refresh_error` / `_cache_ts` / `store.now` / `thread.join` 覆写均系钉住本文件契约的受控观测，非生产偶发访问。
"""图表请求路径：请求线程不联网、慢在哪看得见、后台刷新有确定的生命周期。

背景（实测）：`get_chart_window` 曾在请求线程里 `refresh_readiness(force=False)`，于是快照一过期
（`CACHE_TTL` 一到、又没有新鲜的 WS ticker）就由**某一次图表请求**替整个上游买单——两次 REST
调用加一把全局锁，实测最新的那一屏 305/437/4869 ms，而纯本地的历史窗口只要 24–41 ms。

本文件钉四件事：

1. 请求路径**零上游调用**（从 provider 上取证，不是只看延迟）：快照刷新与行情库补数都不许由
   这一次请求支付；
2. 那一行延迟日志的字段（含"这一屏自己去上游取了几页"）；
3. 后台刷新的生命周期：幂等启动、由 `shutdown` 停掉、join 超时不留第二条线程；
4. **源不是 live 不再等于拒答**：最新那一屏与历史窗口同一个口径——本地库有什么就先给什么
   （如实盖 `cached`），"库这一段确实没有"是 200 + 空 points，而"取数**失败**且库这一段也空"
   才仍是 503。

**放松的只有"答不答"，判据本身没动**：快照过期时 `current_live_source` 照旧报 `cached`，
`_cache_expired` 的流短路与 `readiness_detail("live")` 逐字未变——源只决定这一屏盖什么章。
"""

from __future__ import annotations

import threading
import time
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from unittest import mock

import pytest
from _chart_request_helpers import (
    END_MS,
    NOW_MS,
    _FailingUpstream,
    _RecordingLog,
    _Upstream,
)
from _chart_request_helpers import (
    seed_snapshot as _seed_snapshot,
)
from _chart_request_helpers import (
    service_for as _service,
)
from _chart_request_helpers import (
    write_window as _write_window,
)
from _market_store_helpers import stub_fresh_tickers

from prophex_gateway.error_codes import MARKET_LIVE_UNAVAILABLE
from prophex_gateway.services.market import market_service as market_service_module
from prophex_gateway.services.market.binance_client import BinanceClientError
from prophex_gateway.services.market.constants import CACHE_TTL
from prophex_gateway.services.market_store.store import MarketDataStore

REFRESHER_THREAD_NAME = "market-snapshot-refresher"


def _chart_log_fields(message: str) -> dict[str, str]:
    """把 `Chart requested k=v …` 拆成字段；同时钉住"第一段没说别的"。"""
    parts = message.split()
    assert parts[:2] == ["Chart", "requested"], f"unexpected chart log line: {message!r}"
    return dict(part.split("=", 1) for part in parts[2:])


def _wait_until(predicate: Any, timeout: float = 3.0) -> bool:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if predicate():
            return True
        time.sleep(0.01)
    return bool(predicate())


#: 受控时钟用例专用的"真实时钟"引用：`time.monotonic` 会被换掉，等待不能挂在被换掉的那个上。
_REAL_MONOTONIC = time.monotonic


class _Clock:
    """受控时钟：`market_service` 的 `time.monotonic` 由测试显式推进，节拍仍走真实等待。"""

    def __init__(self, now: float = 1000.0) -> None:
        self.now = now

    def __call__(self) -> float:
        return self.now


def _poll_until(predicate: Callable[[], bool], *, timeout: float = 3.0) -> bool:
    """按**真实**时钟轮询：受控时钟会把 `time.monotonic` 换掉，等待不能挂在它上面。"""
    deadline = _REAL_MONOTONIC() + timeout
    while _REAL_MONOTONIC() < deadline:
        if predicate():
            return True
        time.sleep(0.01)
    return bool(predicate())


# --- 1. 请求路径零上游调用 -----------------------------------------------------


def test_a_local_historical_window_asks_upstream_nothing(tmp_path: Path) -> None:
    """库里够、又是历史窗口 ⇒ 上游一次都不该被打（快照刷新与补数都不许发生）。"""
    upstream = _Upstream()
    store = MarketDataStore(tmp_path, upstream, max_pages_per_request=2, auto_fill_limit=10_000)
    service = _service(upstream, store=store)
    _write_window(store, limit=400)
    _seed_snapshot(service, upstream)

    chart = service.get_chart_window(
        "BTCUSDT",
        timeframe="1h",
        limit=400,
        end_time=datetime.fromtimestamp(END_MS / 1000, tz=UTC),
    )

    assert len(chart.points) == 400
    assert upstream.calls == [], "图表请求不得碰上游：这一屏完全在本地作答"


def test_a_latest_window_with_a_fresh_stream_asks_upstream_nothing(tmp_path: Path) -> None:
    """最新的那一屏同样零上游：不再补刷快照（健康态下行情库也不缺）。

    这里必须让流 ticker 新鲜（与 `test_market_store_fetch` 同一装置）：它一新鲜，`get_window`
    就不再被要求重取最新那一根，于是这一屏真的只读本地。
    """
    upstream = _Upstream()
    store = MarketDataStore(tmp_path, upstream, max_pages_per_request=2, auto_fill_limit=10_000)
    service = _service(upstream, store=store)
    store.now = lambda: NOW_MS
    _write_window(store, limit=400)
    _seed_snapshot(service, upstream)
    stub_fresh_tickers(service)

    chart = service.get_chart_window("BTCUSDT", timeframe="1h", limit=400)

    assert len(chart.points) == 400
    assert upstream.calls == [], "最新的那一屏也不得替上游买单（快照刷新已搬到后台）"


def test_a_local_first_frame_never_waits_for_upstream_fill(tmp_path: Path) -> None:
    """`fill=False` 是图表首帧的纯本地读：库里有几根就给几根，绝不把请求卡在上游补数上。"""
    upstream = _Upstream()
    store = MarketDataStore(tmp_path, upstream, max_pages_per_request=2, auto_fill_limit=10_000)
    service = _service(upstream, store=store)
    store.now = lambda: NOW_MS
    _write_window(store, limit=400)
    _seed_snapshot(service, upstream)

    chart = service.get_chart_window("BTCUSDT", timeframe="1h", limit=400, fill=False)

    assert len(chart.points) == 400
    assert upstream.calls == [], "首帧不得触发快照刷新，也不得触发自动补数"


# --- 1b. 源不是 live：本地库有什么就给什么（不再是拒答） -----------------------


def test_a_stale_snapshot_no_longer_refuses_the_latest_window(tmp_path: Path) -> None:
    """**最新的那一屏** + 快照过期 ⇒ 200 + 本地库那一屏、盖 `cached`——不再是 503。

    反转的正是这条规则本身：此前"最新一屏必须当刻"，源不是 live 就拒答；现在源只决定这一屏盖
    什么章，答的仍是本地库。断言随之从 `pytest.raises(ValueError, MARKET_LIVE_UNAVAILABLE)` +
    `upstream.calls == []` 变成这里的 200 + `cached` + `upstream.calls == ["klines"]`。

    调用列表逐项说清（`_Upstream` 记的是**真的被调用过**的方法名）：没有 `symbols` / `ticker`
    ——这次请求没有替上游补刷快照（那是后台线的事）；恰好一次 `klines` 是**行情库自己**的有界
    取数——库里这一屏是满的、台账没有缺口，所以台账那条一页都不发，发出去的是 `refresh_newest`
    （流不新鲜时重取最新一根，一页封顶）。
    """
    upstream = _Upstream()
    store = MarketDataStore(tmp_path, upstream, max_pages_per_request=2, auto_fill_limit=10_000)
    service = _service(upstream, store=store)
    # 窗口右端钉在库里那段的最右一格**之后**那一格（`NOW_MS` 的说明）：不钉的话"现在"会跑到几周
    # 以后，读的窗口自然读空。
    store.now = lambda: NOW_MS
    _write_window(store, limit=400)
    with mock.patch("prophex_gateway.services.market.market_service.time.monotonic") as clock:
        clock.return_value = 1000.0
        _seed_snapshot(service, upstream)
        clock.return_value = 1000.0 + CACHE_TTL + 1
        assert service.current_live_source() == "cached", "前提：快照已过期（判据没动）"

        chart = service.get_chart_window("BTCUSDT", timeframe="1h", limit=400)

    assert len(chart.points) == 400, "库里有这一屏 ⇒ 图留着"
    assert chart.data_source == "cached"
    assert chart.market_available is False
    assert chart.status_code is not None and chart.status_code.value == "market_cached"
    assert chart.snapshot_at is None, "没有行情事件发生 ⇒ 不许拿'现在'冒充事件时刻"
    assert upstream.calls == ["klines"], "只有行情库自己那次有界取数，快照刷新仍在后台"


def test_a_historical_window_is_served_from_the_library_while_the_upstream_never_answered(
    tmp_path: Path,
) -> None:
    """上游从没答过话（`unavailable`）时，库里存着的那一段历史仍必须答得出来。

    用户库里存着的那几年不该因为 Binance 连不上就变得看不见。
    盖章必须如实：`cached` + `market_available=False`（那个字段的语义是「live 行情源是否可用」，
    见 `models/market.py` 与 `tests/test_market_availability.py` 的词汇表）。
    """
    upstream = _Upstream()
    store = MarketDataStore(tmp_path, upstream, max_pages_per_request=2, auto_fill_limit=10_000)
    service = _service(upstream, store=store)
    _write_window(store, limit=400)
    assert service.current_live_source() == "unavailable", "前提：上游一次都没答过话"

    chart = service.get_chart_window(
        "BTCUSDT",
        timeframe="1h",
        limit=400,
        end_time=datetime.fromtimestamp(END_MS / 1000, tz=UTC),
    )

    assert len(chart.points) == 400
    assert chart.data_source == "cached"
    assert chart.market_available is False, "cached 不等于 live 源可用"
    assert chart.status_code is not None and chart.status_code.value == "market_cached"
    assert chart.snapshot_at is None, "非 live 的一屏没有行情事件可报"
    assert upstream.calls == [], "上游不可用更不能指望它：这一屏完全由本地库作答"


def test_a_historical_window_survives_the_snapshot_going_stale(tmp_path: Path) -> None:
    """曾连上、后来断了（`cached`）也一样：历史窗口照答，且不借这次请求去补刷快照。"""
    upstream = _Upstream()
    store = MarketDataStore(tmp_path, upstream, max_pages_per_request=2, auto_fill_limit=10_000)
    service = _service(upstream, store=store)
    _write_window(store, limit=400)
    with mock.patch("prophex_gateway.services.market.market_service.time.monotonic") as clock:
        clock.return_value = 1000.0
        _seed_snapshot(service, upstream)
        clock.return_value = 1000.0 + CACHE_TTL + 1
        assert service.current_live_source() == "cached"

        chart = service.get_chart_window(
            "BTCUSDT",
            timeframe="1h",
            limit=400,
            end_time=datetime.fromtimestamp(END_MS / 1000, tz=UTC),
        )

    assert len(chart.points) == 400
    assert chart.data_source == "cached"
    assert chart.market_available is False
    assert upstream.calls == [], "快照过期也不许让这次请求去补刷（开头那段事故）"


def test_an_empty_historical_range_is_an_empty_answer_not_a_refusal(tmp_path: Path) -> None:
    """库里这一段确实没有 ⇒ 200 + 空 points（**不是** 503）。

    这是**两个结论**被分开的地方：最新那一屏空 = 上游取不到（503，见上一条）；历史窗口空 = 本地
    库这段没有数据。前端的历史加载器把"没有更老的一根"读作"历史已到头"，这里正是它想要的结论。
    """
    upstream = _Upstream()
    # `auto_fill_limit=100` 让自动补数够不到那么深：这一段就是本地库的全部答案——没有。
    store = MarketDataStore(tmp_path, upstream, max_pages_per_request=2, auto_fill_limit=100)
    service = _service(upstream, store=store)
    _seed_snapshot(service, upstream)

    chart = service.get_chart_window(
        "BTCUSDT",
        timeframe="1h",
        limit=400,
        end_time=datetime.fromtimestamp(END_MS / 1000, tz=UTC),
    )

    assert chart.points == []
    assert chart.data_source == "live", "源是 live ⇒ 盖章逐字不变（空是空，不是源不可用）"
    assert chart.market_available is True
    assert chart.snapshot_at is not None, (
        "live 的一屏逐字保持 `now`（那条 `snapshot_at` 规则只管非 live）"
    )
    assert upstream.calls == [], "补数够不到那一段 ⇒ 连一趟上游都不发"


def test_an_empty_historical_range_while_offline_keeps_the_cached_stamp(tmp_path: Path) -> None:
    """上游不可用 + 库里这段没有 ⇒ 也是 200 + 空 points，但盖章是 `cached`。"""
    upstream = _Upstream()
    store = MarketDataStore(tmp_path, upstream, max_pages_per_request=2, auto_fill_limit=100)
    service = _service(upstream, store=store)

    chart = service.get_chart_window(
        "BTCUSDT",
        timeframe="1h",
        limit=400,
        end_time=datetime.fromtimestamp(END_MS / 1000, tz=UTC),
    )

    assert chart.points == []
    assert chart.data_source == "cached"
    assert chart.market_available is False
    assert chart.snapshot_at is None, "非 live 的一屏没有行情事件可报（此前这里报的是 `now`）"
    assert upstream.calls == []


def test_a_failed_fetch_is_not_read_as_an_empty_history(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """取数**失败** ≠ "库里没有"：**库里这一段也空**时，历史窗口照旧 503。

    否则一次网络抖动会被前端读成"更老的历史已到头"，它就不再往回翻页了。这次放松没有动它：它
    钉的正是五条出路的第 5 行（"失败**且**库这一段也空 ⇒ 503"），断言逐字未改——库是空的，兜底
    读数也是空。
    """
    upstream = _Upstream()
    store = MarketDataStore(tmp_path, upstream, max_pages_per_request=2, auto_fill_limit=10_000)
    service = _service(upstream, store=store)
    monkeypatch.setattr(upstream, "get_klines", _raise_network_error)

    with pytest.raises(ValueError, match=MARKET_LIVE_UNAVAILABLE):
        service.get_chart_window(
            "BTCUSDT",
            timeframe="1h",
            limit=400,
            end_time=datetime.fromtimestamp(END_MS / 1000, tz=UTC),
        )

    assert service._last_refresh_error == "network_error"


# --- 1c. 取数失败：库里有就先给（五条出路的第 4 行） --------------------------


def test_a_latest_window_is_served_from_the_library_when_the_fetch_fails(tmp_path: Path) -> None:
    """**最新的那一屏** + 取数失败 + 库里有 ⇒ 200 + 库里那些根，盖 `cached`（**新结论**）。

    此前这条是 503（最新那一屏要么由上游当刻作答、要么拒答）。现在的判断是：取数失败说的是
    "我们问不到上游"，不是"那儿没有"——先把手头有的交出去（图留着，状态由盖章说）。代价如实说：
    这一屏可能**结束在几天前**，`cached` / `market_available=False` / `snapshot_at=None` 就是
    那件事的标注。`_last_refresh_error` 是"走的是失败那条分支"的证据（下一条只在库有没有数据上
    与之不同，结论却相反）。
    """
    upstream = _FailingUpstream()
    store = MarketDataStore(tmp_path, upstream, max_pages_per_request=2, auto_fill_limit=10_000)
    service = _service(upstream, store=store)
    # 窗口右端 = 库里那段的最右一格（不钉的话"现在"在几周之后，读的窗口里什么都没有）。
    store.now = lambda: NOW_MS
    _write_window(store, limit=400)
    assert service.current_live_source() == "unavailable", "前提：上游一次都没答过话"

    chart = service.get_chart_window("BTCUSDT", timeframe="1h", limit=400)

    assert len(chart.points) == 400, "库里有多少就给多少——这一屏正是库里的那 400 根"
    assert chart.data_source == "cached"
    assert chart.market_available is False
    assert chart.status_code is not None and chart.status_code.value == "market_cached"
    assert chart.snapshot_at is None, "取数失败的那一屏没有行情事件可报"
    assert service._last_refresh_error == "network_error"
    # 调用列表是唯一可观测点：没有 `symbols`/`ticker`；一次 `klines` 是库自己那次注定失败的有界尝试。
    assert "symbols" not in upstream.calls and "ticker" not in upstream.calls
    assert upstream.calls.count("klines") == 1


def test_a_failed_fetch_with_an_empty_library_is_still_a_refusal(tmp_path: Path) -> None:
    """**失败 + 库这一段也空** ⇒ 503：抖动不许被读成"最新那一屏真的什么都没有"。

    与上一条只差库里有没有数据，结论却是 200 与 503——这一对就是这次改动守住的边界。
    """
    upstream = _FailingUpstream()
    store = MarketDataStore(tmp_path, upstream, max_pages_per_request=2, auto_fill_limit=10_000)
    service = _service(upstream, store=store)
    store.now = lambda: NOW_MS

    with pytest.raises(ValueError, match=MARKET_LIVE_UNAVAILABLE):
        service.get_chart_window("BTCUSDT", timeframe="1h", limit=400)

    assert upstream.calls.count("klines") >= 1, "前提：真的去取过（否则这条测的是「没去取」）"
    assert service._last_refresh_error == "network_error"


def test_a_historical_window_is_served_from_the_library_when_the_fetch_fails(
    tmp_path: Path,
) -> None:
    """历史窗口 + 取数失败 + 库里有**一段**（不够这一屏）⇒ 200 + 那段（**新结论**）。

    此前这里是 503：取数失败一律拒答。现在库里那 100 根照样交出去——"这一段更老的部分取不到"
    不是"这一段没有"，而 503 会被前端读成后者（历史到头），它就不再往回翻页了。

    库"不够"是关键：填满这一屏时 `get_window` 连上游都不会问（上一节那几条），走的就不是失败
    分支。这里缺 300 根 ⇒ 台账缺口驱动一次取数 ⇒ 失败 ⇒ 退回纯本地读。
    """
    upstream = _FailingUpstream()
    store = MarketDataStore(tmp_path, upstream, max_pages_per_request=2, auto_fill_limit=10_000)
    service = _service(upstream, store=store)
    _write_window(store, limit=100)

    chart = service.get_chart_window(
        "BTCUSDT",
        timeframe="1h",
        limit=400,
        end_time=datetime.fromtimestamp(END_MS / 1000, tz=UTC),
    )

    assert len(chart.points) == 100, "库里这一段只有 100 根——给了 100，不是空、也不是拒答"
    assert chart.data_source == "cached"
    assert chart.market_available is False
    assert chart.status_code is not None and chart.status_code.value == "market_cached"
    assert chart.snapshot_at is None
    assert service._last_refresh_error == "network_error"
    assert upstream.calls.count("klines") == 1, "失败的那一页只发一次，兜底不再联网重试"


def test_a_failed_fetch_stamps_cached_even_when_the_source_is_live(tmp_path: Path) -> None:
    """源还是 live、但这一屏的取数失败 ⇒ 盖章仍是 `cached`：章说的是**这一屏的数据来源**
    （数据由本地库给出、这次取数什么都没拿到），不是"REST 快照有多新"。
    """
    upstream = _FailingUpstream()
    store = MarketDataStore(tmp_path, upstream, max_pages_per_request=2, auto_fill_limit=10_000)
    service = _service(upstream, store=store)
    store.now = lambda: NOW_MS
    _write_window(store, limit=400)
    _seed_snapshot(service, upstream)
    # 前提摆在这里而不是只靠 `_seed_snapshot`：源真是 live，这条才不是"cached 进、cached 出"。
    assert service.current_live_source() == "live", "前提：失败的是取数，不是源"

    chart = service.get_chart_window("BTCUSDT", timeframe="1h", limit=400)

    assert len(chart.points) == 400
    assert chart.data_source == "cached", "数据由库给出 ⇒ 不许盖 live"
    assert chart.market_available is False
    assert chart.snapshot_at is None
    assert service._last_refresh_error == "network_error"


# --- 2. 那一行延迟日志 ---------------------------------------------------------


def test_chart_request_logs_one_line_with_latency_and_store_pages(tmp_path: Path) -> None:
    """本地直接作答：一行、字段齐、`store_pages=0`。"""
    upstream = _Upstream()
    recorder = _RecordingLog()
    store = MarketDataStore(tmp_path, upstream, max_pages_per_request=2, auto_fill_limit=10_000)
    service = _service(upstream, log_service=recorder, store=store)
    _write_window(store, limit=400)
    _seed_snapshot(service, upstream)
    recorder.infos.clear()

    end_time = datetime.fromtimestamp(END_MS / 1000, tz=UTC)
    service.get_chart_window("BTCUSDT", timeframe="1h", limit=400, end_time=end_time)

    assert len(recorder.infos) == 1, "一次图表请求只留一行（不另起一行、也不重复打印）"
    source, message, context = recorder.infos[0]
    assert source == "gateway.market"
    assert context.get("symbol") == "BTCUSDT"
    fields = _chart_log_fields(message)
    assert set(fields) == {
        "timeframe",
        "limit",
        "cursor",
        "source",
        "points",
        "duration_ms",
        "store_pages",
    }
    assert fields["timeframe"] == "1h"
    assert fields["limit"] == "400"
    assert fields["cursor"] == end_time.isoformat(), "历史窗口的游标要带上终点时间"
    assert fields["source"] == "live"
    assert fields["points"] == "400"
    assert int(fields["duration_ms"]) >= 0
    assert fields["store_pages"] == "0", "本地作答 ⇒ 这一屏自己一页都没取"


def test_chart_request_logs_the_pages_the_store_had_to_fetch(tmp_path: Path) -> None:
    """库里缺 ⇒ 同一行里报出这一屏自己取了几页（`store_pages` 的唯一含义）。"""
    upstream = _Upstream()
    recorder = _RecordingLog()
    store = MarketDataStore(tmp_path, upstream, max_pages_per_request=2, auto_fill_limit=10_000)
    service = _service(upstream, log_service=recorder, store=store)
    _seed_snapshot(service, upstream)
    recorder.infos.clear()

    chart = service.get_chart_window(
        "BTCUSDT",
        timeframe="1h",
        limit=100,
        end_time=datetime.fromtimestamp(END_MS / 1000, tz=UTC),
    )

    assert len(chart.points) == 100
    assert upstream.calls.count("klines") >= 1, "空库必须补数（否则下面的页数是空话）"
    _source, message, _context = recorder.infos[0]
    fields = _chart_log_fields(message)
    assert int(fields["store_pages"]) >= 1


def test_chart_request_logs_latest_as_the_cursor_and_the_failure_duration(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """`cursor=latest` 表示没给 `end_time`；失败那条也带时长（否则"卡在哪"只能靠猜）。"""
    upstream = _Upstream()
    recorder = _RecordingLog()
    service = _service(upstream, log_service=recorder)
    _seed_snapshot(service, upstream)
    recorder.infos.clear()

    monkeypatch.setattr(upstream, "get_klines", _raise_network_error)
    with pytest.raises(ValueError, match=MARKET_LIVE_UNAVAILABLE):
        service.get_chart_window("BTCUSDT", timeframe="1h", limit=100)

    assert recorder.infos == []
    assert len(recorder.warnings) == 1
    _source, message, _context = recorder.warnings[0]
    assert message.startswith("Chart fetch failed timeframe=1h cursor=latest duration_ms=")


def _raise_network_error(
    symbol: str,
    interval: str = "1h",
    limit: int = 240,
    *,
    start_time: datetime | None = None,
    end_time: datetime | None = None,
) -> list[dict[str, Any]]:
    raise BinanceClientError("network_error")


# --- 3. 后台刷新的生命周期 -----------------------------------------------------


def test_background_refresher_fills_the_snapshot_then_stops_with_shutdown() -> None:
    """没有任何请求参与，快照由后台线点亮；`shutdown` 之后**这条**线程不留（启动幂等）。

    断言落在**本服务那条线程对象**上，而不是全局线程名录：整个测试会话里那个应用实例
    自己也有一条同名线程，名录会把它算进来（那是另一条生命周期，与这里无关）。
    """
    upstream = _Upstream()
    service = _service(upstream)
    thread: threading.Thread | None = None
    try:
        service.start_snapshot_refresher()
        thread = service._refresher_thread
        assert thread is not None and thread.is_alive()
        assert thread.name == REFRESHER_THREAD_NAME
        service.start_snapshot_refresher()  # 幂等：再启一次不该多一条线程
        assert service._refresher_thread is thread

        assert _wait_until(lambda: service.current_live_source() == "live"), "后台线没有点亮快照"
        assert upstream.calls == ["symbols", "ticker"], "快照正好被补刷一次（不多打上游）"
    finally:
        service.shutdown()

    assert service._refresher_thread is None
    assert thread is not None and not thread.is_alive(), "shutdown() 必须把刷新线程收干净"


def test_background_refresher_refreshes_again_on_the_next_beat(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """节拍到了、且快照已过期 ⇒ 再刷一次（失败重试与流新鲜都走同一条判据）。"""
    monkeypatch.setattr(market_service_module, "SNAPSHOT_REFRESH_INTERVAL_SECONDS", 0.02)
    upstream = _Upstream()
    service = _service(upstream)
    thread: threading.Thread | None = None
    try:
        service.start_snapshot_refresher()
        thread = service._refresher_thread
        assert thread is not None
        assert _wait_until(lambda: upstream.calls.count("ticker") >= 1)
        # 快照过期（真实路径里由 `CACHE_TTL` 判定，这里直接落到结论上：时钟不必被伪造）。
        service._cache_ts = None
        assert _wait_until(lambda: upstream.calls.count("ticker") >= 2), "第二轮没有刷新"
    finally:
        service.shutdown()

    assert thread is not None and not thread.is_alive()


class _BlockingUpstream(_Upstream):
    """第一次刷新会卡在上游里，直到测试放行（把"停机时线程还活着"摆成确定的形状）。"""

    def __init__(self) -> None:
        super().__init__()
        self.entered = threading.Event()
        self.release = threading.Event()

    def get_usdtm_symbols(self) -> list[dict[str, str]]:
        self.entered.set()
        self.release.wait(timeout=3)
        return super().get_usdtm_symbols()


def test_the_refresher_keeps_refreshing_while_a_fresh_ticker_flows(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """流新鲜**不再是跳过刷新的理由**：判据是快照自己的年龄。

    此前的 hole：`_cache_expired` 在流新鲜时恒为假，常规路径于是永不刷新——快照会无限期地旧
    下去（`quote_volume_24h` / `trade_count_24h` 停在启动那一刻），而流一停、`CACHE_TTL` 一到，
    最新的那一屏立刻开始稳定 503，离原因很远。

    受控时钟：`time.monotonic` 换成测试说了算的值，"快照有多旧"因此不靠真实等待（节拍仍是真的：
    `threading` 的 `Event.wait` 用的是它自己绑定的时钟引用，不受这里影响）。
    """
    interval = 0.02
    round_trip = 0.005
    monkeypatch.setattr(market_service_module, "SNAPSHOT_REFRESH_INTERVAL_SECONDS", interval)
    clock = _Clock()
    monkeypatch.setattr("prophex_gateway.services.market.market_service.time.monotonic", clock)
    upstream = _Upstream()
    service = _service(upstream)
    # **假 ticker 源**：恒新鲜——它正是老实现里让刷新永不发生的那个条件。
    stub_fresh_tickers(service)
    ages: list[float] = []

    def record_age() -> None:
        if service._cache_ts is not None:
            ages.append(clock.now - service._cache_ts)  # 这次刷新要替换掉的那个年龄

    def wait_for_ticker_count(count: int) -> bool:
        return _poll_until(lambda: upstream.calls.count("ticker") >= count)

    upstream.on_ticker = record_age
    thread: threading.Thread | None = None
    try:
        service.start_snapshot_refresher()
        thread = service._refresher_thread
        assert wait_for_ticker_count(1), "第一次刷新没发生"
        for _ in range(3):
            # 受控时钟推进一步 = 一个节拍 + 一轮往返：到点必须补，而 ticker 一直是新鲜的。
            clock.now += interval + round_trip
            assert wait_for_ticker_count(upstream.calls.count("ticker") + 1), (
                "流新鲜时快照没有被补——这就是那个 hole"
            )

        assert service.current_live_source() == "live"
        assert ages, "受控时钟上必须记到至少一次'被替换掉的年龄'"
        assert max(ages) <= interval + round_trip, "快照年龄不得超过'一个节拍 + 一轮往返'"
    finally:
        service.shutdown()

    assert thread is not None and not thread.is_alive()


def test_a_timed_out_join_cannot_produce_a_second_refresher_thread() -> None:
    """停机时 join 超时（线程还活着）**不许**把引用丢掉：丢了下一次 start 会再起一条。

    症状是两条刷新线并行（最新的那一屏时好时坏），而原因离症状很远——所以这条线程的引用必须留到
    它真的退出为止。
    """
    upstream = _BlockingUpstream()
    service = _service(upstream)
    thread: threading.Thread | None = None
    try:
        service.start_snapshot_refresher()
        thread = service._refresher_thread
        assert thread is not None and thread.is_alive()
        assert upstream.entered.wait(timeout=3), "后台线没进到上游那一步，摆不出'停机超时'"
        # 模拟停机超时：join 到点返回，而线程仍卡在上游里（真实那一次是 BinanceClient 已关）。
        thread.__dict__["join"] = lambda timeout=None: None
        service._stop_snapshot_refresher()
        assert thread.is_alive(), "线程仍活着——正是 join 超时那一刻的实际状态"
        assert service._refresher_thread is thread, "活着的线程不许把引用丢掉"

        service.start_snapshot_refresher()
        assert service._refresher_thread is thread, "引用还在 ⇒ 起不出第二条刷新线"
    finally:
        upstream.release.set()
        if thread is not None:
            # 绕过实例上那个假 join（它模拟的是"超时"），把这条线程真的收干净。
            threading.Thread.join(thread, timeout=2)
        service.shutdown()

    assert thread is not None and not thread.is_alive(), "用例自己起的线程不留"
