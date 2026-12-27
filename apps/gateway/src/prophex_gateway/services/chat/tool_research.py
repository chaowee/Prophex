"""Chat 持仓管理与确定性研究只读工具实现。"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any, cast

from prophex_gateway.contracts.generated import (
    TRADE_DIRECTION_VALUES,
    AnalogPresetId,
    PositionActionKind,
    TradeDirection,
)
from prophex_gateway.models.chart_objects import normalize_chart_symbol
from prophex_gateway.models.chat import ChatToolOutcome
from prophex_gateway.models.research import ResearchDocument
from prophex_gateway.services.chat.contracts import (
    ChatResearchDocumentReader,
    ChatResearchFactsReader,
    ToolRunBudget,
)
from prophex_gateway.services.chat.tool_kline import require_str
from prophex_gateway.services.chat.tool_outcome import error_outcome, ok_outcome

JsonDict = dict[str, Any]

_VALID_ACTIONS: frozenset[str] = frozenset({"move_stop", "partial_take_profit", "scale_in"})
_VALID_DIRECTIONS: frozenset[str] = frozenset(TRADE_DIRECTION_VALUES)
_VALID_ANALOG_PRESETS: frozenset[str] = frozenset(
    {
        "extreme_oversold_volume",
        "extreme_overbought_volume",
        "deep_drawdown",
        "volatility_squeeze",
        "ma200_breakdown",
    }
)
_VALID_STAT_KINDS: frozenset[str] = frozenset(
    {"volume_profile", "session_flow", "historical_analogs"}
)


def _clamp_int(raw: object, *, default: int, lo: int, hi: int, name: str) -> int:
    if raw is None:
        return default
    if isinstance(raw, bool) or not isinstance(raw, int):
        raise ValueError(f"{name} 必须是整数")
    return max(lo, min(hi, raw))


def diff_report_to_now_tool(
    args: JsonDict,
    *,
    facts: ChatResearchFactsReader | None,
    language: str,
) -> ChatToolOutcome:
    if facts is None:
        return error_outcome(
            "research_facts_unavailable",
            params={},
            message_key="chat.tool.outcome.research_facts_unavailable.diff",
        )
    report_id = require_str(args, "report_id")
    try:
        diff = facts.diff_report_to_now(report_id, language=language)
    except KeyError:
        return error_outcome("report_not_found", params={"report_id": report_id})
    return ok_outcome(
        diff.model_dump(mode="json"),
        {"source": "report_to_now_diff", "outcome_status": diff.outcome_status},
    )


def simulate_position_action_tool(
    args: JsonDict,
    *,
    facts: ChatResearchFactsReader | None,
    language: str,
) -> ChatToolOutcome:
    if facts is None:
        return error_outcome(
            "research_facts_unavailable",
            params={},
            message_key="chat.tool.outcome.research_facts_unavailable.position",
        )
    symbol = normalize_chart_symbol(require_str(args, "symbol"))
    direction_raw = require_str(args, "direction").lower()
    if direction_raw not in _VALID_DIRECTIONS:
        raise ValueError("direction 必须是 long 或 short")
    action_raw = require_str(args, "action").lower()
    if action_raw not in _VALID_ACTIONS:
        raise ValueError("action 必须是 move_stop、partial_take_profit 或 scale_in")
    sim = facts.simulate_position_action(
        symbol=symbol,
        direction=cast(TradeDirection, direction_raw),
        action=cast(PositionActionKind, action_raw),
        entry_price=args.get("entry_price"),
        position_size=args.get("position_size"),
        new_stop_loss=args.get("new_stop_loss"),
        current_price=args.get("current_price"),
        initial_stop_loss=args.get("initial_stop_loss"),
        target_price=args.get("target_price"),
        reduce_pct=args.get("reduce_pct"),
        reduce_price=args.get("reduce_price"),
        add_size=args.get("add_size"),
        add_price=args.get("add_price"),
        account_capital=args.get("account_capital"),
        max_risk_pct=args.get("max_risk_pct"),
        language=language,
    )
    return ok_outcome(
        sim.model_dump(mode="json"),
        {
            "source": "position_simulator",
            "action": sim.action,
            "stop_in_profit": sim.stop_in_profit,
        },
    )


def get_symbol_research_stats_tool(
    args: JsonDict,
    *,
    facts: ChatResearchFactsReader | None,
    language: str,
) -> ChatToolOutcome:
    if facts is None:
        return error_outcome(
            "research_facts_unavailable",
            params={},
            message_key="chat.tool.outcome.research_facts_unavailable.stats",
        )
    symbol = normalize_chart_symbol(require_str(args, "symbol"))
    raw_analyses = args.get("analyses")
    if raw_analyses is None:
        analyses = ["volume_profile", "session_flow", "historical_analogs"]
    elif isinstance(raw_analyses, list) and raw_analyses:
        analyses = [str(item).strip() for item in raw_analyses if str(item).strip()]
        invalid = [item for item in analyses if item not in _VALID_STAT_KINDS]
        if invalid:
            raise ValueError(f"不支持的统计项：{', '.join(invalid)}")
    else:
        raise ValueError("analyses 必须是非空字符串数组")

    lookback_days = _clamp_int(
        args.get("lookback_days"), default=180, lo=14, hi=730, name="lookback_days"
    )
    session_days = _clamp_int(
        args.get("session_days"), default=30, lo=3, hi=90, name="session_days"
    )
    preset_raw = str(args.get("analog_preset") or "extreme_oversold_volume").strip()
    if preset_raw not in _VALID_ANALOG_PRESETS:
        raise ValueError(f"不支持的历史样本预设：{preset_raw}")
    raw_threshold = args.get("analog_threshold")
    threshold: float | None = None
    if raw_threshold is not None:
        if isinstance(raw_threshold, bool) or not isinstance(raw_threshold, (int, float)):
            raise ValueError("analog_threshold 必须是数字")
        threshold = float(raw_threshold)

    payload: dict[str, Any] = {"symbol": symbol}
    if "volume_profile" in analyses:
        vp = facts.volume_profile(symbol, lookback_days=lookback_days)
        vp_dump = vp.model_dump(mode="json")
        # 聊天工具返回核心读数与 HVN/LVN 区间，剥离冗长全量分桶数组以节省上下文。
        vp_dump.pop("buckets", None)
        payload["volume_profile"] = vp_dump
    if "session_flow" in analyses:
        payload["session_flow"] = facts.session_flow(
            symbol, lookback_days=session_days, language=language
        ).model_dump(mode="json")
    if "historical_analogs" in analyses:
        payload["historical_analogs"] = facts.historical_analogs(
            symbol,
            preset=cast(AnalogPresetId, preset_raw),
            threshold=threshold,
            language=language,
        ).model_dump(mode="json")
    return ok_outcome(payload, {"source": "research_facts", "analyses": analyses})


def scan_market_breadth_tool(
    args: JsonDict,
    *,
    facts: ChatResearchFactsReader | None,
    language: str,
) -> ChatToolOutcome:
    if facts is None:
        return error_outcome(
            "research_facts_unavailable",
            params={},
            message_key="chat.tool.outcome.research_facts_unavailable.breadth",
        )
    top_n = _clamp_int(args.get("top_n"), default=50, lo=15, hi=100, name="top_n")
    summary = facts.market_breadth(top_n=top_n, force=False, language=language)
    return ok_outcome(
        summary.model_dump(mode="json"),
        {"source": "market_breadth", "status": summary.status, "universe": summary.universe_size},
    )


def get_macro_and_review_summary_tool(
    args: JsonDict,
    *,
    facts: ChatResearchFactsReader | None,
    language: str,
) -> ChatToolOutcome:
    if facts is None:
        return error_outcome(
            "research_facts_unavailable",
            params={},
            message_key="chat.tool.outcome.research_facts_unavailable.macro",
        )
    include_macro = bool(args.get("include_macro", True))
    include_option_wall = bool(args.get("include_option_wall", True))
    include_review = bool(args.get("include_report_review", True))
    raw_sym = args.get("symbol")
    symbol = (
        normalize_chart_symbol(str(raw_sym))
        if isinstance(raw_sym, str) and raw_sym.strip()
        else None
    )
    limit = _clamp_int(
        args.get("report_review_limit"), default=30, lo=5, hi=100, name="report_review_limit"
    )

    payload: dict[str, Any] = {}
    if include_macro:
        payload["macro_regime"] = facts.macro_regime(language=language).model_dump(mode="json")
    if include_option_wall:
        payload["option_wall"] = facts.option_wall(symbol or "BTC").model_dump(mode="json")
    if include_review:
        payload["report_review"] = facts.report_review_aggregate(
            symbol=symbol, limit=limit
        ).model_dump(mode="json")
    return ok_outcome(payload, {"source": "macro_and_review"})


def build_strategic_research_reference_payload(doc: ResearchDocument) -> dict[str, object]:
    """将战略研究备忘录装配为会话 `reference/report` 载荷（剔除冗长图表分桶以节省上下文）。"""
    compact_cards = [
        {
            "card_id": card.card_id,
            "kind": card.kind,
            "title": card.title,
            "summary": card.summary,
            "severity": card.severity,
            "facts": card.facts,
            "as_of": card.as_of.isoformat() if card.as_of else None,
        }
        for card in doc.evidence_cards
    ]
    report_payload: dict[str, object] = {
        "research_id": doc.research_id,
        "report_kind": "strategic_research",
        "title": doc.title,
        "lens": doc.lens,
        "symbol": doc.symbol,
        "output_language": doc.output_language,
        "question": doc.question,
        "executive_summary": doc.executive_summary,
        "sections": [sec.model_dump(mode="json") for sec in doc.sections],
        "comparison_table": [row.model_dump(mode="json") for row in doc.comparison_table],
        "counter_evidence": list(doc.counter_evidence),
        "anchor": doc.anchor.model_dump(mode="json") if doc.anchor is not None else None,
        "updated_at": doc.updated_at.isoformat(),
    }
    return {
        "report_id": doc.research_id,
        "report_kind": "strategic_research",
        "report": report_payload,
        "inputs": compact_cards,
        "unavailable_reason": None,
    }


def load_strategic_research_reference(
    reader: ChatResearchDocumentReader, research_id: str
) -> dict[str, object]:
    """按 `res_...` 装载战略研报引用载荷；文档已删除时诚实返回 `missing`。"""
    try:
        doc = reader.get_document(research_id)
    except KeyError:
        return {
            "report_id": research_id,
            "report": None,
            "inputs": None,
            "unavailable_reason": "missing",
        }
    return build_strategic_research_reference_payload(doc)


def get_strategic_research_report_tool(
    reader: ChatResearchDocumentReader, research_id: str
) -> ChatToolOutcome:
    """`get_report` 收到 `res_...` 时返回战略研报结构化载荷。"""
    try:
        doc = reader.get_document(research_id)
    except KeyError:
        return error_outcome("report_not_found", params={"report_id": research_id})
    payload = build_strategic_research_reference_payload(doc)
    return ok_outcome(
        {"report_id": doc.research_id, "report": payload["report"], "inputs": payload["inputs"]},
        {
            "symbol": doc.symbol or "BTCUSDT",
            "updated_at": doc.updated_at.isoformat(),
            "source": "strategic_research",
        },
    )


def build_research_tool_handlers(
    *,
    facts: ChatResearchFactsReader | None,
    language_resolver: Callable[[], str] | None,
) -> dict[str, Callable[[JsonDict, ToolRunBudget], ChatToolOutcome]]:
    def _lang() -> str:
        return language_resolver() if language_resolver else "zh-CN"

    return {
        "diff_report_to_now": lambda args, _b: diff_report_to_now_tool(
            args, facts=facts, language=_lang()
        ),
        "simulate_position_action": lambda args, _b: simulate_position_action_tool(
            args, facts=facts, language=_lang()
        ),
        "get_symbol_research_stats": lambda args, _b: get_symbol_research_stats_tool(
            args, facts=facts, language=_lang()
        ),
        "scan_market_breadth": lambda args, _b: scan_market_breadth_tool(
            args, facts=facts, language=_lang()
        ),
        "get_macro_and_review_summary": lambda args, _b: get_macro_and_review_summary_tool(
            args, facts=facts, language=_lang()
        ),
    }
