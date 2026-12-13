"""战略研究编排服务：透镜一键研报、盘面验真联网与战略基线装配。"""

from __future__ import annotations

import re
import time
from collections.abc import Callable
from concurrent.futures import Future, ThreadPoolExecutor
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from threading import Event, Lock, Thread
from typing import Literal, Protocol
from urllib.parse import urlparse
from uuid import uuid4

from prophex_gateway.json_types import JSONObject
from prophex_gateway.models.research import (
    ResearchDocument,
    ResearchDocumentSummaryItem,
    ResearchEvidenceCard,
    ResearchLensId,
    ResearchProvenanceEntry,
    ResearchRunRequest,
    ResearchRunStatusResponse,
    StrategicAnchorCard,
)
from prophex_gateway.models.settings import DeepSeekModelSettings
from prophex_gateway.services.infra.log_service import LogService
from prophex_gateway.services.infra.provider_registry_service import (
    CompletionResult,
    ProviderRegistryError,
)
from prophex_gateway.services.infra.storage_research import ResearchRepository
from prophex_gateway.services.prompt_builder.pop_normalizer import strip_emphasis_marks
from prophex_gateway.services.research.cockpit_service import ResearchCockpitService
from prophex_gateway.services.research.research_prompts import (
    audit_research_provenance,
    build_synthesis_prompt,
    enforce_research_document_emphasis,
    extract_branches,
    extract_comparison_rows,
    extract_sections,
    extract_zones,
    parse_json_object,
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
    status: Literal["running", "completed", "failed", "cancelled"]
    stage: str
    detail: str | None
    research_id: str | None
    error: str | None
    started_at: datetime
    updated_at: datetime
    cancel_event: Event


_DEFAULT_LENS_QUESTIONS_ZH: dict[ResearchLensId, str] = {
    "panoramic_macro": "一次性穿透宏观净流动性与跨资产体制、大盘周期与长周期筹码地形、时段主动流、期权墙、历史周期基率与全市场广度，给出未来 2–8 周的全局战略总基调与失效红线。",
    "macro_regime": "评估当前宏观流动性体制、美联储净流动性、跨资产相关性切换与未来两周核心外部风压。",
    "structure_base_rate": "解剖大盘/焦点标的的长周期筹码地形（LVN/POC）、全球时段主动流与历史同特征样本基率。",
    "market_rotation": "评估全市场液态合约广度、资金温度与相对强弱领涨/抗跌候选。",
    "report_review": "审计历史分析报告的事后实盘核验分布与主观决定表现，定位主要失血根因。",
    "custom_deep_dive": "围绕焦点标的与盘面反常开展单点深潜研究。",
}

_DEFAULT_LENS_QUESTIONS_EN: dict[ResearchLensId, str] = {
    "panoramic_macro": "Synthesize macro liquidity, cross-asset regime, cycle position & volume profile, global session flow, option walls, historical base rates, and market breadth into one 2–8 week strategic briefing.",
    "macro_regime": "Assess current macro liquidity regime, Fed net liquidity, cross-asset correlation shifts, and near-term external risk pressure.",
    "structure_base_rate": "Analyze long-range volume profile (LVN/POC), global session taker flow, and historical analog base rates.",
    "market_rotation": "Evaluate liquid perp market breadth, funding temperature, and relative-strength leaders.",
    "report_review": "Audit historical report outcome distributions and user decision alpha to surface key leaks.",
    "custom_deep_dive": "Conduct a focused single-point deep-dive research memo.",
}


_FOREIGN_NOISE_SCRIPT_RE = re.compile(
    r"[\u0400-\u04ff\u0590-\u06ff\u0e00-\u0e7f\u1ea0-\u1ef9\u0102\u0103\u0110\u0111\u01a0\u01a1\u01af\u01b0\u3040-\u30ff\uac00-\ud7af]"
)
_FOREIGN_LOCALE_SEGMENT_RE = re.compile(
    r"/(?:uk|ru|vi|vietnamese|es|pt|tr|ar|id|ko|ja|fr|de|pl|th|it|nl)/",
    re.IGNORECASE,
)
_LATEX_NOISE_RE = re.compile(
    r"\\+[a-zA-Z]+(?:\{[^{}]*\})*|\\+[()$[\]]|\*{2,}|_{2,}|`+|\s*#{1,6}\s+"
)


def _is_noisy_foreign_web_item(title: str, snippet: str, url: str) -> bool:
    if _FOREIGN_NOISE_SCRIPT_RE.search(title) or _FOREIGN_NOISE_SCRIPT_RE.search(snippet):
        return True
    return bool(_FOREIGN_LOCALE_SEGMENT_RE.search(url))


def _sanitize_web_snippet(raw: str) -> str:
    cleaned = _LATEX_NOISE_RE.sub(" ", raw)
    return re.sub(r"\s+", " ", cleaned).strip()


def _web_story_dedup_key(url: str, title: str) -> str:
    parsed = urlparse(url)
    parts = [seg for seg in parsed.path.split("/") if seg]
    if parts:
        slug = re.sub(r"[^a-z0-9-]+", "", parts[-1].lower())
        if len(slug) >= 12:
            return f"slug:{slug}"
    return f"title:{re.sub(r'[^a-z0-9\u4e00-\u9fff]+', '', title.lower())[:48]}"


class _ResearchRunCancelled(RuntimeError):
    """研究任务在阶段边界检测到取消信号，不落库也不消耗归档号。"""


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
    ) -> None:
        self._repo = repository
        self._cockpit = cockpit
        self._llm = llm_invoker
        self._model_resolver = model_resolver
        self._web = web_searcher
        self._log = log_service
        self._now_fn = now_fn or (lambda: datetime.now(UTC))
        self._runs_lock = Lock()
        self._runs: dict[str, _RunSlot] = {}
        self._workers: set[Thread] = set()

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
        en = request.output_language == "en-US"
        run_id = f"resrun_{uuid4().hex[:12]}"
        slot = _RunSlot(
            run_id=run_id,
            status="running",
            stage="collecting_evidence",
            detail="Collecting deterministic evidence cards"
            if en
            else "正在采集确定性宏观与盘面物证",
            research_id=None,
            error=None,
            started_at=now,
            updated_at=now,
            cancel_event=Event(),
        )
        with self._runs_lock:
            if len(self._runs) > 40:
                oldest = sorted(self._runs.values(), key=lambda item: item.started_at)[:10]
                for item in oldest:
                    if item.status != "running":
                        self._runs.pop(item.run_id, None)
            self._runs[run_id] = slot

        worker = Thread(target=self._run_worker, args=(slot, request), daemon=True)
        with self._runs_lock:
            self._workers.add(worker)
            response = self._slot_to_response(slot)
        worker.start()
        return response

    def get_run(self, run_id: str) -> ResearchRunStatusResponse:
        with self._runs_lock:
            slot = self._runs.get(run_id)
            if slot is None:
                raise KeyError(run_id)
            return self._slot_to_response(slot)

    def cancel_run(self, run_id: str) -> ResearchRunStatusResponse:
        with self._runs_lock:
            slot = self._runs.get(run_id)
            if slot is None:
                raise KeyError(run_id)
            slot.cancel_event.set()
            if slot.status == "running":
                slot.status = "cancelled"
                slot.stage = "cancelled"
                slot.updated_at = self._now_fn().astimezone(UTC)
            return self._slot_to_response(slot)

    def cancel_all(self) -> None:
        now = self._now_fn().astimezone(UTC)
        with self._runs_lock:
            for slot in self._runs.values():
                slot.cancel_event.set()
                if slot.status == "running":
                    slot.status = "cancelled"
                    slot.stage = "cancelled"
                    slot.updated_at = now

    def join_workers(self, *, timeout: float = 2.0) -> None:
        with self._runs_lock:
            workers = list(self._workers)
        deadline = time.monotonic() + max(0.0, timeout)
        for worker in workers:
            if not worker.is_alive():
                continue
            remaining = max(0.0, deadline - time.monotonic())
            worker.join(timeout=remaining)

    def _slot_to_response(self, slot: _RunSlot) -> ResearchRunStatusResponse:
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
        status: Literal["running", "completed", "failed", "cancelled"] | None = None,
        research_id: str | None = None,
        error: str | None = None,
    ) -> None:
        with self._runs_lock:
            if (slot.status == "cancelled" or slot.cancel_event.is_set()) and status != "cancelled":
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

    def _run_worker(self, slot: _RunSlot, request: ResearchRunRequest) -> None:
        import threading

        try:
            doc = self.execute_sync(
                request,
                cancel_check=slot.cancel_event.is_set,
                on_stage=lambda st, det: self._update_slot(slot, stage=st, detail=det),
            )
            if slot.cancel_event.is_set():
                self._update_slot(slot, stage="cancelled", status="cancelled")
                return
            en = request.output_language == "en-US"
            self._update_slot(
                slot,
                stage="completed",
                detail="Research memo finalized" if en else "战略研报已成稿",
                status="completed",
                research_id=doc.research_id,
            )
        except _ResearchRunCancelled:
            self._update_slot(slot, stage="cancelled", status="cancelled")
        except Exception as exc:
            if slot.cancel_event.is_set():
                self._update_slot(slot, stage="cancelled", status="cancelled")
                return
            if self._log is not None:
                self._log.warning(
                    "gateway.research", f"Research run failed: {exc}", run_id=slot.run_id
                )
            self._update_slot(slot, stage="failed", status="failed", error=str(exc))
        finally:
            current = threading.current_thread()
            with self._runs_lock:
                self._workers.discard(current)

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
            title = _sanitize_web_snippet(str(item.get("title") or ""))
            url = str(item.get("url") or "").strip()
            snippet = _sanitize_web_snippet(str(item.get("snippet") or item.get("summary") or ""))[
                :320
            ]
            pub = str(item.get("published_at") or item.get("date") or "").strip() or None
            if not title or not url:
                continue
            if _is_noisy_foreign_web_item(title, snippet, url):
                continue
            dedup_key = _web_story_dedup_key(url, title)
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

    def execute_sync(
        self,
        request: ResearchRunRequest,
        *,
        cancel_check: Callable[[], bool] | None = None,
        on_stage: Callable[[str, str], None] | None = None,
    ) -> ResearchDocument:
        en = request.output_language == "en-US"
        model = self._model_resolver()
        if model is None or not model.api_key:
            raise RuntimeError(
                "model_not_configured: Please configure a valid DeepSeek API key in Settings."
                if en
                else "model_not_configured: 请先在设置页配置可用的 DeepSeek API Key。"
            )
        if cancel_check is not None and cancel_check():
            raise _ResearchRunCancelled("cancelled")

        now = self._now_fn().astimezone(UTC)
        focus_symbol = (request.symbol or "").strip().upper() or None
        sym = focus_symbol or "BTCUSDT"
        question = (request.question or "").strip() or (
            _DEFAULT_LENS_QUESTIONS_EN[request.lens]
            if en
            else _DEFAULT_LENS_QUESTIONS_ZH[request.lens]
        )

        if on_stage:
            on_stage(
                "collecting_evidence",
                "Computing deterministic research evidence cards"
                if en
                else "正在计算确定性筹码、宏观与历史基率物证",
            )
        web_snippets: list[dict[str, str]] = []
        web_prov: list[ResearchProvenanceEntry] = []
        web_q = f"{sym} {question}"[:120]
        if request.web_enabled and self._web is not None:
            web_pool = ThreadPoolExecutor(max_workers=1)
            aborted = False
            try:
                web_fut: Future[tuple[list[dict[str, str]], list[ResearchProvenanceEntry]]] = (
                    web_pool.submit(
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
                        "Searching external macro and market catalysts"
                        if en
                        else "正在联网检索近期宏观催化与市场新闻",
                    )
                web_snippets, web_prov = web_fut.result()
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
                        "Searching external macro and market catalysts"
                        if en
                        else "正在联网检索近期宏观催化与市场新闻",
                    )
                web_snippets, web_prov = self._collect_web(
                    model=model, query=web_q, ori_question=question, now=now
                )

        if request.web_enabled:
            provenance.extend(web_prov)
            if web_snippets:
                cards.append(
                    ResearchEvidenceCard(
                        card_id="ev_web_sources",
                        kind="web_evidence",
                        title="External Web Sources" if en else "联网检索外部信源",
                        summary=(
                            f"{len(web_snippets)} sources retrieved for cross-verification."
                            if en
                            else f"已检索 {len(web_snippets)} 条外部信源用于交叉验真。"
                        ),
                        as_of=now,
                        source_label="DeepSeek Search" if en else "联网检索信源",
                        facts=[
                            f"{s['title']} ({s['published_at']}): {s['snippet'][:140]}"
                            for s in web_snippets
                        ],
                    )
                )

        if cancel_check is not None and cancel_check():
            raise _ResearchRunCancelled("cancelled")
        if on_stage:
            on_stage(
                "synthesizing",
                "Synthesizing strategic memo and anchor card"
                if en
                else "正在综合战略研报正文与基线票据",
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
        try:
            completion = self._llm.invoke_completion(
                model,
                prompt=prompt,
                language=request.output_language,
                cancel_check=cancel_check,
            )
        except ProviderRegistryError as exc:
            raise RuntimeError(f"provider_error: {exc.detail or exc.code}") from exc

        parsed = parse_json_object(completion.content)
        valid_ids = {c.card_id for c in cards}
        research_id = f"res_{uuid4().hex[:12]}"
        title = str(parsed.get("title") or "").strip() or (
            f"{sym} Strategic Research" if en else f"{sym} 战略研究备忘录"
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
        anchor = self._build_anchor_from_payload(
            raw_anchor=parsed.get("anchor"),
            research_id=research_id,
            symbol=anchor_symbol,
            fallback_title=title,
            fallback_thesis=exec_summary,
            now=now,
            en=en,
        )

        if cancel_check is not None and cancel_check():
            raise _ResearchRunCancelled("cancelled")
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
            drill_rounds=[],
            next_branches=next_branches,
            provenance=provenance,
            audit_warnings=audit_warnings,
            anchor=anchor,
            created_at=now,
            updated_at=now,
        )
        doc = self._repo.save_document(doc)
        return doc

    @staticmethod
    def _build_anchor_from_payload(
        *,
        raw_anchor: object,
        research_id: str,
        symbol: str | None,
        fallback_title: str,
        fallback_thesis: str,
        now: datetime,
        en: bool = False,
    ) -> StrategicAnchorCard:
        data = raw_anchor if isinstance(raw_anchor, dict) else {}
        bias_raw = str(data.get("strategic_bias") or "neutral").strip().lower()
        bias: Literal["bullish", "bearish", "neutral"] = (
            "bullish"
            if bias_raw == "bullish"
            else "bearish"
            if bias_raw == "bearish"
            else "neutral"
        )
        valid_days_raw = data.get("valid_days")
        valid_days = (
            max(1, min(int(valid_days_raw), 90))
            if isinstance(valid_days_raw, (int, float)) and not isinstance(valid_days_raw, bool)
            else 14
        )
        inv_price_raw = data.get("invalidation_price")
        inv_price = (
            str(inv_price_raw).strip()
            if inv_price_raw is not None
            and str(inv_price_raw).strip().lower() not in {"", "null", "none"}
            else None
        )
        inv_dir_raw = str(data.get("invalidation_direction") or "").strip().lower()
        inv_dir: Literal["below", "above"] | None = (
            "below" if inv_dir_raw == "below" else "above" if inv_dir_raw == "above" else None
        )
        macro_rule_raw = data.get("invalidation_macro_rule")
        macro_rule = (
            str(macro_rule_raw).strip()
            if macro_rule_raw is not None
            and str(macro_rule_raw).strip().lower() not in {"", "null", "none"}
            else None
        )
        events_raw = data.get("upcoming_risk_events")
        events = (
            [str(x).strip() for x in events_raw if isinstance(x, str) and str(x).strip()][:5]
            if isinstance(events_raw, list)
            else []
        )
        return StrategicAnchorCard(
            anchor_id=f"anc_{uuid4().hex[:12]}",
            research_id=research_id,
            symbol=symbol,
            title=strip_emphasis_marks(str(data.get("title") or fallback_title).strip())[:120],
            regime_label=str(
                data.get("regime_label") or ("Strategic Observation" if en else "战略观察体制")
            ).strip()[:36],
            strategic_bias=bias,
            thesis=strip_emphasis_marks(str(data.get("thesis") or fallback_thesis).strip())[:1000],
            key_zones=extract_zones(data.get("key_zones")),
            upcoming_risk_events=events,
            invalidation_price=inv_price,
            invalidation_direction=inv_dir,
            invalidation_macro_rule=macro_rule,
            invalidation_summary=strip_emphasis_marks(
                str(data.get("invalidation_summary") or "").strip()
            ),
            expires_at=now + timedelta(days=valid_days),
            is_active=False,
            guardrail_status="inactive",
            updated_at=now,
        )
