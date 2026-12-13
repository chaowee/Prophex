"""按交易对分文件的本地行情库：K 线落盘、覆盖台账、缺口补数与实时热尾。

职责拆为三层：本模块负责每标的独立 SQLite 连接（自带 `PRAGMA user_version` schema，
经 `MarketStoreDatabase` 有界 LRU 池与按标的锁管理，避免业务库迁移与整库备份开销）、
K 线读写、覆盖台账持久化与内存热尾；`coverage` 负责纯缺口与跨度推演；`fetch` 负责按缺口分页取数。

所有 K 线写入统一经 `write_range` 落库并同步销账，相邻跨度自动合并、离散跨度如实留洞待补。
图表自动补数受 `auto_fill_limit` 与单次请求页数约束；显式下载与分析补数传 `max_pages=None` 按目标窗口补齐。
"""

from __future__ import annotations

import shutil
import threading
from collections.abc import Callable, Mapping, Sequence
from datetime import UTC, datetime
from pathlib import Path

from prophex_gateway._utils import utc_now_iso
from prophex_gateway.models.market_store import (
    CoverageRecord,
    ShortfallReport,
    StoreFileUsage,
    WindowGap,
)
from prophex_gateway.services.infra.log_service import LogService
from prophex_gateway.services.market_store.coverage import (
    TIMEFRAME_MS,
    auto_fill_span,
    closed_boundary,
    downloadable_ranges,
    is_pending_fill,
    last_closed_epoch,
)
from prophex_gateway.services.market_store.coverage_facts import CoverageFacts
from prophex_gateway.services.market_store.fetch import MAX_PAGE_SIZE, fill_gaps
from prophex_gateway.services.market_store.storage_tables import (
    MARKET_STORE_SCHEMA_VERSION,
    MarketStoreDatabase,
)
from prophex_gateway.services.market_store.store_support import (
    SAFE_SYMBOL_PATTERN,
    HotTailBuffer,
    InvalidSymbolError,
    KlinesProvider,
    StoreFetchInFlight,
    UnsupportedTimeframeError,
    UpstreamPageCounter,
    contiguous_kline_spans,
    keep_closed,
    window_bounds,
)
from prophex_gateway.services.market_store.time_utils import iso_to_epoch_ms
from prophex_gateway.services.market_store.window_coverage import WindowCoverageReader

__all__ = [
    "MARKET_STORE_SCHEMA_VERSION",
    "MAX_PAGE_SIZE",
    "TIMEFRAME_MS",
    "InvalidSymbolError",
    "KlinesProvider",
    "MarketDataStore",
    "UnsupportedTimeframeError",
]


