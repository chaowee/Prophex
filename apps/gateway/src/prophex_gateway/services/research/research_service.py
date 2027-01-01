"""战略研究编排服务：透镜一键研报、盘面验真联网与战略基线装配。"""

from __future__ import annotations

from collections.abc import Callable
from concurrent.futures import Future, ThreadPoolExecutor
from contextvars import copy_context
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Protocol
from uuid import uuid4

from prophex_gateway.contracts.generated import (
    ResearchRunStatus,
)
from prophex_gateway.json_types import JSONObject
from prophex_gateway.localization import localize, output_language_context
from prophex_gateway.models.research import (
    ResearchCoordinateItem,
    ResearchDocument,
    ResearchDocumentSummaryItem,
    ResearchEvidenceCard,
    ResearchProvenanceEntry,
    ResearchRunRequest,
    ResearchRunStatusResponse,
)
from prophex_gateway.models.settings import DeepSeekModelSettings
from prophex_gateway.services.infra.background_slot import (
    BackgroundTaskSlot,
)
from prophex_gateway.services.infra.cancellable_pool import (
    CancellableWaitCancelled,
    wait_future_cancellable,
)
from prophex_gateway.services.infra.clock import SYSTEM_CLOCK, Clock
from prophex_gateway.services.infra.llm_retry import is_retryable_llm_error, wait_retry_backoff
from prophex_gateway.services.infra.log_service import LogService
from prophex_gateway.services.infra.provider_persona_stream import PersonaStreamCancelled
from prophex_gateway.services.infra.provider_registry_service import (
    CompletionResult,
    ProviderRegistryError,
)
from prophex_gateway.services.infra.single_flight_job_registry import (
    SingleFlightConflictError,
    SingleFlightJobRegistry,
    SingleFlightShuttingDownError,
)
from prophex_gateway.services.infra.storage_research import ResearchRepository
from prophex_gateway.services.research.cockpit_service import ResearchCockpitService
from prophex_gateway.services.research.research_prompts import (
    audit_research_provenance,
    build_anchor_from_payload,
    build_synthesis_prompt,
    enforce_research_document_emphasis,
    extract_branches,
    extract_comparison_rows,
    extract_sections,
    parse_json_object,
)
from prophex_gateway.services.research.research_web_helpers import (
    append_web_sources,
    is_noisy_foreign_web_item,
    sanitize_web_snippet,
    web_story_dedup_key,
)


class ResearchLlmInvoker(Protocol):
    def invoke_completion(
        self,
        model: DeepSeekModelSettings,
        *,
        prompt: str,
        language: str = "en-US",
        timeout_seconds: float | None = None,
        cancel_check: Callable[[], bool] | None = None,
    ) -> CompletionResult: ...


class ResearchWebSearcher(Protocol):
    def search(
        self,
        *,
        base_url: str,
        api_key: str,
        query: str,
        count: int | None,
        ori_question: str | None,
    ) -> JSONObject: ...


@dataclass
class _RunSlot:
    run_id: str
    status: ResearchRunStatus
    stage: str
    detail: str | None
    research_id: str | None
    error: str | None
    started_at: datetime
    updated_at: datetime
    worker: BackgroundTaskSlot = field(default_factory=BackgroundTaskSlot)


class _ResearchRunCancelled(RuntimeError):
    """研究任务在阶段边界检测到取消信号，不落库也不消耗归档号。"""


class ResearchRunConflictError(RuntimeError):
    """全局已有运行中的战略研究任务，调用方应接管当前任务而非并发新建。"""

    def __init__(self, active_run: ResearchRunStatusResponse) -> None:
        self.active_run = active_run
        super().__init__(f"research run already active: {active_run.run_id}")


class ResearchRunShuttingDownError(RuntimeError):
    """网关正在关闭，不再接收新的战略研究任务。"""


_RUN_TERMINAL_STATUSES: frozenset[ResearchRunStatus] = frozenset(
    {"completed", "failed", "cancelled"}
)


