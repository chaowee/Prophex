"""输出契约里那些"说了就得算数"的规则行。

这一册钉的是**契约文本与代码同源**：模式里的必填标注从形状表派生、写作口径（条数/数字写法/
上游缺失哨兵）两语言各一份且与常量同源、摘要列表的上限从常量渲染、以及那些已经死掉的
键名与指引不许回到提示词里。
"""

from __future__ import annotations

from prophex_gateway.contracts.generated import DIGEST_UNCOVERED_SENTINEL
from prophex_gateway.models.reports import REPORT_DIGEST_CHAPTER_KEYS
from prophex_gateway.services.prompt_builder.output_contract import build_output_contract
from prophex_gateway.services.prompt_builder.pop_normalizer import (
    MAX_DATA_GAPS,
    MAX_KEY_POINTS,
    MAX_RISKS,
)
from prophex_gateway.services.prompt_builder.templates import (
    _PERSONA_DESCRIPTIONS,
    _ROLE_DECISION_BOUNDARIES,
)
from prophex_gateway.services.settings.prompt_templates import _PROMPT_TEMPLATE_SPECS_EN
from prophex_gateway.services.settings.prompt_templates_zh import PROMPT_TEMPLATE_SPECS_ZH


def test_final_reporter_schema_declares_four_causal_chapters_and_omits_dual_track_fields() -> None:
    """终稿契约声明四章因果结构，且不声明已移除的事实列表与画布建议块。"""
    for language in ("zh-CN", "en-US"):
        text = build_output_contract("FinalReporter", language)
        for chapter in REPORT_DIGEST_CHAPTER_KEYS:
            assert f'"{chapter}"' in text
        assert '"report_facts"' not in text
        assert '"chart_suggestions"' not in text


def test_the_writing_rules_hold_in_both_languages() -> None:
    """条数、数字写法、哨兵与 UUID 禁令在双语契约中同源对齐。"""
    zh = build_output_contract("FinalReporter", "zh-CN")
    en = build_output_contract("FinalReporter", "en-US")

    assert "2–4 条因果完整的买方论断" in zh and "700–1300 字" in zh
    assert "2-4 causal buy-side points" in en and "450-850 words" in en
    assert "四舍五入" in zh and "rounding" in en.lower()
    assert DIGEST_UNCOVERED_SENTINEL in zh and DIGEST_UNCOVERED_SENTINEL in en
    assert f"`{DIGEST_UNCOVERED_SENTINEL}`" in zh and f"`{DIGEST_UNCOVERED_SENTINEL}`" in en
    assert "report_summary_thesis 与四章正文只写本次分析" in zh
    assert "historical_comparison_summary" in zh
    assert "report_summary_thesis and the four chapters describe this analysis only" in en
    assert "historical_comparison_summary" in en
    assert "UUID" in zh and "UUID" in en
    assert "2–4 条因果完整的买方论断" not in build_output_contract("Technical", "zh-CN")


def test_the_final_reporter_instruction_keeps_comparisons_in_the_digest() -> None:
    """默认用户指令把历史对比钉在 digest 段，不能鼓励写进结论。"""
    for group in (_PROMPT_TEMPLATE_SPECS_EN, PROMPT_TEMPLATE_SPECS_ZH):
        template = next(item for item in group if item["template_id"] == "finalreporter")
        text = str(template["default_template"])
        assert "historical_comparison_summary" in text
    zh = str(
        next(item for item in PROMPT_TEMPLATE_SPECS_ZH if item["template_id"] == "finalreporter")[
            "default_template"
        ]
    )
    assert "不要写进结论" in zh


def test_the_judge_no_longer_picks_a_target() -> None:
    """Judge 只选方案，目标角色由系统按 TP1/TP2/runner 确定。

    这一格一旦回到契约里，模型会开始输出一个系统不再消费的 `selected_target`，
    而报告里真正执行的目标仍是 TP1——两边说的不是同一件事。
    """
    for language in ("zh-CN", "en-US"):
        text = build_output_contract("Judge", language)
        assert "selected_plan" in text
        # 规则行可以**点名禁止** selected_target；模式里不能再声明这一格。
        assert '"selected_target":' not in text
        for personas in _PERSONA_DESCRIPTIONS.values():
            assert "selected_target" not in str(personas.get("Judge", ""))


def test_the_summary_list_caps_are_rendered_from_the_constants() -> None:
    for language, expected in (
        (
            "zh-CN",
            f"key_points ≤ {MAX_KEY_POINTS}、risks ≤ {MAX_RISKS}、data_gaps ≤ {MAX_DATA_GAPS}",
        ),
        (
            "en-US",
            f"key_points ≤ {MAX_KEY_POINTS}, risks ≤ {MAX_RISKS}, data_gaps ≤ {MAX_DATA_GAPS}",
        ),
    ):
        text = build_output_contract("Technical", language)
        assert expected in text, "上限必须从常量渲染（模型写得下，才谈得上不截断）"


def _all_instruction_texts() -> list[str]:
    texts: list[str] = []
    # 两张表都是 {persona: {语言: 文本}}，要展平到文本这一层再拼。
    for by_language in _PERSONA_DESCRIPTIONS.values():
        texts.extend(by_language.values())
    for by_language in _ROLE_DECISION_BOUNDARIES.values():
        texts.extend(by_language.values())
    for group in (_PROMPT_TEMPLATE_SPECS_EN, PROMPT_TEMPLATE_SPECS_ZH):
        for item in group:
            texts.append(str(item.get("description", "")))
            texts.append(str(item.get("default_template", "")))
    for persona in ("Technical", "Sentiment", "FinalReporter", "Evaluator"):
        for language in ("zh-CN", "en-US"):
            texts.append(build_output_contract(persona, language))
    return texts


def test_dead_keys_and_dead_guidance_stay_out_of_the_instructions() -> None:
    """死键名与死指引不许回到提示词里：`downgrade_notes`/`repair_points` 没人读、
    首跑那次的"draft report context"那一层并不存在。"""
    joined = "\n".join(_all_instruction_texts())

    assert "downgrade_notes" not in joined
    assert "repair_points" not in joined
    assert "repair_suggestions" in joined
    assert "draft report context" not in joined.lower()
    # 英文模板里那串旧节名（八节里漏了 uncertainty）也不许回来。
    assert (
        "structure, sentiment, debate, verdict, execution, next_step, risk, data_gap)" not in joined
    )
