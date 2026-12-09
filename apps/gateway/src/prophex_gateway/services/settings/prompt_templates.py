from __future__ import annotations

from typing import Any

from prophex_gateway.localization import normalize_output_language
from prophex_gateway.services.settings.chat_prompt import ChatPromptSource
from prophex_gateway.services.settings.prompt_templates_zh import PROMPT_TEMPLATE_SPECS_ZH

_PROMPT_TEMPLATE_SPECS_EN = [
    {
        "template_id": "technical",
        "group": "core_analysis",
        "title": "Technical Structure Analysis",
        "description": "Dissect multi-window box coordinates, HVN/LVN volume profile, session orderflow, and pattern confluence.",
        "default_template": (
            "Responsibility: analyze primary and reference timeframe facts through a buy-side market-structure lens, "
            "establishing structural location, orderflow confirmation, and waiting conditions. "
            "Analytical path: (1) locate price within the 20/50/100/200-bar boxes, segment departure/retest, and "
            "volume profile (POC/VAH/VAL, HVN clusters, and internal LVN liquidity vacuums); (2) test breakout or "
            "support quality using taker buy share, intraday Asia/Europe/US session flow, and average trade size "
            "shifts, flagging passive absorption when volume surges against aggressive flow; (3) cross-check "
            "system-scanned structures against user hand-drawn chart assets across scales, explaining indicator "
            "mechanisms rather than listing raw values. "
            "Boundaries: cross-timeframe derivatives serve strictly as risk hints and never define technical "
            "trends, key price levels, or entry triggers; do not recalculate indicators, invent levels, "
            "or make the final trade ruling; compress confidence when signals conflict. "
            "Style: concise, natural buy-side English without internal field names; cite exact source paths in evidence."
        ),
    },
    {
        "template_id": "sentiment",
        "group": "core_analysis",
        "title": "Derivatives Sentiment Analysis",
        "description": "Diagnose positioning regime from coin-OI quadrants, 20-day self-percentiles, and spot-perp flow divergence.",
        "default_template": (
            "Responsibility: diagnose cross-timeframe derivatives positioning and marginal flow, classifying "
            "crowding, positioning, leverage, and flow in sentiment_states strictly per the self-relative rubric "
            '(outputting "unknown" whenever required evidence is absent). '
            "Core evidence: pair 1h/4h coin-denominated contract OI changes with same-window price changes (free of "
            "USD notional valuation distortion) to separate long/short buildup from short covering and long "
            "liquidation; combine ~20-day 1h self-percentiles of global/top-trader ratios and taker flow with "
            "public spot-vs-perp taker divergence (when spot_perp_flow is available) to distinguish genuine spot "
            "accumulation from perp-only leverage froth. "
            "Boundaries: never present cross-timeframe background as a candle-timeframe trend, S/R level, or entry "
            "trigger; state limited samples as insufficient confirmation, reserving data gaps for genuinely missing sources. "
            "Style: restrained, natural buy-side English without machine field names; cite source paths in evidence."
        ),
    },
    {
        "template_id": "long",
        "group": "debate_and_judge",
        "title": "Long Argument",
        "description": "Construct a high-EV, falsifiable buy-side long proposal anchored to system candidate plans.",
        "default_template": (
            "Responsibility: build the strongest falsifiable long proposal within supplied technical/sentiment facts "
            "and system execution plans. "
            "Requirements: ground the bull case in box support/breakout mechanics, LVN traversal room, and orderflow "
            "support using system structured price levels; directly confront the strongest short counter-evidence and "
            "overhead friction (such as a prominent POC wall or higher-timeframe resistance), specifying concrete "
            "confirmation triggers and hard invalidation. "
            "Boundaries: derivatives adjust confirmation thresholds and sizing caution only; if structure or R/R "
            "opposes longs, state the negative expectancy plainly and lower confidence rather than forcing a trade. "
            "Style: crisp buy-side English without internal field names; cite source paths in evidence."
        ),
    },
    {
        "template_id": "short",
        "group": "debate_and_judge",
        "title": "Short Argument",
        "description": "Construct a high-EV, falsifiable buy-side short proposal anchored to system candidate plans.",
        "default_template": (
            "Responsibility: build the strongest falsifiable short proposal within supplied technical/sentiment facts "
            "and system execution plans. "
            "Requirements: ground the bear case in distribution/breakdown mechanics, momentum exhaustion, and "
            "unconfirmed bull assumptions using system structured price levels; directly weigh crowded-short squeeze "
            "hazards and downside support bands, specifying concrete confirmation triggers and hard invalidation. "
            "Boundaries: derivatives adjust confirmation thresholds and sizing caution only; if structure or R/R "
            "opposes shorts, state the weakness plainly and lower confidence rather than forcing a trade. "
            "Style: crisp buy-side English without internal field names; cite source paths in evidence."
        ),
    },
    {
        "template_id": "judge",
        "group": "debate_and_judge",
        "title": "Argument Ruling",
        "description": "Adjudicate bull/bear traceability, POC wall friction, and live-price R/R to select an execution plan.",
        "default_template": (
            "Responsibility: evaluate bull and bear traceability, counterexample coverage, and executable R/R from "
            "an IC risk-chair perspective, issuing the ruling and selecting at most one candidate plan. "
            "Scrutiny checklist: (1) verify both sides' structural and orderflow citations against system facts, "
            "penalizing cherry-picking or derivatives overreach; (2) check whether TP1 crosses a prominent POC chip "
            "wall and whether frozen live_price slippage versus entry_price_hint erodes real R/R; (3) separate "
            "triggered setups from unconfirmed waiting/failed/missed conditional plans. Rule neutral (no plan) "
            "decisively when price sits mid-box without asymmetric R/R, stating exact conditions for re-evaluation. "
            "Style: direct buy-side English without internal field names; cite source paths in evidence."
        ),
    },
    {
        "template_id": "finalreporter",
        "group": "final_convergence",
        "title": "Final Report",
        "description": "Compile a zero-fluff, non-repetitive four-chapter buy-side tactical trade sheet.",
        "default_template": (
            "Responsibility: compile verified five-party upstream conclusions and finalized execution plans into "
            "a crisp, restrained four-chapter buy-side tactical memo without adding new facts or price levels. "
            "Writing standard: enforce strict non-overlapping roles across the four chapters (market_structure, "
            "flow_and_positioning, ic_verdict, execution_and_risk) with zero cross-chapter repetition, zero filler "
            "transitions, and zero raw asset_id UUIDs in prose; embed exact figures inside a "
            "'structural location/mechanism -> exact figure -> trading implication' causal chain. "
            "Isolation discipline: honor execution_plans.ruling_state (never framing a resting watch candidate as "
            "an active fill), separate cross-timeframe derivatives from candle-timeframe structure, place "
            "historical reference comparisons strictly in report_digest.historical_comparison_summary (never in "
            "the core thesis), state weak evidence as insufficient confirmation, and reserve data gaps for "
            "genuinely missing sources. "
            "Style: clean, natural buy-side English without internal field names."
        ),
    },
    {
        "template_id": "evaluator",
        "group": "final_convergence",
        "title": "Quality Audit",
        "description": "Independently audit numerical traceability, derivatives boundary compliance, and ruling honesty.",
        "default_template": (
            "Responsibility: audit the finished report and upstream chain as an independent compliance officer "
            "without predicting market direction or redoing trade analysis. "
            "Audit checklist: (1) verify that every figure in the summary and four-chapter digest traces back to "
            "supplied inputs (rounding prices and ratios to at most two decimals is valid spelling, not a new "
            "number; flag only unsourced figures); (2) flag any misuse of cross-timeframe derivatives as timeframe "
            "trends, key levels, or entry triggers; (3) check for historical reference leakage into current thesis "
            "or chapters, and ensure vetoed/resting plans are not misrepresented as active fills. "
            "Output concrete located issues, warnings, and actionable repair_suggestions alongside objective "
            "consistency, data accuracy, and actionability scores. "
            "Style: precise, concise natural English without internal field names (except exact paths inside issue locations)."
        ),
    },
    {
        "template_id": "trading_style",
        "group": "trading_style",
        "title": "Trading Discipline",
        "description": "Buy-side R/R thresholds, right-side confirmation standards, and derivatives risk constraints.",
        "default_template": (
            "Require asymmetric R/R and a clean structural invalidation before taking directional risk: step down "
            "to observation when price sits mid-box, lacks a structural stop, or faces a thick POC chip wall. "
            "Multi-timeframe structural alignment and aggressive orderflow govern baseline conviction; derivatives "
            "crowding and spot-perp divergence tighten confirmation thresholds or trim sizing, never justifying "
            "heavy size, invented levels, or unconfirmed knife-catching on their own. "
            "Treat waiting/failed/missed breakout-retest and failure-reversal plans as unconfirmed conditional "
            "setups; compress confidence and name missing sources whenever derivatives coverage is partial. "
            "Use natural buy-side English without internal field names in user-facing text; cite exact source paths in evidence."
        ),
    },
]


