from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any, Final

from prophex_gateway.localization import normalize_output_language
from prophex_gateway.services.chart.chart_kind_semantics import render_kind_semantics
from prophex_gateway.services.prompt_builder.templates import (
    _ROLE_DECISION_BOUNDARIES,
    _SECTION_HEADINGS,
)


def shape_history_reference_payload(reference_card: dict[str, Any]) -> dict[str, Any]:
    """C 的 reference_context 只装一层 `history_reference`：B 自己的有界卡片。

    卡片是 Pydantic 模型定形的，这里不再按字段白名单二次抄写；`comparison_summary` /
    `reference_provenance` 这些旧槽位已随 bundle 退役。
    """
    return {"history_reference": reference_card}


def format_reference_context_note(language: str, content_scope: str | None) -> str:
    """`reference_context` 的注记：卡片只作对比上下文，并标明被引用报告的内容边界。"""
    if normalize_output_language(language) == "en-US":
        scope = (
            "content_scope=current_only: this report's summary.thesis is "
            "contractually current-analysis-only."
            if content_scope == "current_only"
            else "content_scope is null: the report has no final report scope stamp, so its "
            "summary.thesis may include content inherited from an earlier reference; treat it as unknown."
        )
        return (
            "history_reference is the referenced report's own bounded projection: it contains "
            "no record of the report that one referenced, and it is comparison context only. "
            "prior_plan_outcome (when non-null) is the deterministic post-report K-line replay "
            "verification of that report's selected plan (whether entry triggered, hit TP, "
            "invalidated, missed, or was intrabar-ambiguous). "
            f"{scope} In either case, do not present its thesis or levels as current evidence "
            "for this analysis. If you write the final report, put any comparison strictly in "
            "report_digest.historical_comparison_summary, not in report_summary_thesis."
        )
    scope = (
        "content_scope=current_only：这份报告的 summary.thesis 按契约只写那次分析本身。"
        if content_scope == "current_only"
        else "content_scope 为 null：这份报告无终稿边界标记；它的 summary.thesis 可能夹带更早引用报告的内容，按未知处理。"
    )
    return (
        "history_reference 是被引用报告自己的有界投影：它不含被引用报告所引用过的那份报告的"
        "记录，只作对比上下文；其中 prior_plan_outcome（非空时）是系统用该报告生成后的本地"
        "已收盘 K 线对当时选定方案做的确定性实盘路径核验（是否触发入场、命中止盈、失效、踏空"
        "或同根先后不可判）。"
        f"{scope}无论哪种，都不要把它的 thesis 或价位当成本次分析的当前证据；写终稿时，"
        "比较只写进 report_digest.historical_comparison_summary，不写进 report_summary_thesis。"
    )


def format_post_judge_ruling_note(language: str) -> str:
    """`post_judge_ruling` 的注记：终审定型结果优先于共享前缀里的初始执行方案与结构价位。"""
    if normalize_output_language(language) == "en-US":
        return (
            "post_judge_ruling carries the finalized post-Judge ruling_state, selected_plan, "
            "plan_map, resting_plan, structured_levels, and ruling_contradictions. Whenever it "
            "differs from the pre-Judge snapshot in the shared prefix above, treat post_judge_ruling "
            "as authoritative."
        )
    return (
        "post_judge_ruling 承载 Judge 终审落槌后的最终 ruling_state、selected_plan、plan_map、"
        "resting_plan、structured_levels 与追加结构扣分项；与前文共享前缀中的初算状态存在差异时，"
        "一律以本块为准。"
    )


def shape_strategic_boundaries_payload(anchor: dict[str, Any]) -> dict[str, Any]:
    """发给 Long/Short 的方向中立战略结构边界：严格剥离 strategic_bias 与 thesis，防止污染红蓝对抗。"""
    return {
        "anchor_id": anchor.get("anchor_id"),
        "symbol": anchor.get("symbol"),
        "title": anchor.get("title"),
        "regime_label": anchor.get("regime_label"),
        "key_zones": anchor.get("key_zones") or [],
        "upcoming_risk_events": anchor.get("upcoming_risk_events") or [],
        "updated_at": anchor.get("updated_at"),
    }


