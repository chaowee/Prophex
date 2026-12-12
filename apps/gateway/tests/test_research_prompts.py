"""战略研报提示词与行内强调清洗规则测试。"""

from __future__ import annotations

from prophex_gateway.models.research import ResearchComparisonRow, ResearchSection
from prophex_gateway.services.research.research_prompts import (
    build_synthesis_prompt,
    enforce_research_document_emphasis,
)


def test_enforce_research_document_emphasis_unwraps_backticks_around_markers() -> None:
    _, summary, sections, rows, counter = enforce_research_document_emphasis(
        title="`--标题去标--`",
        executive_summary="BTC 现价 `--低于 200 日均线 32.8%--`，但 `!!二次回踩率 92.3%!!`。",
        sections=[
            ResearchSection(
                section_id="s1",
                heading="周期基率",
                body="- 长周期：`++90 日胜率 69.2%++`；保留普通代码 `EMA20`。",
            )
        ],
        comparison_table=[
            ResearchComparisonRow(
                subject="BTC",
                stage="中继",
                key_levels="40,000",
                stance="`--不追中段--`",
            )
        ],
        counter_evidence=["`**反证要点**`"],
    )
    assert summary == "BTC 现价 --低于 200 日均线 32.8%--，但 !!二次回踩率 92.3%!!。"
    assert "++90 日胜率 69.2%++" in sections[0].body
    assert "`++90" not in sections[0].body
    assert "`EMA20`" in sections[0].body
    assert rows[0].stance == "--不追中段--"
    assert counter == ["**反证要点**"]


def test_synthesis_prompt_forbids_wrapping_emphasis_markers_in_backticks() -> None:
    zh_prompt = build_synthesis_prompt(
        lens="panoramic_macro",
        symbol=None,
        question="评估流动性",
        evidence_cards=[],
        web_snippets=[],
        language="zh-CN",
    )
    en_prompt = build_synthesis_prompt(
        lens="panoramic_macro",
        symbol=None,
        question="Assess liquidity",
        evidence_cards=[],
        web_snippets=[],
        language="en-US",
    )
    assert "`--…--`" not in zh_prompt
    assert "`!!…!!`" not in zh_prompt
    assert "反引号" in zh_prompt
    assert "`--…--`" not in en_prompt
    assert "never wrap these markers in backticks" in en_prompt
