"""把一次分析的共享输入定形成 `ReportInputSnapshot`。

只组合 `request` / `AnalysisExecutionContext` / `AnalysisReport`，不读库、不生成 prompt；
提示词和快照共用 `prompt_builder.payloads` 的块构造，避免第三份拼装。
"""

from __future__ import annotations

from prophex_gateway.models.prompting import AnalysisExecutionContext
from prophex_gateway.models.report_inputs import ReportInputSnapshot
from prophex_gateway.models.reports import AnalysisReport
from prophex_gateway.models.tasks import TaskCreateRequest
from prophex_gateway.services.prompt_builder import payloads


def build_report_input_snapshot(
    request: TaskCreateRequest,
    context: AnalysisExecutionContext,
    report: AnalysisReport,
) -> ReportInputSnapshot:
    """保存报告那一刻的共享输入；不包含完整 K 线、prompt、回包或 prior 摘要。"""
    as_of = context.snapshot.candles[-1].ts if context.snapshot.candles else None
    return ReportInputSnapshot(
        report_id=report.report_id,
        task_id=report.task_id,
        symbol=report.symbol,
        output_language=request.output_language,
        captured_at=report.updated_at,
        as_of=as_of,
        timeframe=request.timeframe,
        reference_timeframes=list(request.reference_timeframes),
        objective_timeframe=request.objective_timeframe,
        workflow=request.workflow.model_copy(deep=True),
        reference_report_id=request.reference_report_id,
        position_inputs=(
            request.position_inputs.model_copy(deep=True)
            if request.position_inputs is not None
            else None
        ),
        risk_per_trade=context.risk_per_trade,
        chart_content=list(context.chart_content),
        fibonacci_readouts=list(context.fibonacci_readouts),
        geometry_readouts=list(context.geometry_readouts),
        market_facts=payloads.market_facts(
            context.snapshot,
            context.backgrounds,
            getattr(context, "recognized_structures", ()),
        ),
        technical_facts=payloads.technical_appendix(context.technical_facts),
        reference_timeframe_summaries=payloads.reference_summaries(
            context.reference_snapshots, context.reference_technical_facts
        ),
        deterministic_analysis=context.deterministic_analysis.model_copy(deep=True),
        market_regime_summary=(
            dict(context.market_regime_summary)
            if context.market_regime_summary is not None
            else None
        ),
        reference_card=(
            context.reference_card.model_copy(deep=True)
            if context.reference_card is not None
            else None
        ),
    )
