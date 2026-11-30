"""谁能看见谁的先前发言（`_VISIBLE_PRIOR_PERSONAS`）——这条策略**零用例**。

`orchestrator.helpers.filter_prior_summaries` 是唯一执行它的地方；**"这一层收不收"也由它派生**
（`prompt_builder/persona_layers.py` 从同一张表算收件人）。所以这里钉的是真那条：
表改一格，可见面就改一格；表里写错一个人名，不会有任何人被通知。
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Final

from prophex_gateway.models.prompting import (
    _VISIBLE_PRIOR_PERSONAS,
    PersonaPopAnalysis,
    PersonaType,
    PriorPersonaSummary,
)
from prophex_gateway.services.analysis.workflow_helpers import filter_prior_summaries

GENERATED_AT: Final = datetime(2026, 8, 13, tzinfo=timezone.utc)
PERSONAS: Final[tuple[PersonaType, ...]] = (
    "Technical",
    "Sentiment",
    "Long",
    "Short",
    "Judge",
    "FinalReporter",
)


def _summaries(*personas: PersonaType) -> list[PriorPersonaSummary]:
    return [
        PriorPersonaSummary(
            persona=persona,
            analysis=PersonaPopAnalysis(direction="neutral", confidence=0.7),
            summary_short=f"{persona} 的结论",
            generated_at=GENERATED_AT,
        )
        for persona in personas
    ]


def test_the_first_two_speakers_see_nobody_elses_summary() -> None:
    """Technical 与 Sentiment 是链条最前端：表里给的是**空集**，不是"漏配"。"""
    everyone = _summaries(*PERSONAS)

    for persona in ("Technical", "Sentiment"):
        assert [item.persona for item in filter_prior_summaries(persona, everyone)] == [], persona


def test_each_later_persona_sees_exactly_its_allow_list() -> None:
    """按表逐格对，不按记忆对：**允许面之外的一概看不见，包括它自己那条**。"""
    everyone = _summaries(*PERSONAS)

    for persona, allowed in _VISIBLE_PRIOR_PERSONAS.items():
        if not allowed:
            continue
        visible = {item.persona for item in filter_prior_summaries(persona, everyone)}
        assert visible == set(allowed), f"{persona} 的可见面不等于表里那一格"


def test_the_evaluator_is_the_one_persona_that_is_not_filtered() -> None:
    """评审要看全场，所以它走的是提前 return，不参与白名单。"""
    everyone = _summaries(*PERSONAS)

    visible = [item.persona for item in filter_prior_summaries("Evaluator", everyone)]

    assert visible == list(PERSONAS)


def test_a_persona_missing_from_the_table_sees_nothing_rather_than_everything() -> None:
    """默认方向是"看不见"：新加一个角色却忘了登记可见面时，表现是它什么也看不到（会被发现），
    而不是它看到了所有人的发言（不会被发现）。"""
    assert filter_prior_summaries("BrandNewPersona", _summaries(*PERSONAS)) == []


def test_no_summary_means_no_work_and_no_invented_list() -> None:
    assert filter_prior_summaries("Judge", []) == []


def test_the_table_only_names_personas_that_have_a_row_of_their_own() -> None:
    """允许面里出现一个不存在的角色名是**静默**的：那一格永远匹配不上，谁也看不见它。"""
    for persona, allowed in _VISIBLE_PRIOR_PERSONAS.items():
        unknown = set(allowed) - set(_VISIBLE_PRIOR_PERSONAS)
        assert not unknown, f"{persona} 的允许面里有没登记的角色：{sorted(unknown)}"
