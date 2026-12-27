"""会话层研究/持仓管理工具与上下文压缩保留规则单测（100% 离线）。"""

from __future__ import annotations

import json
from datetime import UTC, datetime
from typing import Literal

from prophex_gateway.contracts.generated import (
    AnalogPresetId,
    PositionActionKind,
)
from prophex_gateway.models.research import (
    DeribitOptionWallSnapshot,
    HistoricalAnalogSummary,
    MacroRegimeSnapshot,
    MarketBreadthSummary,
    PositionActionSimulation,
    ReportOutcomeAggregate,
    ReportReviewBucketStats,
    ReportToNowDiff,
    SessionFlowSummary,
    VolumeProfileSummary,
)
from prophex_gateway.services.chat.compaction_prompts import _SUMMARY_INSTRUCTIONS
from prophex_gateway.services.chat.contracts import ChatResearchFactsReader, ToolRunBudget
from prophex_gateway.services.chat.tool_research import build_research_tool_handlers
from prophex_gateway.services.research_facts.position_simulator import simulate_position_action


class _FakeResearchFacts:
    def diff_report_to_now(self, report_id: str, *, language: str = "zh-CN") -> ReportToNowDiff:
        if report_id == "missing":
            raise KeyError(report_id)
        now = datetime(2026, 6, 1, 12, 0, tzinfo=UTC)
        return ReportToNowDiff(
            report_id=report_id,
            symbol="BTCUSDT",
            timeframe="4h",
            report_created_at=now,
            as_of=now,
            report_direction="long",
            report_price="64000",
            current_price="66500",
            price_change_pct=3.91,
            outcome_status="entered_open",
        )

    def simulate_position_action(
        self,
        *,
        symbol: str,
        direction: Literal["long", "short"],
        action: PositionActionKind,
        entry_price: object,
        position_size: object,
        new_stop_loss: object,
        current_price: object = None,
        initial_stop_loss: object = None,
        target_price: object = None,
        reduce_pct: object = None,
        reduce_price: object = None,
        add_size: object = None,
        add_price: object = None,
        account_capital: object = None,
        max_risk_pct: object = None,
        language: str = "zh-CN",
    ) -> PositionActionSimulation:
        return simulate_position_action(
            symbol=symbol,
            direction=direction,
            action=action,
            entry_price=entry_price,
            position_size=position_size,
            current_price=current_price or "66000",
            new_stop_loss=new_stop_loss,
            initial_stop_loss=initial_stop_loss,
            target_price=target_price,
            reduce_pct=reduce_pct,
            reduce_price=reduce_price,
            add_size=add_size,
            add_price=add_price,
            account_capital=account_capital,
            max_risk_pct=max_risk_pct,
            language=language,
        )

    def volume_profile(
        self, symbol: str, *, lookback_days: int = 180, bucket_count: int = 36
    ) -> VolumeProfileSummary:
        return VolumeProfileSummary(
            symbol=symbol,
            timeframe="1d",
            lookback_days=lookback_days,
            bars_scanned=180,
            status="ok",
            poc_price=64500.0,
        )

    def session_flow(
        self, symbol: str, *, lookback_days: int = 30, language: str = "zh-CN"
    ) -> SessionFlowSummary:
        return SessionFlowSummary(
            symbol=symbol,
            timeframe="1h",
            lookback_days=lookback_days,
            bars_scanned=720,
            status="ok",
            dominant_session="us",
        )

    def historical_analogs(
        self,
        symbol: str,
        *,
        preset: AnalogPresetId = "extreme_oversold_volume",
        threshold: float | None = None,
        language: str = "zh-CN",
    ) -> HistoricalAnalogSummary:
        return HistoricalAnalogSummary(
            symbol=symbol,
            preset=preset,
            rule_description="RSI oversold + high volume",
            status="ok",
            history_days_covered=900,
            sample_count=12,
        )

    def option_wall(self, symbol: str = "BTCUSDT") -> DeribitOptionWallSnapshot:
        return DeribitOptionWallSnapshot(
            currency="BTC", status="ok", total_call_oi=3000.0, total_put_oi=2000.0
        )

    def market_breadth(
        self, *, top_n: int = 50, force: bool = False, language: str = "zh-CN"
    ) -> MarketBreadthSummary:
        return MarketBreadthSummary(status="ok", universe_size=top_n, advancing_pct=62.0)

    def macro_regime(self, *, language: str = "zh-CN") -> MacroRegimeSnapshot:
        return MacroRegimeSnapshot(
            as_of=datetime(2026, 6, 1, tzinfo=UTC),
            regime="crypto_independent",
            pressure="tailwind",
            summary="宏观顺风",
        )

    def report_review_aggregate(
        self, *, symbol: str | None = None, limit: int = 50
    ) -> ReportOutcomeAggregate:
        return ReportOutcomeAggregate(
            as_of=datetime(2026, 6, 1, tzinfo=UTC),
            total_reports=8,
            overall=ReportReviewBucketStats(
                bucket="overall",
                total=8,
                evaluated=6,
                triggered=4,
                wins=3,
                losses=1,
                missed=1,
                ambiguous=0,
            ),
        )


