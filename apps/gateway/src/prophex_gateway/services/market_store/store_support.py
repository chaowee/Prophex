"""`MarketDataStore` 的支撑类型与纯函数：上游协议、并发去重、页计数、错误与窗口端点。

从 `store.py` 拆出：这些声明不持有库状态，也不参与读写编排；让 store 只留
"读/写/补数"的职责，同时给行数预算留出余量。
"""

from __future__ import annotations

import re
import sqlite3
import threading
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import datetime
from typing import Protocol

from prophex_gateway.services.market_store.coverage import (
    TIMEFRAME_MS,
    closed_boundary,
    contiguous_epoch_spans,
    grid_floor,
)
from prophex_gateway.services.market_store.time_utils import (
    datetime_to_epoch_ms,
    iso_to_epoch_ms,
)

HOT_TAIL_MAX_BARS = 8


class KlinesProvider(Protocol):
    """与 `BinanceClient.get_klines` 同构的数据提供者（测试可用假实现）。

    旧 `candle_cache_service.KlinesProvider` 已随那个模块一起删除，这里的声明即唯一来源。
    """

    def get_klines(
        self,
        symbol: str,
        interval: str = "1h",
        limit: int = 240,
        *,
        start_time: datetime | None = None,
        end_time: datetime | None = None,
    ) -> list[dict[str, object]]: ...


@dataclass
class StoreFetchInFlight:
    """同键并发取数的去重：属主去取，其余等它，并按它的结果/异常收场。"""

    event: threading.Event = field(default_factory=threading.Event)
    error: Exception | None = None
    stopped: bool = False


#: symbol 会被当作文件名用，所以它必须先被证明只含安全字符——路径穿越是真实风险，不只是洁癖。
#:
#: **它刻意是 `models.tasks.SYMBOL_PATTERN` 的超集，不是它的副本**：这里回答的问题是
#: "这串字符能不能安全地当文件名"，与"它是不是一个合法的交易对"是两个问题。放宽一档
#: （允许 `_`、放宽到 32 位）换来一条性质：**本层永远不会拒绝上游已接受的交易对**。
#: 那条性质今天由四条调用链撑着：图表窗口与 `build_snapshot`（`MarketService`）、分析窗口补数
#: （`services/market/analysis_window.py`）、自选显式下载（`MarketDownloadService`）、
#: 实时流落库（`apply_realtime_kline` 经 `MarketStreamService` 的订阅）——它们都在更上游用规范
#: 语法校验过，再把同一个字符串交给本层。一旦这里比规范语法更严，链路已放行的交易对会**在
#: 存储层**被拒，而那不是边缘上一个干脆的 422：市场路由的 `except ValueError` 会把它收成
#: 503 `market_live_unavailable`（见 `api/routers/market.py`）。所以有测试钉住
#: "规范正则能接受的，这里必须也接受"。
SAFE_SYMBOL_PATTERN = re.compile(r"^[A-Z0-9_]{2,32}$")


def keep_closed(
    rows: list[dict[str, object]], timeframe: str, end_epoch: int, ends_now: bool
) -> list[dict[str, object]]:
    """只留下开盘时间不晚于 `coverage.closed_boundary` 的那些根（形成中的那一根出去）。

    逐行比对而不是"去掉最后一行"：一根没收盘的值有两条路进到结果里——`_merge_tail` 并进来的热尾，
    以及 `_refresh_newest` 在 WS 断连时顺手落过库的那种历史形状。只盯最后一行会漏掉后者。
    """
    boundary = closed_boundary(timeframe, end_epoch, ends_now=ends_now)
    return [row for row in rows if iso_to_epoch_ms(str(row["ts"])) <= boundary]