def shape_strategic_anchor_payload(anchor: dict[str, Any]) -> dict[str, Any]:
    """发给 Judge/FinalReporter/Evaluator 的完整战略基线卡：仅在战术分歧时揭示战略-战术张力。"""
    return {
        "anchor_id": anchor.get("anchor_id"),
        "research_id": anchor.get("research_id"),
        "symbol": anchor.get("symbol"),
        "title": anchor.get("title"),
        "regime_label": anchor.get("regime_label"),
        "strategic_bias": anchor.get("strategic_bias"),
        "thesis": anchor.get("thesis"),
        "key_zones": anchor.get("key_zones") or [],
        "upcoming_risk_events": anchor.get("upcoming_risk_events") or [],
        "invalidation_price": anchor.get("invalidation_price"),
        "invalidation_direction": anchor.get("invalidation_direction"),
        "invalidation_macro_rule": anchor.get("invalidation_macro_rule"),
        "invalidation_summary": anchor.get("invalidation_summary"),
        "expires_at": anchor.get("expires_at"),
        "updated_at": anchor.get("updated_at"),
    }


def format_strategic_boundaries_note(language: str) -> str:
    if normalize_output_language(language) == "en-US":
        return (
            "strategic_boundaries provides objective macro regime labels, higher-timeframe strategic "
            "zones, and scheduled risk events from the active research anchor without directional bias. "
            "Use them strictly as risk/location boundaries; construct your tactical thesis solely from "
            "chart structure, orderflow, and execution_plans."
        )
    return (
        "strategic_boundaries 提供生效中战略研究沉淀的客观环境标签、大周期战略价位带与日程风险事件"
        "（已严格剥离方向偏好）。仅将其用作位置与事件风控边界，你的多空论点仍必须完全基于盘面结构、量流与候选方案独立论证。"
    )


def format_strategic_anchor_note(language: str) -> str:
    if normalize_output_language(language) == "en-US":
        return (
            "strategic_anchor is the user's active higher-timeframe strategic baseline. Tactical chart "
            "structure and live R/R remain authoritative for execution — never force the tactical ruling "
            "to match strategic_bias. Whenever tactical direction conflicts with strategic_bias, explicitly "
            "surface the strategic-vs-tactical tension, tighter sizing discipline, and invalidation boundary."
        )
    return (
        "strategic_anchor 是用户当前生效的大周期战略基线卡。战术盘面结构与实时盈亏比仍是执行裁决的第一准则，"
        "严禁为迎合 strategic_bias 强行扭曲战术方向；当战术结论与战略偏置相冲突时，必须在终审裁决与风控章节中"
        "明确点出「战略-战术张力」、逆风轻仓纪律与战略证伪界线。"
    )


def shape_final_report_payload(final_report: dict[str, Any]) -> dict[str, Any]:
    """终稿报告成品那一段的形状：交付给评估器审计的四个核心槽位。"""
    return {
        "summary": final_report.get("summary"),
        "digest": final_report.get("digest"),
        "structured_levels": final_report.get("structured_levels"),
        "position_result": final_report.get("position_result"),
    }


