"""提示词的**层装配**：把请求与结果按固定层号与受众表写进 `layers`。

这里只回答"哪一层、写什么"：不拥有判据、不取数、不读库。引用层与输出契约由服务类装配，
载荷构造住 `payloads.py`。同一组结构化数据只以单一 JSON 形态出现一次，不重复印文字副本，
不向提示词倾倒内部 `debug` 诊断字典。
"""

from __future__ import annotations

import json
from typing import Any

from prophex_gateway.localization import format_role_label
from prophex_gateway.models.prompting import PromptBuildRequest, PromptBuildResult
from prophex_gateway.services.prompt_builder.canvas_context import chart_context_section
from prophex_gateway.services.prompt_builder.persona_layers import receives
from prophex_gateway.services.prompt_builder.sections import (
    build_decision_chain_guide,
    format_candle_count_line,
    format_canvas_context_note,
    section_heading,
)
from prophex_gateway.services.prompt_builder.sections_objective import format_backgrounds_line
from prophex_gateway.services.prompt_builder.templates import (
    _DATA_DISCIPLINE,
    _PERSONA_DESCRIPTIONS,
    PERSONA_DESCRIPTIONS,
)
from prophex_gateway.services.prompt_builder.zh_role_contracts import ZH_PERSONA_DESCRIPTIONS

#: 当角色同时接收 `sentiment_appendix` 时，从 `derivatives_context` 剥离已在附录逐项出现的平面键，
#: 仅保留附录未承载的观察窗口、多周期持仓/价格序列、期现对照与 24h 聚合字段。
_APPENDIX_OVERLAP_DERIVATIVE_KEYS = frozenset(
    {
        "funding_rate",
        "funding_rate_previous",
        "funding_rate_change_bps",
        "funding_window_mean",
        "open_interest",
        "open_interest_previous",
        "open_interest_change_pct",
        "open_interest_window_mean",
        "global_long_short_ratio",
        "global_long_short_ratio_previous",
        "global_long_short_ratio_change_pct",
        "global_long_short_ratio_window_mean",
        "top_trader_long_short_account_ratio",
        "top_trader_long_short_position_ratio",
        "taker_buy_sell_ratio",
        "taker_buy_sell_ratio_change_pct",
        "taker_buy_sell_ratio_window_mean",
        "mark_price",
        "index_price",
        "premium_index",
        "sentiment_direction",
        "realized_vol_percentile",
        "crowding_volatility_regime",
        "crowding_high_pct",
        "crowding_low_pct",
        "crowding_state",
        "sentiment_data_completeness",
        "sentiment_evidence",
    }
)


def analysis_candle_count_note(request: PromptBuildRequest, normalized_language: str) -> str | None:
    """市场事实那一段的根数说明；请求里没有快照时**不写**这句话。"""
    if "snapshot" not in request.model_fields_set:
        return None
    return format_candle_count_line(len(request.snapshot.candles), normalized_language)


def market_facts_note(request: PromptBuildRequest, normalized_language: str) -> str:
    """市场事实那一段的注解：根数 + 按周期背景 + 系统识别结构边界说明。"""
    candle_note = analysis_candle_count_note(request, normalized_language)
    backgrounds_note = format_backgrounds_line(
        len(getattr(request, "backgrounds", [])), normalized_language
    )
    recognized = getattr(request, "recognized_structures", None) or getattr(
        getattr(request, "shared_inputs", None), "market_facts", None
    )
    has_recognized = bool(
        recognized
        if isinstance(recognized, list)
        else getattr(recognized, "recognized_structures", None)
    )
    rec_note: str | None = None
    if has_recognized:
        rec_note = (
            "recognized_structures lists objective closed-bar patterns and confluence zones "
            "detected by the local engine (distinct from user hand-drawn chart_content)."
            if normalized_language == "en-US"
            else "recognized_structures 为本地引擎在已收盘 K 线上客观扫描出的高置信度形态、通道与价格带共振"
            "（纯系统客观检测，不同于用户手绘的 chart_content 图层）。"
        )
    parts = [note for note in (candle_note, backgrounds_note, rec_note) if note]
    return "\n".join(parts)


def add_json_layer(
    layers: dict[float, str],
    index: float,
    key: str,
    payload: Any,
    normalized_language: str,
    *,
    note: str | None = None,
    present: set[str] | None = None,
) -> None:
    if payload is None:
        return
    if present is not None:
        present.add(key)
    lines = [section_heading(key, normalized_language)]
    if note is not None:
        lines.append(note)
    lines.append(json.dumps(payload, ensure_ascii=False, indent=2))
    layers[index] = "\n".join(lines)


