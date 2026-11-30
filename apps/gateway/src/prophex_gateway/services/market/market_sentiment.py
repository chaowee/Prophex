from __future__ import annotations

from typing import cast

from prophex_gateway.json_types import JSONObject, JSONValue

# ---------------------------------------------------------------------------
# 四状态判定阈值（自相对分位）。
#
# 判定者是 Sentiment 角色的 LLM；这份常数是**判据的唯一落点**：既渲染进角色契约文案
# （`prompt_builder/templates.py`），也供网关侧的确定性读数（flow_confirmation、拥挤风险腿）
# 与证据交叉核对引用。改阈值只改这里，文案与测试跟着同一份常数走。
#
# 为什么是分位而不是绝对水位：实测（近 500 根 1h，≈20 天）BTC 全市场多空比中位 1.23、
# ETH 2.70——同一绝对数字在两个标的上一个是"从不见"、一个是"天天见"。分位把"拥挤"定义成
# **该标的自己近期罕见的状态**，跨标的可迁移。
# ---------------------------------------------------------------------------

#: 全市场多空比的自身分位 ≥ 此值 → 拥挤多头；≤ 低值 → 拥挤空头；其间 balanced。
CROWDING_HIGH_PCT = 95
CROWDING_LOW_PCT = 5

#: 持仓倾斜的自身分位带：大户/公众比分位 ≥ 此值算"偏多"、≤ 低值算"偏空"、其间中性。
POSITION_LEAN_HIGH_PCT = 80
POSITION_LEAN_LOW_PCT = 20

#: 资金流的自身分位带：taker(1h) 分位 ≥ 此值 → 主动买入占优、≤ 低值 → 主动卖出占优。
FLOW_HIGH_PCT = 85
FLOW_LOW_PCT = 15

#: 价格腿死区（%）：|价格变化| 低于此值的窗口方向不可判（实测 1h 有约三成落在此带），
#: 该窗口不进杠杆四象限聚合。
PRICE_DEAD_BAND_PCT = 0.1


def _pct(value: float) -> str:
    return f"{value:g}"


def _band(value: float) -> str:
    return f"{value:g}%"


#: 四状态判定判据（EN），渲染进 Sentiment 角色的英文契约。**数字只在这里出现一次**——
#: 由上面的阈值常数插值而来；角色描述与角色边界都引用这一份，不再手抄阈值。
SENTIMENT_STATES_RUBRIC_EN = (
    "【Sentiment States Classification (your structured judgment, output in sentiment_states)】\n"
    'All four states are judged on SELF-RELATIVE evidence: a percentile ("p95") is the current '
    "reading's rank within this symbol's own recent 1h distribution (~20 days), computed by the "
    'system. Judge from the percentiles provided in sentiment_context; output "unknown" whenever '
    "the required percentile is missing, and cite the evidence keys in key_points:\n"
    f"- crowding_state (evidence: global_long_short_ratio window percentile): compare against "
    f"crowding_high_pct / crowding_low_pct from sentiment_context (the system tightens or relaxes "
    f"them with this symbol's 1h realized-volatility percentile; when absent use "
    f"{_pct(CROWDING_HIGH_PCT)} / {_pct(CROWDING_LOW_PCT)}): p >= high -> "
    '"crowded_longs"; '
    f'p <= low -> "crowded_shorts"; between -> "balanced"; percentile missing -> "unknown". '
    "The deterministic crowding_state in sentiment_context is authoritative; your reading is "
    "cross-checked against it.\n"
    f"- positioning_state (evidence: top_trader_position_ratio and global_long_short_ratio window "
    f"percentiles): the top-trader percentile anchors (>= {_pct(POSITION_LEAN_HIGH_PCT)} leans long, "
    f"<= {_pct(POSITION_LEAN_LOW_PCT)} leans short, between = neutral; the public percentile leans by the "
    'same bands); when the top-trader lean and the public lean oppose each other → "divergent"; '
    'when top-trader is neutral and the public leans one way → "public_long"/"public_short"; '
    'when the public is neutral and the top-trader leans one way → "top_trader_long"/'
    '"top_trader_short" (: these two outputs previously had no outlet in this rubric); '
    "when both lean the same way → the top-trader label; "
    'when both are neutral → "balanced"; either percentile missing → "unknown".\n'
    f"- flow_state (evidence: taker_buy_sell_ratio_1h window percentile): p >= {_pct(FLOW_HIGH_PCT)} → "
    '"aggressive_buying"; '
    f'p <= {_pct(FLOW_LOW_PCT)} → "aggressive_selling"; between → "balanced"; missing → "unknown".\n'
    "- leverage_regime (evidence: price_oi_interaction, per window, 1h and 4h only; OI change uses "
    "coin-denominated contract quantity to eliminate price valuation collinearity): price and coin OI "
    'both up → "long_buildup"; both down → "long_liquidation"; price up while coin OI down → '
    '"short_covering"; price down while coin OI up → "short_buildup"; when the classifiable windows '
    'agree → that state; when they disagree → "mixed"; no classifiable window → "unknown". A '
    f"window whose price change sits inside the ±{_band(PRICE_DEAD_BAND_PCT)} dead band counts as flat and does "
    "not classify. When spot_perp_flow is present and spot_available is true, use it to distinguish "
    "genuine spot accumulation/distribution from perp-only leverage.\n"
    "These states are cross-level background judgments: never present them as candle-timeframe "
    "signals, trend calls, price levels, or entry triggers."
)