def build_decision_chain_guide(persona_id: str, output_language: str) -> str:
    lean_persona = persona_id in {"FinalReporter", "Evaluator"}
    if normalize_output_language(output_language) != "en-US":
        role_boundary = _ROLE_DECISION_BOUNDARIES["zh-CN"].get(
            persona_id,
            "只使用当前角色被授权的输入块，不得越权补充事实。",
        )
        lines = [
            _SECTION_HEADINGS["zh-CN"]["decision_discipline"],
            "1. 只能引用本次输入中出现的输入块、字段、数值或上游角色摘要，严禁脑补未提供的指标或外部消息。",
            "2. 字段存在但信号偏弱、分歧或样本有限时，如实写为确认不足或结构摩擦，不得误列为缺失。",
            "3. data_gaps 只记录真实缺失、为 null、请求失败或不可用且影响结论的数据源；系统与实际缺失源交叉核对，失配即记降级。",
        ]
        if persona_id == "Evaluator":
            lines.append(
                "4. 保持审计客观中立：按一致性、数据溯源准确性与可执行边界打分，准确定位问题字段路径，不重做多空方向押注。"
            )
        elif lean_persona:
            lines.append(
                "4. 置信度使用 0.0–1.0：多维结构、主动流与衍生品背景同向印证时上调，关键周期冲突或触发未确认时下调。"
            )
        else:
            lines.extend(
                [
                    "4. summary_short 与 key_points 保持高密度因果直给，严禁复读与内部字段名泄漏。",
                    "5. 置信度使用 0.0–1.0：多维结构与量流同向印证时上调，强反例并存或数据源残缺时下调。",
                ]
            )
        lines.append(f"{len(lines)}. 角色边界：{role_boundary}")
        return "\n".join(lines)

    role_boundary = _ROLE_DECISION_BOUNDARIES["en-US"].get(
        persona_id,
        "Only use the blocks authorized for the current role.",
    )
    lines = [
        _SECTION_HEADINGS["en-US"]["decision_discipline"],
        "1. Cite only blocks, fields, values, or upstream persona summaries present in this prompt; never extrapolate unprovided indicators or external events.",
        "2. When a field exists but the signal is weak, conflicted, or sample-limited, state it as insufficient confirmation or structural friction rather than missing data.",
        "3. data_gaps records only truly missing, null, failed, or unavailable sources that materially affect the conclusion; mismatches against actual missing sources trigger degradation.",
    ]
    if persona_id == "Evaluator":
        lines.append(
            "4. Maintain neutral audit rigor: score consistency, data traceability, and actionability with exact field locations rather than re-arguing market direction."
        )
    elif lean_persona:
        lines.append(
            "4. Use confidence in 0.0-1.0: raise when multi-window structure, orderflow, and positioning align; compress when timeframes conflict or triggers remain unconfirmed."
        )
    else:
        lines.extend(
            [
                "4. Keep summary_short and key_points crisp, causal, and free of internal field names.",
                "5. Use confidence in 0.0-1.0: raise when structure and orderflow align; compress when strong counter-evidence or data gaps exist.",
            ]
        )
    lines.append(f"{len(lines)}. Role boundary: {role_boundary}")
    return "\n".join(lines)


def section_heading(key: str, language: str) -> str:
    return _SECTION_HEADINGS[language][key]


def format_candle_count_line(candle_count: int, lang: str) -> str:
    """「这次分析用了多少根**已收盘** K 线」——写成一句话，写在市场事实那一段的标题下。

    根数由快照给出（`MarketAnalysisSnapshot.candles` 本来就是已收盘那批），不由模型去数：模型
    数不了它没被给到的事实，而"上游历史本身不够"（新上市交易对、上游根数有限的周期）这件事
    没有第二份注解——报告里由它说明结论建立在多少根上，前提就是它**不可能不知道**这个数。
    """
    if normalize_output_language(lang) == "en-US":
        unit = "candle" if candle_count == 1 else "candles"
        return f"This analysis is based on {candle_count} closed {unit}."
    return f"本次分析基于 {candle_count} 根已收盘 K 线。"


