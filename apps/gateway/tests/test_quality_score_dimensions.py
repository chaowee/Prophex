"""报告里的质量分维度不许把"没评估"写成 0 分。

`PersonaPop.consistency` / `data_accuracy` / `actionability` 的声明是 `float | None = None`，
None 就是"这一维没评"；而 `QualityScore.dimensions` 是 `dict[str, int]`，值域 0–100——
**0 是这三维的最低分**，不是"没测"。`compute_quality_score` 过去写 `int((pop.consistency or 0) * 100)`，
于是 Evaluator 只给了总分时，报告里存下的是"一致性 0/100、可操作性 0/100"这样一个模型从没给出的结论
（同一函数在 `overall_score is None` 时整体返回 None，说明"没评估"在这里本来就有表示法）。

此前这条路径**零测试**：`compute_quality_score` 在网关测试树里从没被调用过。
"""

from datetime import datetime, timezone
from types import SimpleNamespace
from typing import cast

from prophex_gateway.models.prompting import (
    PersonaExecutionResult,
    PersonaPop,
    PersonaPopAnalysis,
    PopValidationResult,
)
from prophex_gateway.models.reports import QualityScore
from prophex_gateway.services.analysis.pop_validator_service import PopValidatorService

_GENERATED_AT = datetime(2026, 9, 21, tzinfo=timezone.utc)


def _evaluator_pop(
    *,
    overall_score: float | None,
    consistency: float | None,
    data_accuracy: float | None,
    actionability: float | None,
) -> PersonaPop:
    return PersonaPop(
        persona="Evaluator",
        analysis=PersonaPopAnalysis(direction="long", confidence=0.6),
        generated_at=_GENERATED_AT,
        overall_score=overall_score,
        consistency=consistency,
        data_accuracy=data_accuracy,
        actionability=actionability,
    )


def _score(pop: PersonaPop) -> QualityScore:
    result = PopValidatorService().compute_quality_score(
        cast(
            "list[PersonaExecutionResult]",
            [
                SimpleNamespace(
                    persona="Evaluator",
                    validation=PopValidationResult(pop=pop),
                )
            ],
        )
    )
    assert result is not None
    return result


def test_an_unscored_dimension_is_not_stored_as_a_zero() -> None:
    score = _score(
        _evaluator_pop(
            overall_score=0.72,
            consistency=None,
            data_accuracy=0.5,
            actionability=None,
        )
    )

    assert score.overall == 72
    assert score.dimensions == {"data_accuracy": 50}
    assert "consistency" not in score.dimensions
    assert "actionability" not in score.dimensions


def test_a_real_zero_stays_in_the_report() -> None:
    # 反方向对照：判据必须是 None，不是"分数低"——否则上面那条靠"什么都不写"就能变绿。
    score = _score(
        _evaluator_pop(
            overall_score=0.72,
            consistency=0.0,
            data_accuracy=0.5,
            actionability=0.0,
        )
    )

    assert score.dimensions == {"consistency": 0, "data_accuracy": 50, "actionability": 0}


def test_no_dimension_scored_at_all_yields_no_dimensions() -> None:
    # 空表是 `QualityScore.dimensions` 声明的默认，而三个 0 是一份很差的报告。
    score = _score(
        _evaluator_pop(overall_score=0.9, consistency=None, data_accuracy=None, actionability=None)
    )

    assert score.overall == 90
    assert score.dimensions == {}
