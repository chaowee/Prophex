from __future__ import annotations

import contextlib
import logging
import re
from collections.abc import Mapping
from datetime import datetime
from typing import TypeVar, cast, get_args

from prophex_gateway._utils import dt_from_iso
from prophex_gateway.contracts.generated import (
    CrowdingState,
    FlowState,
    LeverageRegime,
    PositioningState,
    TradeBias,
)
from prophex_gateway.json_types import JSONObject
from prophex_gateway.localization import normalize_output_language
from prophex_gateway.models.prompting import (
    DeterministicAnalysisBundle,
    EvaluatorIssue,
    PersonaKeyPoint,
    PersonaPopAnalysis,
    PersonaType,
)
from prophex_gateway.models.reports import (
    REPORT_DIGEST_CHAPTER_KEYS,
    TRADE_BIASES,
    ExecutionPlan,
)
from prophex_gateway.models.technical import SentimentStates
from prophex_gateway.services.infra.clock import SYSTEM_CLOCK, Clock
from prophex_gateway.services.prompt_builder.persona_layers import (
    ALL_PERSONAS,
    all_citable_sources,
    evidence_tokens,
)

logger = logging.getLogger(__name__)

#: `truncate_to_cap` 的泛型参数：三条上限分别作用于字符串列表与 key point 列表。
_Truncatable = TypeVar("_Truncatable")

_SUMMARY_SHORT_MAX_CHARS = 120
_SUMMARY_SHORT_MAX_CHARS_EN = 280
_CJK_CHAR_RE = re.compile(r"[\u3400-\u9fff]")
_SENTENCE_END_RE = re.compile(r"[。！？]|[.!?](?=\s|$)")
MAX_DATA_GAPS = 3
MAX_KEY_POINTS = 3
MAX_RISKS = 3
_VALID_DATA_SOURCES = all_citable_sources()
"""模型可以声明的来源名。**从 `prompt_builder.persona_layers` 派生**，不手抄。

手抄过的那份漏过 `market_regime`（发给全部八个角色，白名单里却没有它）与
`technical_reference_timeframes`（发给三个角色，白名单里是另一个名字）——两处都不是
"少写了一行"，而是同一个事实有两份声明。派生之后它只剩一份。
"""
_EVIDENCE_TOKENS = evidence_tokens()
"""`evidence` 侧认得出的 token：同一批来源名 + 角色名。与 `data_sources_used` 同一来源，
所以不会有"一边认、一边不认"的半边漂移。"""


def _evidence_pattern() -> re.Pattern[str]:
    """`evidence` 的引用匹配：**词边界**上的完整名字。

    裸子串（`token in lowered`），两个方向都错：`along the way` 里含 `long` 就过闸
    （垃圾引用照过），而契约点名要引用的 `taker_buy_sell_ratio_1h` 反而认不出
    （说了真话被判 `invalid_key_point_evidence` 降级）。采用边界匹配之后，两条一起归位：
    名字要被"认出来"，它得是那个名字，而不是恰好长在别的词里。
    """
    inner = "|".join(re.escape(token.lower()) for token in sorted(_EVIDENCE_TOKENS))
    return re.compile(rf"(?<![a-z0-9_])(?:{inner})(?![a-z0-9_])")


_EVIDENCE_PATTERN = _evidence_pattern()


def evidence_references_known_source(evidence: str) -> bool:
    return _EVIDENCE_PATTERN.search(evidence.lower()) is not None


def truncate_to_cap(items: list[_Truncatable], cap: int, label: str) -> list[_Truncatable]:
    """按**契约已声明的上限**截断，并把"截了多少"写进日志。

    上限写进了输出契约（模型知道要写几条），所以超限是没照契约写——若把它记成
    `degraded_reason`，报告页那句"本次有 N 个阶段降级…结论可信度请按此打折"会为一次
    摘要列表超长而响，噪音反过来会吃掉那句话的分量。这里保留上限、留下服务端痕迹，
    产品里不冒充"结论不可信"。
    """
    if len(items) <= cap:
        return items
    logger.info("Truncated %s from %d to the declared cap %d", label, len(items), cap)
    return items[:cap]


