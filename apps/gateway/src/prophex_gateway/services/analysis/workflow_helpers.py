from __future__ import annotations

import re
from typing import Any, Final, cast, get_args

from prophex_gateway.models.prompting import (
    _VISIBLE_PRIOR_PERSONAS,
    AnalysisExecutionContext,
    MarketBackgroundBlock,
    PersonaExecutionResult,
    PersonaType,
    PopValidationResult,
    PriorPersonaSummary,
    PromptBuildResult,
)
from prophex_gateway.models.reports import TRADE_SIDES, AnalysisReport
from prophex_gateway.models.tasks import (
    TaskCreateRequest,
    WorkflowConfig,
)
from prophex_gateway.models.technical import MarketAnalysisSnapshot
from prophex_gateway.services.infra.log_service import LogService
from prophex_gateway.services.infra.protocols import TaskServiceProtocol
from prophex_gateway.services.prompt_builder.canvas_context import level_payloads
from prophex_gateway.services.prompt_builder.pop_normalizer import MAX_DATA_GAPS
from prophex_gateway.services.prompt_builder.prompt_size import (
    PROMPT_SIZE_BUDGET_CHARS,
    exceeds_budget,
    largest_layers,
)
from prophex_gateway.services.technical.objective_facts_service import ObjectiveFactsService


def build_stage_specs(
    request: TaskCreateRequest,
    workflow_plan: list[tuple[str, PersonaType, int, bool]],
) -> list[str]:
    stages = ["data_gathering", "technical_facts"]
    stages.extend(stage_id for stage_id, _persona, _round, _is_rebuttal in workflow_plan)
    if request.workflow.includes_position:
        stages.append("position")
    stages.extend(["final_report", "evaluator"])
    return stages


def build_objective_backgrounds(
    request: TaskCreateRequest,
    snapshot: MarketAnalysisSnapshot,
    reference_snapshots: list[MarketAnalysisSnapshot],
    objective_facts: ObjectiveFactsService,
) -> list[MarketBackgroundBlock]:
    """主周期 + 参考周期的客观背景。

    同一周期只出现一次；`roles` 说明它是主背景还是参考背景。分析快照全部来自
    `build_snapshot` 的 live 闸门，所以这里固定 `data_source="live"`；`as_of` 是各档末根
    已收盘 K 的时间。
    """
    snapshots: dict[str, MarketAnalysisSnapshot] = {snapshot.timeframe: snapshot}
    for reference in reference_snapshots:
        snapshots.setdefault(reference.timeframe, reference)

    backgrounds: list[MarketBackgroundBlock] = []
    for timeframe in dict.fromkeys([request.timeframe, *request.reference_timeframes]):
        window = snapshots.get(timeframe)
        if window is None:
            continue
        facts = objective_facts.for_snapshot(window, data_source="live")
        roles: list[str] = []
        if timeframe == request.timeframe:
            roles.append("analysis_main")
        if timeframe in request.reference_timeframes:
            roles.append("analysis_reference")
        backgrounds.append(
            MarketBackgroundBlock(
                timeframe=timeframe,
                roles=roles,
                as_of=facts.as_of,
                data_source=facts.data_source,
                levels=level_payloads(facts.levels),
                candle_signals=list(facts.candle_signals),
            )
        )
    return backgrounds


PersonaPlanStep = tuple[str, PersonaType, int, bool]


def build_persona_plan(workflow: WorkflowConfig) -> list[PersonaPlanStep]:
    plan: list[PersonaPlanStep] = []
    if "technical" in workflow.core_steps:
        plan.append(("technical", "Technical", 1, False))
    if "sentiment" in workflow.core_steps:
        plan.append(("sentiment", "Sentiment", 1, False))
    if "debate" in workflow.core_steps:
        rounds = workflow.debate_rounds
        assert 1 <= rounds <= 3
        for r in range(1, rounds + 1):
            if r == 1:
                plan.append((f"long_round_{r}", "Long", r, False))
                plan.append((f"short_round_{r}", "Short", r, False))
            else:
                plan.append((f"long_rebuttal_round_{r}", "Long", r, True))
                plan.append((f"short_rebuttal_round_{r}", "Short", r, True))
            if "judge" in workflow.core_steps:
                plan.append((f"judge_round_{r}", "Judge", r, False))
    return plan