def format_canvas_context_note(lang: str, kinds: Sequence[str] = ()) -> str:
    """画布上下文那一层的注解：图上的内容都是人确认过的。

    层级差异不是缺陷——用户画在 15m 上的线，和 4h 的结论对不齐是**尺度**问题；要反对必须
    指出与哪条市场事实、哪个周期冲突，否则这句约定等于给模型一张空白的否决凭证。

    `chart_content` 的每个条目都是人手画在图上的资产；几何取资产当前的 anchors——人可能改过它。

    `fibonacci_readouts` 与 `geometry_readouts` 都是**对上画的那一段做算术**得到的派生值：
    它们给出一串精确到分的价格/斜率，读起来比谁都像"用户标注过的关键位"，而用户从没写下过
    任何比例或线价。混成一句的表现是报告用"你标注过这里"的口吻说一件系统自己算的事
    （"意图只走 note"）。`geometry_readouts` 还带 `as_of` 与 `unavailable_reason`：
    读不出时模型必须说原因，不得补数。
    """
    normalized = normalize_output_language(lang)
    semantics = render_kind_semantics(kinds, normalized)
    if normalized == "en-US":
        note = (
            "chart_content lists every asset currently on the user's chart, all hand-drawn by the "
            "user. Each asset's note is the user's own words/intent, not a system conclusion. "
            "Geometry is the asset's current anchors, which the user may have edited. "
            "A scale mismatch is a difference of timeframe level, not a defect. To disagree, name which "
            "market fact and which timeframe it conflicts with and on what evidence; never introduce "
            "price levels that are not present here. An empty chart_content means the user has no "
            "assets on this chart; it does not mean structures do not exist. "
            "fibonacci_readouts are ratios and price levels the system computed from the anchors on "
            "the chart and the live price frozen when this analysis started: they are arithmetic over "
            "the drawing, not a "
            "judgement the user wrote down, so never claim the user marked a level such as 0.618. "
            "An entry with unavailable_reason means the asset is on the chart but could not be read; "
            "an empty list means the chart holds no Fibonacci asset. "
            "geometry_readouts are the system's arithmetic for hand-drawn assets: line prices and "
            "slopes are projected onto this analysis' last closed bar (as_of); distance_pct, side and "
            "position are measured against the live price frozen when this analysis started; the rest "
            "are box bounds, risk/reward prices, reward/risk distances and rr, measure "
            "deltas and bar spans, "
            "fan line sets, harmonic leg ratios, pattern boundary prices and Elliott leg deltas. "
            "They are computed from the "
            "anchors, not marks the user wrote; an empty list means no readable geometry, not that "
            "the asset is absent. as_of anchors only the time-based fields (line prices); ratios and "
            "price deltas are properties of the anchors themselves. When the live price is "
            "unavailable the distance fields are omitted with a no_basis_price reason; report that "
            "reason instead of inventing a value. "
            "readout_status is ok, partial, or unavailable; projected=true means an anchor was "
            "beyond the last closed bar and the value is a projection, not a traded price; "
            "time_span_collapsed=true means the anchors map to the same analysis bar and the slope "
            "is computed in time space. Treat projected/collapsed values as derived, and still "
            "report unavailable_reason instead of inventing a missing value. Harmonic "
            "entries report measured ratios only: they are not a family verdict and carry no "
            "projected PRZ. Gann fan lines carry a label and a branch (base is the scale-point "
            "side, mirror is the opposite side); Fibonacci fan lines carry a level and a label. "
            "A measure's change_pct is null when start_price is 0, and a fan line's "
            "distance_pct is null when its line_price is 0; those nulls follow from the visible "
            "zero. When an entry carries "
            "unavailable_reason, report that reason instead of inventing the missing value. "
            "Fibonacci assets have their own block; vertical_line, text, marker and arrow have no "
            "geometric readout - their anchors and note are the whole record."
        )
        if semantics:
            note += "\nKind semantics for the kinds present on this chart:\n" + "\n".join(semantics)
        return note
    note = (
        "chart_content 是此刻图上全部资产的清单，全部是用户手画的图层。"
        "每条资产的 note 是用户自己的话/意图，不是系统结论。"
        "几何取资产当前的 anchors（人可能改过它）。尺度对不齐是周期层级的差异，不是缺陷；"
        "要不同意，必须指出与哪条市场事实、哪个周期相冲突以及依据，不得凭空提出这里没有的"
        "关键价位。chart_content 为空表示图上没有资产，不表示市场里没有结构。"
        "fibonacci_readouts 是系统按图上的锚点、以按下分析那一刻的实时价（live_price）算出的"
        "比例与价位，"
        "它是对那一段的算术解释，不是用户写下的判断，不得据此声称用户标注过 0.618 之类的位置；"
        "带 unavailable_reason 的条目表示资产在图上但读不出；空数组才表示图上没有斐波那契资产。"
        "geometry_readouts 是系统按手画资产的锚点算出的几何读数：线价与每根斜率按末根已收盘 K"
        "（as_of）投影，距现价百分比、上下侧与位置以按下分析那一刻的实时价（live_price）为基准；"
        "还有盒子上下界、风险收益比的三价与风险/回报距离、盈亏比、测量的价差与根数、扇形线集、"
        "谐波腿比、形态边界价与艾略特腿差；它是系统算术，不是用户写下的标注。"
        "as_of 只锚定时间性字段（线价），比例与价差是锚点自身的性质；live_price 不可用时"
        "距现价类字段缺席并带 no_basis_price，照实说原因、不得补数。"
        "readout_status 是 ok、partial 或 unavailable；projected=true 表示锚点超过最后一根已收盘 K、"
        "数值是投影而不是成交价；time_span_collapsed=true 表示两锚点落在同一根分析 bar、斜率按"
        "时间空间计算。投影与同 bar 值都按派生值读，仍然有 unavailable_reason 时照实说原因、"
        "不得补数。谐波只给实测比例，不是族判定，也不带投影 PRZ。"
        "江恩扇形的每条线带 label 与 branch（base 是过尺度点的一侧，mirror 是反向）；"
        "斐波那契扇形的每条线带 level 与 label。"
        "测量的 change_pct 在起点价为 0 时为 null，扇形某条线的 distance_pct 在该线线价为 0 时"
        "为 null；这两个 null 由可见的零值解释。"
        "空数组表示没有可读几何，不表示图上没有这个资产；条目带 unavailable_reason 时"
        "照实说原因，不得补一个看起来像结论的数。斐波那契资产在 fibonacci_readouts；"
        "vertical_line、text、marker、arrow 没有几何读数，锚点与 note 就是它们的全部记录。"
    )
    if semantics:
        note += "\n图上出现的工具语义（只列出现的 kind）：\n" + "\n".join(semantics)
    return note


