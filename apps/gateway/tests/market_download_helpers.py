"""显式下载的两个测试文件共用的装置：常量、假提供者、假自选，以及几条小工具。

**为什么要一个共享模块**：`test_market_download_service.py`（任务生命周期：深度、闸门、崩溃、
淘汰）与 `test_market_download_progress.py`（任务跑起来之后才看得见的东西：读数、取消、取数次序）
用的是**同一套**装置——假的取数提供者配 `tmp_path` 里**真的** `MarketDataStore`。两个文件各抄一份
的结果是两边各漂各的：改了一处（比如页数预算）另一处还停在旧装置上，而它们的断言互相矛盾时谁都
不知道该信哪一个。

**它不是测试模块**：文件名刻意不以 `test_` 开头，pytest 不收集它（这里没有用例，只有装置），两个
测试文件按普通模块导入它。

装置沿用 `test_market_store.py` 的形状：**库必须是真的**——续传状态就是覆盖台账，段内读数也是从
台账现算的，用假台账测"重发不重取"与"读数跟着账走"等于什么都没测。时钟冻结在一个对齐的整点上
（`NOW_MS`），于是区间与断言都不随真实日期漂移。
"""

from __future__ import annotations

import threading
import time
from collections.abc import Callable, Sequence
from datetime import datetime
from pathlib import Path

from _market_store_helpers import _kline

from prophex_gateway.contracts.generated import (
    MarketDataSource,
)
from prophex_gateway.models.market import MarketSymbolListItem
from prophex_gateway.models.market_data import MarketDownloadJob
from prophex_gateway.models.market_store import CoverageRecord
from prophex_gateway.services.infra.coverage import grid_floor
from prophex_gateway.services.infra.time_utils import (
    datetime_to_epoch_ms,
    iso_to_epoch_ms,
)
from prophex_gateway.services.market.binance_client import BinanceClientError
from prophex_gateway.services.market.market_download_service import MarketDownloadService
from prophex_gateway.services.market_store.store import (
    TIMEFRAME_MS,
    KlinesProvider,
    MarketDataStore,
)

HOUR_MS = TIMEFRAME_MS["1h"]
DAY_MS = TIMEFRAME_MS["1d"]
#: 冻结的"现在"：对齐到整点，于是"最后一根已关盘"是 NOW - 1h。
NOW_MS = iso_to_epoch_ms("2026-06-01T12:00:00+00:00")
LAST_CLOSED_MS = NOW_MS - HOUR_MS
#: 比页数预算宽的一段：装置里 max_pages_per_request=2，取满 3,000 根必须**不限页**才做得到。
WIDE_BARS = 3_000


def live_market_source() -> MarketDataSource:
    """测试的默认行情源状态：可用（下载闸门放行）。"""
    return "live"


class _FakeKlinesProvider:
    """按 `end_time` 往回给出确定性的 K 线；记录每次调用，供"取了几次"类断言使用。

    `earliest_ms` 是**上游历史最早到哪一根**这个旋钮：不设它等于一个"无限深"的上游（缺数据就只
    可能来自库里没取——多数用例想要的）；设了它，取到那一根之前就是一页**空数组**，真实上游正是
    这样（窗口整段落在合约最早那根之前时回 `200 + []`，见 `binance_client.get_klines`）。

    带 `start_time` 的调用只有一种——"上游最早一根"的探测（`probe_earliest_known` 是唯一用
    `start_time` 的调用）——它按同一个旋钮回答，于是"这个事实是下载顺手学到的，还是探测问来的"
    可以靠 `_probe_calls` 分辨。

    **空数组这一半必须留着**：旧假提供者恒返 `limit` 根，于是"上游在这里没有数据"这条现实在测试
    里从来没有代理——而那正是真客户端把 `全部` 深度打成失败段的那一段现实。
    """

    def __init__(self, *, earliest_ms: int | None = None) -> None:
        self.calls: list[dict[str, object]] = []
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
        self.calls.append(
            {
                "symbol": symbol,
                "interval": interval,
                "limit": limit,
                "start_time": start_time,
                "end_time": end_time,
            }
        )
        interval_ms = TIMEFRAME_MS[interval]
        if start_time is not None and end_time is None:
            # 真实上游"从 startTime 起返回"：无限深的假上游按那一格回答。
            oldest = self.earliest_ms
            if oldest is None:
                oldest = grid_floor(datetime_to_epoch_ms(start_time), interval)
            return [_kline(oldest)]
        end_epoch = (
            datetime_to_epoch_ms(end_time) if end_time is not None else int(time.time() * 1000)
        )
        # 与 store 用同一个周期网格（见 test_market_store 的同名假提供者注释）。
        base = grid_floor(end_epoch, interval)
        floor_ms = self.earliest_ms
        if start_time is not None:
            start_floor = grid_floor(datetime_to_epoch_ms(start_time), interval)
            floor_ms = max(floor_ms, start_floor) if floor_ms is not None else start_floor
        count = limit
        if floor_ms is not None:
            depth = (base - floor_ms) // interval_ms + 1
            count = max(0, min(count, depth))
        return [_kline(base - index * interval_ms) for index in range(count - 1, -1, -1)]