def group_persona_waves(plan: list[PersonaPlanStep]) -> list[list[PersonaPlanStep]]:
    """将无依赖的前序阶段（Technical ∥ Sentiment、首轮 Long ∥ Short）组合成并发执行波。"""
    waves: list[list[PersonaPlanStep]] = []
    index = 0
    while index < len(plan):
        current = plan[index]
        if index + 1 < len(plan):
            nxt = plan[index + 1]
            pair = (current[1], nxt[1])
            if (pair == ("Technical", "Sentiment") and current[2] == 1 and nxt[2] == 1) or (
                pair == ("Long", "Short")
                and current[2] == 1
                and nxt[2] == 1
                and not current[3]
                and not nxt[3]
            ):
                waves.append([current, nxt])
                index += 2
                continue
        waves.append([current])
        index += 1
    return waves


def filter_prior_summaries(
    current_persona: str,
    prior_summaries: list[PriorPersonaSummary],
) -> list[PriorPersonaSummary]:
    if not prior_summaries:
        return []

    if current_persona == "Evaluator":
        return list(prior_summaries)

    allowed = _VISIBLE_PRIOR_PERSONAS.get(current_persona, frozenset())
    if not allowed:
        return []
    return [s for s in prior_summaries if s.persona in allowed]


def fill_final_report_slots(context: AnalysisExecutionContext, report: AnalysisReport) -> None:
    """将已装配报告的终稿槽位写入执行上下文，供 Evaluator 审计。"""
    context.final_report_summary = report.summary
    context.final_report_digest = report.digest
    context.final_report_structured_levels = report.structured_levels
    context.final_position_result = report.position_result


def stage_index(stage_specs: list[str], stage_id: str) -> int:
    try:
        return stage_specs.index(stage_id) + 1
    except ValueError:
        return 0


def record_stage_started(
    task_service: TaskServiceProtocol,
    task_id: str,
    stage_id: str,
    current_index: int,
    total_stages: int,
    current_note: str | None = None,
    *,
    concurrent: bool = False,
) -> None:
    task_service.record_stage_event(
        task_id,
        stage_id,
        "stage_started",
        {"stage_id": stage_id},
        total_stages=total_stages,
        current_index=current_index,
        current_label=stage_id,
        current_note=current_note,
        concurrent=concurrent,
    )


def record_stage_completed(
    task_service: TaskServiceProtocol,
    task_id: str,
    stage_id: str,
    completed_stages: int,
    total_stages: int,
    payload: dict[str, Any],
    current_note: str | None = None,
) -> None:
    task_service.record_stage_event(
        task_id,
        stage_id,
        "stage_completed",
        {"stage_id": stage_id, **payload},
        completed_stages=completed_stages,
        total_stages=total_stages,
        current_index=completed_stages,
        current_label=stage_id,
        current_note=current_note,
    )


def reconcile_sentiment_validation(
    validation: PopValidationResult, prompt: PromptBuildResult
) -> PopValidationResult:
    available_pairs = [
        (
            "sentiment_appendix.funding_rate",
            bool(prompt.sentiment_facts and prompt.sentiment_facts.funding_rate),
        ),
        (
            "sentiment_appendix.funding_rate_change_bps",
            bool(prompt.sentiment_facts and prompt.sentiment_facts.funding_rate_change_bps),
        ),
        (
            "sentiment_appendix.open_interest",
            bool(prompt.sentiment_facts and prompt.sentiment_facts.open_interest),
        ),
        (
            "sentiment_appendix.open_interest_change_pct",
            bool(prompt.sentiment_facts and prompt.sentiment_facts.open_interest_change_pct),
        ),
        (
            "sentiment_appendix.global_long_short_ratio",
            bool(prompt.sentiment_facts and prompt.sentiment_facts.global_long_short_ratio),
        ),
        (
            "sentiment_appendix.taker_buy_sell_ratio",
            bool(prompt.sentiment_facts and prompt.sentiment_facts.taker_buy_sell_ratio),
        ),
        (
            "sentiment_appendix.mark_or_index_price",
            bool(
                prompt.sentiment_facts
                and (prompt.sentiment_facts.mark_price or prompt.sentiment_facts.index_price)
            ),
        ),
    ]
    # 必须按**整词边界**匹配：这些标签互相是前缀——`…open_interest` ⊂ `…open_interest_change_pct`、
    # `…funding_rate` ⊂ `…funding_rate_change_bps`。用子串匹配时，OI 水平有值就会把
    # "OI 变化率缺失"这条真缺口一起删掉，于是"没读到"被折叠成"没有缺口"（§2 反向的谎）。
    label_patterns = [
        (re.compile(re.escape(label) + r"(?![A-Za-z0-9_])"), available)
        for label, available in available_pairs
    ]
    filtered_gaps = [
        item
        for item in validation.pop.data_gaps
        if not any(pattern.search(item) and available for pattern, available in label_patterns)
    ]
    # 条数上限只有一个住处（`pop_normalizer.MAX_DATA_GAPS`）；这里再截一次是因为对齐判据
    # 可能让列表变短，但**不会**变长，所以两端必须认同一个数。
    validation.pop.data_gaps = filtered_gaps[:MAX_DATA_GAPS]
    return validation