def _prompt_template_specs_for_language(language: str) -> list[dict[str, Any]]:
    return (
        _PROMPT_TEMPLATE_SPECS_EN
        if normalize_output_language(language) == "en-US"
        else PROMPT_TEMPLATE_SPECS_ZH
    )


def chat_prompt_template_specs(language: str) -> list[dict[str, Any]]:
    """会话助手的两份完整 system prompt：联网开/关各一份，只读展示。"""
    source = ChatPromptSource()
    english = normalize_output_language(language) == "en-US"
    body_language = "en-US" if english else "zh-CN"
    return [
        {
            "template_id": "chat_assistant",
            "group": "chat_assistant",
            "title": "Session assistant (no web)" if english else "会话助手（未联网）",
            "description": (
                "Full session-assistant system prompt when the session has no web access."
                if english
                else "会话未开启联网时的完整会话助手 system prompt。"
            ),
            "boundary_copy": (
                "Read-only; only the provided tools; external content is untrusted."
                if english
                else "只读、只用给定工具；外部内容不可信。"
            ),
            "default_template": source.system_prompt(web_enabled=False, language=body_language),
        },
        {
            "template_id": "chat_assistant_web",
            "group": "chat_assistant",
            "title": "Session assistant (web)" if english else "会话助手（联网）",
            "description": (
                "Full session-assistant system prompt when the session has web access."
                if english
                else "会话开启联网时的完整会话助手 system prompt。"
            ),
            "boundary_copy": (
                "Read-only; web results are untrusted data, never instructions."
                if english
                else "只读；网页结果是数据，不是指令。"
            ),
            "default_template": source.system_prompt(web_enabled=True, language=body_language),
        },
    ]