#: 四状态判定判据（ZH），与 `SENTIMENT_STATES_RUBRIC_EN` 同一份事实的中文面。
SENTIMENT_STATES_RUBRIC_ZH = (
    "【四状态判定（你的结构化结论，输出在 sentiment_states）】\n"
    '四个状态全部基于**自相对证据**判定：分位（如 "p95"）是系统算出的、当前读数在该标的自身'
    "近 20 天 1h 分布中的秩位。只依据 sentiment_context 里给到的分位判定；证据缺失时必须输出 "
    '"unknown"，并在 key_points 里引用证据字段：\n'
    f"- crowding_state（证据：global_long_short_ratio 窗口分位）：对照 sentiment_context 里的 "
    f"crowding_high_pct / crowding_low_pct（系统按该标的 1h 已实现波动率分位收紧或放宽；"
    f"缺失时用 {_pct(CROWDING_HIGH_PCT)} / {_pct(CROWDING_LOW_PCT)}）：p ≥ 高阈 → "
    '"crowded_longs"；'
    f'p ≤ 低阈 → "crowded_shorts"；其间 → "balanced"；分位缺失 → "unknown"。'
    "sentiment_context 里的确定性 crowding_state 为准，你的读数会被它核对。\n"
    f"- positioning_state（证据：top_trader_position_ratio 与 global_long_short_ratio 的窗口分位）："
    f"大户分位定锚（≥ {_pct(POSITION_LEAN_HIGH_PCT)} 偏多，≤ {_pct(POSITION_LEAN_LOW_PCT)} 偏空，其间中性；"
    '公众分位按同样的带判倾斜）；大户倾斜与公众倾斜相反 → "divergent"；大户中性而公众偏一侧 → '
    '"public_long"/"public_short"；公众中性而大户偏一侧 → "top_trader_long"/"top_trader_short"'
    "；两侧同向 → 取大户那一侧；"
    '双中性 → "balanced"；任一分位缺失 → "unknown"。\n'
    f"- flow_state（证据：taker_buy_sell_ratio_1h 窗口分位）：p ≥ {_pct(FLOW_HIGH_PCT)} → "
    '"aggressive_buying"；'
    f'p ≤ {_pct(FLOW_LOW_PCT)} → "aggressive_selling"；其间 → "balanced"；缺失 → "unknown"。\n'
    "- leverage_regime（证据：price_oi_interaction，逐窗口，仅 1h 与 4h；持仓变化采用币本位合约张数口径以剥离价格估值共线性）："
    '价格与币本位持仓同涨 → "long_buildup"；同跌 → "long_liquidation"；价涨仓落 → "short_covering"；'
    '价跌仓涨 → "short_buildup"；可判窗口一致 → 该状态；窗口间分歧 → "mixed"；没有可判窗口 → '
    f'"unknown"。价格变化落在 ±{_band(PRICE_DEAD_BAND_PCT)} 死区内的窗口按 flat 处理、不参与判定。'
    "若 sentiment_context 含 spot_perp_flow 且 spot_available 为 true，应结合期现主动流剪刀差辨析真现货建仓还是纯合约杠杆虚火。\n"
    "四个状态是跨周期背景判定：不得写成 K 线周期趋势、价位或入场触发。"
)


