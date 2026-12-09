"""角色专属字段的降级判定（从 `pop_normalizer` 分出的规则层）。

每个角色一族判据，`validate_persona_specific_fields` 按固定顺序调用；新增角色规则只加一支，
不再往同一个函数里叠分支。
"""

from __future__ import annotations

import re
from collections.abc import Mapping
from typing import cast

from prophex_gateway.models.prompting import (
    DeterministicAnalysisBundle,
    PersonaPop,
    SentimentAssessmentBlock,
)
from prophex_gateway.models.reports import TRADE_SIDES

EVALUATOR_PASS_THRESHOLD = 0.6
DEGRADED_ANCHOR_CONFIDENCE_CAP = 0.55
_JUDGE_REASONING_MIN_CHARS = 30
#: bias（"bullish"/"bearish"）与 direction（"long"/"short"）是同义空间，比较前先映射。
_BIAS_TO_DIRECTION = {"bullish": "long", "bearish": "short"}
_NEGATED_FATAL_RE = re.compile(
    r"\b(?:no|not|without|zero)\s+(?:\w+\s+){0,2}"
    r"(?:unauthorized[_\s]reference|untraceable|evidence[_\s]untraceable)\b"
)


def _validate_judge_fields(pop: PersonaPop, degraded_reasons: list[str]) -> None:
    if pop.persona != "Judge":
        return
    if not pop.reasoning:
        degraded_reasons.append("missing_reasoning")
    elif len(pop.reasoning.strip()) < _JUDGE_REASONING_MIN_CHARS:
        degraded_reasons.append("insufficient_reasoning")
    if not (pop.bull_fatal_flaw and pop.bull_fatal_flaw.strip()) or not (
        pop.bear_fatal_flaw and pop.bear_fatal_flaw.strip()
    ):
        degraded_reasons.append("missing_judge_fatal_flaw")


def _validate_evaluator_fields(pop: PersonaPop, degraded_reasons: list[str]) -> None:
    if pop.persona != "Evaluator":
        return
    required = {
        "consistency": pop.consistency,
        "data_accuracy": pop.data_accuracy,
        "actionability": pop.actionability,
        "overall_score": pop.overall_score,
        "is_passed": pop.is_passed,
        "evaluation_summary": pop.evaluation_summary,
    }
    for field_name, field_value in required.items():
        if field_value is None:
            degraded_reasons.append(f"missing_{field_name}")
    # 解析 Evaluator issues，检测未授权引用 / 证据不可追溯。
    # 优先信任结构化 issue_type；无 issue_type 时仅在 severity=error 且非否定句时匹配文本，
    # 防止英文 info/warning 说明（如 "no untraceable claims"）被误判为致命缺陷。
    for issue in pop.issues:
        issue_type = (issue.issue_type or "").strip().lower()
        detail = issue.detail.lower()
        is_negated = bool(_NEGATED_FATAL_RE.search(detail))
        if issue_type == "unauthorized_reference" or (
            issue.severity == "error"
            and not is_negated
            and ("unauthorized_reference" in detail or "unauthorized reference" in detail)
        ):
            degraded_reasons.append(f"unauthorized_reference:{issue.location}")
        if issue_type == "evidence_untraceable" or (
            issue.severity == "error"
            and not is_negated
            and ("evidence_untraceable" in detail or "untraceable" in detail)
        ):
            degraded_reasons.append(f"evidence_untraceable:{issue.location}")
    # 运行时强制 is_passed 与 overall_score 阈值一致性：
    # 只拦截"低分却自报通过"；高分但评估器显式否决（is_passed=False）属合法合规否决，不记阈值违规降级。
    if pop.overall_score is not None and pop.is_passed is True:
        if pop.overall_score < EVALUATOR_PASS_THRESHOLD:
            degraded_reasons.append("is_passed_threshold_violation")
            pop.is_passed = False


