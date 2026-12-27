"""Chat `get_report_outcome` 工具实现。"""

from __future__ import annotations

from typing import Any

from prophex_gateway.models.chat import ChatToolOutcome
from prophex_gateway.services.chat.contracts import ChatReportOutcomeReader, ChatReportReader
from prophex_gateway.services.chat.tool_kline import require_str
from prophex_gateway.services.chat.tool_outcome import error_outcome, ok_outcome


def read_report_outcome_tool(
    args: dict[str, Any],
    *,
    report_service: ChatReportReader,
    report_outcome_service: ChatReportOutcomeReader | None,
) -> ChatToolOutcome:
    report_id = require_str(args, "report_id")
    try:
        report = report_service.get(report_id)
    except KeyError:
        return error_outcome("report_not_found", params={"report_id": report_id})
    if report_outcome_service is None:
        return error_outcome("outcome_unavailable", params={})
    outcome = report_outcome_service.evaluate(report)
    return ok_outcome(
        outcome.model_dump(mode="json"),
        meta={"source": "report_outcome", "status": outcome.status},
    )