class ResearchService:
    """异步研究任务编排（独立于战术分析队列）、单点下钻与研报持久化。"""

    def __init__(
        self,
        *,
        repository: ResearchRepository,
        cockpit: ResearchCockpitService,
        llm_invoker: ResearchLlmInvoker,
        model_resolver: Callable[[], DeepSeekModelSettings | None],
        web_searcher: ResearchWebSearcher | None = None,
        log_service: LogService | None = None,
        now_fn: Callable[[], datetime] | None = None,
        clock: Clock = SYSTEM_CLOCK,
    ) -> None:
        self._repo = repository
        self._cockpit = cockpit
        self._llm = llm_invoker
        self._model_resolver = model_resolver
        self._web = web_searcher
        self._log = log_service
        self._clock = clock
        self._now_fn = now_fn or clock.now
        self._registry = SingleFlightJobRegistry[_RunSlot, ResearchRunStatusResponse](
            snapshot=self._slot_to_response,
            is_terminal=lambda slot: slot.status in _RUN_TERMINAL_STATUSES,
            clock=clock,
        )

    def list_documents(
        self, *, symbol: str | None = None, limit: int = 50, offset: int = 0
    ) -> list[ResearchDocumentSummaryItem]:
        return self._repo.list_document_summaries(symbol=symbol, limit=limit, offset=offset)

    def count_documents(self, *, symbol: str | None = None) -> int:
        return self._repo.count_documents(symbol=symbol)

    def get_document(self, research_id: str) -> ResearchDocument:
        doc = self._repo.get_document(research_id)
        if doc is None:
            raise KeyError(research_id)
        return doc

    def delete_document(self, research_id: str) -> bool:
        return self._repo.delete_document(research_id)

    def start_run(self, request: ResearchRunRequest) -> ResearchRunStatusResponse:
        now = self._now_fn().astimezone(UTC)
        run_id = f"resrun_{uuid4().hex[:12]}"
        slot = _RunSlot(
            run_id=run_id,
            status="running",
            stage="collecting_evidence",
            detail=localize("research.service.stage.collecting", request.output_language),
            research_id=None,
            error=None,
            started_at=now,
            updated_at=now,
        )
        try:
            response = self._registry.reserve(run_id, slot)
        except SingleFlightShuttingDownError as exc:
            raise ResearchRunShuttingDownError("research service is shutting down") from exc
        except SingleFlightConflictError as exc:
            raise ResearchRunConflictError(exc.active_snapshot) from exc

        def on_start_failed(failed_slot: _RunSlot, exc: Exception) -> None:
            failed_slot.status = "failed"
            failed_slot.stage = "failed"
            failed_slot.error = str(exc)
            failed_slot.updated_at = self._now_fn().astimezone(UTC)

        try:
            self._registry.start_worker(
                run_id,
                slot,
                lambda: self._run_worker(slot, request),
                name=f"research-run-{run_id}",
                on_start_failed=on_start_failed,
            )
        except SingleFlightShuttingDownError as exc:
            raise ResearchRunShuttingDownError("research service is shutting down") from exc
        return response

    def get_active_run(self) -> ResearchRunStatusResponse | None:
        return self._registry.active()

    def get_run(self, run_id: str) -> ResearchRunStatusResponse:
        return self._registry.get(run_id)

    def cancel_run(self, run_id: str) -> ResearchRunStatusResponse:
        with self._registry.lock:
            slot = self._registry.get_slot_locked(run_id)
            if slot is None:
                raise KeyError(run_id)
            slot.worker.cancel()
            if slot.status == "running":
                # 仅标记正在取消，单飞锁留待工作线程退出落账终态后释放，避免并发重叠跑出两份研报。
                slot.stage = "cancelling"
                slot.updated_at = self._now_fn().astimezone(UTC)
            return self._registry.snapshot_locked(slot)

    def cancel_all(self) -> None:
        now = self._now_fn().astimezone(UTC)

        def on_cancel(slot: _RunSlot) -> None:
            slot.status = "cancelled"
            slot.stage = "cancelled"
            slot.updated_at = now

        self._registry.request_shutdown(on_cancel=on_cancel)

    def join_workers(self, *, timeout: float = 2.0) -> None:
        self._registry.join(timeout=timeout)

    @staticmethod
    def _slot_to_response(slot: _RunSlot) -> ResearchRunStatusResponse:
        return ResearchRunStatusResponse(
            run_id=slot.run_id,
            status=slot.status,
            stage=slot.stage,
            detail=slot.detail,
            research_id=slot.research_id,
            error=slot.error,
            started_at=slot.started_at,
            updated_at=slot.updated_at,
        )

    def _update_slot(
        self,
        slot: _RunSlot,
        *,
        stage: str,
        detail: str | None = None,
        status: ResearchRunStatus | None = None,
        research_id: str | None = None,
        error: str | None = None,
    ) -> None:
        with self._registry.lock:
            if (slot.status == "cancelled" or slot.worker.cancelled) and status != "cancelled":
                return
            if status is not None:
                slot.status = status
            slot.stage = stage
            slot.detail = detail
            if research_id is not None:
                slot.research_id = research_id
            if error is not None:
                slot.error = error
            slot.updated_at = self._now_fn().astimezone(UTC)
            if slot.status in _RUN_TERMINAL_STATUSES:
                self._registry.release_active_locked(slot.run_id)

    def _run_worker(self, slot: _RunSlot, request: ResearchRunRequest) -> None:
        with output_language_context(request.output_language):
            self._run_worker_inner(slot, request)

    def _run_worker_inner(self, slot: _RunSlot, request: ResearchRunRequest) -> None:
        try:
            doc = self.execute_sync(
                request,
                cancel_check=slot.worker.cancel_event.is_set,
                on_stage=lambda st, det: self._update_slot(slot, stage=st, detail=det),
            )
            if slot.worker.cancelled:
                self._update_slot(slot, stage="cancelled", status="cancelled")
                return
            self._update_slot(
                slot,
                stage="completed",
                detail=localize("research.service.stage.completed", request.output_language),
                status="completed",
                research_id=doc.research_id,
            )
        except _ResearchRunCancelled:
            self._update_slot(slot, stage="cancelled", status="cancelled")
        except Exception as exc:
            if slot.worker.cancelled:
                self._update_slot(slot, stage="cancelled", status="cancelled")
                return
            if self._log is not None:
                self._log.warning(
                    "gateway.research", f"Research run failed: {exc}", run_id=slot.run_id
                )
            self._update_slot(slot, stage="failed", status="failed", error=str(exc))

    def _collect_web(
        self,
        *,
        model: DeepSeekModelSettings,
        query: str,
        ori_question: str,
        now: datetime,
    ) -> tuple[list[dict[str, str]], list[ResearchProvenanceEntry]]:
        if self._web is None or not model.api_key:
            return [], []
        api_key = model.api_key.get_secret_value().strip()
        if not api_key:
            return [], []
        try:
            raw = self._web.search(
                base_url=model.base_url,
                api_key=api_key,
                query=query,
                count=6,
                ori_question=ori_question,
            )
        except Exception as exc:
            if self._log is not None:
                self._log.warning(
                    "gateway.research",
                    f"Research web search failed; continuing with deterministic evidence: {exc}",
                )
            return [], []
        results = raw.get("results")
        if not isinstance(results, list):
            return [], []
        snippets: list[dict[str, str]] = []
        prov: list[ResearchProvenanceEntry] = []
        seen_keys: set[str] = set()
        for item in results:
            if len(snippets) >= 5:
                break
            if not isinstance(item, dict):
                continue
            title = sanitize_web_snippet(str(item.get("title") or ""))
            url = str(item.get("url") or "").strip()
            snippet = sanitize_web_snippet(str(item.get("snippet") or item.get("summary") or ""))[
                :320
            ]
            pub = str(item.get("published_at") or item.get("date") or "").strip() or None
            if not title or not url:
                continue
            if is_noisy_foreign_web_item(title, snippet, url):
                continue
            dedup_key = web_story_dedup_key(url, title)
            if dedup_key in seen_keys:
                continue
            seen_keys.add(dedup_key)
            snippets.append(
                {"title": title, "url": url, "published_at": pub or "unknown", "snippet": snippet}
            )
            prov.append(
                ResearchProvenanceEntry(
                    source_kind="web",
                    label=title,
                    url=url,
                    published_at=pub,
                    retrieved_at=now,
                )
            )
        return snippets, prov

    def _collect_evidence(
        self,
        request: ResearchRunRequest,
        *,
        model: DeepSeekModelSettings,
        sym: str,
        web_q: str,
        question: str,
        now: datetime,
        cancel_check: Callable[[], bool] | None,
        on_stage: Callable[[str, str], None] | None,
    ) -> tuple[
        list[ResearchEvidenceCard],
        list[ResearchProvenanceEntry],
        list[dict[str, str]],
        list[ResearchProvenanceEntry],
    ]:
        web_snippets: list[dict[str, str]] = []
        web_prov: list[ResearchProvenanceEntry] = []
        if request.web_enabled and self._web is not None:
            web_pool = ThreadPoolExecutor(max_workers=1)
            aborted = False
            try:
                web_ctx = copy_context()
                web_fut: Future[tuple[list[dict[str, str]], list[ResearchProvenanceEntry]]] = (
                    web_pool.submit(
                        web_ctx.run,
                        self._collect_web,
                        model=model,
                        query=web_q,
                        ori_question=question,
                        now=now,
                    )
                )
                cards, provenance = self._cockpit.collect_lens_evidence(
                    lens=request.lens,
                    symbol=sym,
                    reference_report_id=request.reference_report_id,
                    analog_preset=request.analog_preset,
                    lookback_days=request.lookback_days,
                    language=request.output_language,
                )
                if cancel_check is not None and cancel_check():
                    aborted = True
                    web_fut.cancel()
                    raise _ResearchRunCancelled("cancelled")
                if on_stage:
                    on_stage(
                        "web_research",
                        localize(
                            "research.service.stage.web_research",
                            request.output_language,
                        ),
                    )
                try:
                    web_snippets, web_prov = wait_future_cancellable(
                        web_fut, cancel_check=cancel_check, clock=self._clock
                    )
                except CancellableWaitCancelled as exc:
                    raise _ResearchRunCancelled("cancelled") from exc
            except BaseException:
                aborted = True
                raise
            finally:
                web_pool.shutdown(wait=not aborted, cancel_futures=aborted)
        else:
            cards, provenance = self._cockpit.collect_lens_evidence(
                lens=request.lens,
                symbol=sym,
                reference_report_id=request.reference_report_id,
                analog_preset=request.analog_preset,
                lookback_days=request.lookback_days,
                language=request.output_language,
            )
            if cancel_check is not None and cancel_check():
                raise _ResearchRunCancelled("cancelled")
            if request.web_enabled:
                if on_stage:
                    on_stage(
                        "web_research",
                        localize(
                            "research.service.stage.web_research",
                            request.output_language,
                        ),
                    )
                web_snippets, web_prov = self._collect_web(
                    model=model, query=web_q, ori_question=question, now=now
                )
        return cards, provenance, web_snippets, web_prov

    def _assemble_document(
        self,
        completion: CompletionResult,
        *,
        request: ResearchRunRequest,
        cards: list[ResearchEvidenceCard],
        provenance: list[ResearchProvenanceEntry],
        question: str,
        focus_symbol: str | None,
        sym: str,
        prompt_symbol: str | None,
        now: datetime,
        cancel_check: Callable[[], bool] | None,
    ) -> ResearchDocument:
        parsed = parse_json_object(completion.content)
        valid_ids = {c.card_id for c in cards}
        research_id = f"res_{uuid4().hex[:12]}"
        title = str(parsed.get("title") or "").strip() or localize(
            "research.service.title",
            request.output_language,
            sym=sym,
        )
        exec_summary = str(parsed.get("executive_summary") or "").strip()
        sections = extract_sections(parsed.get("sections"), valid_ids)
        comp_rows = extract_comparison_rows(parsed.get("comparison_table"))
        raw_counter = parsed.get("counter_evidence")
        counter_ev = (
            [str(x).strip() for x in raw_counter if isinstance(x, str) and str(x).strip()][:6]
            if isinstance(raw_counter, list)
            else []
        )
        next_branches = extract_branches(parsed.get("next_branches"))
        audit_warnings = audit_research_provenance(
            provenance, now=now, language=request.output_language
        )
        title, exec_summary, sections, comp_rows, counter_ev = enforce_research_document_emphasis(
            title=title,
            executive_summary=exec_summary,
            sections=sections,
            comparison_table=comp_rows,
            counter_evidence=counter_ev,
        )

        anchor_symbol = (
            focus_symbol
            if focus_symbol is not None
            and request.lens in {"panoramic_macro", "structure_base_rate", "custom_deep_dive"}
            else None
        )
        anchor = build_anchor_from_payload(
            raw_anchor=parsed.get("anchor"),
            research_id=research_id,
            symbol=anchor_symbol,
            fallback_title=title,
            fallback_thesis=exec_summary,
            now=now,
            language=request.output_language,
        )

        if cancel_check is not None and cancel_check():
            raise _ResearchRunCancelled("cancelled")
        coordinates = list(
            self._cockpit.build_lens_coordinates(
                lens=request.lens,
                symbol=sym,
                analog_preset=request.analog_preset,
                lookback_days=request.lookback_days,
                language=request.output_language,
            )
        )
        if anchor.invalidation_price:
            target = anchor.symbol or "BTCUSDT"
            coordinates.append(
                ResearchCoordinateItem(
                    kind="invalidation",
                    value=f"{target} {anchor.invalidation_price}",
                )
            )
        doc = ResearchDocument(
            research_id=research_id,
            lens=request.lens,
            symbol=prompt_symbol,
            reference_report_id=request.reference_report_id,
            output_language=request.output_language,
            title=title,
            question=question,
            status="finalized",
            web_enabled=request.web_enabled,
            executive_summary=exec_summary,
            sections=sections,
            comparison_table=comp_rows,
            counter_evidence=counter_ev,
            evidence_cards=cards,
            coordinates=coordinates[:4],
            drill_rounds=[],
            next_branches=next_branches,
            provenance=provenance,
            audit_warnings=audit_warnings,
            anchor=anchor,
            created_at=now,
            updated_at=now,
        )
        return self._repo.save_document(doc)

    def execute_sync(
        self,
        request: ResearchRunRequest,
        *,
        cancel_check: Callable[[], bool] | None = None,
        on_stage: Callable[[str, str], None] | None = None,
    ) -> ResearchDocument:
        model = self._model_resolver()
        if model is None or not model.api_key:
            raise RuntimeError(
                localize("research.service.model_not_configured", request.output_language)
            )
        if cancel_check is not None and cancel_check():
            raise _ResearchRunCancelled("cancelled")

        now = self._now_fn().astimezone(UTC)
        focus_symbol = (request.symbol or "").strip().upper() or None
        sym = focus_symbol or "BTCUSDT"
        question = (request.question or "").strip() or localize(
            f"research.service.lens_question.{request.lens}",
            request.output_language,
        )

        if on_stage:
            on_stage(
                "collecting_evidence",
                localize("research.service.stage.computing", request.output_language),
            )
        web_q = f"{sym} {question}"[:120]
        cards, provenance, web_snippets, web_prov = self._collect_evidence(
            request,
            model=model,
            sym=sym,
            web_q=web_q,
            question=question,
            now=now,
            cancel_check=cancel_check,
            on_stage=on_stage,
        )

        if request.web_enabled:
            append_web_sources(
                cards,
                provenance,
                web_snippets,
                web_prov,
                now=now,
                language=request.output_language,
            )

        if cancel_check is not None and cancel_check():
            raise _ResearchRunCancelled("cancelled")
        if on_stage:
            on_stage(
                "synthesizing",
                localize("research.service.stage.synthesizing", request.output_language),
            )
        prompt_symbol = focus_symbol if request.lens != "macro_regime" else None
        prompt = build_synthesis_prompt(
            lens=request.lens,
            symbol=prompt_symbol,
            question=question,
            evidence_cards=cards,
            web_snippets=web_snippets,
            language=request.output_language,
        )
        completion: CompletionResult | None = None
        for attempt in range(3):
            try:
                completion = self._llm.invoke_completion(
                    model,
                    prompt=prompt,
                    language=request.output_language,
                    cancel_check=cancel_check,
                )
                break
            except PersonaStreamCancelled as exc:
                raise _ResearchRunCancelled("cancelled") from exc
            except ProviderRegistryError as exc:
                if attempt >= 2 or not is_retryable_llm_error(exc):
                    raise RuntimeError(f"provider_error: {exc.detail or exc.code}") from exc
                if (
                    wait_retry_backoff(
                        float(2**attempt), cancel_check=cancel_check, clock=self._clock
                    )
                    == "cancelled"
                ):
                    raise _ResearchRunCancelled("cancelled") from exc
        assert completion is not None
        return self._assemble_document(
            completion,
            request=request,
            cards=cards,
            provenance=provenance,
            question=question,
            focus_symbol=focus_symbol,
            sym=sym,
            prompt_symbol=prompt_symbol,
            now=now,
            cancel_check=cancel_check,
        )