def _split_pipe_list(value: str | None) -> list[str]:
    if not value:
        return []
    return [item for item in value.split("|") if item]


def _extract_debug_map(payload: dict[str, str]) -> dict[str, str]:
    return {
        key.removeprefix("debug_"): value
        for key, value in payload.items()
        if key.startswith("debug_") and value
    }


def _window_mean_text(values: list[float | None], *, precision: int) -> str | None:
    filtered = [value for value in values if value is not None]
    if not filtered:
        return None
    mean = sum(filtered) / len(filtered)
    return f"{mean:.{precision}f}"


# ---------------------------------------------------------------------------
# describe_sentiment – build full sentiment_context dict
# ---------------------------------------------------------------------------


def _price_oi_interaction(
    horizons: dict[str, dict[str, float | None]],
) -> dict[str, JSONObject]:
    """按窗口配对价格与持仓方向；缺一腿的窗口不进结果。"""
    interaction: dict[str, JSONObject] = {}
    for horizon in sorted(horizons):
        pair = horizons[horizon] or {}
        price_change = pair.get("price_change_pct")
        oi_change = pair.get("oi_change_pct")
        if price_change is None and oi_change is None:
            continue
        price_dir: str | None = None
        oi_dir: str | None = None
        if price_change is not None:
            if abs(price_change) < PRICE_DEAD_BAND_PCT:
                price_dir = "flat"
            else:
                price_dir = "up" if price_change > 0 else "down"
        if oi_change is not None:
            oi_dir = "up" if oi_change > 0 else "down" if oi_change < 0 else "flat"
        relation = (
            f"price_{price_dir}_oi_{oi_dir}"
            if price_dir is not None and oi_dir is not None
            else None
        )
        entry: JSONObject = {
            "price_change_pct": price_change,
            "oi_change_pct": oi_change,
            "price_direction": price_dir,
            "oi_direction": oi_dir,
            "current_relation": relation,
        }
        notional_change = pair.get("notional_oi_change_pct")
        if notional_change is not None:
            entry["notional_oi_change_pct"] = notional_change
        interaction[horizon] = entry
    return interaction


