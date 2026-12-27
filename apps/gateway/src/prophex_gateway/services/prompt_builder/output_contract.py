"""输出合约的纯函数（按角色受众与消费边界输出精简 JSON 模式与硬规则）。

`_PERSONA_OUTPUT_CONTRACT_UPDATES` 与角色模板同源（`prompt_builder/templates`）：
- 前序分析与辩论角色（`Technical / Sentiment / Long / Short / Judge`）输出紧凑高密度的结构化观点（`analysis` + `summary_short`）；
- `FinalReporter` 直接输出终稿核心论点与四章战术正文（`report_summary_thesis` + 四章 `report_digest`）；
- `Evaluator` 直接输出纯质量审计字段。
"""

from __future__ import annotations

import json
from typing import Any

from prophex_gateway.contracts.generated import (
    DIGEST_UNCOVERED_SENTINEL,
)
from prophex_gateway.localization import normalize_output_language
from prophex_gateway.services.prompt_builder.persona_layers import (
    citable_sources,
    citable_sources_in,
)
from prophex_gateway.services.prompt_builder.pop_normalizer import (
    MAX_DATA_GAPS,
    MAX_KEY_POINTS,
    MAX_RISKS,
)
from prophex_gateway.services.prompt_builder.templates import (
    _PERSONA_OUTPUT_CONTRACT_UPDATES,
    DIGEST_SECTION_SHAPE_EN,
    DIGEST_SECTION_SHAPE_ZH,
)


def judge_plan_rules(persona: str, is_english: bool) -> list[str]:
    """Judge 的方案选择规则：只能从候选里挑，或果断置空。"""
    if persona != "Judge":
        return []
    if is_english:
        return [
            "Choose at most one execution plan from execution_plans.candidates by copying its "
            "plan_id into selected_plan; set winner to neutral and selected_plan to null when none "
            "fits (especially when price sits mid-box or at exhausted support/resistance without "
            "asymmetric R/R). Do not invent or adjust prices.",
            "selected_plan must match the direction you put in analysis.direction and winner; an "
            "unknown id or direction mismatch is rejected by the system.",
            "Target roles (TP1/TP2/runner) are determined by the system from the management "
            "timeframe, the objective timeframe and the wide ladder. Do not output selected_target.",
            "Each candidate's target_refs says where each target comes from; weigh POC wall "
            "friction (target_crosses_poc) and live_price vs entry_price_hint R/R erosion "
            "(current_rr / current_grade) when comparing candidates.",
            "A breakout-retest or failure-reversal candidate reports trigger_state: only triggered "
            "means the condition has been confirmed; waiting, failed and missed are not filled trades.",
            "You must explicitly fill bull_fatal_flaw (the single most fatal flaw or falsification risk "
            "of the long thesis) and bear_fatal_flaw (the single most fatal flaw or falsification risk "
            "of the short thesis) in concise, natural English without empty filler.",
        ]
    return [
        "从 execution_plans.candidates 里最多选一套执行方案，把它的 plan_id 原样写进 "
        "selected_plan；当价格处于箱体中轴或贴近极端支撑/阻力而缺乏不对称赔率时，果断将 winner 设为 "
        "neutral 且 selected_plan 置 null。不得另编或改动价位。",
        "selected_plan 的方向必须与 analysis.direction 及 winner 一致；未知 id 或方向不符会被系统拒绝。",
        "目标角色（TP1/TP2/runner）由系统按管理周期、目标周期与宽阶梯确定；不要输出 selected_target。",
        "每张候选的 target_refs 说明每一档目标来源；遴选时重点核查是否横亘突出 POC 筹码阻挡"
        "（target_crosses_poc），以及实时价 live_price 相对参考入场价是否已侵蚀真实盈亏比"
        "（current_rr / current_grade）。",
        "突破回抽/失败反转候选带 trigger_state：只有 triggered 表示条件已确认，waiting、failed、"
        "missed 都不是已成交的单。",
        "必须填写 bull_fatal_flaw（多头论证最致命的单一硬伤或证伪风险）与 bear_fatal_flaw"
        "（空头论证最致命的单一硬伤或证伪风险），使用冷峻克制的自然中文直指要害，不得留空或敷衍。",
    ]