_DIVERGENCE_READING_NOTE: Final[dict[str, str]] = {
    "en-US": (
        "divergence_readings lists regular price-versus-indicator divergences for the analysis "
        "timeframe only, newest first: the first entry is closest to now. Every entry carries "
        "indicator (the exact active series and parameters, such as rsi, MACD histogram, "
        "StochRSI or cvd(20)), bars_since_right, span_bars (capped at 100 bars), "
        "pairing_mode ('adjacent' for neighbouring same-kind swing pivots, 'nearest_match' for the "
        "nearest earlier opposite-moving pivot where adjacent found nothing), swing_window, and "
        "left/right times, prices and indicator values. An empty list means either no divergence "
        "was found on the active series, the series is still warming up, or no divergence-capable "
        "indicator was enabled; it never means market data is missing. Hidden divergences are not "
        "computed. A divergence describes momentum thrust, not a standalone reversal verdict."
    ),
    "zh-CN": (
        "divergence_readings 是分析周期上的常规价格—指标背离读数，最近优先：第一条离现在最近。"
        "每条携带 indicator（本次实际激活的指标序列及参数，如 rsi、MACD 柱、"
        "StochRSI 或 cvd(20)）、bars_since_right、span_bars（上限 100 根）、"
        "pairing_mode（adjacent 比相邻同类极值，nearest_match 在紧邻未命中时向前找最近反向极值）、"
        "swing_window 以及左右时间、价格与指标值。空列表代表本次激活序列未测到常规背离、尚在预热、"
        "或当前未启用支持背离的指标（如纯裸 K 模式），绝不代表行情缺失。隐藏背离不计算；背离只表征"
        "推进动能衰减，不能单独作为方向反转裁决。"
    ),
}


@dataclass(frozen=True)
class AppendixIndicatorNote:
    """技术附录各子块的读法说明。`key` 与 `TECHNICAL_APPENDIX_KEYS` 一一对应。"""

    key: str
    zh: str
    en: str