def _validate_sentiment_anchor(
    pop: PersonaPop,
    degraded_reasons: list[str],
    sentiment_assessment: SentimentAssessmentBlock,
) -> None:
    direction = pop.analysis.direction
    sentiment_dir = _BIAS_TO_DIRECTION.get(sentiment_assessment.sentiment_bias)
    states = pop.sentiment_states
    # 同族：状态判了值，它的证据源就必须在场——缺证据的判定是编的。
    # 证据可用性读确定性 `sentiment_context`（判定原料的唯一来源）；
    # 判定语言是自相对分位，所以"在场"指的是**分位**在场。
    context = (
        sentiment_assessment.sentiment_context
        if isinstance(sentiment_assessment.sentiment_context, Mapping)
        else {}
    )

    def _evidence_percentile(key: str) -> float | None:
        item = context.get(key)
        if isinstance(item, dict):
            return cast("float | None", item.get("window_percentile"))
        return None

    paired_windows = context.get("price_oi_interaction")
    paired = isinstance(paired_windows, dict) and len(paired_windows) > 0
    if states is not None:
        public = _evidence_percentile("global_long_short_ratio")
        top = _evidence_percentile("top_trader_position_ratio")
        missing_evidence = (
            (states.crowding_state != "unknown" and public is None)
            or (states.positioning_state != "unknown" and (public is None or top is None))
            or (
                states.flow_state != "unknown"
                and _evidence_percentile("taker_buy_sell_ratio_1h") is None
            )
            or (states.leverage_regime != "unknown" and not paired)
        )
        if missing_evidence:
            degraded_reasons.append("sentiment_states_mismatch")
    if sentiment_dir and sentiment_dir != direction and states is not None:
        # 方向锚冲突的**确认腿**采用角色自己判出的杠杆状态：
        # direction=long 而杠杆状态在"多头退场/空头进攻"象限 → 论证与自判互斥。
        # 旧分支拿 `positioning_state` 与 `"long_unwind"` 比较值——那个词不在任何
        # 值族里，比较恒 False，是条从没活过的护栏。
        contradicting = (
            {"long_liquidation", "short_buildup"}
            if direction == "long"
            else {"short_covering", "long_buildup"}
        )
        if states.leverage_regime in contradicting:
            degraded_reasons.append("direction_anchor_conflict")


def _validate_direction_anchor(
    pop: PersonaPop,
    degraded_reasons: list[str],
    deterministic_analysis: DeterministicAnalysisBundle | None,
) -> None:
    # persona-vs-anchor 强冲突检测 —— Technical/Sentiment 的 direction 与确定性锚点冲突时触发 degraded
    # 触发后：(a) 该 persona 标 degraded（配合 confidence cap 生效）；
    # (b) 该 persona 不可重试，所以不触发 retry，仅降低下游 confidence 上限。
    if deterministic_analysis is None:
        return
    direction = pop.analysis.direction
    if direction not in TRADE_SIDES:
        return
    if pop.persona == "Technical":
        technical_assessment = deterministic_analysis.technical_assessment
        # trend_bias / momentum_bias 均明确指向反向才判定强冲突
        trend_dir = _BIAS_TO_DIRECTION.get(technical_assessment.trend_bias)
        momentum_dir = _BIAS_TO_DIRECTION.get(technical_assessment.momentum_bias)
        if trend_dir and momentum_dir and trend_dir != direction and momentum_dir != direction:
            degraded_reasons.append("direction_anchor_conflict")
            pop.analysis.confidence = min(pop.analysis.confidence, DEGRADED_ANCHOR_CONFIDENCE_CAP)
    elif pop.persona == "Sentiment":
        before = len(degraded_reasons)
        _validate_sentiment_anchor(
            pop, degraded_reasons, deterministic_analysis.sentiment_assessment
        )
        if "direction_anchor_conflict" in degraded_reasons[before:]:
            pop.analysis.confidence = min(pop.analysis.confidence, DEGRADED_ANCHOR_CONFIDENCE_CAP)


def validate_persona_specific_fields(
    pop: PersonaPop,
    degraded_reasons: list[str],
    deterministic_analysis: DeterministicAnalysisBundle | None = None,
) -> None:
    _validate_judge_fields(pop, degraded_reasons)
    _validate_evaluator_fields(pop, degraded_reasons)
    _validate_direction_anchor(pop, degraded_reasons, deterministic_analysis)