def report_writing_rules(persona: str, is_english: bool) -> list[str]:
    """终稿正文的四章买方写作口径：条数、因果嵌数、去套话、不复读、哨兵词。"""
    if persona != "FinalReporter":
        return []
    if is_english:
        return [
            f"report_digest: {DIGEST_SECTION_SHAPE_EN} Keep the four chapters around 450-850 "
            "words in total — not an outline and not an indicator glossary; each item is a complete "
            "causal buy-side argument.",
            "Zero-fluff buy-side prose: ban empty filler transitions ('It is worth noting', 'Overall', "
            "'In conclusion') and ban repeating the same conclusion across chapters. Each chapter "
            "answers strictly its own question (01 market_structure: box coordinates & volume terrain -> "
            "02 flow_and_positioning: derivatives positioning & spot-perp flow -> 03 ic_verdict: bull/bear "
            "clash & IC ruling -> 04 execution_and_risk: playbook, sizing, invalidation & tail risk), "
            "embedding exact figures inside causal chains.",
            "Respect execution_plans.ruling_state (and post_judge_ruling when present, which supersedes "
            "the pre-Judge candidate state in execution_plans): when ruling_state is resting_watch or standby "
            "(selected_plan is null), state plainly that immediate execution is vetoed and frame any "
            "resting candidate strictly as a right-side conditional watch order rather than an active fill.",
            "Every number in the user-facing prose must be findable in a supplied field. Rounding to "
            "a readable precision is not a new number (prices and ratios at most 2 decimals; smaller "
            "quantities such as funding rates or premium index keep their significant digits, never "
            "0.00) — a number with no source field must not appear.",
            f"When a digest chapter has no upstream basis, write exactly `{DIGEST_UNCOVERED_SENTINEL}` "
            "as that chapter's line — do not leave the chapter empty and do not invent content.",
            "report_summary_thesis and the four chapters describe this analysis only. Any comparison "
            "with the referenced report belongs strictly in report_digest.historical_comparison_summary; "
            "when no reference_context block is supplied, historical_comparison_summary must be null "
            "(never treat current-run upstream persona differences as a historical comparison).",
        ]
    return [
        f"report_digest：{DIGEST_SECTION_SHAPE_ZH}四章合计约 700–1300 字；不是提纲、不是指标术语表。",
        "冷峻买方文风：严禁空洞公关腔与过渡套话（禁用“值得注意的是”“需要指出的是”“总体而言”"
        "“综上所述”），严禁同一结论在跨章之间换词复读。四章严守职责边界（market_structure 盘面结构与筹码地形 → "
        "flow_and_positioning 衍生品仓位与期现资金流 → ic_verdict 多空交锋与终审取舍 → "
        "execution_and_risk 执行剧本、仓位风控与证伪边界），每条论断将关键数值嵌入因果链。",
        "严格遵循 execution_plans.ruling_state（若存在 post_judge_ruling，则以终审定型裁决覆盖"
        "前文初始候选状态）：当 ruling_state 为 resting_watch 或 standby"
        "（selected_plan 为 null）时，必须如实写明终审置空立即执行单，右侧预案仅作挂单观察条件，不得冒充已激活建仓方案。",
        "正文里出现的每个数字都必须能在给定字段里找到——四舍五入到可读精度不算新数"
        "（价格与比率最多两位小数；资金费率、溢价指数这类小量保留有效数字，不要写成 0.00），"
        "字段里找不到来源的数不许出现。",
        f"某一章上游没有依据时，那一章就写 `{DIGEST_UNCOVERED_SENTINEL}` 这一个词"
        "（界面会把它念成「本节上游未覆盖。」）——不许留空，也不许为它编内容。",
        "report_summary_thesis 与四章正文只写本次分析；与引用报告的比较（验证、延续、失效、变化）"
        "只写进 report_digest.historical_comparison_summary，不得把历史报告结论写成本次发现；"
        "若本次输入未提供 reference_context 历史参考块，historical_comparison_summary 必须填 null，"
        "严禁拿同一次运行里的上游分歧或参考价/现价口径差异冒充历史对比。",
    ]