def extract_evaluator_fatal_defects(
    *,
    evaluator_result: PersonaExecutionResult,
    results: list[PersonaExecutionResult],
) -> list[str]:
    """从 Evaluator validation.degraded_reason 解析 fatal defects + 确定性分歧注入。"""
    fatal_defects: list[str] = []
    degraded_reason = evaluator_result.validation.degraded_reason or ""
    if (
        "unauthorized_reference" in degraded_reason.lower()
        or "evidence_untraceable" in degraded_reason.lower()
    ):
        # 拆分多缺陷拼接串，逐个解析路由（degraded_reason 由 ", ".join 生成）
        fatal_defects = [d.strip() for d in degraded_reason.split(", ") if d.strip()]

    # 确定性检查 —— FinalReporter direction 与 Judge stance 明确冲突时注入 fatal_defect
    # 不依赖 Evaluator LLM 检测，确保决策链末端一致性硬约束。
    # 只有 long/short 明确反向才冲突；neutral 不触发（允许 FinalReporter 给中性结论）。
    final_reporter_result = next(
        (r for r in reversed(results) if r.persona == "FinalReporter"), None
    )
    judge_result = next((r for r in reversed(results) if r.persona == "Judge"), None)
    if final_reporter_result is not None and judge_result is not None:
        fr_dir = final_reporter_result.validation.pop.analysis.direction
        judge_stance = (
            judge_result.validation.pop.winner or judge_result.validation.pop.analysis.direction
        )
        if fr_dir in TRADE_SIDES and judge_stance in TRADE_SIDES and fr_dir != judge_stance:
            injected = "unauthorized_reference:FinalReporter.analysis.direction"
            if injected not in fatal_defects:
                fatal_defects.append(injected)
    return fatal_defects


def apply_round2_evaluator_fatal_defects(
    *,
    evaluator_result: PersonaExecutionResult,
    results: list[PersonaExecutionResult],
    degraded_stages: list[str],
) -> list[str]:
    """二轮评估后复核致命缺陷（含确定性方向一致性）：若仍未消除则强制判为未通过并记入降级原因。"""
    fatal_defects = extract_evaluator_fatal_defects(
        evaluator_result=evaluator_result,
        results=results,
    )
    if not fatal_defects:
        return []
    evaluator_result.validation.pop.is_passed = False
    existing_raw = evaluator_result.validation.degraded_reason or ""
    merged = [item.strip() for item in existing_raw.split(", ") if item.strip()]
    for defect in fatal_defects:
        if defect not in merged:
            merged.append(defect)
    evaluator_result.validation.degraded_reason = ", ".join(merged)
    if "evaluator" not in degraded_stages:
        degraded_stages.append("evaluator")
    return fatal_defects


def log_skipped_retry_defects(
    log_service: Any,
    *,
    task_id: str,
    fatal_defects: list[str],
    retry_skip_reason: str | None,
) -> None:
    """不可重试缺陷的分类告警（不可重试角色 vs 无法识别的位置路径）。"""
    if log_service is None:
        return
    reason = (
        "location names no persona"
        if retry_skip_reason == DEFECT_SKIP_UNRECOGNIZED_LOCATION
        else "non-retryable persona"
    )
    log_service.warning(
        "gateway.orchestrator",
        f"Quality defects skipped for retry ({reason}). defects={fatal_defects}",
        task_id=task_id,
    )


#: 可重试 persona 与它对应的 stage id（终稿层支持 `correction_hints` 精准修复）。
_RETRYABLE_PERSONA_STAGES: Final[dict[str, str]] = {
    "FinalReporter": "final_report",
}

#: Evaluator 审计的终稿成品段名，落在这些段上的致命缺陷直接路由至 FinalReporter 重跑。
_FINAL_REPORTER_SECTIONS: Final[frozenset[str]] = frozenset(
    {"final_report", "summary", "digest", "structured_levels"}
)

#: 缺陷无法落到任何可重试角色时的两种原因。**两者必须分开说**：把"认不出的路径"讲成
#: "不可重试的角色"，下一个人就会去查一个并不存在的角色。
DEFECT_SKIP_NON_RETRYABLE_PERSONA: Final = "non_retryable_persona"
DEFECT_SKIP_UNRECOGNIZED_LOCATION: Final = "unrecognized_location"