class UpstreamPageCounter(threading.local):
    """本线程发出的 K 线页请求数（只喂诊断，见 `MarketDataStore.upstream_page_count`）。

    用 `threading.local` 而不是普通整数：它要回答的是"**这一次**请求自己去上游取了几页"，
    而进程级计数会把并发的另一个请求算进来。逐线程累加之后，同一个线程前后取差就是本次的量。

    计的是**发出去的请求**，不是取回的行数，也不含 `probe_earliest_known` 那一趟
    （它不走 `_fetch_klines`，问的是另一件事：上游最早一根在哪）。
    """

    count = 0


class InvalidSymbolError(ValueError):
    """标的格式不合法。**它是调用方的问题（422），不是"行情不可用"（503）**。

    仍然是 `ValueError` 子类：调用方原有的 `except ValueError` 兜底不会因此破裂，只是路由那一层
    多了一条更精确的分支。
    """


class UnsupportedTimeframeError(ValueError):
    """周期不在支持列表里。同上：调用方写错了参数，不是行情够不着。"""


class UnknownStoreError(KeyError):
    """本机没有这个交易对的任何库文件。

    清理请求找不到对象（404）与"文件删不掉"是两件事：前者是这一次请求指错了地方，
    后者是文件系统此刻不让删（见 `StoreFileBusyError`）。
    """

    def __init__(self, symbol: str) -> None:
        self.symbol = symbol
        super().__init__(symbol)


class StoreFileBusyError(RuntimeError):
    """操作系统拒绝删除（Windows 上文件仍被连接占用）。

    调用方该做的是稍后再试，而不是把这次当作"库里没有数据"——文件还在，账也还在。
    """

    def __init__(self, symbol: str) -> None:
        self.symbol = symbol
        super().__init__(f"market store file is in use: {symbol}")


class CorruptStoreError(sqlite3.DatabaseError, ValueError):
    """行情库文件在磁盘上存在但不是合法的 SQLite 数据库（与"尚未下载"区分开）。"""

    def __init__(self, symbol: str, detail: str) -> None:
        self.symbol = symbol
        super().__init__(f"corrupt market store for {symbol}: {detail}")


def contiguous_kline_spans(
    klines: Sequence[Mapping[str, object]], interval_ms: int
) -> list[tuple[int, int]]:
    """按 K 线时间戳切分连续区间：中间跨过停盘断档时分成多段，让台账如实记录停盘空洞。"""
    epochs = [iso_to_epoch_ms(str(item["ts"])) for item in klines if item.get("ts")]
    return contiguous_epoch_spans(epochs, interval_ms)


class HotTailBuffer:
    """按 `(symbol, timeframe)` 维护有界有序的内存热尾，承接尚未落库的关盘 K 线与新开盘 K 线。"""

    def __init__(self, *, max_bars: int = HOT_TAIL_MAX_BARS) -> None:
        self._max_bars = max(2, max_bars)
        self._lock = threading.Lock()
        self._buckets: dict[tuple[str, str], dict[int, dict[str, object]]] = {}

    def put(self, symbol: str, timeframe: str, ts_epoch: int, point: Mapping[str, object]) -> None:
        copied = dict(point)
        with self._lock:
            bucket = self._buckets.setdefault((symbol, timeframe), {})
            bucket[ts_epoch] = copied
            if len(bucket) > self._max_bars:
                overflow = len(bucket) - self._max_bars
                for oldest_ts in sorted(bucket)[:overflow]:
                    bucket.pop(oldest_ts, None)

    def prune_through(self, symbol: str, timeframe: str, end_epoch: int) -> None:
        """数据落入 SQLite 后清理 `<= end_epoch` 的已持久化热尾，仅保留更新的盘中根。"""
        key = (symbol, timeframe)
        with self._lock:
            bucket = self._buckets.get(key)
            if not bucket:
                return
            for ts_epoch in [ts for ts in bucket if ts <= end_epoch]:
                bucket.pop(ts_epoch, None)
            if not bucket:
                self._buckets.pop(key, None)

    def pop_symbol(self, symbol: str) -> None:
        with self._lock:
            for key in [item for item in self._buckets if item[0] == symbol]:
                self._buckets.pop(key, None)

    def clear(self) -> None:
        with self._lock:
            self._buckets.clear()

    def __contains__(self, key: object) -> bool:
        if not isinstance(key, tuple) or len(key) != 2:
            return False
        with self._lock:
            bucket = self._buckets.get(key)
            return bool(bucket)

    def merge_into(
        self,
        symbol: str,
        timeframe: str,
        rows: list[dict[str, object]],
        interval_ms: int,
    ) -> list[dict[str, object]]:
        with self._lock:
            bucket = self._buckets.get((symbol, timeframe))
            if not bucket:
                return rows
            entries = sorted(bucket.items())
        return _merge_tail_entries(rows, entries, interval_ms)

    def merge_range(
        self,
        symbol: str,
        timeframe: str,
        rows: list[dict[str, object]],
        interval_ms: int,
        start_epoch: int,
        end_epoch: int,
    ) -> list[dict[str, object]]:
        with self._lock:
            bucket = self._buckets.get((symbol, timeframe))
            if not bucket:
                return rows
            entries = [
                (ts_epoch, point)
                for ts_epoch, point in sorted(bucket.items())
                if start_epoch <= ts_epoch <= end_epoch
            ]
        if not entries:
            return rows
        return _merge_tail_entries(rows, entries, interval_ms)