def normalize_persona(value: object, degraded_reasons: list[str]) -> PersonaType:
    if isinstance(value, str):
        for candidate in ALL_PERSONAS:
            if value == candidate:
                return candidate
    degraded_reasons.append("invalid_persona")
    return "Technical"


def normalize_analysis(
    payload: JSONObject,
    degraded_reasons: list[str],
    *,
    require_points_and_risks: bool = True,
) -> PersonaPopAnalysis:
    direction = payload.get("direction")
    if direction not in TRADE_BIASES:
        degraded_reasons.append("invalid_direction")
        direction = "neutral"
    confidence = payload.get("confidence")
    if not isinstance(confidence, (int, float)) or not 0.0 <= float(confidence) <= 1.0:
        degraded_reasons.append("invalid_confidence")
        confidence = 0.0
    raw_points = payload.get("key_points")
    key_points = (
        normalize_key_points(raw_points, degraded_reasons)
        if require_points_and_risks or raw_points is not None
        else []
    )
    raw_risks = payload.get("risks")
    risks = (
        normalize_risks(raw_risks, degraded_reasons)
        if require_points_and_risks or raw_risks is not None
        else []
    )
    cited_asset_ids = normalize_cited_asset_ids(payload.get("cited_asset_ids"), degraded_reasons)
    return PersonaPopAnalysis(
        direction=cast(TradeBias, direction),
        confidence=float(confidence),
        key_points=key_points,
        risks=risks,
        cited_asset_ids=cited_asset_ids,
    )


def normalize_cited_asset_ids(payload: object, degraded_reasons: list[str]) -> list[str]:
    """模型声明的画布资产 id：去空、去重、保留顺序；类型不对就记降级，不猜。"""
    if payload is None:
        return []
    if not isinstance(payload, list):
        degraded_reasons.append("invalid_cited_asset_ids")
        return []
    results: list[str] = []
    seen: set[str] = set()
    for item in payload:
        if not isinstance(item, str) or not item.strip():
            degraded_reasons.append("invalid_cited_asset_ids")
            continue
        normalized = item.strip()
        if normalized in seen:
            continue
        seen.add(normalized)
        results.append(normalized)
    return results


def normalize_key_points(payload: object, degraded_reasons: list[str]) -> list[PersonaKeyPoint]:
    if not isinstance(payload, list):
        degraded_reasons.append("invalid_key_points")
        return []
    results: list[PersonaKeyPoint] = []
    for item in payload:
        if not isinstance(item, dict):
            degraded_reasons.append("invalid_key_point_item")
            continue
        point = item.get("point")
        evidence = item.get("evidence")
        if not isinstance(point, str) or not isinstance(evidence, str):
            degraded_reasons.append("invalid_key_point_item")
            continue
        if not evidence_references_known_source(evidence):
            degraded_reasons.append("invalid_key_point_evidence")
        weight = item.get("weight")
        if weight is not None and not isinstance(weight, (int, float)):
            degraded_reasons.append("invalid_key_point_weight")
            weight = None
        results.append(
            PersonaKeyPoint(
                point=point,
                evidence=evidence,
                weight=float(weight) if weight is not None else None,
            )
        )
    return truncate_to_cap(results, MAX_KEY_POINTS, "key_points")


def normalize_risks(payload: object, degraded_reasons: list[str]) -> list[str]:
    if payload is None:
        degraded_reasons.append("missing_risks")
        return []
    if not isinstance(payload, list):
        degraded_reasons.append("invalid_risks")
        return []
    return truncate_to_cap([item for item in payload if isinstance(item, str)], MAX_RISKS, "risks")


