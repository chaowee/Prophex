"""数据缺口对齐不能把"没读到"折叠成"没有缺口"。

`reconcile_sentiment_validation` 用子串匹配把"这个字段其实有值"的缺口删掉，
而那些标签互相是前缀：`sentiment_appendix.open_interest` ⊂
`sentiment_appendix.open_interest_change_pct`。于是 OI 水平有值时，
"OI 变化率没读到"这条真缺口会被连带删除——报告里从此看不见一个真实的数据洞。
"""

from __future__ import annotations

from types import SimpleNamespace
from typing import cast

from prophex_gateway.models.prompting import PopValidationResult, PromptBuildResult
from prophex_gateway.services.analysis.workflow_helpers import reconcile_sentiment_validation


def _reconcile(gaps: list[str], *, open_interest: str | None, oi_change: str | None) -> list[str]:
    validation = SimpleNamespace(pop=SimpleNamespace(data_gaps=list(gaps)))
    prompt = SimpleNamespace(
        sentiment_facts=SimpleNamespace(
            funding_rate=None,
            funding_rate_change_bps=None,
            open_interest=open_interest,
            open_interest_change_pct=oi_change,
            global_long_short_ratio=None,
            taker_buy_sell_ratio=None,
            mark_price=None,
            index_price=None,
        )
    )
    result = reconcile_sentiment_validation(
        cast(PopValidationResult, validation), cast(PromptBuildResult, prompt)
    )
    return list(cast(SimpleNamespace, result).pop.data_gaps)


def test_a_missing_derivative_change_survives_its_available_level() -> None:
    gaps = ["sentiment_appendix.open_interest_change_pct 未读到"]

    kept = _reconcile(gaps, open_interest="42100", oi_change=None)

    assert kept == gaps, "OI 水平有值不能顺手把变化率的缺口删掉——那是两条不同的读结果"


def test_a_field_that_is_actually_present_still_has_its_gap_removed() -> None:
    # 反方向：判据不能退化成"什么都不删"，否则字段明明有值仍报告缺口。
    kept = _reconcile(
        ["sentiment_appendix.open_interest 未读到"], open_interest="42100", oi_change="1.2"
    )

    assert kept == []