def _merge_tail_entries(
    rows: list[dict[str, object]],
    entries: list[tuple[int, dict[str, object]]],
    interval_ms: int,
) -> list[dict[str, object]]:
    if not rows:
        contiguous: list[dict[str, object]] = [entries[-1][1]]
        cursor = entries[-1][0]
        for ts_epoch, point in reversed(entries[:-1]):
            if cursor - ts_epoch == interval_ms:
                contiguous.append(point)
                cursor = ts_epoch
            else:
                break
        contiguous.reverse()
        return contiguous
    merged = list(rows)
    last_epoch = iso_to_epoch_ms(str(merged[-1]["ts"]))
    for ts_epoch, point in entries:
        if ts_epoch < last_epoch:
            continue
        if ts_epoch == last_epoch:
            merged[-1] = point
        elif ts_epoch - last_epoch == interval_ms:
            merged.append(point)
            last_epoch = ts_epoch
        else:
            break
    return merged


def window_bounds(
    limit: int, timeframe: str, end_time: datetime | None, now_epoch_ms: Callable[[], int]
) -> tuple[int, int]:
    """`get_window` 那个窗口的闭区间端点：`[floor(end - limit*interval), end]`，`end` = `end_time` 或现在。

    **左端贴网格**：`end - limit*interval` 不落在格点上时（`now` 在一格中间就是这种情形），
    最老那根已收盘的会被推出窗口——实测 1h 库里连续三根、`now = g + 5min` 时只回 2 根。
    贴齐只会**多要一格**、不会少要（与 给下载深度起点定的是同一条口径）。

    **右端不贴网格**：读路径读的就是**现在**这一刻，形成中的那一根由热尾合并进来显示；
    "该取到哪一格"是另一件事，走 `last_closed_epoch`（下面的 `fill_end` 与 `coverage_shortfall`
    共用它）。`end_time is None` 时"现在"经 `now_epoch_ms` 只读一次——正常路径与兜底路径共用本函数，
    两次读时钟之间跨过一个周期边界就会让兜底窗口多一格少一格（`market/analysis_window` 里同一条教训）。
    `read_window` 的区间是闭的，所以这个窗口一般比 `limit` 多覆盖一格：那是既有契约，不在这里改。
    """
    end_epoch = datetime_to_epoch_ms(end_time) if end_time is not None else now_epoch_ms()
    start_epoch = grid_floor(end_epoch - limit * TIMEFRAME_MS[timeframe], timeframe)
    return start_epoch, end_epoch