def _truncate_summary(
    text: str,
    limit: int | None = None,
    *,
    output_language: str | None = None,
) -> str:
    """按语种上限优先截到完整句终结符；小数点不作句尾，无完整句时按词边界补省略号。"""
    stripped = text.strip()
    is_english = (
        normalize_output_language(output_language) == "en-US"
        if output_language is not None
        else not bool(_CJK_CHAR_RE.search(stripped))
    )
    resolved_limit = (
        limit
        if limit is not None
        else (_SUMMARY_SHORT_MAX_CHARS_EN if is_english else _SUMMARY_SHORT_MAX_CHARS)
    )
    if len(stripped) <= resolved_limit:
        return stripped
    last_end = -1
    for match in _SENTENCE_END_RE.finditer(stripped):
        if match.end() <= resolved_limit:
            last_end = match.end()
        else:
            break
    if last_end > 0:
        return stripped[:last_end]
    window = stripped[:resolved_limit]
    if is_english and not stripped[resolved_limit].isspace():
        space_idx = window.rfind(" ")
        if space_idx >= resolved_limit // 2:
            window = window[:space_idx]
    return f"{window.rstrip('，、；：,;:. ')}…"


def normalize_summary_short(
    value: object,
    fallback_text: str,
    *,
    output_language: str | None = None,
) -> str:
    """摘要短句：模型给了就截断，没给就从主结论或首条要点派生。"""
    if isinstance(value, str) and value.strip():
        return _truncate_summary(value, output_language=output_language)
    fallback = next((line.strip() for line in fallback_text.splitlines() if line.strip()), "")
    return _truncate_summary(fallback, output_language=output_language)


def normalize_data_gaps(
    value: object,
    degraded_reasons: list[str],
    missing_sources: list[str] | None = None,
) -> list[str]:
    if value is None:
        return []
    if not isinstance(value, list):
        degraded_reasons.append("invalid_data_gaps")
        return []
    normalized = truncate_to_cap(
        [item.strip() for item in value if isinstance(item, str) and item.strip()],
        MAX_DATA_GAPS,
        "data_gaps",
    )
    # 交叉校验 data_gaps 与实际 missing_sources
    if missing_sources is not None and normalized and missing_sources:
        declared = {s.lower().strip() for s in normalized}
        actual = {s.lower().strip() for s in missing_sources}
        # 声明的 data_gaps 与实际缺失源完全不交集 → 标记降级
        if not (declared & actual):
            degraded_reasons.append("data_gaps_mismatch")
    return normalized


def extract_missing_sources(
    deterministic_analysis: DeterministicAnalysisBundle | None,
) -> list[str] | None:
    """: 从 deterministic_analysis 提取所有 missing_sources。"""
    if not deterministic_analysis:
        return None
    all_missing: list[str] = []
    for data_profile in (
        deterministic_analysis.technical_assessment.data_profile,
        deterministic_analysis.sentiment_assessment.data_profile,
    ):
        if isinstance(data_profile, Mapping):
            missing = data_profile.get("missing_sources", [])
            if isinstance(missing, list):
                all_missing.extend(item for item in missing if isinstance(item, str))
    return all_missing if all_missing else None


def normalize_evaluator_issues(value: object) -> list[EvaluatorIssue]:
    """: 解析 Evaluator 产出的 issues 数组。"""
    if not isinstance(value, list):
        return []
    results: list[EvaluatorIssue] = []
    for item in value:
        if not isinstance(item, dict):
            continue
        location = item.get("location")
        if not isinstance(location, str) or not location.strip():
            continue
        severity = item.get("severity", "warning")
        if severity not in ("error", "warning", "info"):
            severity = "warning"
        detail = item.get("detail", "")
        if not isinstance(detail, str):
            detail = ""
        elif "\ufffd" in detail:
            detail = re.sub("\ufffd+", "", detail).strip()
        issue_type = item.get("issue_type")
        if not isinstance(issue_type, str):
            issue_type = None
        results.append(
            EvaluatorIssue(
                location=location.strip(),
                severity=severity,
                detail=detail,
                issue_type=issue_type,
            )
        )
    return results