def populate_persona_intro_layers(
    layers: dict[float, str],
    result: PromptBuildResult,
    request: PromptBuildRequest,
    normalized_language: str,
    present: set[str],
) -> None:
    del request
    fallback_description = (
        PERSONA_DESCRIPTIONS.get(result.persona, "")
        if normalized_language == "en-US"
        else ZH_PERSONA_DESCRIPTIONS.get(
            result.persona, PERSONA_DESCRIPTIONS.get(result.persona, "")
        )
    )
    persona_name = format_role_label(result.persona, normalized_language)
    intro = (
        f"You are the {result.persona} analyst on a crypto buy-side USDT-M perpetual desk."
        if normalized_language == "en-US"
        else f"你是加密买方交易台 USDT-M 永续合约的「{persona_name}」分析角色。"
    )
    layers[1] = intro
    layers[2] = _PERSONA_DESCRIPTIONS[normalized_language].get(result.persona, fallback_description)
    layers[3] = _DATA_DISCIPLINE[normalized_language]
    layers[10] = build_decision_chain_guide(result.persona, normalized_language)
    present.add("decision_discipline")
    if result.market_regime_summary and receives(result.persona, "market_regime"):
        present.add("market_regime")
        layers[2] = (
            layers[2]
            + "\n\n"
            + section_heading("market_regime", normalized_language)
            + "\n"
            + json.dumps(
                result.market_regime_summary,
                ensure_ascii=False,
                indent=2,
            )
        )


def _shape_derivatives_payload(
    result: PromptBuildResult, normalized_language: str
) -> dict[str, Any] | None:
    derivatives_context = result.derivatives_context
    if derivatives_context is None or not receives(result.persona, "derivatives_context"):
        return None
    raw = derivatives_context.model_dump(mode="json", exclude={"sentiment_debug"})
    if receives(result.persona, "sentiment_appendix"):
        raw = {k: v for k, v in raw.items() if k not in _APPENDIX_OVERLAP_DERIVATIVE_KEYS}
    constraints = (
        "Cross-timeframe positioning & orderflow context (settlement funding, 5m/1h/4h coin & notional OI, "
        "1h x 24 premium, optional 1h spot-vs-perp flow). Use to verify leverage regime or crowding risk; "
        "never treat it as a candle-timeframe trend, support/resistance, or standalone entry trigger."
        if normalized_language == "en-US"
        else "跨周期衍生品与期现订单流背景（结算费率、5m/1h/4h 币本位与名义持仓、1h×24 溢价、同窗期现对照）："
        "用于校验杠杆象限与拥挤风险；never treat it as a candle-timeframe trend，不得充当 K 线周期支撑阻力或独立入场触发。"
    )
    return {
        "scope": "cross_timeframe_market_background",
        "usage_constraints": constraints,
        "data": raw,
    }


