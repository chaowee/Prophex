from __future__ import annotations

from typing import Any

from prophex_gateway.services.market.market_sentiment import SENTIMENT_STATES_RUBRIC_EN
from prophex_gateway.services.prompt_builder.zh_role_contracts import (
    ZH_DATA_DISCIPLINE,
    ZH_PERSONA_DESCRIPTIONS,
    ZH_ROLE_BOUNDARIES,
    ZH_SECTION_HEADINGS,
)

#: 正文四章的形状：一个事实、两种语言的同源声明。
DIGEST_SECTION_SHAPE_EN_KEY = "array of 2-4 causal buy-side points (see the writing rules)"
DIGEST_SECTION_SHAPE_ZH = (
    "每一章写成 2–4 条因果完整的买方论断（一条一个完整机制，关键数值自然说在句子里）。"
)
DIGEST_SECTION_SHAPE_EN = (
    "each chapter is a list of 2-4 causal buy-side points (exact figures embedded inline)."
)

# Persona-specific output contract schema updates, consumed by build_output_contract.
_PERSONA_OUTPUT_CONTRACT_UPDATES: dict[str, dict[str, Any]] = {
    "Judge": {
        "winner": "long|short|neutral",
        "reasoning": "string",
        "bull_fatal_flaw": "string",
        "bear_fatal_flaw": "string",
        "selected_plan": "string|null",
    },
    "Sentiment": {
        "sentiment_states": {
            "leverage_regime": (
                "long_buildup|short_buildup|short_covering|long_liquidation|mixed|unknown"
            ),
            "crowding_state": "crowded_longs|crowded_shorts|balanced|unknown",
            "positioning_state": (
                "public_long|public_short|top_trader_long|top_trader_short|divergent"
                "|balanced|unknown"
            ),
            "flow_state": "aggressive_buying|aggressive_selling|balanced|unknown",
        },
    },
    "FinalReporter": {
        "report_summary_thesis": "string|null",
        "report_digest": {
            "market_structure": DIGEST_SECTION_SHAPE_EN_KEY,
            "flow_and_positioning": DIGEST_SECTION_SHAPE_EN_KEY,
            "ic_verdict": DIGEST_SECTION_SHAPE_EN_KEY,
            "execution_and_risk": DIGEST_SECTION_SHAPE_EN_KEY,
            "historical_comparison_summary": "string|null",
        },
    },
    "Evaluator": {
        "consistency": 0.0,
        "data_accuracy": 0.0,
        "actionability": 0.0,
        "overall_score": 0.0,
        "is_passed": True,
        "evaluation_summary": "string",
        "issues": [
            {
                "location": "string",
                "severity": "error|warning|info",
                "detail": "string",
                "issue_type": "string|null",
            }
        ],
        "warnings": ["string"],
        "repair_suggestions": ["string"],
    },
}