def normalize_generated_at(
    value: object, degraded_reasons: list[str], *, clock: Clock = SYSTEM_CLOCK
) -> datetime:
    if isinstance(value, str):
        with contextlib.suppress(ValueError):
            return dt_from_iso(value)
    degraded_reasons.append("invalid_generated_at")
    return clock.now()


def normalize_data_sources(payload: object, degraded_reasons: list[str]) -> list[str]:
    if not isinstance(payload, list):
        return []
    normalized: list[str] = []
    for item in payload:
        if not isinstance(item, str):
            degraded_reasons.append("invalid_data_source_item")
            continue
        candidate = item.strip()
        if candidate not in _VALID_DATA_SOURCES:
            degraded_reasons.append("invalid_data_source")
            continue
        if candidate not in normalized:
            normalized.append(candidate)
    return normalized


def normalize_score(value: object, degraded_reasons: list[str], field_name: str) -> float | None:
    if value is None:
        return None
    if not isinstance(value, (int, float)) or not 0.0 <= float(value) <= 1.0:
        degraded_reasons.append(f"invalid_{field_name}")
        return None
    return float(value)


_SENTIMENT_STATE_ALLOWED: dict[str, frozenset[str]] = {
    "leverage_regime": frozenset(get_args(LeverageRegime)),
    "crowding_state": frozenset(get_args(CrowdingState)),
    "positioning_state": frozenset(get_args(PositioningState)),
    "flow_state": frozenset(get_args(FlowState)),
}
"""四状态的合法取值，从 `models.technical` 的 Literal **派生**，不手抄——枚举加一值，
这里的门自动跟上；从枚举里删值，喂旧值会在这里落回 unknown 并降级。"""


def normalize_sentiment_states(
    value: object,
    persona: PersonaType,
    degraded_reasons: list[str],
) -> SentimentStates | None:
    """四状态的枚举校验。只有 Sentiment 角色产出；其他角色恒 None。

    缺整块 → 全 unknown + `missing_sentiment_states`；任一字段缺格或取值不在枚举内 →
    该格落回 unknown + 一次 `invalid_sentiment_states`。不猜测、不把非法值改写成"最接近"的
    合法值——校验器的职责是拒收，不是翻译。
    """
    if persona != "Sentiment":
        return None
    if value is None:
        degraded_reasons.append("missing_sentiment_states")
        return SentimentStates()
    if not isinstance(value, dict):
        degraded_reasons.append("invalid_sentiment_states")
        return SentimentStates()
    kwargs: dict[str, str] = {}
    invalid = False
    for field_name, allowed in _SENTIMENT_STATE_ALLOWED.items():
        raw = value.get(field_name)
        if isinstance(raw, str) and raw in allowed:
            kwargs[field_name] = raw
        else:
            invalid = True
    if invalid:
        degraded_reasons.append("invalid_sentiment_states")
    # 过滤后再交 pydantic：缺格落默认 unknown，非法值进不了这里。
    return SentimentStates.model_validate(kwargs)


# ---------------------------------------------------------------------------
# 内联强调标记：封闭词表 + 预算执法。
#
# 词表只有四种，全部是**左右同形的 delimiter**（换表）：`**…**` 中性加重、
# `++…++` 多头、`--…--` 空头、`!!…!!` 警示。旧表的花括号语法（`{+…+}` 那族）被
# 实机证伪：模型总把它归一成"对称包裹"的 `{+}文本{+}`（与 `**` 四处全对形成对照），
# 解析器把两端配对后渲染出 `}文本{` 残片。
#
# 三条不变量：
# - **只认闭合对**：未闭合的序列一律按字面——不计数、不剥除、不吞字符（畸形输入
# 不得损毁正文；这是换表的另一半修复，也消掉了"剥掉标记保留原文"与实际吐残片的矛盾）。
# - **内文允许含 delimiter 字符**（非贪婪 + 不跨行）：金融正文里 `-`（价格区间）、
# `+`（涨跌号）是家常便饭——"内文禁本组字符"的收紧写法会把合法标记判成字面。
# - 执法在装配边界（`report_assembler_service`）：超限剥语法、留内文，以确定性
# quality issue 上屏——样式违规不降级整段结论，但也不该无人知晓。
# ---------------------------------------------------------------------------