class MarketDataStore:
    """按交易对分文件的 K 线库（市场数据在本地的唯一落点）。

    目录布局：`<database_dir>/<symbol>.db`，每个文件自带 K 线与覆盖台账两张表。
    """

    def __init__(
        self,
        database_dir: Path,
        klines_provider: KlinesProvider,
        *,
        max_pages_per_request: int,
        auto_fill_limit: int,
        log_service: LogService | None = None,
    ) -> None:
        self._database_dir = Path(database_dir)
        self._database = MarketStoreDatabase(self._database_dir)
        self._coverage_facts = CoverageFacts(self._database)
        self._window_coverage = WindowCoverageReader(
            coverage=self.coverage,
            read_window_timestamps=self.read_window_timestamps,
            now=self._now_epoch_ms,
            auto_fill_limit=auto_fill_limit,
            log_service=log_service,
        )
        self._klines_provider = klines_provider
        self._max_pages_per_request = max_pages_per_request
        self._auto_fill_limit = auto_fill_limit
        self._log_service = log_service
        # 时钟接缝：测试注入固定时刻，生产用真实 UTC。
        self.now: Callable[[], int] = lambda: int(datetime.now(UTC).timestamp() * 1000)
        # 有界有序内存热尾：承接异步排队中的已关盘根与最新盘中根，防止关盘交界两根回退。
        self._tail = HotTailBuffer()
        self._fetch_lock = threading.Lock()
        self._fetches: dict[str, StoreFetchInFlight] = {}
        self._page_counter = UpstreamPageCounter()

    @property
    def database(self) -> MarketStoreDatabase:
        """暴露底层连接池与按标的锁，供同库的衍生品存储共享同一份文件生命周期。"""
        return self._database

    def write_range(
        self,
        symbol: str,
        timeframe: str,
        start_epoch: int,
        end_epoch: int,
        klines: Sequence[Mapping[str, object]],
    ) -> None:
        """幂等写入一段区间，并在**数据提交之后**按实际连续段更新覆盖台账与清理已落库热尾。"""
        self._validate_symbol(symbol)
        self._validate_timeframe(timeframe)
        if not klines:
            return
        interval_ms = TIMEFRAME_MS[timeframe]
        spans = contiguous_kline_spans(klines, interval_ms)
        if not spans:
            return
        now_iso = utc_now_iso()
        self._database.write_candles_and_coverage(
            symbol,
            timeframe,
            klines,
            spans,
            now_iso,
            after_coverage=lambda conn: self._coverage_facts.trim_upstream_empty_in_conn(
                conn, timeframe, spans
            ),
        )
        self._tail.prune_through(symbol, timeframe, max(end_epoch, spans[-1][1]))

    def read_window_timestamps(
        self, symbol: str, timeframe: str, start_epoch: int, end_epoch: int
    ) -> list[int]:
        """仅读 [start, end] 的 K 线开盘时间戳（升序），供缺口判定避免全列编解码。"""
        self._validate_symbol(symbol)
        self._validate_timeframe(timeframe)
        return self._database.read_candle_timestamps(symbol, timeframe, start_epoch, end_epoch)

    def read_window(
        self, symbol: str, timeframe: str, start_epoch: int, end_epoch: int
    ) -> list[dict[str, object]]:
        """读 [start, end] 的 K 线（闭区间，升序），形状与取数提供者返回的一致。

        未知周期**抛错而不是返回空数组**：空数组读起来是"这一段没有数据"，而真相是"这个周期
        根本不支持"——那是两个结论，不能混成一个。
        """
        self._validate_symbol(symbol)
        self._validate_timeframe(timeframe)
        return self._database.read_candles(symbol, timeframe, start_epoch, end_epoch)

    def read_range_local(
        self,
        symbol: str,
        timeframe: str,
        start_epoch: int,
        end_epoch: int,
        limit: int,
    ) -> list[dict[str, object]]:
        """读 [start, end] 内最新 `limit` 根本地 K 线并合并同区间连续热尾（升序，不发上游）。"""
        self._validate_symbol(symbol)
        self._validate_timeframe(timeframe)
        if limit <= 0 or start_epoch > end_epoch:
            return []
        rows = self._database.read_candles_latest(symbol, timeframe, start_epoch, end_epoch, limit)
        merged = self._tail.merge_range(
            symbol, timeframe, rows, TIMEFRAME_MS[timeframe], start_epoch, end_epoch
        )
        return merged[-limit:] if len(merged) > limit else merged

    def read_window_local(
        self,
        symbol: str,
        timeframe: str,
        limit: int,
        end_time: datetime | None = None,
        *,
        include_forming: bool = True,
    ) -> list[dict[str, object]]:
        """`get_window` 那个窗口的**纯本地**读数：不联网、不补洞、不并实时热尾。

        它是给"取数失败"那一刻用的兜底：失败说的是"我们问不到上游"，不是"那儿没有"，所以先把
        手头有的交出去（调用方即 `services/market/chart_windows.read_chart_window` 那张五条出路
        的表）。窗口算式与 `get_window` **共用 `window_bounds`**——不是照抄一遍：两者只要差一格，
        "库里有"就会被读成"库里没有"，而"库里这一屏到底有没有"正是它们必须一致的地方。

        与 `read_window` 的差别只有一处：读的是这个窗口，而不是调用方给的区间。
        `include_forming=False` 在这里同样生效：兜底不许交出实时路径会裁掉的那一根。
        """
        self._validate_symbol(symbol)
        self._validate_timeframe(timeframe)
        start_epoch, end_epoch = window_bounds(limit, timeframe, end_time, self.now)
        rows = self.read_window(symbol, timeframe, start_epoch, end_epoch)
        if include_forming or end_time is not None:
            return rows
        return keep_closed(rows, timeframe, end_epoch, ends_now=True)

    def coverage(self, symbol: str, timeframe: str) -> CoverageRecord | None:
        """读覆盖台账；从没写过时返回 `None`——"没有结论"，不是"覆盖为零"。"""
        self._validate_symbol(symbol)
        self._validate_timeframe(timeframe)
        return self._coverage_facts.read_coverage(symbol, timeframe)

    def all_coverage(self, symbol: str) -> dict[str, CoverageRecord]:
        """单次只读会话返回该交易对全部周期的覆盖台账。"""
        self._validate_symbol(symbol)
        return self._coverage_facts.read_all_coverage(symbol)

    def probe_earliest_known(self, symbol: str, timeframe: str) -> int | None:
        """问上游"这个周期最早的一根是哪根"，**学到就落库**——每个键一辈子一次。

        它是**兜底**，不是主路径：正常路径上这个事实是**下载的副产品**（往回取到某一页变短，
        那一页的最旧一根就是边界，见 `_fill_gaps` 的 `report_upstream_end`）；探测只补
        "库里有数据、但从没下到过头"那种库。台账非空即短路；**要再问一次**走
        `reprobe_earliest_known`（边界也可能是假的）。

        **失败与被探测对象的诚实性**：上游报错、返回空、周期不支持时返回 `None`——"没有结论"，
        不会被写成 0（那会读成"上游从 epoch 开始就有"，比没有结论更糟）。
        """
        self._validate_symbol(symbol)
        self._validate_timeframe(timeframe)
        record = self._coverage_facts.read_coverage(symbol, timeframe)
        if record is not None and record.earliest_known_epoch is not None:
            return record.earliest_known_epoch
        return self._ask_earliest_known(symbol, timeframe)

    def reprobe_earliest_known(self, symbol: str, timeframe: str) -> int | None:
        """**再问一次**上游起点：与前者只差"不等台账"。

        假边界（一页被截短、那页最旧一根被当成边界）是它会发生的唯一原因：写库只往更早写、
        取数也绝不越过边界，所以那个错没法被后续取数纠正——再问一次是唯一的纠正路径。
        写库仍只往更早写，所以重探**不可能把事实改坏**；返回这次问到的值（`None` = 没问到），
        "台账此刻记着什么"读 `coverage`。
        """
        self._validate_symbol(symbol)
        self._validate_timeframe(timeframe)
        return self._ask_earliest_known(symbol, timeframe, raise_on_access_block=True)

    def _ask_earliest_known(
        self, symbol: str, timeframe: str, *, raise_on_access_block: bool = False
    ) -> int | None:
        """问一次上游并把答案落账（只往更早写）；问不出来返回 `None`，一个字都不写。"""
        try:
            rows = self._klines_provider.get_klines(
                symbol,
                interval=timeframe,
                limit=1,
                # epoch 0 就是"最早"：上游会从它能给的第一根开始返回。用 fromtimestamp(0)
                # 而不是 datetime(1970, 1, 1)：后者要写 tzinfo=，少一个字母就是 UTC 变本地时区。
                start_time=datetime.fromtimestamp(0, tz=UTC),
            )
        except Exception as exc:
            if self._log_service is not None:
                self._log_service.debug(
                    "gateway.market_store",
                    f"earliest-known probe failed timeframe={timeframe}: {exc}",
                    symbol=symbol,
                )
            reason = str(exc).strip().lower()
            if raise_on_access_block and (
                reason.startswith("http_451") or reason.startswith("http_403")
            ):
                raise ValueError(str(exc)) from exc
            return None
        if not rows:
            return None
        epoch_ms = iso_to_epoch_ms(str(rows[0]["ts"]))
        self._coverage_facts.record_earliest_known(symbol, timeframe, epoch_ms, utc_now_iso())
        return epoch_ms

    def coverage_shortfall(
        self, symbol: str, timeframe: str, limit: int, end_time: datetime | None = None
    ) -> ShortfallReport:
        """这个窗口**实际**够不够完整（从本屏 K 线派生，不读台账洞）。"""
        self._validate_symbol(symbol)
        self._validate_timeframe(timeframe)
        return self._window_coverage.coverage_shortfall(symbol, timeframe, limit, end_time)

    def shortfall_for_record(
        self,
        record: CoverageRecord | None,
        timeframe: str,
        limit: int,
        end_time: datetime | None = None,
    ) -> ShortfallReport:
        """基于台账缓存的窗口短fall（设置页视图，零额外查库）。"""
        self._validate_timeframe(timeframe)
        return self._window_coverage.shortfall_for_record(record, timeframe, limit, end_time)

    def upstream_page_count(self) -> int:
        """**本线程**累计发出的 K 线页请求数（诊断口径，只读、不重置）。

        调用方取两次之差即可回答"这一屏是不是本地直接作答的"。
        """
        return self._page_counter.count

    def store_file_bytes(self, symbol: str) -> int | None:
        """这个交易对库文件的字节数；文件不存在时返回 `None`（"还没下过"不是"0 字节"）。

        只报主库文件（不含 WAL 旁文件）：它是这个单元是否存在的判据，而 WAL 的大小随写入
        在变、不构成"这个交易对占了多少"的答案。文件布局在存储层，占用因此经它算。
        """
        self._validate_symbol(symbol)
        return self._database.file_bytes(symbol)

    def list_stores(self) -> list[StoreFileUsage]:
        """本机全部行情库的实际占用（含已不在自选的孤儿库与 WAL/SHM 旁文件）。

        只做目录枚举与 `stat`，不打开数据库、不创建文件；调用点是设置页的存储面板，
        不在请求线程里联网。
        """
        return [
            StoreFileUsage(symbol=symbol, bytes=self._database.store_disk_bytes(symbol))
            for symbol in self._database.store_symbols()
        ]

    def free_bytes(self) -> int | None:
        """行情库所在卷的剩余字节数；读不出来时返回 `None`（**不是 0**）。

        首次运行时行情数据目录可能还不存在（读路径不建目录），所以先向上找最近的存在祖先
        再问剩余空间；`OSError` 是"这个读数拿不到"，不是"磁盘满了"。
        """
        path = self._database_dir
        while not path.exists() and path != path.parent:
            path = path.parent
        try:
            return shutil.disk_usage(path).free
        except OSError:
            return None

    def delete_store(self, symbol: str) -> int:
        """删除一个交易对的行情库文件，返回释放的字节数。

        **热尾必须清，哪怕删除失败**：主库可能在删除过程中已消失（部分删除），而内存里的热尾
        仍会在下一次读窗口时被并回去——那会让"已删除"看起来还有数据。清理失败时也清：
        账面上这个单元已经不可信了，留下旧热尾只会把失败伪装成成功。

        写入锁在这里是必要的：删除与 `write_range` 同时发生会让一页写入落进一个已被删掉的
        文件（Windows 上多半是 `OSError`，POSIX 上则是无声地写进一个没人看得见的 inode）。
        """
        self._validate_symbol(symbol)
        with self._database.symbol_lock(symbol):
            try:
                reclaimed = self._database.delete_store_files(symbol)
            finally:
                self._tail.pop_symbol(symbol)
        if self._log_service is not None:
            self._log_service.info(
                "gateway.market_store",
                f"Market store deleted reclaimed_bytes={reclaimed}",
                symbol=symbol,
            )
        return reclaimed

    def get_window(
        self,
        symbol: str,
        timeframe: str,
        limit: int,
        end_time: datetime | None = None,
        *,
        refresh_newest: bool = False,
        include_forming: bool = True,
        fill: bool = True,
    ) -> list[dict[str, object]]:
        """返回 [end - limit*interval, end] 的 K 线（升序）。

        `end_time` 为 `None` 表示"最新"窗口：终点取当前时间，并与实时热尾合并。
        取数由**台账缺口**驱动；`refresh_newest` 额外要求把最新那一根也重取一次（WS 断连时用）。
        `include_forming=False` 只要已收盘的那几根（分析那一屏用，画布要含形成中的那根）：用的就是
        本窗口已经读过的那个 `end_epoch`，不第二次读时钟；裁在热尾合并**之后**，两条进来的路都挡。

        "这一段库里有没有"在取数失败时由 `read_window_local` 用**同一个窗口**回答（同一个
        `window_bounds`）：差一格就会让下面的兜底把"库里有"读成"库里没有"。

        `fill=False` 是图表首帧的**纯本地读**：不触发自动补数、不问上游，把库里这一屏原样交出去。
        图表在拿到首帧后另起一次完整请求补洞；这样切换周期不会因为一次上游超时而整屏空白。
        """
        self._validate_symbol(symbol)
        self._validate_timeframe(timeframe)
        interval_ms = TIMEFRAME_MS[timeframe]
        now_ms = self._now_epoch_ms()
        start_epoch, end_epoch = window_bounds(limit, timeframe, end_time, lambda: now_ms)
        rows = self.read_window(symbol, timeframe, start_epoch, end_epoch)
        # 窗口目标跨度先按请求右端定起点，再把补数右端钳在最后一根已收盘格，杜绝未收盘 K 线入库且不偏移左界。
        window_fill_end = closed_boundary(timeframe, end_epoch, ends_now=end_time is None)
        fill_start = auto_fill_span(
            start_epoch=start_epoch,
            fill_end=window_fill_end,
            limit=limit,
            interval_ms=interval_ms,
            timeframe=timeframe,
            now_epoch_ms=now_ms,
            auto_fill_limit=self._auto_fill_limit,
        )
        fill_end = min(window_fill_end, last_closed_epoch(now_ms, timeframe))
        pending_ranges: list[tuple[int, int]] = []
        if fill:
            observed = self._window_coverage.observed_gaps_for_span(
                symbol,
                timeframe,
                fill_start,
                fill_end,
                record=self.coverage(symbol, timeframe),
                bar_opens=[iso_to_epoch_ms(str(row["ts"])) for row in rows],
                now_ms=now_ms,
                apply_auto_fill_limit=True,
            )
            pending_ranges = [
                (gap.start, gap.end) for gap in observed if is_pending_fill(gap.reason)
            ]
        if fill and (pending_ranges or refresh_newest):
            fetched = False
            if pending_ranges:
                fetched = self.ensure_range(
                    symbol,
                    timeframe,
                    fill_start,
                    fill_end,
                    max_pages=self._max_pages_per_request,
                    gaps=pending_ranges,
                )
            # 缺口已经把最新那一格补回来了，就别再单独刷一次——否则它会被取两次（WS 断连期间
            # 每 30 秒一轮，白跑一次小请求）。
            if refresh_newest and not fetched:
                self._refresh_newest(symbol, timeframe, fill_end)
            rows = self.read_window(symbol, timeframe, start_epoch, end_epoch)
        if end_time is None:
            rows = self._merge_tail(symbol, timeframe, rows)
            if not include_forming:
                rows = keep_closed(rows, timeframe, end_epoch, ends_now=True)
        return rows

    def window_gaps(
        self,
        symbol: str,
        timeframe: str,
        limit: int,
        end_time: datetime | None = None,
        *,
        bar_opens: Sequence[int] | None = None,
        apply_auto_fill_limit: bool = True,
    ) -> list[WindowGap]:
        """这一刻这个窗口里**实际**缺的那几段、每段为什么缺（完整性声明的判据）。"""
        self._validate_symbol(symbol)
        self._validate_timeframe(timeframe)
        return self._window_coverage.window_gaps(
            symbol,
            timeframe,
            limit,
            end_time,
            bar_opens=bar_opens,
            apply_auto_fill_limit=apply_auto_fill_limit,
        )

    def window_gaps_for_span(
        self,
        symbol: str,
        timeframe: str,
        start_epoch: int,
        end_epoch: int,
    ) -> list[WindowGap]:
        """指定闭区间内的实测缺口（分析重判/补数用）。"""
        self._validate_symbol(symbol)
        self._validate_timeframe(timeframe)
        return self._window_coverage.window_gaps_for_span(symbol, timeframe, start_epoch, end_epoch)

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
        """把 [start, end] 补齐：按给定缺口或台账缓存逐个缺口从后往前分页取数落库。

        返回**这次是否真的取到了数据**。`gaps` 给了就只取这些区间（图表/分析用实测 pending
        区间；调用方负责只传可补段）；`None` 表示显式下载路径，从台账缓存里取"还能去要"的段
        （排除上游边界之外与已核实空段）。`max_pages=None` = 不限页；图表自动路传
        `max_pages_per_request`。同键并发只取一次；键里带缺口签名，避免不同补数计划互相顶替。

        调用方给的 start/end 必须是 K 线开盘时间——本层不猜周期边界，周期网格的取整口径只有
        `coverage.grid_floor` 一份（1w 锚在周一，不是 epoch 取模）。
        `should_stop` 直接交给 `fetch.fill_gaps`（只在页与页之间被问一次）。
        """
        self._validate_symbol(symbol)
        self._validate_timeframe(timeframe)
        if end_epoch < start_epoch:
            return False
        if gaps is not None and not gaps:
            return False
        gap_key = (
            ""
            if gaps is None
            else "|".join(f"{gap_start}-{gap_end}" for gap_start, gap_end in gaps)
        )
        key = f"{symbol}:{timeframe}:{start_epoch}:{end_epoch}:{max_pages}:{gap_key}"
        while True:
            with self._fetch_lock:
                in_flight = self._fetches.get(key)
                if in_flight is None:
                    in_flight = StoreFetchInFlight()
                    self._fetches[key] = in_flight
                    owns_fetch = True
                else:
                    owns_fetch = False
            if owns_fetch:
                break
            while not in_flight.event.wait(timeout=0.2):
                if should_stop is not None and should_stop():
                    return False
            if in_flight.error is not None:
                raise in_flight.error
            if in_flight.stopped:
                continue
            # 是别人取的：本次调用没有取到数据（最坏情况只是多刷一次最新那根）。
            return False
        tracked_stop: Callable[[], bool] | None = None
        if should_stop is not None:

            def _tracked_stop() -> bool:
                if should_stop():
                    in_flight.stopped = True
                    return True
                return False

            tracked_stop = _tracked_stop
        try:
            return self._fill_gaps(
                symbol, timeframe, start_epoch, end_epoch, max_pages, tracked_stop, gaps, on_page
            )
        except Exception as exc:
            in_flight.error = exc
            raise
        finally:
            with self._fetch_lock:
                self._fetches.pop(key, None)
                in_flight.event.set()

    def apply_realtime_kline(
        self, symbol: str, timeframe: str, point: Mapping[str, object], closed: bool
    ) -> None:
        """接收实时流 K 线：写入有序热尾，并在 `closed=True` 时落库记账。"""
        self._validate_symbol(symbol)
        self._validate_timeframe(timeframe)
        if not point.get("ts"):
            return
        ts_epoch = iso_to_epoch_ms(str(point["ts"]))
        self._tail.put(symbol, timeframe, ts_epoch, point)
        if closed:
            self.write_range(symbol, timeframe, ts_epoch, ts_epoch, [dict(point)])

    def close(self) -> None:
        """关闭：释放全部驻留 SQLite 连接、清空内存热尾与在飞记录。"""
        self._database.close_all()
        self._tail.clear()
        with self._fetch_lock:
            self._fetches.clear()

    def _fill_gaps(
        self,
        symbol: str,
        timeframe: str,
        start_epoch: int,
        end_epoch: int,
        max_pages: int | None,
        should_stop: Callable[[], bool] | None = None,
        gaps: Sequence[tuple[int, int]] | None = None,
        on_page: Callable[[int], None] | None = None,
    ) -> bool:
        """按给定缺口取数落库；返回**这次是否真的取到了数据**。

        循环本身在 `fetch.fill_gaps`；这里只接三件事：本次可补区间（显式传入，或从台账缓存
        取"还能去要"的段）、"取一页 + 落库"（`write_range` 是落库唯一入口）、以及短页确认出的
        上游边界与空段事实。空段只记录 `upstream_empty`，绝不销本地洞。

        `should_stop` 原样转交（只在页与页之间被问）；停止时台账仍自洽的理由在 `fill_gaps`。
        """

        def fetch_and_store(
            cursor: int, limit: int, page_start: int | None = None
        ) -> list[dict[str, object]]:
            fetched = self._fetch_klines(symbol, timeframe, cursor, limit, start_epoch=page_start)
            if fetched:
                self.write_range(
                    symbol,
                    timeframe,
                    iso_to_epoch_ms(str(fetched[0]["ts"])),
                    iso_to_epoch_ms(str(fetched[-1]["ts"])),
                    fetched,
                )
            return fetched

        def report_upstream_end(oldest_epoch: int) -> None:
            """经复核确认的上游起点落库（`record_earliest_known` 保证首次或更早才写）。"""
            self._coverage_facts.record_earliest_known(
                symbol, timeframe, oldest_epoch, utc_now_iso()
            )

        def report_upstream_empty(empty_start: int, empty_end: int) -> None:
            """上游已核实为空的一段：只记事实，不销本地洞；近期尾窗不记（可能是迟到/断流）。"""
            interval_ms = TIMEFRAME_MS[timeframe]
            if empty_end >= last_closed_epoch(self._now_epoch_ms(), timeframe) - interval_ms:
                return
            recorded = self._coverage_facts.record_upstream_empty(
                symbol, timeframe, empty_start, empty_end
            )
            if recorded and self._log_service is not None:
                self._log_service.info(
                    "gateway.market_store",
                    f"Upstream empty span recorded start={empty_start} end={empty_end}",
                    symbol=symbol,
                )

        if gaps is None:
            gaps = downloadable_ranges(
                self.coverage(symbol, timeframe), start_epoch, end_epoch, timeframe
            )
        resolved_gaps = list(gaps)
        return fill_gaps(
            symbol=symbol,
            timeframe=timeframe,
            start_epoch=start_epoch,
            end_epoch=end_epoch,
            max_pages=max_pages,
            read_gaps=lambda: resolved_gaps,
            fetch_and_store=fetch_and_store,
            report_upstream_end=report_upstream_end,
            report_upstream_empty=report_upstream_empty,
            should_stop=should_stop,
            on_page=on_page,
        )

    def _refresh_newest(self, symbol: str, timeframe: str, fill_end: int) -> None:
        """强制重取最新一段（WS 断连时库里最新那根可能已经过时）。"""
        interval_ms = TIMEFRAME_MS[timeframe]
        rows = self.read_window(symbol, timeframe, fill_end - interval_ms, fill_end)
        oldest = iso_to_epoch_ms(str(rows[0]["ts"])) if rows else fill_end
        needed = min((fill_end - oldest) // interval_ms + 1, MAX_PAGE_SIZE)
        fetched = self._fetch_klines(symbol, timeframe, fill_end, max(1, needed))
        if not fetched:
            return
        self.write_range(
            symbol,
            timeframe,
            iso_to_epoch_ms(str(fetched[0]["ts"])),
            iso_to_epoch_ms(str(fetched[-1]["ts"])),
            fetched,
        )

    def _merge_tail(
        self, symbol: str, timeframe: str, rows: list[dict[str, object]]
    ) -> list[dict[str, object]]:
        return self._tail.merge_into(symbol, timeframe, rows, TIMEFRAME_MS[timeframe])

    def _now_epoch_ms(self) -> int:
        return self.now()

    def _fetch_klines(
        self,
        symbol: str,
        timeframe: str,
        end_epoch: int,
        limit: int,
        *,
        start_epoch: int | None = None,
    ) -> list[dict[str, object]]:
        end_dt = datetime.fromtimestamp(end_epoch / 1000, tz=UTC)
        start_dt = (
            datetime.fromtimestamp(start_epoch / 1000, tz=UTC) if start_epoch is not None else None
        )
        # 计数在 try 之前：失败的那一次也真的打上去了，"这次请求去上游了吗"要算它。
        self._page_counter.count += 1
        try:
            if start_dt is not None:
                return self._klines_provider.get_klines(
                    symbol,
                    interval=timeframe,
                    limit=limit,
                    start_time=start_dt,
                    end_time=end_dt,
                )
            return self._klines_provider.get_klines(
                symbol, interval=timeframe, limit=limit, end_time=end_dt
            )
        except Exception as exc:
            if self._log_service is not None:
                message = f"fetch failed timeframe={timeframe} limit={limit}: {exc}"
                log = self._log_service.debug if limit <= 2 else self._log_service.warning
                log("gateway.market_store", message, symbol=symbol)
            raise

    def _validate_symbol(self, symbol: str) -> None:
        if not SAFE_SYMBOL_PATTERN.match(symbol):
            raise InvalidSymbolError(f"invalid symbol for market store: {symbol!r}")

    def _validate_timeframe(self, timeframe: str) -> None:
        if timeframe not in TIMEFRAME_MS:
            raise UnsupportedTimeframeError(f"unsupported timeframe: {timeframe}")
