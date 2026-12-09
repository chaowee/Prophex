"""指令里**当作数据块点名**的名字，必须能被 evidence 侧认出。

实测那次回归：英文技术面描述里写着 "…in reference_timeframe_summaries"，
而那个名字在同一轮里被移出了证据集合——模型照指令引用它，整条 key point 被判
`invalid_key_point_evidence`（`pop_normalizer.normalize_key_points`），进而降级。
这与 那次"提示词教模型写一种引用、校验器读的是字面"是同一形状：
**指令与校验器各说一套名字，而它们之间没有任何断言。**

判据是**机械的**，不手抄清单：指令文本里凡是以 `in <snake_case>` 或「例如 / e.g. <名字>」
的形状被点名的标识符，要么本身可引用、要么登记在 `_INSTRUCTION_SUBFIELDS` 里（它们是块
**内部**的键，靠父块引用）。新写一个名字进指令，就必须在这里做一个决定。
"""

from __future__ import annotations

import re

from prophex_gateway.services.prompt_builder.output_contract import build_output_contract
from prophex_gateway.services.prompt_builder.pop_normalizer import evidence_references_known_source
from prophex_gateway.services.prompt_builder.templates import (
    _DATA_DISCIPLINE,
    _DEFAULT_USER_INSTRUCTION,
    _PERSONA_DESCRIPTIONS,
)

#: 指令里点名、但**本身不必可引用**的名字：它们是某个块**内部**的键，模型引用时会带上父块名
#: （`trend_context.ema12`、`market_facts.price_action`），父块名可引用就够了。
_INSTRUCTION_SUBFIELDS: frozenset[str] = frozenset(
    {
        "trend_context",
        "momentum_indicators",
        "price_action",
        "volume_profile",
        "data_profile",
        "data_gaps",
        # `analysis.key_points`：四状态判定判据要求把证据引用写进 key_points，
        # 模型引用时会带上父块名（`analysis.key_points`）。
        "key_points",
        # 四状态判据还教模型"`output in sentiment_states`"——它是**角色自己的输出字段**
        # （`PersonaPop` 上的键），不是某个输入块：模型引用它时带的是自己的父键名。
        # 把证据匹配从子串收紧成词边界之后，这个名字才第一次被这条提取器抓出来
        # （此前它靠"名字里含 sentiment"蒙混过闸）。
        "sentiment_states",
        # `report_digest` 是 FinalReporter 的输出正文块，
        # `historical_comparison_summary` 住在它里面；模型引用时带父键名。
        "report_digest",
        # `cited_asset_ids` 是 persona 自己的输出字段（`analysis.cited_asset_ids`），
        # 不是输入块；模型引用画布资产时带的是 `chart_content` 父块名。
        "cited_asset_ids",
        # `bull_fatal_flaw` / `bear_fatal_flaw` 是 Judge 角色自身的输出字段（`PersonaPop` 键），
        # 用于强制裁决双向硬伤并随 `prior_summaries` / `post_judge_ruling` 透传，不是独立输入块名。
        "bull_fatal_flaw",
        "bear_fatal_flaw",
    }
)

#: `in <snake_case>`：英文指令点块名的形状。要求带下划线，否则英文散文里的每个单词都会被抓进来。
_IN_BLOCK = re.compile(r"\bin ([a-z][a-z0-9]*_[a-z0-9_]+)")
#: 「例如 / e.g.」后面那串示例名——陈旧的名字最容易出现在这里。
_EXAMPLES = re.compile(r"(?:例如|e\.g\.)\s*([^\n。）)]+)")


def _instruction_texts() -> list[str]:
    """全部指令文本：分角色描述 + 数据纪律 + 用户指令兜底 + **每个角色的输出契约**。

    契约也算指令：它里面的规则原句直接给模型看（"写字段路径或数据块名（例如 …）"），
    在那里出现一个陈旧的名字，效果与角色描述里出现一样。
    """
    texts: list[str] = []
    for by_persona in _PERSONA_DESCRIPTIONS.values():
        texts.extend(by_persona.values())
    texts.extend(_DATA_DISCIPLINE.values())
    texts.extend(_DEFAULT_USER_INSTRUCTION.values())
    for persona in (
        "Technical",
        "Sentiment",
        "Long",
        "Short",
        "Judge",
        "FinalReporter",
        "Evaluator",
    ):
        for language in ("zh-CN", "en-US"):
            texts.append(build_output_contract(persona, language))
    return texts