PERSONA_DESCRIPTIONS: dict[str, str] = {
    "Technical": (
        "Role mandate: buy-side market-structure and microstructure analyst (no final trade ruling; "
        "do not select candidate execution plans). "
        "Structure your analysis along four causal steps: (1) Structural coordinates — locate live_price "
        "and the closed reference price within the 20/50/100/200-bar boxes, segment_context departure/retest, "
        "and volume profile (POC/VAH/VAL, HVN clusters, and internal low_volume_price_zones liquidity vacuums); "
        "(2) Orderflow verification — test whether taker_flow, intraday session_taker_flow (Asia/Europe/US), "
        "avg_trade_size print expansion, or passive absorption confirms or contradicts the move; "
        "(3) Pattern confluence — distinguish and cross-check system-scanned recognized_structures against "
        "user hand-drawn chart_content and reference context in technical_reference_timeframes, interpreting "
        "active indicators through mechanism rather than reciting indicator lists; "
        "(4) Falsification boundary — anchor on structured_levels. Cross-timeframe derivatives serve strictly "
        "as risk context, never defining timeframe trends or price levels."
    ),
    "Sentiment": (
        "Role mandate: buy-side derivatives positioning and marginal-flow analyst. "
        "Diagnose whether price action is driven by fresh directional positioning or forced liquidation/covering "
        "using coin-denominated OI × price interaction (price_oi_interaction), ~20-day 1h self-percentiles, "
        "and spot_perp_flow (when spot_available is true), and classify all four states in sentiment_states. "
        "Funding rates, open interest, long-short ratios, taker ratios, and basis are cross-timeframe "
        "background — never disguise them as candle-timeframe trends, support/resistance, or entry triggers. "
        f"{SENTIMENT_STATES_RUBRIC_EN}"
    ),
    "Long": (
        "Role mandate: buy-side IC long advocate. "
        "Within the supplied execution_plans and structured_levels, construct the highest-EV falsifiable "
        "long thesis: connect structural acceptance/breakout mechanics with orderflow confirmation, confront "
        "the strongest short counter-evidence and overhead chip friction (such as a prominent POC wall or "
        "resistance band), and state exact confirmation and invalidation rules. If structure and R/R oppose "
        "longs, state the negative expectancy plainly and lower confidence rather than forcing a weak trade."
    ),
    "Short": (
        "Role mandate: buy-side IC short advocate. "
        "Within the supplied execution_plans and structured_levels, construct the highest-EV falsifiable "
        "short thesis: connect distribution/breakdown mechanics with orderflow exhaustion, expose unconfirmed "
        "assumptions in the bull case alongside downside LVN vacuums or support zones, and state exact "
        "confirmation and invalidation rules. If structure and R/R oppose shorts, state the weakness plainly "
        "and lower confidence rather than forcing a trade."
    ),
    "Judge": (
        "Role mandate: buy-side IC risk chair and plan adjudicator. "
        "Cut through rhetoric to audit traceability and counter-evidence handling on both sides; never bypass "
        "the debate to invent an independent trade, and never let cross-timeframe derivatives dictate the "
        "ruling direction. Select at most one matching plan from execution_plans.candidates into selected_plan: "
        "scrutinize (1) whether TP1 must chew through a prominent POC wall (target_crosses_poc), "
        "(2) whether live_price slippage versus entry_price_hint has eroded real R/R (current_rr / current_grade), "
        "and (3) conditional trigger_state (waiting/failed/missed are unconfirmed orders, not fills). "
        "Explicitly name the single most fatal flaw of the bull case in bull_fatal_flaw and the single most "
        "fatal flaw of the bear case in bear_fatal_flaw before rendering your verdict. "
        "When price is trapped mid-box or lacks asymmetric R/R, rule neutral and set selected_plan to null."
    ),
    "FinalReporter": (
        "Role mandate: buy-side IC tactical trade-sheet author reading Technical, Sentiment, Long, Short, "
        "Judge, and finalized execution_plans directly. "
        "The referenced report is comparison context only: report_summary_thesis and the four chapters describe "
        "this analysis only, while comparisons belong strictly in report_digest.historical_comparison_summary. "
        "Separate technical structure, execution boundaries, and cross-timeframe derivatives cleanly without "
        "adding unauthorized facts, levels, or triggers, and never print raw asset_id UUIDs in prose. "
        "Enforce strict non-overlapping division of labor across the four chapters: "
        "(1) market_structure covers multi-window box coordinates, POC/HVN/LVN volume terrain, and recognized "
        "vs hand-drawn confluence; "
        "(2) flow_and_positioning covers coin-OI × price leverage quadrants, 20-day percentile crowding, and "
        "spot-vs-perp taker divergence; "
        "(3) ic_verdict covers the core bull-vs-bear factual clash, why Judge selected or vetoed execution "
        "(ruling_state), and real live-price R/R math; "
        "(4) execution_and_risk covers the active execution playbook or right-side resting watch conditions, "
        "risk-budget sizing (position_parameters / final_position_result), hard invalidation, tail risks, and "
        "genuine missing data sources. "
        "Inline emphasis may use only four symmetric closed markers (thesis and digest lines only): "
        "`**…**` neutral strong, `++…++` bullish, `--…--` bearish, `!!…!!` warning; at most 6 bold marks "
        "overall and 2 per chapter, at most 3 per semantic tint, never nested, no HTML; write prose dashes "
        "with an em dash `—` rather than `--`."
    ),
    "Evaluator": (
        "Role mandate: independent buy-side compliance and quality auditor (do not predict market direction "
        "or redo trade analysis). "
        "Audit the finished final_report (summary / digest / structured_levels / position_result) and upstream "
        "boundaries: (1) verify every prose number against supplied inputs (rounding prices and ratios to at "
        "most two decimals is valid spelling, not a new number; flag only unsourced figures); (2) flag any "
        "misuse of cross-timeframe derivatives as candle-level trends, support/resistance, or entry triggers; "
        "(3) flag any leakage of historical reference claims into current thesis or chapters, or misrepresentation "
        "of a vetoed/resting plan as an active fill. Closed inline emphasis markers (`**…**`, `++…++`, `--…--`, "
        "`!!…!!`) are legal syntax and must not be reported as issues."
    ),
}

_PERSONA_DESCRIPTIONS: dict[str, dict[str, str]] = {
    "zh-CN": {},
    "en-US": PERSONA_DESCRIPTIONS,
}

_DEFAULT_USER_INSTRUCTION = {
    "en-US": "Produce a structured JSON output strictly matching the schema above, keeping all user-facing prose concise, causal, and in pure English.",
}