def _defect_location_root(defect: str) -> str | None:
    """取 `"<理由>:<location>"` 里 location 的**第一段路径根**。

    location 是 Evaluator 写的自由文本，既可能是角色前缀（`FinalReporter.report_digest`），
    也可能是成品段或多位置串接（`digest.execution_and_risk[1] / position_result.account_capital、…`
    或 `final_report.digest.ic_verdict[0]`）。一条缺陷该重跑哪个角色由它指出的**第一处**位置决定，
    因此只取第一段路径根。
    """
    if ":" not in defect:
        return None
    location = defect.split(":", 1)[1].strip()
    head = re.split(r"[/、]", location, maxsplit=1)[0].strip()
    if not head:
        return None
    return head.split(".", 1)[0].strip() or None


def route_defect_to_retry_persona(
    fatal_defects: list[str],
) -> tuple[PersonaType | None, str | None, str | None]:
    """按 location 根路由 retry persona（替代子串匹配）。

    Returns (retry_persona, retry_stage_id, skip_reason)。可路由时 skip_reason 为 None；
    不可路由时前两者为 None，skip_reason 说明是哪一种（见上面两个原因码）。
    仅 FinalReporter 可重试（其 prompt 模板支持 correction_hints 解析）；
    落在 FinalReporter 成品段上的缺陷同样归它。
    """
    if not fatal_defects:
        return None, None, None
    # 按 location 根精确路由：degraded_reason 形如
    # "unauthorized_reference:FinalReporter.report_digest" 或 "evidence_untraceable:final_report.digest"
    skip_reason: str | None = None
    for defect in fatal_defects:
        root = _defect_location_root(defect)
        if root is None:
            skip_reason = skip_reason or DEFECT_SKIP_UNRECOGNIZED_LOCATION
            continue
        stage_id = _RETRYABLE_PERSONA_STAGES.get(root)
        if stage_id is not None:
            return cast("PersonaType", root), stage_id, None
        if root in _FINAL_REPORTER_SECTIONS:
            return "FinalReporter", _RETRYABLE_PERSONA_STAGES["FinalReporter"], None
        # 若缺陷指向不可重试 persona（Technical/Sentiment/Long/Short/Judge）
        # → retry_persona 保持 None，跳过重试，让 Evaluator 降级生效。
        skip_reason = (
            DEFECT_SKIP_NON_RETRYABLE_PERSONA
            if root in get_args(PersonaType)
            else DEFECT_SKIP_UNRECOGNIZED_LOCATION
        )
    return None, None, skip_reason


def build_parse_retry_hint(
    degraded_reason: str | None,
    finish_reason: str | None,
    language: str,
) -> str:
    """解析失败重试的提示：说清上一次为什么坏、这次只要什么。

    `finish_reason=length` 说明输出被 `max_tokens` 截断，提示据此要求压缩篇幅；
    其余（坏 JSON / 围栏 / 非对象）只要求合法 JSON。
    """
    if (language or "").strip() == "en-US":
        hint = (
            "Your previous output could not be parsed as JSON "
            f"({degraded_reason or 'invalid format'}). "
            "Return exactly one valid JSON object — no Markdown fences, no extra text."
        )
        if finish_reason == "length":
            hint += (
                " Your previous output was truncated; compress the content and make sure "
                "the JSON closes completely."
            )
        return hint
    hint = (
        f"上一次输出解析失败（{degraded_reason or '格式非法'}）。"
        "只返回一个合法 JSON 对象，不要 Markdown 围栏、不要附加文字。"
    )
    if finish_reason == "length":
        hint += " 上一次输出被截断：请压缩篇幅，确保 JSON 完整闭合。"
    return hint


def note_prompt_size(
    log_service: LogService | None,
    *,
    stage_id: str,
    persona: str,
    prompt: PromptBuildResult,
) -> None:
    """超预算就在日志里点名最大的几层。"""
    if log_service is None or not exceeds_budget(prompt.full_prompt):
        return
    biggest = "、".join(f"{name} {size}" for name, size in largest_layers(prompt.full_prompt))
    log_service.warning(
        "gateway.orchestrator",
        f"stage={stage_id} 提示词超过体积预算：{len(prompt.full_prompt)} 字符 "
        f"> {PROMPT_SIZE_BUDGET_CHARS}；最大几层：{biggest}。",
        persona=persona,
    )