def test_all_five_research_chat_tools_execute_read_only() -> None:
    facts: ChatResearchFactsReader = _FakeResearchFacts()
    handlers = build_research_tool_handlers(facts=facts, language_resolver=lambda: "zh-CN")
    budget = ToolRunBudget()
    assert set(handlers) == {
        "diff_report_to_now",
        "simulate_position_action",
        "get_symbol_research_stats",
        "scan_market_breadth",
        "get_macro_and_review_summary",
    }

    diff_res = handlers["diff_report_to_now"]({"report_id": "rpt_1"}, budget)
    assert diff_res.is_error is False
    diff_data = json.loads(diff_res.content)
    assert diff_data["outcome_status"] == "entered_open"
    assert diff_data["symbol"] == "BTCUSDT"

    missing_res = handlers["diff_report_to_now"]({"report_id": "missing"}, budget)
    assert missing_res.is_error is True
    assert json.loads(missing_res.content)["code"] == "report_not_found"

    sim_res = handlers["simulate_position_action"](
        {
            "symbol": "BTCUSDT",
            "direction": "long",
            "action": "move_stop",
            "entry_price": "60000",
            "position_size": "0.5",
            "current_price": "66000",
            "new_stop_loss": "62000",
        },
        budget,
    )
    assert sim_res.is_error is False
    sim_data = json.loads(sim_res.content)
    assert sim_data["stop_in_profit"] is True
    assert sim_data["combined_worst_case_pnl"] == "1000.00"

    stats_res = handlers["get_symbol_research_stats"](
        {
            "symbol": "BTCUSDT",
            "analyses": ["volume_profile", "session_flow", "historical_analogs"],
        },
        budget,
    )
    assert stats_res.is_error is False
    stats_data = json.loads(stats_res.content)
    assert stats_data["symbol"] == "BTCUSDT"
    assert "volume_profile" in stats_data and "historical_analogs" in stats_data

    breadth_res = handlers["scan_market_breadth"]({"top_n": 30}, budget)
    assert breadth_res.is_error is False
    breadth_data = json.loads(breadth_res.content)
    assert breadth_data["status"] == "ok"
    assert breadth_data["universe_size"] == 30

    macro_res = handlers["get_macro_and_review_summary"](
        {"include_macro": True, "include_report_review": True}, budget
    )
    assert macro_res.is_error is False
    macro_data = json.loads(macro_res.content)
    assert "macro_regime" in macro_data and "report_review" in macro_data


def test_compaction_prompt_preserves_open_position_facts_in_both_languages() -> None:
    zh = _SUMMARY_INSTRUCTIONS["zh-CN"]
    en = _SUMMARY_INSTRUCTIONS["en-US"]
    assert "持仓" in zh and "止损" in zh and "丢弃旧止损" in zh
    assert "open-position" in en.lower() and "superseded" in en.lower()


def test_chat_loads_and_formats_strategic_research_reference() -> None:
    from prophex_gateway.models.research import (
        ResearchDocument,
        ResearchEvidenceCard,
        ResearchSection,
    )
    from prophex_gateway.services.chat.formatting import (
        format_reference_context_block,
        format_reference_report_title,
    )
    from prophex_gateway.services.chat.tool_research import load_strategic_research_reference

    now = datetime(2026, 6, 1, 12, 0, tzinfo=UTC)
    sample_doc = ResearchDocument(
        research_id="res_chat_ref_1",
        lens="panoramic_macro",
        symbol=None,
        title="全球美元抽水下的筹码真空",
        question="全维战略评估",
        executive_summary="以防守为主，等二探确认。",
        sections=[
            ResearchSection(section_id="s1", heading="宏观水龙头", body="- 实际利率维持高位")
        ],
        evidence_cards=[
            ResearchEvidenceCard(
                card_id="ev_vp",
                kind="volume_profile",
                title="长周期筹码",
                summary="POC 63,363",
                facts=["核心筹码峰 POC：63,363"],
                chart_data={"buckets": [{"price_mid": 60000}] * 32},
            )
        ],
        created_at=now,
        updated_at=now,
    )

    class _FakeDocReader:
        def get_document(self, research_id: str) -> ResearchDocument:
            if research_id != sample_doc.research_id:
                raise KeyError(research_id)
            return sample_doc

    payload = load_strategic_research_reference(_FakeDocReader(), "res_chat_ref_1")
    assert payload["report_kind"] == "strategic_research"
    assert payload["unavailable_reason"] is None
    # 剔除冗长图表分桶，保留精简物证 facts
    inputs = payload["inputs"]
    assert isinstance(inputs, list) and len(inputs) == 1
    assert "chart_data" not in inputs[0]
    assert inputs[0]["facts"] == ["核心筹码峰 POC：63,363"]

    assert (
        format_reference_report_title(payload["report"], "zh-CN")
        == "战略研报 · 全球美元抽水下的筹码真空"
    )
    assert (
        format_reference_report_title(payload["report"], "en-US")
        == "Strategic Memo · 全球美元抽水下的筹码真空"
    )
    ctx_zh = format_reference_context_block(payload, language="zh-CN")
    assert "【引用战略研报 res_chat_ref_1（研报正文与确定性物证快照）】" in ctx_zh
    assert "以防守为主" in ctx_zh

    missing = load_strategic_research_reference(_FakeDocReader(), "res_missing")
    assert missing["report"] is None and missing["unavailable_reason"] == "missing"