def output_shape_rules(persona: str, is_english: bool) -> list[str]:
    """按角色实际拥有的列表字段输出硬上限说明。"""
    if persona == "Evaluator":
        return []
    if persona == "FinalReporter":
        if is_english:
            return [
                f"Hard cap on data_gaps: data_gaps ≤ {MAX_DATA_GAPS}; items beyond the cap are truncated.",
            ]
        return [
            f"数据缺口硬上限：data_gaps ≤ {MAX_DATA_GAPS}；超出上限的部分会被系统截断。",
        ]
    caps = f"key_points ≤ {MAX_KEY_POINTS}, risks ≤ {MAX_RISKS}, data_gaps ≤ {MAX_DATA_GAPS}"
    if is_english:
        return [
            f"Hard caps on summary lists: {caps}; items beyond a cap are truncated by the system.",
        ]
    return [
        f"摘要列表的硬上限：key_points ≤ {MAX_KEY_POINTS}、risks ≤ {MAX_RISKS}、"
        f"data_gaps ≤ {MAX_DATA_GAPS}；超出上限的部分会被系统截断。"
    ]


def _build_schema_for_persona(
    persona: str, present_layers: frozenset[str] | set[str] | None
) -> dict[str, Any]:
    sources = default_data_sources_for_persona(persona, present_layers)
    has_canvas_layer = persona not in {"Sentiment", "Evaluator"} and (
        present_layers is None or "chart_content" in present_layers
    )
    if persona == "FinalReporter":
        final_updates = dict(_PERSONA_OUTPUT_CONTRACT_UPDATES["FinalReporter"])
        digest_schema = dict(final_updates.get("report_digest", {}))
        if present_layers is not None and "reference_context" not in present_layers:
            digest_schema.pop("historical_comparison_summary", None)
        final_updates["report_digest"] = digest_schema
        final_analysis: dict[str, Any] = {
            "direction": "long|short|neutral",
            "confidence": 0.0,
        }
        if has_canvas_layer:
            final_analysis["cited_asset_ids"] = ["string"]
        return {
            "persona": "FinalReporter",
            "analysis": final_analysis,
            **final_updates,
            "data_sources_used": sources,
            "data_gaps": ["string"],
            "generated_at": "ISO-8601 datetime",
        }

    if persona == "Evaluator":
        return {
            "persona": "Evaluator",
            **_PERSONA_OUTPUT_CONTRACT_UPDATES["Evaluator"],
            "data_sources_used": sources,
            "data_gaps": ["string"],
            "generated_at": "ISO-8601 datetime",
        }

    analysis_schema: dict[str, Any] = {
        "direction": "long|short|neutral",
        "confidence": 0.0,
        "key_points": [{"point": "string", "evidence": "string", "weight": 0.0}],
        "risks": ["string"],
    }
    if has_canvas_layer:
        analysis_schema["cited_asset_ids"] = ["string"]
    common: dict[str, Any] = {
        "persona": persona,
        "analysis": analysis_schema,
        "summary_short": "string",
        "data_sources_used": sources,
        "data_gaps": ["string"],
        "generated_at": "ISO-8601 datetime",
    }
    common.update(_PERSONA_OUTPUT_CONTRACT_UPDATES.get(persona, {}))
    return common