class _ProbeFailingProvider(_FakeKlinesProvider):
    """探测那一问（`start_time` 非空且无 `end_time`）恒抛；取数那一半照旧正常。

    用它钉住"探测不许把段变成失败段"：起点问不出来时取数左端不夹，照请求范围取——账只算库内。
    """

    def get_klines(
        self,
        symbol: str,
        interval: str = "1h",
        limit: int = 240,
        *,
        start_time: datetime | None = None,
        end_time: datetime | None = None,
    ) -> list[dict[str, object]]:
        if start_time is not None and end_time is None:
            self.calls.append(
                {
                    "symbol": symbol,
                    "interval": interval,
                    "limit": limit,
                    "start_time": start_time,
                    "end_time": end_time,
                }
            )
            raise BinanceClientError("request_timeout")
        return super().get_klines(symbol, interval, limit, start_time=start_time, end_time=end_time)


def _probe_calls(provider: _FakeKlinesProvider) -> list[dict[str, object]]:
    """只挑"上游最早一根"的探测调用（`start_time` 非空且无 `end_time`）。"""
    return [
        call
        for call in provider.calls
        if call.get("start_time") is not None and call.get("end_time") is None
    ]


def _page_calls(provider: _FakeKlinesProvider) -> list[dict[str, object]]:
    """只挑按 `end_time` 取数的那一类调用——"这次下载真的去取了几页"。"""
    return [
        call
        for call in provider.calls
        if not (call.get("start_time") is not None and call.get("end_time") is None)
    ]


class _SymbolFailingProvider(_FakeKlinesProvider):
    """指定交易对的取数恒抛 `BinanceClientError`（其余交易对正常）：用来钉段落级的失败。"""

    def __init__(self, failing_symbol: str) -> None:
        super().__init__()
        self.failing_symbol = failing_symbol

    def get_klines(
        self,
        symbol: str,
        interval: str = "1h",
        limit: int = 240,
        *,
        start_time: datetime | None = None,
        end_time: datetime | None = None,
    ) -> list[dict[str, object]]:
        if symbol == self.failing_symbol:
            self.calls.append({"symbol": symbol, "interval": interval, "limit": limit})
            raise BinanceClientError("http_418")
        return super().get_klines(symbol, interval, limit, start_time=start_time, end_time=end_time)


class _AlwaysFailingProvider(_FakeKlinesProvider):
    """任何取数都立刻失败：用来测"区间是怎么算出来的"，同时让取数无从真的跑起来。"""

    def get_klines(
        self,
        symbol: str,
        interval: str = "1h",
        limit: int = 240,
        *,
        start_time: datetime | None = None,
        end_time: datetime | None = None,
    ) -> list[dict[str, object]]:
        raise BinanceClientError("http_451")