EMPHASIS_BOLD_PATTERN = re.compile(r"\*\*([^*\n]+)\*\*")
#: 三种语义色在单趟非重叠扫描中按从左到右顺序匹配，且要求定界符内侧紧贴非空白字符，
#: 避免英文双连字符破折号（` -- `）误触发空头标红，并与前端解析器保持完全同构。
EMPHASIS_TINT_SCAN_PATTERN = re.compile(r"(\+\+|--|!!)(?!\s)(?!\1)([^\n]*?\S|\S)\1")
_TINT_KIND_BY_DELIMITER: dict[str, str] = {
    "++": "bull",
    "--": "bear",
    "!!": "warn",
}

#: 报告级预算：加粗全文 ≤ 此数，三种语义色各 ≤ `MAX_TINT_PER_TYPE`。
MAX_BOLD_PER_REPORT = 6
#: 段级预算：每个 digest 小节（与 thesis 各算一段）加粗 ≤ 此数。
MAX_BOLD_PER_SECTION = 2
MAX_TINT_PER_TYPE = 3


def strip_emphasis_marks(text: str) -> str:
    """剥掉全部强调语法、保留内文——用于不承载强调的字段。"""
    stripped = EMPHASIS_BOLD_PATTERN.sub(r"\1", text)
    while True:
        next_text = EMPHASIS_TINT_SCAN_PATTERN.sub(r"\2", stripped)
        if next_text == stripped:
            return stripped
        stripped = next_text


def enforce_text_emphasis_budget(
    text: str,
    *,
    bold_report_left: list[int],
    bold_section_left: int,
    tint_left: dict[str, int],
) -> tuple[str, int, bool]:
    """对单段文本执行预算：保留额度内的标记，超限剥语法留内文。

    返回 (清洗后文本, 该段剩余加粗额度, 是否发生超限)。`bold_report_left` 用单元素列表
    携带报告级余量（跨段共享），`tint_left` 同理是跨段共享的三色余量。
    """
    exceeded = False
    out: list[str] = []
    cursor = 0
    section_left = bold_section_left
    for match in EMPHASIS_BOLD_PATTERN.finditer(text):
        out.append(text[cursor : match.start()])
        if bold_report_left[0] > 0 and section_left > 0:
            bold_report_left[0] -= 1
            section_left -= 1
            out.append(match.group(0))
        else:
            out.append(match.group(1))
            exceeded = True
        cursor = match.end()
    out.append(text[cursor:])
    bold_done = "".join(out)

    # 三种语义色在单趟非重叠扫描中按文本出现顺序消费共享预算。
    out = []
    cursor = 0
    for match in EMPHASIS_TINT_SCAN_PATTERN.finditer(bold_done):
        out.append(bold_done[cursor : match.start()])
        kind = _TINT_KIND_BY_DELIMITER[match.group(1)]
        if tint_left[kind] > 0:
            tint_left[kind] -= 1
            out.append(match.group(0))
        else:
            out.append(match.group(2))
            exceeded = True
        cursor = match.end()
    out.append(bold_done[cursor:])
    return "".join(out), section_left, exceeded