APPENDIX_INDICATOR_NOTES: Final[tuple[AppendixIndicatorNote, ...]] = (
    AppendixIndicatorNote(
        key="price_structure",
        zh=(
            "price_structure 是恒在的客观价格与风控底座：price 为末根已收盘价，atr 与 atr_pct 为系统"
            "内部 Wilder ATR(14) 止损与波动标尺（即使用户未在画布开启 ATR 副图也恒提供以锚定风控带），"
            "structure_context 的支撑/阻力区外沿保留窗口真实影线极值、内沿做抗插针收敛。"
        ),
        en=(
            "price_structure is the always-on objective foundation: price is the last closed bar, "
            "atr and atr_pct are the internal Wilder ATR(14) stop/volatility yardstick (always "
            "provided to anchor risk bands even in naked-K mode), and structure_context zones keep "
            "true wick extremes on the outer edge with anti-wick inner bounds."
        ),
    ),
    AppendixIndicatorNote(
        key="multi_window_structure",
        zh=(
            "multi_window_structure 给出 20/50/100/200 根四档窗口区间与突破状态；其中 role=near"
            "（20 根）附带 HH/HL/LH/LL 交替摆动标签，方向首点与等高平台标注为 null。"
        ),
        en=(
            "multi_window_structure provides the 20/50/100/200-bar structure windows and breakout "
            "states; only role=near (20-bar) carries HH/HL/LH/LL swing labels, with null on the "
            "first pivot of a side or equal platforms."
        ),
    ),
    AppendixIndicatorNote(
        key="indicator_readings",
        zh=(
            "indicator_readings 严格只包含本次激活的技术指标（默认方案 8 项正交预设，或跟随图表模式下"
            "用户画布可见实例与自定义参数）：切勿引用未在此列表中出现的指标；若为空列表且 "
            "indicator_mode 为 custom（跟随图表），说明用户主动选择了 0 指标纯裸 K 模式，请完全基于价格结构、"
            "量分布与画布资产分析，不得将空列表视作数据缺失。多周期 MA/EMA 的 fan 给出排列与 ATR "
            "归一化发散度；BOLL 与 KC 同启时 extra.ttm_squeeze 标注精确挤压；Ichimoku 的 extra 含前移 "
            "26 根未来云方向；KDJ 采用归一化指数平滑（不以 50 硬播种）；CVD/OBV/PVT 使用窗口归一化"
            "净流量比而非受起点影响的累计绝对水平值。"
        ),
        en=(
            "indicator_readings contains strictly the indicators active for this run (the 8-item "
            "orthogonal preset or the user's visible chart instances with custom parameters): never "
            "cite indicators absent from this list. When empty under indicator_mode = custom "
            "(follow chart), the user intentionally chose 0-indicator naked-K mode — analyze purely from price "
            "structure, volume profile and canvas assets without treating the empty list as missing "
            "data. Multi-period MA/EMA include ATR-normalized fan spread; BOLL+KC include "
            "extra.ttm_squeeze; Ichimoku includes 26-bar future cloud bias; KDJ uses normalized "
            "exponential smoothing rather than seeded at 50; CVD/OBV/PVT report "
            "window-normalized net flow ratios rather than origin-dependent cumulative levels."
        ),
    ),
    AppendixIndicatorNote(
        key="divergence_readings",
        zh=_DIVERGENCE_READING_NOTE["zh-CN"],
        en=_DIVERGENCE_READING_NOTE["en-US"],
    ),
)


def format_technical_appendix_note(lang: str) -> str:
    """技术附录层的逐块读法注解（与 `TECHNICAL_APPENDIX_KEYS` 对账）。"""
    english = normalize_output_language(lang) == "en-US"
    return " ".join(note.en if english else note.zh for note in APPENDIX_INDICATOR_NOTES)


_SENTIMENT_APPENDIX_NOTE: Final[dict[str, str]] = {
    "zh-CN": (
        "情绪附录里的 realized_vol_percentile 是该标的 1h 收盘价、20 根滚动对数收益标准差在自身"
        "滚动序列里的秩位（0–100）：它只回答「这段波动在该标的自己的历史里算高还是低」，"
        "不是当前分析周期的波动分位，也不跨标的比较。crowding_volatility_regime 是它的三档"
        "（low / normal / high）；crowding_high_pct 与 crowding_low_pct 是据此收紧或放宽后的"
        "拥挤阈值（波动分位 ≥70 用 90/10，≤30 用 97/3，其余 95/5）。这一格缺失（null）表示"
        "没有可用的 1h 价格窗口，**不是「波动很低」**。crowding_state 是确定性结论，报告以它为准，"
        "不要另判。available 只判四个主来源（资金费率 / 持仓量 / 多空比 / 主动买卖比），不判这一组。"
    ),
    "en-US": (
        "realized_vol_percentile in the sentiment appendix is the self-rank (0-100) of the "
        "20-bar rolling standard deviation of 1h log returns within that symbol's own rolling "
        "series: it answers only whether this stretch of volatility is high or low relative to "
        "the symbol's own history, not the current analysis timeframe's volatility percentile, "
        "and it is not comparable across symbols. crowding_volatility_regime is its three-band "
        "reading (low / normal / high); crowding_high_pct and crowding_low_pct are the crowding "
        "thresholds tightened or relaxed from it (vol percentile >= 70 uses 90/10, <= 30 uses "
        "97/3, otherwise 95/5). A null here means no usable 1h price window, NOT 'volatility is "
        "low'. crowding_state is the deterministic conclusion and the report defers to it; do not "
        "form a second one. available judges only the four primary sources (funding / open "
        "interest / long-short ratio / taker ratio), not this group."
    ),
}


def format_sentiment_appendix_note(lang: str) -> str:
    """情绪附录那一层的注解：拥挤组的口径与"缺失不是低波动"。"""
    return _SENTIMENT_APPENDIX_NOTE[normalize_output_language(lang)]