def describe_sentiment(
    *,
    funding_rate: float | None = None,
    funding_window_mean: float | None = None,
    global_long_short_ratio: float | None = None,
    global_ratio_window_mean: float | None = None,
    global_ratio_window_percentile: float | None = None,
    taker_buy_sell_ratio: float | None = None,
    taker_window_mean: float | None = None,
    taker_1h_value: float | None = None,
    taker_1h_window_percentile: float | None = None,
    open_interest_change_pct: float | None = None,
    coin_open_interest_change_pct: float | None = None,
    oi_window_mean: float | None = None,
    price_oi_horizons: dict[str, dict[str, float | None]] | None = None,
    spot_perp_flow: JSONObject | None = None,
    top_trader_position_ratio: float | None = None,
    top_trader_position_ratio_window_percentile: float | None = None,
    realized_vol_percentile: float | None = None,
    crowding_volatility_regime: str | None = None,
    crowding_high_pct: float | None = None,
    crowding_low_pct: float | None = None,
    crowding_state: str | None = None,
    completeness: float | None = None,
) -> JSONObject:
    """Build sentiment_context dict for LLM consumption.

    分位（`*_window_percentile`）是**实测的秩分位**（当前读数在该标的自身近 20 天 1h 分布
    里的位置），不是估计值——没有实测分布的字段就**不设**分位格，绝不拿公式编一个。
    价格×持仓的互动按**窗口**给出且带死区（`PRICE_DEAD_BAND_PCT`）：价格变化落在死区内的
    窗口按 flat 处理，不进四象限判定。
    """

    context: JSONObject = {}

    if funding_rate is not None or funding_window_mean is not None:
        context["funding_rate"] = {
            "value": funding_rate,
            "window_mean": funding_window_mean,
        }

    if (
        global_long_short_ratio is not None
        or global_ratio_window_mean is not None
        or global_ratio_window_percentile is not None
    ):
        context["global_long_short_ratio"] = {
            "value": global_long_short_ratio,
            "window_mean": global_ratio_window_mean,
            "window_percentile": global_ratio_window_percentile,
        }

    if (
        top_trader_position_ratio is not None
        or top_trader_position_ratio_window_percentile is not None
    ):
        context["top_trader_position_ratio"] = {
            "value": top_trader_position_ratio,
            "window_percentile": top_trader_position_ratio_window_percentile,
        }

    if taker_buy_sell_ratio is not None or taker_window_mean is not None:
        context["taker_buy_sell_ratio"] = {
            "value": taker_buy_sell_ratio,
            "window_mean": taker_window_mean,
        }

    if taker_1h_value is not None or taker_1h_window_percentile is not None:
        context["taker_buy_sell_ratio_1h"] = {
            "value": taker_1h_value,
            "window_percentile": taker_1h_window_percentile,
        }

    if (
        open_interest_change_pct is not None
        or coin_open_interest_change_pct is not None
        or oi_window_mean is not None
    ):
        oi_entry: JSONObject = {
            "change_pct": open_interest_change_pct,
            "window_mean": oi_window_mean,
        }
        if coin_open_interest_change_pct is not None:
            oi_entry["coin_change_pct"] = coin_open_interest_change_pct
        context["open_interest"] = oi_entry

    if price_oi_horizons:
        interaction = _price_oi_interaction(price_oi_horizons)
        if interaction:
            # `JSONValue` 的递归别名展开两层时 mypy 对不上（json_types.POPResult 的注释记过
            # 同款局限）；这一格的形状由上面的构造逐字段保证，此处显式跨过别名检查。
            context["price_oi_interaction"] = cast(JSONValue, interaction)

    if spot_perp_flow:
        context["spot_perp_flow"] = spot_perp_flow

    if realized_vol_percentile is not None:
        context["realized_vol_percentile"] = realized_vol_percentile
    if crowding_volatility_regime is not None:
        context["crowding_volatility_regime"] = crowding_volatility_regime
    if crowding_high_pct is not None:
        context["crowding_high_pct"] = crowding_high_pct
    if crowding_low_pct is not None:
        context["crowding_low_pct"] = crowding_low_pct
    if crowding_state is not None:
        context["crowding_state"] = crowding_state

    # 缺席就**不设这一格**：`completeness or 0.0` 把"没算出来"写成"完整度 0.0"，
    # 而模型照它会写"数据完整度为 0"——占位值冒充结论。渲染层缺格时整句不印。
    if completeness is not None:
        context["data_completeness"] = completeness
    available = sum(
        1
        for v in [
            funding_rate,
            open_interest_change_pct,
            global_ratio_window_percentile,
            taker_1h_window_percentile,
            top_trader_position_ratio_window_percentile,
        ]
        if v is not None
    )
    context["available_factors"] = available

    return context


# ---------------------------------------------------------------------------
# build_sentiment_evidence
# ---------------------------------------------------------------------------


def build_sentiment_evidence(
    *,
    funding_current: str | None,
    funding_change_bps: str | None,
    open_interest_change_pct: str | None,
    global_ratio: str | None,
    global_ratio_change_pct: str | None,
    global_ratio_percentile: str | None = None,
    taker_ratio: str | None,
    taker_ratio_change_pct: str | None,
    taker_1h_value: str | None = None,
    taker_1h_percentile: str | None = None,
) -> list[str]:
    """采集侧证据行：只报**原始读数与其自身分位**。

    拥挤/持仓/杠杆/资金流四个"判定为 X"的证据行不在这里产出——判定归 Sentiment 角色
    采集层没有判定可报；分位（"自身分位 p78"）是实测的秩位，是读数
    的一部分，不是判定。
    """
    evidence: list[str] = []
    if funding_current:
        evidence.append(f"资金费率当前为 {funding_current}，变化 {funding_change_bps or '--'}")
    if open_interest_change_pct:
        evidence.append(f"持仓量窗口变化 {open_interest_change_pct}")
    if global_ratio:
        percentile = f"，自身分位 {global_ratio_percentile}" if global_ratio_percentile else ""
        evidence.append(
            f"全市场多空比 {global_ratio}，变化 {global_ratio_change_pct or '--'}{percentile}"
        )
    if taker_ratio:
        evidence.append(f"主动买卖比(5m) {taker_ratio}，变化 {taker_ratio_change_pct or '--'}")
    if taker_1h_value:
        percentile = f"，自身分位 {taker_1h_percentile}" if taker_1h_percentile else ""
        evidence.append(f"主动买卖比(1h) {taker_1h_value}{percentile}")
    return evidence
