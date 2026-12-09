"""提示词的**体积账**与**停止原因/用量**的透传。

两件事同住一个文件，因为它们是同一条纪律的两半：**一次分析花在哪、有没有顶到上限，
必须留下痕迹**。此前 `finish_reason` 与 `usage` 被丢在解析边界上，而提示词体积只有
注释说它重要——表现是"输出被截断"与"模型输出坏了"在日志里长得一样，
而提示词在悄悄长大时没有任何地方会响。
"""

from __future__ import annotations

from prophex_gateway.json_types import JSONObject
from prophex_gateway.services.infra.provider_persona_stream import (
    _finish_reason,
    _token_usage,
)
from prophex_gateway.services.infra.provider_registry_service import CompletionResult
from prophex_gateway.services.prompt_builder.prompt_size import (
    PROMPT_SIZE_BUDGET_CHARS,
    exceeds_budget,
    largest_layers,
    layer_sizes,
)


def test_layer_sizes_split_on_headings_and_ignore_the_head() -> None:
    prompt = '头部两行\n第二行\n=== 市场事实 ===\n{"a": 1}\n=== 执行方案 ===\n{}'

    sizes = layer_sizes(prompt)

    assert set(sizes) == {"=== 市场事实 ===", "=== 执行方案 ==="}
    # 头部（标题之前那两行）不进任何一层：它不是层，量它只会让"最大的一层"看起来是它。
    assert sum(sizes.values()) < len(prompt)
    assert sizes["=== 市场事实 ==="] == len("=== 市场事实 ===\n") + len('{"a": 1}\n')


def test_largest_layers_are_ordered_and_capped() -> None:
    # 用**真标题**：这一格只按 `ZH_SECTION_HEADINGS` 里的标题切段，编一个假标题会让它
    # 什么都量不到（那正是"量不出来"与"没有这一层"分不清的那一类错）。
    from prophex_gateway.services.prompt_builder.zh_role_contracts import ZH_SECTION_HEADINGS

    keys = ["market_facts", "execution_plans", "technical_appendix", "prior_summaries"]
    prompt = "\n".join(
        f"{ZH_SECTION_HEADINGS[key]}\n" + "x" * (index * 10)
        for index, key in enumerate(keys, start=1)
    )

    biggest = largest_layers(prompt, limit=3)

    assert [name for name, _ in biggest] == [
        ZH_SECTION_HEADINGS["prior_summaries"],
        ZH_SECTION_HEADINGS["technical_appendix"],
        ZH_SECTION_HEADINGS["execution_plans"],
    ]


def test_layer_sizes_splits_english_section_headings() -> None:
    from prophex_gateway.services.prompt_builder.templates import _SECTION_HEADINGS

    en_headings = _SECTION_HEADINGS["en-US"]
    keys = ["market_facts", "execution_plans", "technical_appendix"]
    prompt = "Intro line\n" + "\n".join(
        f"{en_headings[key]}\n" + "y" * (index * 15) for index, key in enumerate(keys, start=1)
    )

    sizes = layer_sizes(prompt)
    assert set(sizes) == {en_headings[key] for key in keys}
    biggest = largest_layers(prompt, limit=2)
    assert [name for name, _ in biggest] == [
        en_headings["technical_appendix"],
        en_headings["execution_plans"],
    ]


def test_the_budget_is_a_ceiling_that_only_goes_down() -> None:
    """预算的**唯一落点**。单份结构化 JSON 渲染下上限收紧为 200,000 字符。

    它不拦任何东西：超了只告警。所以这条钉的是"数值本身"而不是行为——
    一个随手抬上去的预算等于没有预算。
    """
    assert PROMPT_SIZE_BUDGET_CHARS == 200_000
    assert not exceeds_budget("x" * PROMPT_SIZE_BUDGET_CHARS)
    assert exceeds_budget("x" * (PROMPT_SIZE_BUDGET_CHARS + 1))


def test_finish_reason_and_usage_are_read_from_the_same_response() -> None:
    assert _finish_reason({"finish_reason": "length"}) == "length"
    assert _finish_reason({"finish_reason": ""}) is None
    assert _finish_reason({}) is None

    assert _token_usage({"prompt_tokens": 12, "completion_tokens": 34}) == {
        "prompt_tokens": 12,
        "completion_tokens": 34,
    }
    # 非整数与布尔值不进账：账本只收数得上来的数（`True` 是 `int` 的子类，得单独挡）。
    assert _token_usage({"prompt_tokens": "12", "cached": True}) is None
    assert _token_usage(None) is None


def test_a_completion_carries_all_three_pieces() -> None:
    usage: JSONObject = {"prompt_tokens": 7}
    result = CompletionResult(content="{}", finish_reason="stop", usage=usage)

    assert result.content == "{}"
    assert result.finish_reason == "stop"
    assert result.usage == usage
    # 默认值也要说得出"不知道"：上游没给就是 None，不编一个 0。
    assert CompletionResult(content="{}").finish_reason is None
    assert CompletionResult(content="{}").usage is None