def _named_blocks() -> set[str]:
    found: set[str] = set()
    for text in _instruction_texts():
        found.update(_IN_BLOCK.findall(text))
        for chunk in _EXAMPLES.findall(text):
            # 示例串里也夹着普通散文（"e.g. when support and resistance…"），所以只取**像标识符**的
            # 那些：带下划线的 snake_case，或大驼峰（`Technical.sections[1]` 那种）。
            found.update(re.findall(r"[a-z][a-z0-9]*_[a-z0-9_]+|[A-Z][a-z]+", chunk))
    return found


def test_every_block_the_instructions_point_at_is_recognizable() -> None:
    unaccounted = sorted(
        name
        for name in _named_blocks()
        if not evidence_references_known_source(name) and name not in _INSTRUCTION_SUBFIELDS
    )

    assert not unaccounted, (
        "指令点名了既不可引用、也没登记为块内字段的名字："
        f"{unaccounted}。要么把它改成 prompt 里真正的块名，要么在 `_INSTRUCTION_SUBFIELDS` "
        "登记并说明它住在哪个块里。"
    )


def test_the_name_this_regression_was_about_is_the_rendered_one() -> None:
    """那条真的踩过的名字：`reference_timeframe_summaries` 不是渲染名，不该出现在指令里。

    它在 `PromptBuildResult` 上是字段名，而 prompt 里那一层的名字是
    `technical_reference_timeframes`——指令必须说模型看得见的那个。
    """
    for text in _instruction_texts():
        assert "reference_timeframe_summaries" not in text
    assert evidence_references_known_source("technical_reference_timeframes")


def test_the_extraction_actually_finds_the_names_it_claims_to() -> None:
    """反向确认这条用例不是空转：它至少抓得到那几个真名字。

    抽取规则一旦退化（例如正则改错），上面两条会在"什么都没抓到"的状态下恒绿——
    这一条钉的是抽取器本身。
    """
    found = _named_blocks()

    assert {"technical_reference_timeframes", "structured_levels"} <= found
    assert "trend_context" in found


#: 四状态判据教模型"在 key_points 里引用证据键"，键名写在 `(evidence: …)` 括号里——
#: 抽取器只认 `in <name>` 与「例如」，这一形在它的盲区里。
_RUBRIC_EVIDENCE = re.compile(r"证据：([^）]+)|evidence: ([^)]+)")


def test_every_evidence_key_the_rubric_names_is_citable() -> None:
    """判据点名的证据键必须过闸：此前一个都不认——照契约引用反被判降级（"说了真话却被判降级"）。"""
    from prophex_gateway.services.market.market_sentiment import (
        SENTIMENT_STATES_RUBRIC_EN,
        SENTIMENT_STATES_RUBRIC_ZH,
    )

    names: set[str] = set()
    for rubric in (SENTIMENT_STATES_RUBRIC_EN, SENTIMENT_STATES_RUBRIC_ZH):
        for match in _RUBRIC_EVIDENCE.finditer(rubric):
            chunk = match.group(1) or match.group(2) or ""
            names.update(re.findall(r"[a-z][a-z0-9]*_[a-z0-9_]+", chunk))

    assert names, "抽取器对不上了：判据里的证据键一个都没抓到，这条正在空转"
    unaccounted = sorted(name for name in names if not evidence_references_known_source(name))
    assert not unaccounted, (
        f"判据教模型引用这些键，而证据白名单不认：{unaccounted}——"
        "照契约引用会被判 invalid_key_point_evidence 降级。"
    )


def test_junk_that_merely_contains_a_persona_name_no_longer_passes() -> None:
    """匹配口径是**词边界**上的完整名字：子串匹配时 `along the way` 靠"含 long"过闸。"""
    assert not evidence_references_known_source("along the way")
    assert not evidence_references_known_source("this is shorter prose")
    assert not evidence_references_known_source("随便写一句没有来源的话")
    assert evidence_references_known_source("market_facts.price_action")
    assert evidence_references_known_source("taker_buy_sell_ratio_1h 窗口分位")
