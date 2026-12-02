"""报告装配用例的共用夹具：一份只带 `normalized_payload` 的终稿结果 + 一次装配。

装配层读的就是 `normalized_payload`（其余字段走 `model_construct` 缺省）。两册用例
（画布建议的形状、正文的收敛解析）都从同一份夹具拼载荷——写在两处就会各漂各的。
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Literal

from prophex_gateway.models.prompting import (
    DeterministicAnalysisBundle,
    PersonaExecutionResult,
    PersonaPop,
    PersonaPopAnalysis,
    PopValidationResult,
)
from prophex_gateway.models.reports import AnalysisReport
from prophex_gateway.models.technical import DerivativeMarketContext, TechnicalFacts
from prophex_gateway.services.report.report_assembler_service import ReportAssemblerService


def final_result(
    payload: dict[str, object],
    *,
    direction: Literal["long", "short", "neutral"] = "long",
    confidence: float = 0.6,
    degraded_reason: str | None = None,
) -> PersonaExecutionResult:
    return PersonaExecutionResult.model_construct(
        persona="FinalReporter",
        validation=PopValidationResult(
            pop=PersonaPop(
                persona="FinalReporter",
                analysis=PersonaPopAnalysis(direction=direction, confidence=confidence),
                generated_at=datetime(2026, 10, 12, tzinfo=timezone.utc),
            ),
            degraded_reason=degraded_reason,
        ),
        normalized_payload=payload,
    )


def assemble_report(
    payload: dict[str, object],
    *,
    task_id: str = "task_report_assembly",
    deterministic_analysis: DeterministicAnalysisBundle | None = None,
    derivatives_context: DerivativeMarketContext | None = None,
    technical_facts: TechnicalFacts | None = None,
    final: PersonaExecutionResult | None = None,
    reference_report_id: str | None = None,
    live_price: str | None = None,
    live_price_at: datetime | None = None,
    output_language: str = "zh-CN",
) -> AnalysisReport:
    """跑一次真实装配：载荷 → `AnalysisReport`（不含编排，直接调装配服务）。"""
    return ReportAssemblerService().assemble(
        task_id=task_id,
        symbol="BTCUSDT",
        status="completed",
        persona_results=[final or final_result(payload)],
        deterministic_analysis=deterministic_analysis,
        derivatives_context=derivatives_context,
        technical_facts=technical_facts,
        reference_report_id=reference_report_id,
        output_language=output_language,
        live_price=live_price,
        live_price_at=live_price_at,
    )
