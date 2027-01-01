"""显式下载：用户触发的长任务，把指定深度的历史填进行情库（可轮询、可取消、可续传）。

核心机制：
- 异步任务 + 轮询：任务态驻留内存，续传依托覆盖台账，取数共用 `ensure_range(max_pages=None)`。
- 进度读账：段内轮询与段末结算共用同一条台账缺口算式；当冷库 `all` 下载中途学到真实上游起点时，
  同步将 `entry.start_epoch` 与基线收缩到可达跨度，使完整下载收敛于 `missing_bars = 0`。
- 页级取消与单任务闸门：取消旗标在每页边界与衍生品预热前后生效；同一时刻只允许一个非终态下载，
  重复发起返回 409 并附带当前在跑的 `job_id` 供客户端接管进度。
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from threading import Event
from typing import Callable
from uuid import uuid4

from prophex_gateway.contracts.generated import (
    TIMEFRAME_MS,
    MarketDataSource,
)
from prophex_gateway.error_codes import MARKET_LIVE_UNAVAILABLE
from prophex_gateway.models.market_data import (
    DOWNLOAD_DEPTH_PRESETS,
    DownloadJobStatus,
    MarketDataCoverage,
    MarketDataDepth,
    MarketDataEarliestKnownProbe,
    MarketDownloadEntry,
    MarketDownloadJob,
)
from prophex_gateway.models.market_store import CoverageRecord
from prophex_gateway.services.infra.background_slot import BackgroundTaskSlot
from prophex_gateway.services.infra.clock import SYSTEM_CLOCK, Clock
from prophex_gateway.services.infra.coverage import (
    count_bars,
    grid_floor,
    last_closed_epoch,
    missing_ranges,
)
from prophex_gateway.services.infra.log_service import LogService
from prophex_gateway.services.infra.protocols import (
    MarketArchivePrefetcher,
    MarketDataStoreBackend,
    WatchlistSymbolsProvider,
)
from prophex_gateway.services.infra.single_flight_job_registry import (
    SingleFlightConflictError,
    SingleFlightJobRegistry,
    SingleFlightShuttingDownError,
)
from prophex_gateway.services.market.coverage_view import MarketCoverageView
from prophex_gateway.services.market.request_budget import background_budget_pacing

#: 段与段之间的让路时长。上限只受上游预算约束，这个值只决定"下载看起来多温和"——它**不**决定
#: 取消多久生效（旗标在取数循环的每一页边界就被看到，见模块 docstring）。
_DEFAULT_PACE_SECONDS = 0.25

#: 内存里最多留多少个任务（只淘汰终态的，且从最旧的开始）。长时间运行的工作站不该被任务堆满。
_MAX_RETAINED_JOBS = 50

_TERMINAL_JOB_STATUSES = frozenset({"done", "failed", "cancelled"})

_LOG_CATEGORY = "gateway.market_download"


class UnknownTimeframeError(ValueError):
    """周期不在 `TIMEFRAME_MS` 里：契约错误，与上游可用性无关。参数是那个周期。"""


class SymbolNotInWatchlistError(ValueError):
    """下载只允许针对自选交易对。参数是那个不在自选里的交易对。"""


class UnknownDownloadJobError(KeyError):
    """未知的任务 id（任务状态只在内存里，进程重启后旧 id 就是未知）。"""


class DownloadAlreadyRunningError(RuntimeError):
    """已有下载在跑：同一时刻只允许一个（共享的上游权重不该被两个长任务争）。

    参数是那个**在跑**的任务 id，它同时进消息，于是一行日志就能说明白是哪一次在跑。
    基类刻意**不是** `ValueError`：路由把 `ValueError` 一律译成 503「行情源不可用」，而这里
    与行情源无关——这是一次**状态冲突**（409），混进那条映射会把事实说错。
    """

    def __init__(self, job_id: str, *, status: DownloadJobStatus = "running") -> None:
        self.job_id = job_id
        self.status = status
        super().__init__(f"已有下载任务在跑：{job_id}")


class DownloadShuttingDownError(RuntimeError):
    """网关正在停机回收，拒绝启动新的历史下载任务。"""


@dataclass
class _DownloadSlot:
    job: MarketDownloadJob
    started_at: datetime
    worker: BackgroundTaskSlot


def _error_text(exc: BaseException) -> str:
    """上游错误**原话**；只有连一句话都没有时（如 `ValueError`）才退回异常类名。"""
    return str(exc) or type(exc).__name__


def _utc(epoch_ms: int) -> datetime:
    return datetime.fromtimestamp(epoch_ms / 1000, tz=UTC)


class MarketDownloadService:
    """显式下载：任务态在内存、续传靠台账、取数走 `ensure_range(max_pages=None)`。"""

    def __init__(
        self,
        market_data_store: MarketDataStoreBackend,
        watchlist: WatchlistSymbolsProvider,
        *,
        market_source_state: Callable[[], MarketDataSource],
        market_error_reason: Callable[[], str | None] | None = None,
        derivatives_warmer: Callable[[str, Callable[[], bool]], object] | None = None,
        archive_prefetcher: MarketArchivePrefetcher | None = None,
        log_service: LogService | None = None,
        pace_seconds: float = _DEFAULT_PACE_SECONDS,
        max_retained_jobs: int = _MAX_RETAINED_JOBS,
        now: Callable[[], int] | None = None,
        clock: Clock = SYSTEM_CLOCK,
    ) -> None:
        self._store = market_data_store
        self._watchlist = watchlist
        self._market_source_state = market_source_state
        self._market_error_reason = market_error_reason
        self._derivatives_warmer = derivatives_warmer
        self._archive_prefetcher = archive_prefetcher
        self._log_service = log_service
        self._pace_seconds = pace_seconds
        self._max_retained_jobs = max_retained_jobs
        # 时钟可注入（epoch ms）：与 `MarketDataStore._now_epoch_ms` 同一口径，测试才能冻结时间轴。
        self._now_epoch_ms = now or clock.now_ms
        self._coverage_view = MarketCoverageView(
            market_data_store, last_closed=self._last_closed_epoch
        )
        self._registry: SingleFlightJobRegistry[_DownloadSlot, MarketDownloadJob] = (
            SingleFlightJobRegistry(
                snapshot=lambda slot: slot.job.model_copy(deep=True),
                is_terminal=lambda slot: slot.job.status in _TERMINAL_JOB_STATUSES,
                max_retained=max_retained_jobs,
                clock=clock,
            )
        )
        self._lock = self._registry.lock
        #: 每个 `(job_id, symbol, timeframe)` 在**段起点**的缺口，只服务段内读数
        #: （`_refresh_running_entry`）。它刻意**不放在模型上**：`MarketDownloadJob` /
        #: `MarketDownloadEntry` 是 `extra="forbid"` 的 API 契约，键集被测试冻结，加字段等于改契约；
        #: 而基线是本服务自己的一个测量，与调用方无关。
        self._entry_baselines: dict[tuple[str, str, str], int] = {}
        self._entry_initial_records: dict[tuple[str, str, str], CoverageRecord | None] = {}

    def coverage(self) -> list[MarketDataCoverage]:
        """自选每个交易对的逐周期覆盖与库文件占用（顺序即自选顺序）。

        没有台账的周期返回 `missing_bars=None`（无法判定），而不是 0——0 是一个结论。
        """
        return [self._coverage_view.for_symbol(symbol) for symbol in self._watchlist_symbols()]

    def reprobe_earliest_known(self, symbol: str, timeframe: str) -> MarketDataEarliestKnownProbe:
        """重探上游起点：问一次上游，答"这次问到什么"与"台账此刻记着什么"。

        准入与下载同一套：周期要在支持表里、交易对要在自选里（两个错误沿用那边的类，路由照旧
        译成 422 / 400）。这一次问**不受下载闸门约束**：它是一个 `limit=1` 的上游请求（1 个
        权重），与长任务不冲突。`probed` 为假 = 这次没问到——不编成"上游没有更旧的"，
        台账里已有的结论一个字不动。
        """
        normalized_timeframe = self._normalize_timeframes([timeframe])[0]
        normalized_symbol = self._normalize_symbols([symbol])[0]
        if self._market_source_state() == "unavailable":
            reason = self._market_error_reason() if self._market_error_reason is not None else None
            raise ValueError(reason or MARKET_LIVE_UNAVAILABLE)
        probed = self._store.reprobe_earliest_known(normalized_symbol, normalized_timeframe)
        record = self._store.coverage(normalized_symbol, normalized_timeframe)
        return MarketDataEarliestKnownProbe(
            symbol=normalized_symbol,
            timeframe=normalized_timeframe,
            probed=probed is not None,
            probed_earliest_epoch=probed,
            earliest_known_epoch=None if record is None else record.earliest_known_epoch,
        )

    def start_download(
        self,
        symbols: Sequence[str],
        timeframes: Sequence[str],
        depth: MarketDataDepth,
    ) -> MarketDownloadJob:
        """校验请求、建任务、起后台线程，返回初始进度（各段 pending）。

        异常是普通异常，翻译成 HTTP 由路由负责：周期未知 → `UnknownTimeframeError`；
        交易对不在自选里 → `SymbolNotInWatchlistError`；已有下载在跑 →
        `DownloadAlreadyRunningError`（路由译成 409，并把在跑的那个 `job_id` 放进 detail）；
        行情源不可用 → `ValueError`（下载必须能问到上游）。
        """
        normalized_timeframes = self._normalize_timeframes(timeframes)
        normalized_symbols = self._normalize_symbols(symbols)
        if self._market_source_state() == "unavailable":
            reason = self._market_error_reason() if self._market_error_reason is not None else None
            raise ValueError(reason or MARKET_LIVE_UNAVAILABLE)
        entries = [
            self._new_entry(symbol, timeframe, depth)
            for symbol in normalized_symbols
            for timeframe in normalized_timeframes
        ]
        # 按**估计工作量**（缺口根数）升序排：段与段之间是串行的，最贵的那一段（`all` 深度的
        # 15m）原本排在最前，它的失败 / 被限流 / 被取消的代价因此最大——那三件事一发生，后面那些
        # 便宜段就一根都拿不到。先做便宜的，让"已经到手的可用历史"尽可能多。
        # 排序是**稳定**的：工作量相同的段保持客户端给的相对顺序，于是段的次序从"客户端发来什么
        # 顺序就是什么顺序"（一个隐式契约，前端列表换个排法就变了）变成一个确定性的契约（按工作量）。
        entries.sort(key=lambda entry: entry.missing_bars)
        now = self._now_epoch_ms()
        created_at = _utc(now)
        job = MarketDownloadJob(
            job_id=f"dl_{uuid4().hex[:12]}",
            status="pending",
            entries=entries,
            created_at=created_at,
            updated_at=created_at,
        )
        slot = _DownloadSlot(job=job, started_at=created_at, worker=BackgroundTaskSlot())
        try:
            self._registry.reserve(job.job_id, slot)
        except SingleFlightShuttingDownError as exc:
            raise DownloadShuttingDownError("market download service is shutting down") from exc
        except SingleFlightConflictError as exc:
            active_job: MarketDownloadJob = exc.active_snapshot
            raise DownloadAlreadyRunningError(active_job.job_id, status=active_job.status) from exc
        if self._log_service:
            self._log_service.info(
                _LOG_CATEGORY,
                f"Download started: {len(normalized_symbols)} symbol(s) "
                f"x {len(normalized_timeframes)} timeframe(s)",
                job_id=job.job_id,
            )

        def on_start_failed(failed_slot: _DownloadSlot, exc: Exception) -> None:
            failed_slot.job.status = "failed"
            failed_slot.job.updated_at = _utc(self._now_epoch_ms())
            for entry in failed_slot.job.entries:
                if entry.status in {"pending", "running"}:
                    entry.status = "failed"
                    entry.error = _error_text(exc)

        try:
            self._registry.start_worker(
                job.job_id,
                slot,
                lambda: self._run(job.job_id),
                name=f"market-download-{job.job_id}",
                on_start_failed=on_start_failed,
            )
        except SingleFlightShuttingDownError as exc:
            raise DownloadShuttingDownError("market download service is shutting down") from exc
        return self.job_progress(job.job_id)

    def job_progress(self, job_id: str) -> MarketDownloadJob:
        """读任务当前进度（深拷贝快照）。未知 id 抛 `UnknownDownloadJobError`。

        在跑的那一段**先按台账刷新一次读数**再拷快照：轮询是调用方唯一的观测口，冻在段起点的
        计数器读起来与卡死没有区别（理由与代价见 `_refresh_running_entry`）。
        """
        with self._lock:
            slot = self._registry.get_slot_locked(job_id)
            if slot is None:
                raise UnknownDownloadJobError(job_id)
            job = slot.job
        self._refresh_running_entry(job)
        with self._lock:
            return job.model_copy(deep=True)

    def active_job(self) -> MarketDownloadJob | None:
        """当前**非终态**任务的一份快照（没有就返回 `None`），读数与 `job_progress` 同一口径。

        **为什么它必须存在**：`job_id` 只经 409 的响应体到过客户端，于是面板一重挂就再也找不回
        那个正在跑的任务，只能显示"没有下载"而库里正在涨。有了它，重挂的调用方第一件事就是问
        "现在有没有在跑的任务"，然后接管它的进度——这正是 409 那条文案让调用方做的事。

        **判据与闸门、淘汰同源**（`SingleFlightJobRegistry`）：`pending` 也算在跑，因为线程可能
        还没被调度起来；"非终态"只有一个定义，路由与服务层不各判一套。

        **代价如实记在这里**：任务态只在内存里，网关重启后这个方法一律答 `None`。那不是"没有
        下载"，那是"这个进程不知道"——调用方此刻没有别的账可查，但重发一次同样的请求就是续传
        （见模块 docstring）。
        """
        with self._lock:
            slot = self._registry.active_slot_locked()
            job = None if slot is None else slot.job
        if job is None:
            return None
        self._refresh_running_entry(job)
        with self._lock:
            return job.model_copy(deep=True)

    def in_flight_symbols(self) -> dict[str, str]:
        """非终态下载任务里每个交易对对应的 `job_id`（行情库清理的闸门用）。

        `pending` 也算在跑：线程可能还没被调度起来，但它已经会写这个库。
        闸门的判据与淘汰同源（`_TERMINAL_JOB_STATUSES`），不另立一套终态定义。
        """
        active = self._registry.active()
        if active is None:
            return {}
        return {entry.symbol: active.job_id for entry in active.entries}

    def cancel_download(self, job_id: str) -> MarketDownloadJob:
        """请求取消：只置旗标，线程在两处看到它才收工——**正在取的那一批会取完**。

        ① 段与段之间（这一段跑完了、下一段不开工）；② **取数循环的每一页边界**（旗标以
        `should_stop` 传进 `ensure_range`，见 `market_store.fetch`）。所以一段 `all` 深度不会
        再拖完几百页才响应取消：它在下一次"该取下一页了吗"的判据上就收工，正在飞的那一次上游
        请求仍然正常返回并落库。被中途叫停的那一段记成 `pending`（没做完，也没失败）。

        返回的是**此刻**的进度（可能仍是 running），取消真正生效后 status 才变 cancelled。
        立刻把状态改成 cancelled 会是一句谎话：那一次请求的数据还在写入。
        """
        with self._lock:
            slot = self._registry.get_slot_locked(job_id)
            if slot is None:
                raise UnknownDownloadJobError(job_id)
            slot.worker.cancel()
        return self.job_progress(job_id)

    def request_shutdown(self) -> None:
        """进入停机态：拒绝新下载并广播取消旗标，供 `request_server_exit` 与 `shutdown` 共用。"""
        self._registry.request_shutdown()

    def shutdown(self) -> None:
        """停掉所有在跑的任务（拒绝新任务 + 广播取消 + 共享截止时间 join）。"""
        self._registry.request_shutdown()
        self._registry.join(timeout=2.0)

    def _run(self, job_id: str) -> None:
        with self._lock:
            slot = self._registry.get_slot_locked(job_id)
            if slot is None:  # 只可能在关停竞态下发生
                return
            job = slot.job
            cancel = slot.worker.cancel_event
            job.status = "running"
            job.updated_at = _utc(self._now_epoch_ms())
            entries = list(job.entries)
        crashed: str | None = None
        cancelled_during_warmup = False
        try:
            for entry in entries:
                if cancel.is_set():
                    break
                self._attempt(job, entry, cancel)
                # 让路：显式下载的优先级**低于**图表实时路径。用 wait 而不是 sleep，
                # 取消请求能立刻叫醒它，不必等满一个让路周期。
                cancel.wait(self._pace_seconds)
            done_symbols = list(
                dict.fromkeys(entry.symbol for entry in entries if entry.status == "done")
            )
            if self._derivatives_warmer is not None and done_symbols:
                if cancel.is_set():
                    cancelled_during_warmup = True
                else:
                    for symbol in done_symbols:
                        if cancel.is_set():
                            cancelled_during_warmup = True
                            break
                        with background_budget_pacing(should_stop=cancel.is_set):
                            self._derivatives_warmer(symbol, cancel.is_set)
                        if cancel.is_set():
                            cancelled_during_warmup = True
                            break
            with self._lock:
                job.status = self._terminal_status(
                    job, cancel, cancelled_during_warmup=cancelled_during_warmup
                )
        except Exception as exc:
            crashed = _error_text(exc)
            if self._log_service:
                self._log_service.warning(
                    _LOG_CATEGORY, f"Download thread crashed: {crashed}", job_id=job_id
                )
        finally:
            # 正常跑完、提前 break、线程异常三条路都必须落到终态并释放单飞槽位。
            with self._lock:
                if job.status not in _TERMINAL_JOB_STATUSES:
                    job.status = "failed"
                    for entry in job.entries:
                        if entry.status == "running":
                            entry.status = "failed"
                            entry.error = crashed
                job.updated_at = _utc(self._now_epoch_ms())
                self._registry.release_active_locked(job_id)
        if self._log_service:
            self._log_service.info(
                _LOG_CATEGORY,
                f"Download finished: {job.status}",
                job_id=job_id,
            )

    def _refresh_running_entry(self, job: MarketDownloadJob) -> None:
        """把**正在跑**的那一段的读数按台账现状重算一遍（一次读数，不是第二本账）。

        **为什么需要它**：段的字段只在段的**两端**写，而一段 `all` 深度是几百页上游请求（分钟级），
        期间每一格计数器都是冻的——一个正在推进的下载看起来与卡死没有区别。台账却**逐页**在涨
        （`_fill_gaps` 每取一页就 `write_range` 落库记账），所以只要读数顺着账走，进度就是活的。

        **不新造计数器**：取到多少根 = **账上推进了多少根**（段起点的缺口 - 此刻的缺口），这正是
        `_attempt` 收工时的那个定义，两处共用段起点登记的那条基线（`_entry_baselines`）。段内的
        每一步都只是把同一个式子重新算一遍，所以段末的结算与轮询看到的数字永远对得上。

        **锁的边界**：台账读取在 `self._lock` **之外**（下载线程每段都在读写同一个库，服务锁绝不
        跨 SQLite I/O），写回时重新取锁并**再确认这一段仍是 running**——读台账那会儿它可能已经
        收工，那就不该由这次读数覆盖它的结算结果。

        **代价如实记在这里**：每次轮询都为在跑的那一段多做一次**只读**的台账查询——这是"读数
        必须是活的"本身要付的钱，而且只有确实有一段在跑（且它已经读出过第一次账）时才付。

        没有基线时整段跳过（不读台账、什么都不动）：基线缺席只有一种情形——段刚翻到 running、
        还没读到第一次账。此刻没有任何"推进"可言，模型里已有的那几个数就是段起点的数。
        """
        with self._lock:
            entry = next((item for item in job.entries if item.status == "running"), None)
            if entry is None:
                return
            key = (job.job_id, entry.symbol, entry.timeframe)
            baseline = self._entry_baselines.get(key)
            if baseline is None:
                return
            initial_record = self._entry_initial_records.get(key)
            symbol, timeframe = entry.symbol, entry.timeframe
            start_epoch, end_epoch = entry.start_epoch, entry.end_epoch
        interval_ms = TIMEFRAME_MS[timeframe]
        record = self._store.coverage(symbol, timeframe)
        effective_start = start_epoch
        if (
            record is not None
            and record.earliest_known_epoch is not None
            and record.earliest_known_epoch > effective_start
        ):
            effective_start = record.earliest_known_epoch
            baseline = count_bars(
                missing_ranges(initial_record, effective_start, end_epoch), interval_ms
            )
        missing_now = count_bars(missing_ranges(record, effective_start, end_epoch), interval_ms)
        with self._lock:
            if entry.status != "running":
                return
            if effective_start > entry.start_epoch:
                entry.start_epoch = effective_start
                self._entry_baselines[key] = baseline
            entry.covered_from = record.covered_from if record is not None else None
            entry.covered_to = record.covered_to if record is not None else None
            entry.missing_bars = missing_now
            entry.fetched_bars = max(baseline - missing_now, 0)

    def _attempt(self, job: MarketDownloadJob, entry: MarketDownloadEntry, cancel: Event) -> None:
        """跑一段 `(symbol, timeframe)`：失败只记在这段上，其余各段继续。

        取数左端由 `_fetch_start` 夹取：请求起点与上游起点取晚者——`全部` 深度的起点是 0，而
        上游在合约最早那根之前一根都没有，不夹这一下第一次请求就打在虚空里。

        取消旗标以 `should_stop=cancel.is_set` 交给 `ensure_range`：取数循环**每页开头**问一次，
        所以一段能在页边界上收工，不必等它把整段几百页跑完（见 `fetch.fill_gaps`）。正在飞的那
        一次上游请求仍会取完并落库——本地叫不停一个已经发出去的请求。
        """
        symbol = entry.symbol
        timeframe = entry.timeframe
        interval_ms = TIMEFRAME_MS[timeframe]
        baseline_key = (job.job_id, symbol, timeframe)
        with self._lock:
            entry.status = "running"
            job.updated_at = _utc(self._now_epoch_ms())
        record = self._store.coverage(symbol, timeframe)
        # 段一开始就把区间换成**实际要补的**那一段：`全部` 的 0 是"从头"的哨兵，夹到上游起点上。
        # 这一步必须在登记基线**之前**——段内读数与段末结算都按 `entry.start_epoch` 现算，换晚了
        # 就会先报一个下游永远还不上的分母（那个以百万计的数字就是这么来的）。
        fetch_start = self._fetch_start(symbol, timeframe, entry.start_epoch, record)
        if fetch_start != entry.start_epoch:
            with self._lock:
                entry.start_epoch = fetch_start
        before = count_bars(missing_ranges(record, fetch_start, entry.end_epoch), interval_ms)
        with self._lock:
            # 段起点登记基线与初始台账快照：段内读数与冷库 `all` 发现边界后的重算共用它。
            self._entry_baselines[baseline_key] = before
            self._entry_initial_records[baseline_key] = record
        try:
            error: str | None = None
            try:
                if self._archive_prefetcher is not None and not cancel.is_set():
                    written = self._prefetch_archive(
                        symbol, timeframe, fetch_start, entry.end_epoch, cancel
                    )
                    if written > 0 and fetch_start == 0 and not cancel.is_set():
                        post_archive = self._store.coverage(symbol, timeframe)
                        refined_start = self._fetch_start(
                            symbol, timeframe, fetch_start, post_archive
                        )
                        if refined_start > fetch_start:
                            fetch_start = refined_start
                            refined_baseline = count_bars(
                                missing_ranges(record, fetch_start, entry.end_epoch), interval_ms
                            )
                            with self._lock:
                                entry.start_epoch = fetch_start
                                self._entry_baselines[baseline_key] = refined_baseline
                with background_budget_pacing(should_stop=cancel.is_set):
                    self._store.ensure_range(
                        symbol,
                        timeframe,
                        fetch_start,
                        entry.end_epoch,
                        max_pages=None,
                        should_stop=cancel.is_set,
                    )
            except Exception as exc:
                error = _error_text(exc)
                if self._log_service:
                    self._log_service.warning(
                        _LOG_CATEGORY,
                        f"Download range failed timeframe={timeframe}: {error}",
                        symbol=symbol,
                    )
            settled_record = self._store.coverage(symbol, timeframe)
            settled_start = entry.start_epoch
            recomputed_baseline: int | None = None
            if (
                settled_record is not None
                and settled_record.earliest_known_epoch is not None
                and settled_record.earliest_known_epoch > settled_start
            ):
                settled_start = settled_record.earliest_known_epoch
                recomputed_baseline = count_bars(
                    missing_ranges(record, settled_start, entry.end_epoch), interval_ms
                )
            after = count_bars(
                missing_ranges(settled_record, settled_start, entry.end_epoch), interval_ms
            )
            with self._lock:
                if settled_start > entry.start_epoch:
                    entry.start_epoch = settled_start
                if error is not None:
                    entry.status = "failed"
                elif cancel.is_set() and after > 0:
                    entry.status = "pending"
                else:
                    entry.status = "done"
                entry.error = error
                entry.covered_from = (
                    settled_record.covered_from if settled_record is not None else None
                )
                entry.covered_to = settled_record.covered_to if settled_record is not None else None
                entry.missing_bars = after
                popped_baseline = self._entry_baselines.pop(baseline_key, before)
                baseline = (
                    recomputed_baseline if recomputed_baseline is not None else popped_baseline
                )
                entry.fetched_bars = max(baseline - after, 0)
                job.updated_at = _utc(self._now_epoch_ms())
        finally:
            with self._lock:
                self._entry_baselines.pop(baseline_key, None)
                self._entry_initial_records.pop(baseline_key, None)

    def _prefetch_archive(
        self,
        symbol: str,
        timeframe: str,
        start_epoch: int,
        end_epoch: int,
        cancel: Event,
    ) -> int:
        if self._archive_prefetcher is None:
            return 0
        try:
            return self._archive_prefetcher.prefetch_range(
                symbol, timeframe, start_epoch, end_epoch, should_stop=cancel.is_set
            )
        except Exception as exc:
            if self._log_service:
                self._log_service.warning(
                    _LOG_CATEGORY,
                    f"Archive prefetch failed timeframe={timeframe}: {_error_text(exc)}",
                    symbol=symbol,
                )
            return 0

    def _terminal_status(
        self,
        job: MarketDownloadJob,
        cancel: Event,
        *,
        cancelled_during_warmup: bool = False,
    ) -> DownloadJobStatus:
        unfinished = any(entry.status != "done" for entry in job.entries)
        if cancel.is_set() and (unfinished or cancelled_during_warmup):
            return "cancelled"
        if any(entry.status == "failed" for entry in job.entries):
            return "failed"
        return "done"

    def _new_entry(
        self, symbol: str, timeframe: str, depth: MarketDataDepth
    ) -> MarketDownloadEntry:
        """建一段：区间来自**请求的深度**，但上游起点已知时当场夹到它上面。

        为什么建段时也要夹：`job_progress` 的「账上仍缺」是**逐段求和**的，排在后面的段在开跑之前
        交出来的就是建段时那个数——不夹的话，一个 `全部` 下载一开头整面板都是不可达的分母（那次
        事故里"33 段全失败"的情形下，面板显示的就是这些建段时的数）。

        这里**刻意不探测**：建段是同步路径，33 段就是 33 次上游请求。起点未知的段由 `_fetch_start`
        在段首问一次，问到了再把区间换掉。
        """
        start_epoch, end_epoch = self._requested_range(timeframe, depth)
        record = self._store.coverage(symbol, timeframe)
        if record is not None and record.earliest_known_epoch is not None:
            start_epoch = max(start_epoch, record.earliest_known_epoch)
        return MarketDownloadEntry(
            symbol=symbol,
            timeframe=timeframe,
            start_epoch=start_epoch,
            end_epoch=end_epoch,
            covered_from=record.covered_from if record is not None else None,
            covered_to=record.covered_to if record is not None else None,
            missing_bars=count_bars(
                missing_ranges(record, start_epoch, end_epoch), TIMEFRAME_MS[timeframe]
            ),
        )

    def _fetch_start(
        self,
        symbol: str,
        timeframe: str,
        start_epoch: int,
        record: CoverageRecord | None,
    ) -> int:
        """这一段**实际**的取数左端：请求起点与上游起点取晚者。

        为什么不能就按请求起点取：`全部` 的起点是 0，而上游在合约最早那根之前一根都没有——不夹
        这一下，第一次请求就打在虚空里，上游回一个空窗口（`200 + []`；那个空本身不是故障，见
        `get_klines`，但它是一次注定取不到东西的请求，还会把这一段的第一个缺口空手收掉）。

        上游起点从哪来：台账已知就用它；**未知时问上游一次**（`probe_earliest_known` 自己从不抛
        ——失败只留一条 warning 并返回 `None`，所以段的状态不受它影响；问不出来就不夹，照请求
        范围取数）。只在这三种情形同时成立时才问：

        1. **库里有账**——从没下过的交易对不在这里问。它从右端往回取，取到起点那一页变短自然
           学到边界（那正是 `probe_earliest_known` docstring 里的正常路径），白问一次没必要；
        2. **起点还未知**——已知时这一问在 `probe_earliest_known` 里就被台账短路了；
        3. **这次请求确实要够到库之前**（`start_epoch` 在库起点之下）——起点在库起点之上时，
           取数范围里根本没有那个虚空，问了也只白花一次上游配额。
        """
        if record is None:
            return start_epoch
        boundary = record.earliest_known_epoch
        if (
            boundary is None
            and record.covered_from is not None
            and start_epoch < record.covered_from
        ):
            boundary = self._store.probe_earliest_known(symbol, timeframe)
        if boundary is None:
            return start_epoch
        return max(start_epoch, boundary)

    def _requested_range(self, timeframe: str, depth: MarketDataDepth) -> tuple[int, int]:
        """把深度折成 [start, end]（epoch ms，闭区间），终点是最后一根已关盘 K 线。"""
        end_epoch = self._last_closed_epoch(timeframe)
        if depth.start_epoch is not None:
            # 起点也要贴网格（理由见 `grid_floor`：1w 锚在周一、3d 未核对）：落在两格之间时
            # `[起点, 第一根真实 K 线开盘)` 是一段上游永远给不出的缝，台账却必须跨过它才算覆盖——
            # 于是这"缺一根"永远销不掉，每一轮下载都再去取同一段。右端早就这么对齐了。
            return grid_floor(min(depth.start_epoch, end_epoch), timeframe), end_epoch
        if depth.bars is not None:
            return end_epoch - (depth.bars - 1) * TIMEFRAME_MS[timeframe], end_epoch
        if depth.preset is None:
            # 校验器保证三者恰有其一；走到这里说明契约被绕过了（不可达）。如实报错，
            # 而不是替调用方猜一个深度——猜出来的深度会是一段没人要的历史。
            raise ValueError("depth 未给出：必须选择预设、根数或起始时间之一")
        preset_ms = DOWNLOAD_DEPTH_PRESETS[depth.preset]
        # "all" 的 0 是"从头"的哨兵：**范围**记的就是用户选的深度，而**实际取数**的左端由
        # `_fetch_start` 夹到上游起点上（上游在合约最早那根之前一根都没有）。这里不贴网格——
        # `grid_floor(0, "1w")` 会算出负 epoch，而毫秒负值在这条链下游的日期换算上不成立。
        if preset_ms is None:
            return 0, end_epoch
        return grid_floor(end_epoch - preset_ms, timeframe), end_epoch

    def _last_closed_epoch(self, timeframe: str) -> int:
        """最后一根**已关盘** K 线的开盘时间。本方法只负责读时钟，算式在 `coverage.last_closed_epoch`。

        正在形成的那一根既不该落库（关盘才不可变），也不该被算进"缺多少根"。取数上界全仓只有
        `last_closed_epoch` 一处写法：各处自己写一遍就会与分析窗口那处差一格，同一时刻
        "该取到哪"就有两个答案（网格取整为何必须走 `grid_floor`，见那里的注释）。
        """
        return last_closed_epoch(self._now_epoch_ms(), timeframe)

    def _watchlist_symbols(self) -> list[str]:
        return self._watchlist.list_symbols()

    def _normalize_timeframes(self, timeframes: Sequence[str]) -> list[str]:
        """周期先于交易对校验：一个不存在的周期是契约错误，不该依赖自选/行情源此刻是否可用。"""
        normalized: list[str] = []
        for timeframe in timeframes:
            candidate = timeframe.strip()
            if candidate not in TIMEFRAME_MS:
                raise UnknownTimeframeError(candidate)
            if candidate not in normalized:
                normalized.append(candidate)
        if not normalized:
            raise ValueError("timeframes 不能为空")
        return normalized

    def _normalize_symbols(self, symbols: Sequence[str]) -> list[str]:
        """只允许自选里的交易对；顺序去重，保持调用方给的次序。"""
        allowed = set(self._watchlist_symbols())
        normalized: list[str] = []
        for symbol in symbols:
            candidate = symbol.strip().upper()
            if candidate not in allowed:
                raise SymbolNotInWatchlistError(candidate)
            if candidate not in normalized:
                normalized.append(candidate)
        if not normalized:
            raise ValueError("symbols 不能为空")
        return normalized
