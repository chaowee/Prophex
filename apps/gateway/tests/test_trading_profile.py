"""交易偏好退役后只剩**默认单笔风险**。

这里验四件事：

1. 旧载荷里的判断侧三项（`setups` / `entry_trigger` / `divergence_lowers_conviction`）
   被当成退役键丢弃、风险照常解析——退役不该把整段设置打成"读不出来"；
2. 风险的 `(0, 100]` 判据仍在写入口；
3. 报告不再有 `trading_profile` 字段；旧报告带着它照旧读得出来（外层 `extra="ignore"`）；
4. 提示词里不再有"交易偏好"层（`PromptBuildRequest` 没有这个字段）。
"""

from __future__ import annotations

import pytest
from _canvas_prompt_sample import _derivatives, _deterministic, _snapshot, _technical_facts
from pydantic import ValidationError

from prophex_gateway.models.prompting import PromptBuildRequest
from prophex_gateway.models.reports import AnalysisReport
from prophex_gateway.models.settings import TradingProfileSettings
from prophex_gateway.models.tasks import TaskCreateRequest, WorkflowConfig
from prophex_gateway.services.prompt_builder.prompt_builder_service import PromptBuilderService


def test_retired_judgment_fields_are_dropped_and_the_risk_survives() -> None:
    profile = TradingProfileSettings.model_validate(
        {
            "setups": ["range_lower_pullback"],
            "entry_trigger": "touch",
            "divergence_lowers_conviction": False,
            "risk_per_trade_percent": "2.5",
        }
    )

    assert profile.risk_per_trade_percent == "2.5"
    assert profile.model_dump() == {"risk_per_trade_percent": "2.5"}


def test_the_risk_stays_inside_the_write_boundary() -> None:
    for bad in ("", "0", "101", "abc"):
        with pytest.raises(ValidationError):
            TradingProfileSettings.model_validate({"risk_per_trade_percent": bad})

    assert (
        TradingProfileSettings.model_validate(
            {"risk_per_trade_percent": "0.1"}
        ).risk_per_trade_percent
        == "0.1"
    )


def test_an_old_report_with_a_trading_profile_still_loads() -> None:
    """旧报告的回显字段已退役；它不该再让整份报告读不出来，也不再出现在载荷里。"""
    report = AnalysisReport.model_validate(
        {
            "report_id": "rpt_old",
            "task_id": "task_old",
            "symbol": "BTCUSDT",
            "status": "completed",
            "trading_profile": {
                "setups": ["range_lower_pullback"],
                "entry_trigger": "touch",
                "divergence_lowers_conviction": True,
                "risk_per_trade_percent": "5",
            },
        }
    )

    assert report.report_id == "rpt_old"
    assert "trading_profile" not in report.model_dump()


def test_the_prompt_has_no_trading_profile_layer() -> None:
    request = PromptBuildRequest(
        persona="Technical",
        output_language="zh-CN",
        task=TaskCreateRequest(symbol="BTCUSDT", workflow=WorkflowConfig(core_steps=["technical"])),
        snapshot=_snapshot(),
        technical_facts=_technical_facts(),
        deterministic_analysis=_deterministic(),
        derivatives_context=_derivatives(),
        risk_per_trade="2",
    )

    prompt = PromptBuilderService().build(request).full_prompt

    assert "=== 交易偏好 ===" not in prompt
    assert "=== TRADING PREFERENCES ===" not in prompt