def enforce_final_report_emphasis(
    thesis: object,
    digest: object,
) -> tuple[object, object, bool]:
    """终稿成品的强调预算执法。

    - thesis 与四章正文（`market_structure` / `flow_and_positioning` / `ic_verdict` /
      `execution_and_risk`）：预算内的标记原样保留，超限的剥语法、留内文。预算：
      加粗全文 ≤ `MAX_BOLD_PER_REPORT` 且每段 ≤ `MAX_BOLD_PER_SECTION`（thesis 先消费
      报告级额度），三种语义色各全文 ≤ `MAX_TINT_PER_TYPE`。
    - digest 的其余键（historical_comparison_summary）：不承载强调，标记一律剥除。
    - 非字符串/非预期形状的输入原样返回。
    返回 (thesis, digest, 是否发生过超限剥除)。
    """
    bold_report_left = [MAX_BOLD_PER_REPORT]
    tint_left = {kind: MAX_TINT_PER_TYPE for kind in _TINT_KIND_BY_DELIMITER.values()}
    exceeded = False

    cleaned_thesis: object = thesis
    if isinstance(thesis, str) and thesis:
        cleaned_thesis, _, thesis_exceeded = enforce_text_emphasis_budget(
            thesis,
            bold_report_left=bold_report_left,
            bold_section_left=MAX_BOLD_PER_SECTION,
            tint_left=tint_left,
        )
        exceeded = exceeded or thesis_exceeded

    cleaned_digest: object = digest
    if isinstance(digest, dict):
        cleaned: dict[str, object] = {}
        for key, value in digest.items():
            if key in REPORT_DIGEST_CHAPTER_KEYS and isinstance(value, list):
                points: list[object] = []
                section_exceeded = False
                # 节级预算**在节内累减**：契约承诺的是"每节至多 2 处"，每条
                # 都拿一份新的 2、返回值被丢掉——一节六条各带两处加粗也能过，承诺的预算
                # 在"节"这一层就没执法。
                section_left = MAX_BOLD_PER_SECTION
                for item in value:
                    if isinstance(item, str) and item:
                        cleaned_text, section_left, item_exceeded = enforce_text_emphasis_budget(
                            item,
                            bold_report_left=bold_report_left,
                            bold_section_left=section_left,
                            tint_left=tint_left,
                        )
                        points.append(cleaned_text)
                        section_exceeded = section_exceeded or item_exceeded
                    else:
                        points.append(item)
                exceeded = exceeded or section_exceeded
                cleaned[key] = points
            elif isinstance(value, str) and value:
                cleaned[key] = strip_emphasis_marks(value)
            else:
                cleaned[key] = value
        cleaned_digest = cleaned

    return cleaned_thesis, cleaned_digest, exceeded


def normalize_winner(
    value: object,
    persona: PersonaType,
    degraded_reasons: list[str],
) -> TradeBias | None:
    if persona != "Judge":
        return None
    if value in TRADE_BIASES:
        return cast(TradeBias, value)
    degraded_reasons.append("invalid_winner")
    return None


def _candidate_has_usable_levels(candidate: ExecutionPlan) -> bool:
    return bool(
        (candidate.entry_zone or candidate.entry_price_hint)
        and (candidate.invalidation_level or candidate.stop_loss)
        and candidate.targets
        and candidate.trigger_state not in {"failed", "missed"}
    )


def normalize_selected_plan(
    value: object,
    persona: PersonaType,
    candidates: list[ExecutionPlan],
    direction: TradeBias,
    degraded_reasons: list[str],
    *,
    winner: TradeBias | None = None,
) -> str | None:
    """Judge 选的方案 id：必须是候选中具备完整有效价位且方向与裁决一致的方案。

    不选（None/空）是合法的——会进入中性观察态；选了不存在、不可执行/已失效或方向矛盾的候选才降级。
    """
    if persona != "Judge" or value is None:
        return None
    if not isinstance(value, str) or not value.strip():
        degraded_reasons.append("invalid_selected_plan")
        return None
    plan_id = value.strip()
    candidate = next((item for item in candidates if item.plan_id == plan_id), None)
    if candidate is None:
        degraded_reasons.append("selected_plan_unknown")
        return None
    if candidate.direction != direction:
        degraded_reasons.append("selected_plan_direction_mismatch")
        return None
    if winner is not None and candidate.direction != winner:
        degraded_reasons.append("selected_plan_winner_mismatch")
        return None
    if not _candidate_has_usable_levels(candidate):
        degraded_reasons.append("selected_plan_unusable")
        return None
    return plan_id
