"""侧栏「方向」必须来自真实报告，而不是硬编码的"观察"。

背景：`market_symbol_service` 曾在三处写死 `direction="watch"`，于是侧栏对任何
已完成的交易对都显示「观察 · HH:MM」——那是系统从未得出的结论（报告可能偏多/偏空）。
这些用例锁定"接线真实方向 + 无方向性结论时不冒充"。
"""

from __future__ import annotations

from datetime import datetime, timezone
from types import SimpleNamespace
from typing import cast

from prophex_gateway.models.market import MarketSymbolListItem
from prophex_gateway.services.market.market_symbol_service import MarketSymbolService
from prophex_gateway.services.report.report_service import ReportService

_NOW = datetime(2026, 9, 12, 3, 0, tzinfo=timezone.utc)


def _service(*, report_direction: str | None, has_report: bool = True) -> MarketSymbolService:
    class Tasks:
        def get_symbol_status(self, symbol: str) -> str:
            return "idle"

    report = (
        SimpleNamespace(
            updated_at=_NOW,
            summary=SimpleNamespace(direction=report_direction)
            if report_direction is not None
            else None,
        )
        if has_report
        else None
    )

    class Reports:
        def latest_for_symbol(self, symbol: str, statuses: set[str] | None = None) -> object:
            return report

    return MarketSymbolService(
        log_service=None,
        task_service=Tasks(),
        report_service=cast(ReportService, Reports()),
        source_state=lambda: "live",
        read_snapshot=lambda: None,
        last_live_refresh_at=lambda: _NOW,
    )


def _item() -> MarketSymbolListItem:
    return MarketSymbolListItem(
        symbol="BTCUSDT",
        price="100",
        change_24h="0.00%",
        analysis_status="idle",
        direction=None,
        last_conclusion_at=None,
        data_source="live",
        market_available=True,
        status_message=None,
        status_code=None,
    )


def test_completed_report_exposes_its_real_direction() -> None:
    service = _service(report_direction="long")

    resolved = service._with_runtime_status(_item())

    assert resolved.analysis_status == "ready"
    assert resolved.direction == "long", "侧栏必须显示报告的真实方向"


def test_neutral_report_does_not_claim_a_direction() -> None:
    service = _service(report_direction="neutral")

    resolved = service._with_runtime_status(_item())

    assert resolved.analysis_status == "ready"
    assert resolved.direction is None, "无方向性结论时必须留空，不能冒充'观察'"


def test_unmappable_direction_text_is_left_empty_rather_than_guessed() -> None:
    service = _service(report_direction="看多")

    resolved = service._with_runtime_status(_item())

    assert resolved.direction is None


def test_symbol_without_report_has_no_direction() -> None:
    service = _service(report_direction=None, has_report=False)

    resolved = service._with_runtime_status(_item())

    assert resolved.analysis_status == "idle"
    assert resolved.direction is None
