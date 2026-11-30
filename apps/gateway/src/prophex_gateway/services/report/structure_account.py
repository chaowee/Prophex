"""图表内容账：图上手画资产的条数。

它只做计数，不重算任何判据：输入是 `canvas_context.chart_content_payloads` 的产物。
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Any

from prophex_gateway.models.report_provenance import ReportChartContentAccount


def build_chart_content_account(
    content: Sequence[Mapping[str, Any]],
) -> ReportChartContentAccount:
    return ReportChartContentAccount(total=len(content))