def populate_data_layers(
    layers: dict[float, str],
    result: PromptBuildResult,
    request: PromptBuildRequest,
    normalized_language: str,
    present: set[str],
) -> None:
    trading_style = request.trading_style_template
    if (
        trading_style is not None
        and trading_style.strip()
        and receives(result.persona, "trading_style")
    ):
        present.add("trading_style")
        layers[4] = (
            section_heading("trading_style", normalized_language) + "\n" + trading_style.strip()
        )

    if receives(result.persona, "market_facts"):
        market_dump = result.market_facts.model_dump(mode="json")
        # Sentiment 只读基础市场规模与客观背景，不向其倾倒周期摆动点位以减少越权干扰。
        if result.persona == "Sentiment":
            market_dump = {
                key: market_dump[key]
                for key in ("symbol", "timeframe", "quote_volume_24h", "trade_count_24h")
                if key in market_dump
            }
        add_json_layer(
            layers,
            5,
            "market_facts",
            market_dump,
            normalized_language,
            note=market_facts_note(request, normalized_language)
            if result.persona != "Sentiment"
            else None,
            present=present,
        )

    if receives(result.persona, "canvas_context"):
        canvas_kinds = tuple(
            str(item["kind"])
            for item in request.chart_content
            if isinstance(item, dict) and item.get("kind")
        )
        add_json_layer(
            layers,
            5.5,
            "canvas_context",
            chart_context_section(
                request.chart_content,
                request.fibonacci_readouts,
                request.geometry_readouts,
            ),
            normalized_language,
            note=format_canvas_context_note(normalized_language, canvas_kinds),
            present=present,
        )

    derivatives_payload = _shape_derivatives_payload(result, normalized_language)
    if derivatives_payload is not None:
        add_json_layer(
            layers,
            6,
            "derivatives_context",
            derivatives_payload,
            normalized_language,
            present=present,
        )

    append_technical_assessment_layer(layers, result, normalized_language, present)
    append_sentiment_assessment_layer(layers, result, normalized_language, present)

    if receives(result.persona, "structured_levels"):
        add_json_layer(
            layers,
            8,
            "structured_levels",
            result.deterministic_analysis.structured_levels.model_dump(mode="json"),
            normalized_language,
            present=present,
        )
    if receives(result.persona, "execution_plans"):
        add_json_layer(
            layers,
            9,
            "execution_plans",
            result.deterministic_analysis.execution_plans.model_dump(mode="json"),
            normalized_language,
            present=present,
        )
    segment_context = result.deterministic_analysis.segment_context
    if segment_context is not None and receives(result.persona, "segment_context"):
        add_json_layer(
            layers,
            9.5,
            "segment_context",
            segment_context.model_dump(mode="json"),
            normalized_language,
            note=(
                "Machine read of the current box, the latest departure from it, and where "
                "the reference timeframes sit. Do not replace it with a different box."
                if normalized_language == "en-US"
                else "当前箱体、最近一次离开箱体的突破、以及参考周期所在的一侧。"
                "它是机器读数，不要用另一个箱体替换它。"
            ),
            present=present,
        )

    cross_persona_alerts = result.cross_persona_alerts
    if cross_persona_alerts:
        alert_lines = [section_heading("cross_persona_alerts", normalized_language)]
        for alert in cross_persona_alerts:
            alert_lines.append(f"- {alert}")
        layers[10] = layers[10] + "\n\n" + "\n".join(alert_lines)

    prior_summaries = (
        prior_summaries_payload(result) if receives(result.persona, "prior_summaries") else []
    )
    if prior_summaries:
        present.add("prior_summaries")
        lines = [section_heading("prior_summaries", normalized_language)]
        for idx, summary in enumerate(prior_summaries, 1):
            lines.append(f"[{idx}] " + json.dumps(summary, ensure_ascii=False))
        layers[11] = "\n".join(lines)


def append_technical_assessment_layer(
    layers: dict[float, str],
    result: PromptBuildResult,
    normalized_language: str,
    present: set[str],
) -> None:
    if not receives(result.persona, "deterministic_technical_assessment"):
        return
    deterministic_technical_assessment = (
        result.deterministic_analysis.technical_assessment.model_dump(mode="json")
    )
    if not deterministic_technical_assessment:
        return
    ta_content = (
        section_heading("deterministic_technical_assessment", normalized_language)
        + "\n"
        + json.dumps(
            deterministic_technical_assessment,
            ensure_ascii=False,
            indent=2,
        )
    )
    present.add("deterministic_technical_assessment")
    if 6 in layers:
        layers[6] = layers[6] + "\n\n" + ta_content
    else:
        layers[6] = ta_content


def append_sentiment_assessment_layer(
    layers: dict[float, str],
    result: PromptBuildResult,
    normalized_language: str,
    present: set[str],
) -> None:
    if not receives(result.persona, "deterministic_sentiment_assessment"):
        return
    deterministic_sentiment_assessment = (
        result.deterministic_analysis.sentiment_assessment.model_dump(mode="json")
    )
    add_json_layer(
        layers,
        7,
        "deterministic_sentiment_assessment",
        deterministic_sentiment_assessment,
        normalized_language,
        present=present,
    )


def prior_summaries_payload(prompt: PromptBuildResult) -> list[dict[str, Any]]:
    """紧凑高密度上游摘要：保留核心论点、风险、数据缺口及角色专属结构化判定（含 Judge 裁决与选定方案），
    剔除与上述字段同义重复的多段 `sections` 和长散文 `narrative`，降低下游小模型注意力稀释。
    """
    items: list[dict[str, Any]] = []
    for item in prompt.prior_persona_summaries:
        entry: dict[str, Any] = {
            "persona": item.persona,
            "round": item.round,
            "is_rebuttal": item.is_rebuttal,
            "direction": item.analysis.direction,
            "confidence": item.analysis.confidence,
            "summary_short": item.summary_short or "",
            "key_points": [kp.model_dump(mode="json") for kp in item.analysis.key_points],
            "risks": list(item.analysis.risks),
            "data_gaps": list(item.data_gaps),
        }
        if item.analysis.cited_asset_ids:
            entry["cited_asset_ids"] = list(item.analysis.cited_asset_ids)
        if item.sentiment_states is not None:
            entry["sentiment_states"] = item.sentiment_states.model_dump(mode="json")
        if item.persona == "Judge":
            entry["winner"] = item.winner
            entry["selected_plan"] = item.selected_plan
            if item.reasoning:
                entry["reasoning"] = item.reasoning
        items.append(entry)
    return items
