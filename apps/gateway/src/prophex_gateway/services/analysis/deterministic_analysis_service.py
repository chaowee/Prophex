from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Any

from prophex_gateway.models.prompting import (
    DeterministicAnalysisBundle,
    SentimentAssessmentBlock,
    TechnicalAssessmentBlock,
)
from prophex_gateway.models.reports import ExecutionPlans, SegmentContext, StructuredLevels
from prophex_gateway.models.technical import (
    DerivativeMarketContext,
    MarketAnalysisSnapshot,
    TechnicalFacts,
)
from prophex_gateway.services.deterministic.assessments import (
    sentiment_assessment,
    technical_assessment,
)
from prophex_gateway.services.deterministic.plan_family import execution_plans
from prophex_gateway.services.deterministic.plan_levels import structured_levels
from prophex_gateway.services.deterministic.plan_map import attach_default_plan_map
from prophex_gateway.services.deterministic.segment_context import build_segment_context
from prophex_gateway.services.deterministic.trend_readings import build_market_regime_summary
from prophex_gateway.services.infra.clock import Clock


class DeterministicAnalysisService:
    def __init__(self, *, clock: Clock | None = None) -> None:
        self._clock = clock

    @staticmethod
    def build_market_regime_summary(analysis: DeterministicAnalysisBundle) -> dict[str, Any]:
        return build_market_regime_summary(analysis)

    def compute(
        self,
        *,
        snapshot: MarketAnalysisSnapshot,
        technical_facts: TechnicalFacts,
        derivatives_context: DerivativeMarketContext,
        reference_snapshots: list[MarketAnalysisSnapshot] | None = None,
        reference_technical_facts: list[TechnicalFacts] | None = None,
        objective_snapshot: MarketAnalysisSnapshot | None = None,
        objective_technical_facts: TechnicalFacts | None = None,
        objective_timeframe: str | None = None,
        chart_content: Sequence[Mapping[str, Any]] = (),
        geometry_readouts: Sequence[Mapping[str, Any]] = (),
        recognized_structures: Sequence[Mapping[str, object]] = (),
        output_language: str = "zh-CN",
    ) -> DeterministicAnalysisBundle:
        reference_snapshots = reference_snapshots or []
        reference_technical_facts = reference_technical_facts or []

        technical_assessment = self._technical_assessment(
            snapshot=snapshot,
            technical_facts=technical_facts,
            reference_technical_facts=reference_technical_facts,
            reference_snapshots=reference_snapshots,
        )
        sentiment_assessment = self._sentiment_assessment(derivatives_context=derivatives_context)
        execution_plans = self._execution_plans(
            technical_facts=technical_facts,
            technical_assessment=technical_assessment,
            sentiment_assessment=sentiment_assessment,
            snapshot=snapshot,
            reference_snapshots=reference_snapshots,
            chart_content=chart_content,
            geometry_readouts=geometry_readouts,
            recognized_structures=recognized_structures,
            output_language=output_language,
        )
        # 默认方案的 TP1/TP2/runner 在结构化价位之前挂上：prompt、报告与仓位读同一份
        # Judge 选了别的方案时，`apply_plan_selection` 会按同一套规则重算。
        execution_plans = attach_default_plan_map(
            execution_plans,
            snapshot=snapshot,
            technical_facts=technical_facts,
            technical_assessment=technical_assessment,
            sentiment_assessment=sentiment_assessment,
            reference_snapshots=reference_snapshots,
            objective_snapshot=objective_snapshot,
            objective_technical_facts=objective_technical_facts,
            objective_timeframe=objective_timeframe,
            recognized_structures=recognized_structures,
        )
        structured_levels = self._structured_levels(
            technical_facts,
            execution_plans,
            trend_bias=technical_assessment.trend_bias,
            output_language=output_language,
        )
        segment_context = self._segment_context(
            technical_facts=technical_facts,
            snapshot=snapshot,
            reference_snapshots=reference_snapshots,
        )

        # 背离与方案方向相反时的那条**分歧提示**不在这里记：它连同另两条结构判据一起，
        # 由 `helpers.execution_plans` 记进 `contradictions`（那是"哪些方案真被采纳"
        # 之后才知道的事，而这里还没选出方案）。为什么是提示而不是票：背离的语义天然是
        # "降低执行强度、提高确认门槛"（"这波上涨的动能不如上一波"），不是"该做空"。
        # 实测也支持这个边界——给 `momentum_bias` 加第四票在那一次仍是 2:1 偏多，
        # 加票不翻方向，只让方向锚多一个不可解释的输入。

        return DeterministicAnalysisBundle(
            technical_assessment=technical_assessment,
            sentiment_assessment=sentiment_assessment,
            structured_levels=structured_levels,
            execution_plans=execution_plans,
            segment_context=segment_context,
        )

    def _technical_assessment(
        self,
        *,
        snapshot: MarketAnalysisSnapshot,
        technical_facts: TechnicalFacts,
        reference_technical_facts: list[TechnicalFacts],
        reference_snapshots: list[MarketAnalysisSnapshot] | None = None,
    ) -> TechnicalAssessmentBlock:
        return technical_assessment(
            snapshot=snapshot,
            technical_facts=technical_facts,
            reference_technical_facts=reference_technical_facts,
            reference_snapshots=reference_snapshots,
            clock=self._clock,
        )

    def _sentiment_assessment(
        self, *, derivatives_context: DerivativeMarketContext
    ) -> SentimentAssessmentBlock:
        return sentiment_assessment(derivatives_context=derivatives_context, clock=self._clock)

    @staticmethod
    def _structured_levels(
        technical_facts: TechnicalFacts,
        execution_plans: ExecutionPlans | None = None,
        *,
        trend_bias: str = "neutral",
        output_language: str = "zh-CN",
    ) -> StructuredLevels:
        return structured_levels(
            technical_facts,
            execution_plans,
            trend_bias=trend_bias,
            output_language=output_language,
        )

    @staticmethod
    def _segment_context(
        *,
        technical_facts: TechnicalFacts,
        snapshot: MarketAnalysisSnapshot,
        reference_snapshots: list[MarketAnalysisSnapshot],
    ) -> SegmentContext:
        return build_segment_context(
            technical_facts=technical_facts,
            snapshot=snapshot,
            reference_snapshots=reference_snapshots,
        )

    @staticmethod
    def _execution_plans(
        *,
        technical_facts: TechnicalFacts,
        technical_assessment: TechnicalAssessmentBlock,
        sentiment_assessment: SentimentAssessmentBlock,
        snapshot: MarketAnalysisSnapshot | None = None,
        reference_snapshots: list[MarketAnalysisSnapshot] | None = None,
        chart_content: Sequence[Mapping[str, Any]] = (),
        geometry_readouts: Sequence[Mapping[str, Any]] = (),
        recognized_structures: Sequence[Mapping[str, object]] = (),
        output_language: str = "zh-CN",
    ) -> ExecutionPlans:
        return execution_plans(
            technical_facts=technical_facts,
            technical_assessment=technical_assessment,
            sentiment_assessment=sentiment_assessment,
            snapshot=snapshot,
            reference_snapshots=reference_snapshots or [],
            chart_content=chart_content,
            geometry_readouts=geometry_readouts,
            recognized_structures=recognized_structures,
            output_language=output_language,
        )
