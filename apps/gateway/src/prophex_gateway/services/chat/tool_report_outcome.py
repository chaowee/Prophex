"""Chat `get_report_outcome` 工具实现。"""

from __future__ import annotations

import json
from datetime import datetime
from typing import Any

from prophex_gateway.models.chat import ChatToolOutcome
from prophex_gateway.services.chat.contracts import ChatReportOutcomeReader, ChatReportReader
from prophex_gateway.services.chat.tool_kline import require_str


def _json_default(value: object) -> object:
    if isinstance(value, datetime):
        return value.isoformat()
    return str(value)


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
        return ChatToolOutcome(
            content=json.dumps(
                {"code": "report_not_found", "message": f"没有报告 {report_id}"},
                ensure_ascii=False,
            ),
            is_error=True,
        )
    if report_outcome_service is None:
        return ChatToolOutcome(
            content=json.dumps(
                {"code": "outcome_unavailable", "message": "事后核验服务未就绪"},
                ensure_ascii=False,
            ),
            is_error=True,
        )
    outcome = report_outcome_service.evaluate(report)
    return ChatToolOutcome(
        content=json.dumps(
            outcome.model_dump(mode="json"), ensure_ascii=False, default=_json_default
        ),
        meta={"source": "report_outcome", "status": outcome.status},
    )
