"""战略研究后台同步任务编排服务：单飞宏观源同步、全市场广度扫描与日线全历史补齐。"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime
from threading import Lock
from typing import Final
from uuid import uuid4

from prophex_gateway.contracts.generated import (
    ResearchSyncJobKind,
    ResearchSyncJobSourceStatus,
    ResearchSyncJobStage,
    ResearchSyncJobStatus,
    ResearchUpstreamSource,
)
from prophex_gateway.localization import localize, output_language_context
from prophex_gateway.models.research_sync import (
    ResearchSyncJob,
    ResearchSyncJobProgress,
    ResearchSyncJobRequest,
    ResearchSyncJobResult,
    ResearchSyncJobSource,
)
from prophex_gateway.services.infra.background_slot import (
    BackgroundTaskGroup,
    BackgroundTaskSlot,
)
from prophex_gateway.services.infra.clock import SYSTEM_CLOCK, Clock
from prophex_gateway.services.infra.log_service import LogService
from prophex_gateway.services.macro.macro_service import MacroProgressStatus, MacroService
from prophex_gateway.services.research.cockpit_service import ResearchCockpitService
from prophex_gateway.services.research.context_bridge import ResearchContextBridgeService
from prophex_gateway.services.research_facts.market_breadth import (
    BreadthProgressStage,
    MarketBreadthCancelled,
)
from prophex_gateway.services.research_facts.research_facts_service import (
    DailyHistoryFillCancelled,
    ResearchFactsService,
)

_MACRO_SOURCES: Final[tuple[ResearchUpstreamSource, ...]] = ("fred", "yahoo", "deribit")
_TERMINAL_STATUSES: Final[frozenset[ResearchSyncJobStatus]] = frozenset(
    {"completed", "failed", "cancelled"}
)
_SOURCE_TERMINAL_STATUSES: Final[frozenset[ResearchSyncJobSourceStatus]] = frozenset(
    {"ok", "skipped", "error", "cancelled"}
)
_MAX_RETAINED_JOBS: Final[int] = 40
_LOG_CATEGORY: Final[str] = "gateway.research_sync"


class ResearchSyncConflictError(RuntimeError):
    """全局已有运行中的研究同步任务，调用方应接管当前任务而非重复启动。"""

    def __init__(self, active_job: ResearchSyncJob) -> None:
        self.active_job = active_job
        super().__init__(f"research sync job already active: {active_job.job_id}")


class ResearchSyncShuttingDownError(RuntimeError):
    """网关正在关闭，不再接收新的研究同步任务。"""


@dataclass
class _SyncJobSlot:
    job_id: str
    kind: ResearchSyncJobKind
    symbol: str | None
    force: bool
    status: ResearchSyncJobStatus
    stage: ResearchSyncJobStage
    detail: str | None
    progress_done: int
    progress_total: int
    sources: list[ResearchSyncJobSource]
    result: ResearchSyncJobResult | None
    error_code: str | None
    error_detail: str | None
    started_at: datetime
    updated_at: datetime
    worker: BackgroundTaskSlot = field(default_factory=BackgroundTaskSlot)


class SyncJobService:
    """内存态研究同步任务管理器：全局单飞、检查点取消、逐源进度与优雅回收。"""

    def __init__(
        self,
        *,
        macro_service: MacroService,
        facts_service: ResearchFactsService,
        cockpit_service: ResearchCockpitService,
        context_bridge: ResearchContextBridgeService,
        log_service: LogService | None = None,
        now_fn: Callable[[], datetime] | None = None,
        clock: Clock = SYSTEM_CLOCK,
    ) -> None:
        self._macro = macro_service
        self._facts = facts_service
        self._cockpit = cockpit_service
        self._bridge = context_bridge
        self._log = log_service
        self._clock = clock
        self._now_fn = now_fn or clock.now
        self._lock = Lock()
        self._jobs: dict[str, _SyncJobSlot] = {}
        self._active_job_id: str | None = None
        self._task_group = BackgroundTaskGroup(clock=clock)
        self._shutting_down = False

    def start(self, request: ResearchSyncJobRequest, *, language: str = "zh-CN") -> ResearchSyncJob:
        now = self._now_fn().astimezone(UTC)
        raw_sym = (request.symbol or "").strip().upper()
        symbol: str | None
        if request.kind == "daily_history":
            symbol = raw_sym or "BTCUSDT"
        else:
            symbol = raw_sym or None

        with self._lock:
            if self._shutting_down:
                raise ResearchSyncShuttingDownError("research sync service is shutting down")
            if self._active_job_id is not None:
                existing = self._jobs.get(self._active_job_id)
                if existing is not None and existing.status not in _TERMINAL_STATUSES:
                    raise ResearchSyncConflictError(self._snapshot(existing))
                self._active_job_id = None

            self._prune_old_jobs_locked()
            job_id = f"rsj_{uuid4().hex[:12]}"
            sources: list[ResearchSyncJobSource] = []
            if request.kind == "macro":
                sources = [
                    ResearchSyncJobSource(source=src, status="pending") for src in _MACRO_SOURCES
                ]
                total = len(_MACRO_SOURCES)
            elif request.kind == "daily_history":
                total = 3
            else:
                total = 1

            slot = _SyncJobSlot(
                job_id=job_id,
                kind=request.kind,
                symbol=symbol,
                force=request.force,
                status="queued",
                stage="queued",
                detail=localize("research.sync.waiting", language),
                progress_done=0,
                progress_total=total,
                sources=sources,
                result=None,
                error_code=None,
                error_detail=None,
                started_at=now,
                updated_at=now,
            )
            self._jobs[job_id] = slot
            self._active_job_id = job_id
            snap = self._snapshot(slot)

        if self._log is not None:
            self._log.info(
                _LOG_CATEGORY,
                f"Research sync job started kind={request.kind} force={request.force}",
                job_id=job_id,
                kind=request.kind,
                symbol=symbol,
            )
        try:
            self._task_group.start(
                slot.worker,
                lambda: self._run_worker(slot, language),
                name=f"research-sync-{job_id}",
            )
        except Exception as exc:
            with self._lock:
                if self._active_job_id == job_id:
                    self._active_job_id = None
                slot.status = "failed"
                slot.stage = "done"
                slot.error_code = "worker_start_failed"
                slot.error_detail = str(exc)
                slot.detail = str(exc)
                slot.updated_at = self._now_fn().astimezone(UTC)
            raise
        return snap

    def get(self, job_id: str) -> ResearchSyncJob:
        with self._lock:
            slot = self._jobs.get(job_id)
            if slot is None:
                raise KeyError(job_id)
            return self._snapshot(slot)

    def active(self) -> ResearchSyncJob | None:
        with self._lock:
            if self._active_job_id is None:
                return None
            slot = self._jobs.get(self._active_job_id)
            if slot is None or slot.status in _TERMINAL_STATUSES:
                self._active_job_id = None
                return None
            return self._snapshot(slot)

    def cancel(self, job_id: str, *, language: str = "zh-CN") -> ResearchSyncJob:
        now = self._now_fn().astimezone(UTC)
        with self._lock:
            slot = self._jobs.get(job_id)
            if slot is None:
                raise KeyError(job_id)
            if slot.status in _TERMINAL_STATUSES:
                return self._snapshot(slot)
            slot.worker.cancel()
            slot.detail = localize("research.sync.cancelling", language)
            slot.updated_at = now
            return self._snapshot(slot)

    def active_daily_history_symbols(self) -> dict[str, str]:
        with self._lock:
            if self._active_job_id is None:
                return {}
            slot = self._jobs.get(self._active_job_id)
            if (
                slot is None
                or slot.kind != "daily_history"
                or slot.status in _TERMINAL_STATUSES
                or not slot.symbol
            ):
                return {}
            return {slot.symbol: slot.job_id}

    def request_shutdown(self) -> None:
        with self._lock:
            self._shutting_down = True
            for slot in self._jobs.values():
                if slot.status not in _TERMINAL_STATUSES:
                    slot.worker.cancel()

    def join_workers(self, *, timeout: float = 2.0) -> None:
        self._task_group.join(timeout=timeout)

    def _run_worker(self, slot: _SyncJobSlot, language: str) -> None:
        with output_language_context(language):
            self._run_worker_inner(slot, language)

    def _run_worker_inner(self, slot: _SyncJobSlot, language: str) -> None:
        started_mono = self._clock.monotonic()
        try:
            with self._lock:
                if slot.worker.cancelled:
                    self._mark_cancelled_locked(slot, language=language)
                    return
                slot.status = "running"
                slot.updated_at = self._now_fn().astimezone(UTC)

            if slot.kind == "macro":
                self._run_macro(slot, language=language)
            elif slot.kind == "breadth":
                self._run_breadth(slot, language=language)
            else:
                self._run_daily_history(slot, language=language)
        except Exception as exc:
            with self._lock:
                if slot.worker.cancelled or self._shutting_down:
                    self._mark_cancelled_locked(slot, language=language)
                else:
                    slot.status = "failed"
                    slot.stage = "done"
                    slot.error_code = "sync_job_error"
                    slot.error_detail = str(exc)
                    slot.detail = str(exc)
                    slot.updated_at = self._now_fn().astimezone(UTC)
            if self._log is not None and not (slot.worker.cancelled or self._shutting_down):
                self._log.warning(
                    _LOG_CATEGORY,
                    f"Research sync job failed unexpectedly: {exc}",
                    job_id=slot.job_id,
                    kind=slot.kind,
                )
        finally:
            duration_ms = int((self._clock.monotonic() - started_mono) * 1000)
            with self._lock:
                final_status = slot.status
                final_err = slot.error_code
                if self._active_job_id == slot.job_id:
                    self._active_job_id = None
            if self._log is not None:
                if final_status == "failed":
                    self._log.warning(
                        _LOG_CATEGORY,
                        f"Research sync job finished status={final_status}",
                        job_id=slot.job_id,
                        kind=slot.kind,
                        duration_ms=duration_ms,
                        error_code=final_err,
                    )
                else:
                    self._log.info(
                        _LOG_CATEGORY,
                        f"Research sync job finished status={final_status}",
                        job_id=slot.job_id,
                        kind=slot.kind,
                        duration_ms=duration_ms,
                    )

    def _run_macro(self, slot: _SyncJobSlot, *, language: str) -> None:
        sym = slot.symbol or "BTCUSDT"
        currency = "ETH" if sym.startswith("ETH") else "BTC"

        def on_progress(
            source: ResearchUpstreamSource,
            status: MacroProgressStatus,
            detail: str | None,
            error_code: str | None,
        ) -> None:
            now = self._now_fn().astimezone(UTC)
            with self._lock:
                for idx, item in enumerate(slot.sources):
                    if item.source == source:
                        slot.sources[idx] = ResearchSyncJobSource(
                            source=source,
                            status=status,
                            detail=detail,
                            error_code=error_code,
                        )
                        break
                done_count = sum(
                    1 for item in slot.sources if item.status in _SOURCE_TERMINAL_STATUSES
                )
                slot.stage = "macro_source"
                slot.progress_done = done_count
                slot.progress_total = len(slot.sources)
                if not slot.worker.cancelled:
                    slot.detail = detail or source.upper()
                slot.updated_at = now

        statuses = self._macro.sync_sources(
            currency=currency,
            force=slot.force,
            should_stop=slot.worker.cancel_event.is_set,
            progress=on_progress,
        )
        if slot.worker.cancelled:
            with self._lock:
                self._mark_cancelled_locked(slot, language=language)
            return

        with self._lock:
            all_error = bool(slot.sources) and all(s.status == "error" for s in slot.sources)
        if not all_error:
            self._refresh_context_bundle(symbol=sym, language=language)
        if slot.worker.cancelled:
            with self._lock:
                self._mark_cancelled_locked(slot, language=language)
            return

        with self._lock:
            all_error = bool(slot.sources) and all(s.status == "error" for s in slot.sources)
            all_fresh = bool(slot.sources) and all(
                s.status == "skipped" and s.detail == "fresh" for s in slot.sources
            )
            first_err = next((s for s in slot.sources if s.status == "error"), None)
            now = self._now_fn().astimezone(UTC)
            slot.result = ResearchSyncJobResult(macro_sources=statuses)
            slot.progress_done = len(slot.sources)
            slot.progress_total = len(slot.sources)
            slot.stage = "done"
            if all_error:
                slot.status = "failed"
                slot.error_code = (
                    first_err.error_code if first_err else None
                ) or "macro_sync_failed"
                slot.error_detail = first_err.detail if first_err else None
                slot.detail = localize("research.sync.macro.all_failed", language)
            else:
                slot.status = "completed"
                slot.error_code = None
                slot.error_detail = None
                if all_fresh:
                    slot.detail = localize("research.sync.macro.all_fresh", language)
                elif first_err is not None:
                    slot.detail = localize("research.sync.macro.partial", language)
                else:
                    slot.detail = localize("research.sync.macro.synced", language)
            slot.updated_at = now

    def _run_breadth(self, slot: _SyncJobSlot, *, language: str) -> None:
        sym = slot.symbol or "BTCUSDT"

        def on_progress(
            stage: BreadthProgressStage, done: int, total: int, current_sym: str | None
        ) -> None:
            now = self._now_fn().astimezone(UTC)
            with self._lock:
                slot.stage = stage
                slot.progress_done = done
                slot.progress_total = max(1, total)
                if not slot.worker.cancelled:
                    if stage == "catalog":
                        slot.detail = localize("research.sync.breadth.catalog", language)
                    elif stage == "daily":
                        suffix = f" ({current_sym})" if current_sym else ""
                        slot.detail = localize(
                            "research.sync.breadth.daily",
                            language,
                            done=done,
                            total=total,
                            suffix=suffix,
                        )
                    else:
                        slot.detail = localize("research.sync.breadth.scanned", language)
                slot.updated_at = now

        try:
            summary = self._facts.market_breadth(
                top_n=50,
                force=slot.force,
                language=language,
                should_stop=slot.worker.cancel_event.is_set,
                progress=on_progress,
            )
        except MarketBreadthCancelled:
            with self._lock:
                self._mark_cancelled_locked(slot, language=language)
            return

        if slot.worker.cancelled:
            with self._lock:
                self._mark_cancelled_locked(slot, language=language)
            return

        if summary.status == "ok":
            self._refresh_context_bundle(symbol=sym, language=language)
        if slot.worker.cancelled:
            with self._lock:
                self._mark_cancelled_locked(slot, language=language)
            return

        now = self._now_fn().astimezone(UTC)
        with self._lock:
            slot.result = ResearchSyncJobResult(breadth=summary)
            slot.stage = "done"
            if summary.status != "ok":
                slot.status = "failed"
                slot.error_code = summary.status
                slot.error_detail = summary.error_detail
                slot.detail = summary.error_detail or summary.status
            else:
                slot.status = "completed"
                slot.progress_done = slot.progress_total
                slot.detail = localize("research.sync.breadth.completed", language)
            slot.updated_at = now

    def _run_daily_history(self, slot: _SyncJobSlot, *, language: str) -> None:
        sym = slot.symbol or "BTCUSDT"

        def on_progress(done: int, total: int) -> None:
            now = self._now_fn().astimezone(UTC)
            with self._lock:
                slot.stage = "daily_history"
                slot.progress_done = done
                slot.progress_total = max(1, total)
                if not slot.worker.cancelled:
                    shown = min(total, done + 1) if done < total else total
                    slot.detail = localize(
                        "research.sync.daily.page",
                        language,
                        shown=shown,
                        total=total,
                    )
                slot.updated_at = now

        try:
            res = self._facts.fill_full_daily_history(
                sym,
                force=slot.force,
                should_stop=slot.worker.cancel_event.is_set,
                progress=on_progress,
            )
        except DailyHistoryFillCancelled:
            with self._lock:
                self._mark_cancelled_locked(slot, language=language)
            return

        if slot.worker.cancelled:
            with self._lock:
                self._mark_cancelled_locked(slot, language=language)
            return

        if res.status in {"ok", "already_sufficient"}:
            self._refresh_context_bundle(symbol=sym, language=language)
        if slot.worker.cancelled:
            with self._lock:
                self._mark_cancelled_locked(slot, language=language)
            return

        now = self._now_fn().astimezone(UTC)
        with self._lock:
            slot.result = ResearchSyncJobResult(daily_history=res)
            slot.stage = "done"
            if res.status == "upstream_unavailable":
                slot.status = "failed"
                slot.error_code = "upstream_unavailable"
                slot.error_detail = res.detail
                slot.detail = res.detail or "upstream_unavailable"
            else:
                slot.status = "completed"
                slot.progress_done = slot.progress_total
                if res.status == "already_sufficient":
                    slot.detail = localize(
                        "research.sync.daily.already",
                        language,
                        days=res.history_days_covered,
                    )
                else:
                    slot.detail = localize(
                        "research.sync.daily.filled",
                        language,
                        days=res.history_days_covered,
                    )
            slot.updated_at = now

    def _refresh_context_bundle(self, *, symbol: str, language: str) -> None:
        if self._shutting_down:
            return
        try:
            cockpit = self._cockpit.build_cockpit(symbol=symbol, language=language)
            scope = "global" if symbol == "BTCUSDT" else symbol
            self._bridge.build_and_dump_bundle(cockpit, scope=scope, language=language)
        except Exception as exc:
            if self._log is not None:
                self._log.debug(
                    _LOG_CATEGORY,
                    f"Post-sync context bundle refresh skipped: {exc}",
                    symbol=symbol,
                )

    def _mark_cancelled_locked(self, slot: _SyncJobSlot, *, language: str) -> None:
        now = self._now_fn().astimezone(UTC)
        slot.status = "cancelled"
        slot.stage = "done"
        slot.detail = localize("research.sync.cancelled", language)
        slot.updated_at = now
        for idx, item in enumerate(slot.sources):
            if item.status not in _SOURCE_TERMINAL_STATUSES:
                slot.sources[idx] = item.model_copy(update={"status": "cancelled"})

    def _prune_old_jobs_locked(self) -> None:
        if len(self._jobs) < _MAX_RETAINED_JOBS:
            return
        terminal = [item for item in self._jobs.values() if item.status in _TERMINAL_STATUSES]
        terminal.sort(key=lambda item: item.started_at)
        for item in terminal[:10]:
            self._jobs.pop(item.job_id, None)

    def _snapshot(self, slot: _SyncJobSlot) -> ResearchSyncJob:
        return ResearchSyncJob(
            job_id=slot.job_id,
            kind=slot.kind,
            symbol=slot.symbol,
            force=slot.force,
            status=slot.status,
            stage=slot.stage,
            detail=slot.detail,
            progress=ResearchSyncJobProgress(done=slot.progress_done, total=slot.progress_total),
            sources=[item.model_copy() for item in slot.sources],
            result=slot.result,
            error_code=slot.error_code,
            error_detail=slot.error_detail,
            started_at=slot.started_at,
            updated_at=slot.updated_at,
        )