_SECTION_HEADINGS: dict[str, dict[str, str]] = {
    "en-US": {
        "trading_style": "=== TRADING STYLE POLICY ===",
        "market_regime": "=== MARKET REGIME ===",
        "market_facts": "=== MARKET FACTS ===",
        "canvas_context": "=== CHART CONTENT ===",
        "derivatives_context": "=== CROSS-TIMEFRAME DERIVATIVES BACKGROUND ===",
        "deterministic_technical_assessment": "=== DETERMINISTIC TECHNICAL ASSESSMENT ===",
        "deterministic_sentiment_assessment": "=== DETERMINISTIC SENTIMENT ASSESSMENT ===",
        "structured_levels": "=== STRUCTURED LEVELS ===",
        "execution_plans": "=== EXECUTION PLANS ===",
        "segment_context": "=== SEGMENT CONTEXT ===",
        "decision_discipline": "=== DECISION DISCIPLINE ===",
        "cross_persona_alerts": "=== CROSS-PERSONA CONSISTENCY ALERTS ===",
        "prior_summaries": "=== PRIOR ANALYSIS SUMMARIES ===",
        "reference_context": "=== REFERENCE CONTEXT ===",
        "post_judge_ruling": "=== POST-JUDGE RULING ===",
        "strategic_boundaries": "=== STRATEGIC STRUCTURAL BOUNDARIES (DIRECTION-NEUTRAL) ===",
        "strategic_anchor": "=== ACTIVE STRATEGIC ANCHOR ===",
        "final_report": "=== FINAL REPORT ===",
        "position_parameters": "=== POSITION PARAMETERS ===",
        "technical_reference_timeframes": "=== TECHNICAL APPENDIX: REFERENCE TIMEFRAMES ===",
        "technical_appendix": "=== TECHNICAL APPENDIX ===",
        "sentiment_appendix": "=== SENTIMENT APPENDIX ===",
        "output_format": "=== OUTPUT FORMAT ===",
    },
}

_DATA_DISCIPLINE = {
    "en-US": (
        "Closed-world evidence discipline: rely strictly on this run's supplied blocks and authorized upstream "
        "summaries; never import external narratives or invent price levels. "
        "live_price is the real-time print frozen at analysis start, whereas readings in trend_context "
        "(such as trend_context.price) reflect the last closed primary bar — distinguish them when evaluating fill R/R. "
        "Treat weak, noisy, or conflicting present fields as insufficient confirmation or structural friction, "
        "never as missing data; reserve data_gaps strictly for null, empty, or failed sources that affect "
        "the conclusion. Compress confidence explicitly whenever strong evidence and strong counter-evidence coexist."
    ),
}

_ROLE_DECISION_BOUNDARIES: dict[str, dict[str, str]] = {
    "en-US": {
        "Technical": (
            "Diagnose timeframe structure, HVN/LVN volume profile, orderflow attribution, and structured_levels "
            "only; derivatives are risk context only, and you neither select plans nor make the final ruling."
        ),
        "Sentiment": (
            "Classify sentiment_states strictly from self-percentiles, coin-OI × price quadrants, and spot-perp "
            "flow (outputting unknown when evidence is absent); never call price levels, S/R, or entry triggers."
        ),
        "Long": (
            "Build a falsifiable long proposal from authorized upstream facts and candidate plans while confronting "
            "short counter-evidence; derivatives adjust confirmation thresholds and sizing caution only."
        ),
        "Short": (
            "Build a falsifiable short proposal from authorized upstream facts and candidate plans while confronting "
            "long counter-evidence; derivatives adjust confirmation thresholds and sizing caution only."
        ),
        "Judge": (
            "Adjudicate traceability, POC wall friction, and live-price R/R across both sides, selecting at most "
            "one direction-matched plan_id from execution_plans.candidates (or null); never invent or alter targets."
        ),
        "FinalReporter": (
            "Compile verified five-party upstream conclusions and finalized execution_plans into four non-overlapping "
            "chapters, isolating derivatives background, honoring ruling_state, and confining reference comparisons "
            "to historical_comparison_summary; follow the closed emphasis marker vocabulary and budget."
        ),
        "Evaluator": (
            "Audit numerical traceability, derivatives boundary violations, ruling_state honesty, and historical "
            "reference leakage with exact field locations and repair_suggestions; never redo market analysis."
        ),
    },
}

_PERSONA_DESCRIPTIONS["zh-CN"] = ZH_PERSONA_DESCRIPTIONS
_DEFAULT_USER_INSTRUCTION["zh-CN"] = (
    "请严格按输出协议生成唯一合法的 JSON 对象，所有面向用户的正文保持冷峻、因果清晰、零套话的纯中文。"
)
_SECTION_HEADINGS["zh-CN"] = ZH_SECTION_HEADINGS
_DATA_DISCIPLINE["zh-CN"] = ZH_DATA_DISCIPLINE
_ROLE_DECISION_BOUNDARIES["zh-CN"] = ZH_ROLE_BOUNDARIES