class _GatedStore(MarketDataStore):
    """每次取数都卡在门口，直到测试放行。

    "任务正在跑"必须是一个**可确定观察**的瞬间，否则取消与进度单调这两条用例要么在赌调度、
    要么什么都没测到（任务早跑完了）。取数入口只有 `ensure_range` 一个，所以门只装在这里就够。

    门装在**段**的门口：它挡的是"这一段开始取数"这一步。要观察"段内"（页与页之间）的那个瞬间，
    门得装在提供者上——见 `test_market_download_progress.py` 的 `_PageGatedProvider`。
    """

    def __init__(
        self,
        directory: Path,
        provider: KlinesProvider,
        *,
        max_pages_per_request: int,
        auto_fill_limit: int,
    ) -> None:
        super().__init__(
            directory,
            provider,
            max_pages_per_request=max_pages_per_request,
            auto_fill_limit=auto_fill_limit,
        )
        self.entered = threading.Semaphore(0)
        self.gate = threading.Semaphore(0)
        self.calls: list[tuple[str, str]] = []

    def ensure_range(
        self,
        symbol: str,
        timeframe: str,
        start_epoch: int,
        end_epoch: int,
        *,
        max_pages: int | None = None,
        should_stop: Callable[[], bool] | None = None,
        gaps: Sequence[tuple[int, int]] | None = None,
        on_page: Callable[[int], None] | None = None,
    ) -> bool:
        self.calls.append((symbol, timeframe))
        self.entered.release()
        if not self.gate.acquire(timeout=5):
            raise RuntimeError("test gate timed out")
        return super().ensure_range(
            symbol,
            timeframe,
            start_epoch,
            end_epoch,
            max_pages=max_pages,
            should_stop=should_stop,
            gaps=gaps,
            on_page=on_page,
        )

    def open_gate(self) -> None:
        """放行所有还在等门的取数（用例收尾用，别让线程空等满 5 秒）。"""
        self.gate.release(16)


class _CoverageExplodingStore(MarketDataStore):
    """第 `explode_on` 次 `coverage` 直接抛错：模拟"线程在取数**之外**崩掉"。

    `_attempt` 内层的 try 只兜 `ensure_range`，`coverage` 落在它之外——所以这种异常会一路冒出
    `_run`。而"线程总能落到终态"正是闸门的释放条件，这也是测试要覆盖的失败模式。
    """

    def __init__(
        self,
        directory: Path,
        provider: KlinesProvider,
        *,
        max_pages_per_request: int,
        auto_fill_limit: int,
        explode_on: int = 2,
    ) -> None:
        super().__init__(
            directory,
            provider,
            max_pages_per_request=max_pages_per_request,
            auto_fill_limit=auto_fill_limit,
        )
        self.coverage_calls = 0
        self._explode_on = explode_on

    def coverage(self, symbol: str, timeframe: str) -> CoverageRecord | None:
        self.coverage_calls += 1
        if self.coverage_calls == self._explode_on:
            raise RuntimeError("coverage exploded")
        return super().coverage(symbol, timeframe)


class _StubWatchlist:
    """`WatchlistSymbolsProvider` 的最小实现：只报"当前有哪些交易对"。"""

    def __init__(self, symbols: Sequence[str]) -> None:
        self._symbols = list(symbols)

    def list_symbols(self) -> list[str]:
        return [symbol.strip().upper() for symbol in self._symbols]

    def list_items(self) -> list[MarketSymbolListItem]:
        return [
            MarketSymbolListItem(
                symbol=symbol,
                price="100",
                change_24h="0.00%",
                analysis_status="idle",
                direction=None,
                last_conclusion_at=None,
            )
            for symbol in self._symbols
        ]


def _wait_for_terminal(
    service: MarketDownloadService, job_id: str, timeout: float = 10.0
) -> MarketDownloadJob:
    deadline = time.monotonic() + timeout
    while True:
        job = service.job_progress(job_id)
        if job.status in {"done", "failed", "cancelled"}:
            return job
        if time.monotonic() > deadline:
            raise AssertionError(f"download job did not finish in {timeout}s: {job.status}")
        time.sleep(0.01)


def _progress(job: MarketDownloadJob) -> dict[str, tuple[int, int]]:
    """把一份进度折成 {交易对: (取到几根, 还缺几根)}，便于逐段比对。"""
    return {entry.symbol: (entry.fetched_bars, entry.missing_bars) for entry in job.entries}