def _common_rules(persona: str, is_english: bool) -> list[str]:
    has_evidence_points = persona not in {"FinalReporter", "Evaluator"}
    has_canvas = persona not in {"Sentiment", "Evaluator"}
    if is_english:
        rules = [
            "Return exactly one valid JSON object; do not append Markdown or extra text.",
        ]
        if has_evidence_points:
            rules.extend(
                [
                    "Every evidence item must cite a supplied system field, known block, or upstream persona id: "
                    "write the exact field path or block name (e.g. structured_levels., execution_plans., "
                    "market_facts., prior_persona_summaries) without paraphrasing or inventing block names; "
                    "naming an indicator and a value alone does not count as a citation.",
                    "All user-facing text must be natural, concise buy-side English: conclusions, key points, risks "
                    "and summaries must never contain internal field names, enum values, raw asset_id UUIDs, or "
                    "candidate ids — those belong strictly in evidence and cited_asset_ids.",
                ]
            )
        else:
            rules.append(
                "All user-facing text must be natural, concise buy-side English without internal field names, "
                "enum literals, or raw asset_id UUIDs (except exact field paths inside Evaluator issue locations)."
            )
        rules.extend(
            [
                "Only when a field is truly absent, null, empty, or the request failed may it be written "
                "into data_gaps.",
                "Do not invent entry, stop, target, or other price levels that the system does not supply.",
            ]
        )
        if has_canvas:
            rules.extend(
                [
                    "When referring to a user-drawn layer in chart_content inside user-facing prose, describe it "
                    "naturally by tool kind, anchor price, or user note (never print raw asset_id UUIDs in prose); "
                    "distinguish user-drawn chart_content from system-scanned recognized_structures.",
                    "Record every used chart_content asset in cited_asset_ids (asset_id must be copied verbatim "
                    "into cited_asset_ids and evidence when applicable); do not list unused assets.",
                ]
            )
        return rules

    rules = [
        "只返回一个合法 JSON 对象；不得附加 Markdown 或额外文字。",
    ]
    if has_evidence_points:
        rules.extend(
            [
                "每个 evidence 必须引用系统输入字段、已知数据块或上游 persona 标识：写字段路径或数据块名"
                "（例如 structured_levels.、execution_plans.、market_facts.、prior_persona_summaries），"
                "只写指标名与数值不算引用。",
                "面向用户的文字一律使用自然、专业的中文（行文冷峻克制、零套话）：结论、要点、风险与摘要里"
                "严禁出现内部字段名、枚举值、裸 asset_id UUID 或候选 id——机器标识只允许出现在 evidence 与 "
                "cited_asset_ids 里，且不许把 evidence 改写成纯中文的值列表。",
            ]
        )
    else:
        rules.append(
            "面向用户的文字一律使用自然、专业的中文（行文冷峻克制、零套话），严禁暴露内部字段名、"
            "枚举字面量或裸 asset_id UUID（Evaluator 的 issues.location 字段路径定位除外）。"
        )
    rules.extend(
        [
            "只有字段真实缺失、为 null、为空或请求失败时，才可以写入 data_gaps。",
            "不得编造系统未提供的入场、止损、目标或其他价格水平。",
        ]
    )
    if has_canvas:
        rules.extend(
            [
                "正文中提到 chart_content 里的用户手画图层时，一律用自然可读名称（如「用户手绘 65,156.48 水平线」或带备注名称）指代，"
                "严禁在正文中打印裸 asset_id UUID；务必区分用户手绘的 chart_content 与系统客观扫描的 recognized_structures。",
                "cited_asset_ids 只列你实际用到的 chart_content 资产（asset_id 必须照抄原样供台账核对）；未使用的不列。",
            ]
        )
    return rules


def build_output_contract(
    persona: str, output_language: str, present_layers: frozenset[str] | set[str] | None = None
) -> str:
    """这个角色的输出契约文本。"""
    is_english = normalize_output_language(output_language) == "en-US"
    schema = _build_schema_for_persona(persona, present_layers)
    heading = "Rules" if is_english else "规则"
    schema_label = "JSON Schema" if is_english else "JSON 模式"
    rules = [
        *_common_rules(persona, is_english),
        *output_shape_rules(persona, is_english),
        *judge_plan_rules(persona, is_english),
        *report_writing_rules(persona, is_english),
    ]
    return (
        f"{heading}:\n"
        + "\n".join(f"- {rule}" for rule in rules)
        + f"\n\n{schema_label}:\n{json.dumps(schema, ensure_ascii=False, indent=2)}"
    )


def default_data_sources_for_persona(
    persona: str, present_layers: frozenset[str] | set[str] | None = None
) -> list[str]:
    """这个角色可以声明哪些来源——从 `persona_layers` 派生。"""
    if present_layers is None:
        return list(citable_sources(persona))
    return list(citable_sources_in(persona, present_layers))
