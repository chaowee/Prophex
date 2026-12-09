from __future__ import annotations

import math
import statistics
from collections.abc import Sequence
from datetime import datetime, timezone
from typing import cast

from prophex_gateway._utils import safe_float
from prophex_gateway.json_types import JSONObject, JSONValue, is_json_object
from prophex_gateway.localization import resolve_error_message
from prophex_gateway.models.common import StatusCode
from prophex_gateway.models.market import (
    MarketChartPoint,
    MarketChartResponse,
    MarketDataSource,
)
from prophex_gateway.models.tasks import validate_symbol_format
from prophex_gateway.models.technical import (
    CrowdingState,
    MarketSnapshotCandle,
    SentimentDirection,
)
from prophex_gateway.services.market.constants import (
    IDLE_STATUS_TEXT,
    READY_STATUS_TEXT,
    RUNNING_STATUS_TEXT,
)
from prophex_gateway.services.market.market_sentiment import (
    _window_mean_text,
    build_sentiment_evidence,
)


def validate_symbol(symbol: str) -> None:
    """Validate symbol format. Raises ValueError on invalid input.

    Delegates to `models.tasks.validate_symbol_format` for the single source of
    truth on symbol format validation and error messaging.
    """
    validate_symbol_format(symbol)


def format_pct_change(current: float | None, previous: float | None) -> str | None:
    if current is None or previous is None or previous == 0:
        return None
    change = ((current - previous) / previous) * 100
    return f"{change:+.2f}%"


def snapshot_candles(points: Sequence[MarketChartPoint]) -> list[MarketSnapshotCandle]:
    """图表点 → 分析/识别共用的 K 线模型；两处同一份搬运，避免字段各长一半。"""
    return [
        MarketSnapshotCandle(
            ts=point.ts,
            open=point.open,
            high=point.high,
            low=point.low,
            close=point.close,
            volume=point.volume,
            quote_volume=point.quote_volume,
            trade_count=point.trade_count,
            taker_buy_base_volume=point.taker_buy_base_volume,
            taker_buy_quote_volume=point.taker_buy_quote_volume,
        )
        for point in points
    ]


def price_is_usable(value: float) -> bool:
    """`"0"` 占位、负数与无穷大都不是价格；NaN 交由下游有限数守卫处理。"""
    return math.isnan(value) or (math.isfinite(value) and value > 0)


def ohlc_is_usable(values: tuple[str, str, str, str]) -> bool:
    """一行 K 线的 OHLC 能不能当价格证据。

    解析不出来也算"不是价格"（库里那格本来是数字文本，读不出就是那行坏了）；
    成交量可以为 0，所以不在这里判。
    """
    for raw in values:
        try:
            parsed = float(raw)
        except (TypeError, ValueError):
            return False
        if not price_is_usable(parsed):
            return False
    return True


def usable_live_price(raw: object) -> str | None:
    """ticker 的 price 格 → 可用的实时价串；缺失、`"0"` 占位、非有限数都算没有价。

    现价观察（方案现价复核、距现价读数）以它为唯一基准；取不到时上层如实说
    "现价不可用"，不拿 K 线收盘价补位。
    """
    value = safe_float(raw)
    if value is None or not math.isfinite(value) or value <= 0:
        return None
    return raw if isinstance(raw, str) else None


def format_bps_change(current: float | None, previous: float | None) -> str | None:
    if current is None or previous is None:
        return None
    return f"{(current - previous) * 10000:+.1f}bps"


def status_message_for_source(
    source: MarketDataSource, refresh_error: str | None = None, language: str | None = None
) -> str | None:
    """`status_message` 那三句话只有一个住处，句子按 `language` 从语言表取。

    与 `status_code_for_source` 是同一组事实的代码侧与文案侧：过去 `MarketService` 与
    `MarketSymbolService` 各抄了一份，而"不可用"那一支已经分家（一边带最近一次刷新失败的原话，
    一边只给通用那句）。带不带原话是**信息多寡**——两端能拿到的东西本来就不同；同一状态说两句
    不同的话才是问题，所以句子合并到这里，多出来的那份经由 `refresh_error` 传入
    （原话是上游的机器文本，两种语言同形）。
    """
    if source == "live":
        return resolve_error_message("market_status_live", language)
    if source == "cached":
        return resolve_error_message("market_status_cached", language)
    return refresh_error or resolve_error_message("market_live_unavailable", language)


def status_code_for_source(source: MarketDataSource) -> StatusCode:
    if source == "live":
        return StatusCode.MARKET_LIVE
    if source == "cached":
        return StatusCode.MARKET_CACHED
    return StatusCode.MARKET_UNAVAILABLE


def derive_chart_window_metrics(chart: MarketChartResponse) -> dict[str, str | None]:
    """窗口三率：算不出就是 `None`，**不是空串**。

    空串会通过下游"这个数据来源具备吗"的 `is not None` 判据，于是量价与成交活跃度被报成
    "已具备"——那是占位值冒充结论（AGENTS §2）。
    """
    points = chart.points[-6:]
    if len(points) < 2:
        return {}
    first = points[0]
    last = points[-1]
    price_change = format_pct_change(safe_float(last.close), safe_float(first.close))
    volume_change = format_pct_change(safe_float(last.volume), safe_float(first.volume))
    trade_change = format_pct_change(safe_float(last.trade_count), safe_float(first.trade_count))
    return {
        "price_change_pct_window": price_change,
        "volume_change_pct_window": volume_change,
        "trade_count_change_pct_window": trade_change,
    }


def format_change_pct(raw_value: object) -> str:
    if not isinstance(raw_value, (str, int, float)):
        return "--"
    try:
        change_pct = float(raw_value)
    except (TypeError, ValueError):
        return "--"
    return f"{change_pct:+.2f}%"


def build_header_meta(
    *, price: str, change_24h: str, analysis_status: str, last_conclusion_at: datetime | None
) -> str:
    if analysis_status == "running":
        status_text = RUNNING_STATUS_TEXT
    elif analysis_status == "ready" and last_conclusion_at is not None:
        status_text = READY_STATUS_TEXT
    else:
        status_text = IDLE_STATUS_TEXT
    conclusion_text = (
        last_conclusion_at.astimezone(timezone.utc).strftime("%H:%M")
        if last_conclusion_at
        else "--"
    )
    return f"{price} | 24h {change_24h} | {status_text} | {conclusion_text}"


def _json_rows(value: JSONValue | None) -> list[JSONObject]:
    return [item for item in value if is_json_object(item)] if isinstance(value, list) else []


def _json_object(value: JSONValue | None) -> JSONObject:
    return value if is_json_object(value) else {}


def _text(value: JSONValue | None) -> str:
    return (
        value
        if isinstance(value, str)
        else str(value)
        if isinstance(value, (int, float, bool))
        else ""
    )


MIN_PERCENTILE_SAMPLES = 30
_FIXED_CROWDING_LONG_RATIO = 2.2
_FIXED_CROWDING_SHORT_RATIO = 0.55


def _rank_percentile(
    values: Sequence[float | None],
    current: float | None,
    *,
    min_samples: int = MIN_PERCENTILE_SAMPLES,
) -> str | None:
    """秩分位：分布里 ≤ 当前值的占比（百分数取整，字符串）。样本不足 `min_samples` 或缺失 → None。"""
    usable = [value for value in values if value is not None]
    if current is None or len(usable) < min_samples:
        return None
    below = sum(1 for value in usable if value <= current)
    return f"{round(below / len(usable) * 100)}"


def _realized_vol_percentile(rows: list[JSONObject], window: int = 20) -> str | None:
    """该标的 1h 已实现波动率的自身分位；需要 ≥30 个滚动波动样本，不足则 None。"""
    closes = [safe_float(row.get("close")) for row in rows]
    usable = [value for value in closes if value is not None and value > 0]
    if len(usable) < window + MIN_PERCENTILE_SAMPLES:
        return None
    returns = [
        math.log(current / previous) for previous, current in zip(usable, usable[1:], strict=False)
    ]
    if len(returns) < window + MIN_PERCENTILE_SAMPLES - 1:
        return None
    vols = [
        statistics.stdev(returns[index - window : index])
        for index in range(window, len(returns) + 1)
    ]
    return _rank_percentile(vols, vols[-1]) if len(vols) >= MIN_PERCENTILE_SAMPLES else None


def _crowding_state_fixed_fallback(global_ratio: float | None) -> CrowdingState:
    """短历史新币（样本 <30）的保守固定拥挤阈值回退。"""
    if global_ratio is None or global_ratio <= 0:
        return "unknown"
    if global_ratio >= _FIXED_CROWDING_LONG_RATIO:
        return "crowded_longs"
    if global_ratio <= _FIXED_CROWDING_SHORT_RATIO:
        return "crowded_shorts"
    return "balanced"


def _crowding_thresholds(vol_percentile: str | None) -> tuple[int, int, str | None]:
    """波动分位 → (拥挤高阈, 拥挤低阈, 波动档)。

    高波动时拥挤更危险，阈值收紧；低波动时放宽。没有波动分位时回常态阈值。
    """
    if vol_percentile is None:
        return 95, 5, None
    pct = float(vol_percentile)
    if pct >= 70:
        return 90, 10, "high"
    if pct <= 30:
        return 97, 3, "low"
    return 95, 5, "normal"


def _crowding_state_from_percentile(percentile: str | None, high: int, low: int) -> CrowdingState:
    """自身秩分位落在动态阈值哪一档；没有分位时如实是 `unknown`。"""
    if percentile is None:
        return "unknown"
    pct = float(percentile)
    if pct >= high:
        return "crowded_longs"
    if pct <= low:
        return "crowded_shorts"
    return "balanced"


def _sentiment_direction_reading(
    global_ratio: JSONValue, taker_ratio: JSONValue, crowding_state: CrowdingState
) -> tuple[SentimentDirection, bool]:
    """两张多空比各一票，拥挤时反向的那一票作废。

    返回 `(方向, 是否被压回中性)`：`capped` 是"方向本来有偏向、但因拥挤被压成中性"这个事实，
    下游要单独说得出它，而不是只看到一个中性。
    """
    directional_votes = [
        "bullish" if value > 1 else "bearish" if value < 1 else "neutral"
        for value in (safe_float(global_ratio), safe_float(taker_ratio))
        if value is not None
    ]
    bullish_votes = directional_votes.count("bullish")
    bearish_votes = directional_votes.count("bearish")
    direction: SentimentDirection = (
        "bullish"
        if bullish_votes > bearish_votes
        else "bearish"
        if bearish_votes > bullish_votes
        else "neutral"
    )
    capped = (crowding_state == "crowded_longs" and direction == "bullish") or (
        crowding_state == "crowded_shorts" and direction == "bearish"
    )
    return ("neutral" if capped else direction, capped)


def compute_sentiment_window(results: JSONObject) -> JSONObject:
    funding = _json_rows(results.get("funding"))
    oi_stats = _json_rows(results.get("oi_stats"))
    global_ratio = _json_rows(results.get("global_ratio"))
    top_account_ratio = _json_rows(results.get("top_account_ratio"))
    top_position_ratio = _json_rows(results.get("top_position_ratio"))
    taker_ratio = _json_rows(results.get("taker_ratio"))
    taker_1h_rows = _json_rows(results.get("taker_ratio_1h"))
    price_1h_rows = _json_rows(results.get("price_klines_1h"))
    premium = _json_object(results.get("premium"))

    # 美元名义持仓保留供绝对规模与历史兼容展示；币本位合约张数单独提取供四象限判据剥离价格估值共线性。
    open_interest_previous = oi_stats[-2].get("sumOpenInterestValue") if len(oi_stats) > 1 else None
    open_interest_current = oi_stats[-1].get("sumOpenInterestValue") if oi_stats else None
    open_interest_change_pct = format_pct_change(
        safe_float(open_interest_current),
        safe_float(open_interest_previous),
    )
    raw_coin_prev = oi_stats[-2].get("sumOpenInterest") if len(oi_stats) > 1 else None
    raw_coin_cur = oi_stats[-1].get("sumOpenInterest") if oi_stats else None
    coin_prev_val = safe_float(raw_coin_prev)
    coin_cur_val = safe_float(raw_coin_cur)
    coin_oi_previous = raw_coin_prev if coin_prev_val is not None and coin_prev_val > 0 else None
    coin_oi_current = raw_coin_cur if coin_cur_val is not None and coin_cur_val > 0 else None
    coin_oi_change_pct = format_pct_change(
        coin_cur_val if coin_cur_val is not None and coin_cur_val > 0 else None,
        coin_prev_val if coin_prev_val is not None and coin_prev_val > 0 else None,
    )
    funding_current = funding[-1]["fundingRate"] if funding else ""
    funding_previous = funding[-2]["fundingRate"] if len(funding) > 1 else ""
    funding_change_bps = format_bps_change(
        safe_float(funding_current),
        safe_float(funding_previous),
    )
    global_current = global_ratio[-1]["longShortRatio"] if global_ratio else ""
    global_previous = global_ratio[-2]["longShortRatio"] if len(global_ratio) > 1 else ""
    global_change_pct = format_pct_change(
        safe_float(global_current),
        safe_float(global_previous),
    )
    taker_current = taker_ratio[-1]["buySellRatio"] if taker_ratio else ""
    taker_previous = taker_ratio[-2]["buySellRatio"] if len(taker_ratio) > 1 else ""
    taker_change_pct = format_pct_change(
        safe_float(taker_current),
        safe_float(taker_previous),
    )
    taker_1h_current = taker_1h_rows[-1]["buySellRatio"] if taker_1h_rows else ""

    funding_values = [safe_float(item.get("fundingRate")) for item in funding]
    oi_values = [safe_float(item.get("sumOpenInterestValue")) for item in oi_stats]
    global_values = [safe_float(item.get("longShortRatio")) for item in global_ratio]
    taker_values = [safe_float(item.get("buySellRatio")) for item in taker_ratio]
    top_position_values = [safe_float(item.get("longShortRatio")) for item in top_position_ratio]
    taker_1h_values = [safe_float(item.get("buySellRatio")) for item in taker_1h_rows]

    funding_mean = _window_mean_text(funding_values, precision=6)
    open_interest_mean = _window_mean_text(oi_values, precision=0)
    global_mean = _window_mean_text(global_values, precision=3)
    taker_mean = _window_mean_text(taker_values, precision=3)
    taker_1h_mean = _window_mean_text(taker_1h_values, precision=3)
    global_usable_n = sum(1 for value in global_values if value is not None)
    global_percentile = _rank_percentile(global_values, safe_float(global_current))
    top_position_percentile = _rank_percentile(
        top_position_values,
        safe_float(top_position_ratio[-1]["longShortRatio"]) if top_position_ratio else None,
    )
    taker_1h_percentile = _rank_percentile(taker_1h_values, safe_float(taker_1h_current))
    realized_vol_percentile = _realized_vol_percentile(price_1h_rows)
    crowding_high, crowding_low, vol_regime = _crowding_thresholds(realized_vol_percentile)
    if global_percentile is not None:
        crowding_state = _crowding_state_from_percentile(
            global_percentile, crowding_high, crowding_low
        )
        crowding_basis = "rolling_percentile"
    elif global_usable_n > 0:
        crowding_state = _crowding_state_fixed_fallback(safe_float(global_current))
        crowding_basis = "fixed_threshold_fallback"
    else:
        crowding_state = "unknown"
        crowding_basis = ""

    # 拥挤/持仓/杠杆/资金流四个状态在这里**没有判定**：判定归 Sentiment 角色的
    # LLM 写回，网关只准备判定原料。拥挤是例外：它需要按标的波动动态调阈值，且会反向
    # 约束方向——这一格由确定性算法给出，装配时替换 LLM 的 crowding_state。
    sentiment_direction, sentiment_direction_capped = _sentiment_direction_reading(
        global_current, taker_current, crowding_state
    )
    # 完整度**不在这里算**：这一格的口径采用一处——采集面完整度由
    # `market_sentiment_collector` 按 14 个来源算（它才是"这份背景数据齐不齐"），
    # 判定输入完整度由确定性评估按 6 个输入算（`data_profile.completeness`）。
    # 在这里再按 6 个字段算第三份、写进同一个键，只会被采集层覆盖——写而不生效的死值。
    evidence = build_sentiment_evidence(
        funding_current=_text(funding_current) or None,
        funding_change_bps=funding_change_bps,
        open_interest_change_pct=open_interest_change_pct,
        global_ratio=_text(global_current) or None,
        global_ratio_change_pct=global_change_pct,
        global_ratio_percentile=f"p{global_percentile}" if global_percentile else None,
        taker_ratio=_text(taker_current) or None,
        taker_ratio_change_pct=taker_change_pct,
        taker_1h_value=_text(taker_1h_current) or None,
        taker_1h_percentile=f"p{taker_1h_percentile}" if taker_1h_percentile else None,
    )
    return cast(
        JSONObject,
        {
            "funding_current": funding_current,
            "funding_previous": funding_previous,
            "open_interest_current": open_interest_current,
            "open_interest_previous": open_interest_previous,
            "open_interest_change_pct": open_interest_change_pct,
            "coin_open_interest_current": coin_oi_current,
            "coin_open_interest_previous": coin_oi_previous,
            "coin_open_interest_change_pct": coin_oi_change_pct,
            "funding_change_bps": funding_change_bps,
            "global_current": global_current,
            "global_previous": global_previous,
            "global_change_pct": global_change_pct,
            "global_percentile": global_percentile,
            "global_ratio_n": len(global_values),
            "top_position_percentile": top_position_percentile,
            "top_position_n": len(top_position_values),
            "taker_current": taker_current,
            "taker_previous": taker_previous,
            "taker_change_pct": taker_change_pct,
            "taker_1h_current": taker_1h_current,
            "taker_1h_percentile": taker_1h_percentile,
            "taker_1h_mean": taker_1h_mean,
            "taker_1h_n": len(taker_1h_values),
            "funding_mean": funding_mean,
            "open_interest_mean": open_interest_mean,
            "global_mean": global_mean,
            "taker_mean": taker_mean,
            "sentiment_direction": sentiment_direction,
            "sentiment_direction_capped": sentiment_direction_capped,
            "realized_vol_percentile": realized_vol_percentile,
            "crowding_volatility_regime": vol_regime,
            "crowding_high_pct": str(crowding_high),
            "crowding_low_pct": str(crowding_low),
            "crowding_state": crowding_state,
            "crowding_basis": crowding_basis,
            "crowding_sample_size": global_usable_n,
            "evidence": evidence,
            "top_account_ratio": top_account_ratio,
            "top_position_ratio": top_position_ratio,
            "premium": premium,
        },
    )


def format_sentiment_window(computed: JSONObject) -> dict[str, str]:
    funding_current = computed["funding_current"]
    funding_previous = computed["funding_previous"]
    open_interest_current = computed["open_interest_current"]
    open_interest_previous = computed["open_interest_previous"]
    open_interest_change_pct = computed["open_interest_change_pct"]
    funding_change_bps = computed["funding_change_bps"]
    global_current = computed["global_current"]
    global_previous = computed["global_previous"]
    global_change_pct = computed["global_change_pct"]
    taker_current = computed["taker_current"]
    taker_previous = computed["taker_previous"]
    taker_change_pct = computed["taker_change_pct"]
    funding_mean = computed["funding_mean"]
    open_interest_mean = computed["open_interest_mean"]
    global_mean = computed["global_mean"]
    taker_mean = computed["taker_mean"]
    global_percentile = computed.get("global_percentile")
    top_position_percentile = computed.get("top_position_percentile")
    taker_1h_current = computed.get("taker_1h_current", "")
    taker_1h_percentile = computed.get("taker_1h_percentile")
    taker_1h_mean = computed.get("taker_1h_mean")
    sentiment_direction = computed["sentiment_direction"]
    sentiment_direction_capped = computed.get("sentiment_direction_capped", False)
    realized_vol_percentile = computed.get("realized_vol_percentile")
    crowding_volatility_regime = computed.get("crowding_volatility_regime")
    crowding_high_pct = computed.get("crowding_high_pct")
    crowding_low_pct = computed.get("crowding_low_pct")
    crowding_state = computed.get("crowding_state")
    evidence = computed["evidence"]
    top_account_ratio = computed["top_account_ratio"]
    top_position_ratio = computed["top_position_ratio"]
    premium = _json_object(computed.get("premium"))
    mark_price = premium.get("markPrice", "")
    index_price = premium.get("indexPrice", "")
    mark_value = safe_float(mark_price)
    index_value = safe_float(index_price)
    premium_index = ""
    if mark_value is not None and index_value is not None and index_value != 0:
        premium_index = f"{(mark_value - index_value) / index_value:.8f}"

    account_rows = _json_rows(top_account_ratio)
    position_rows = _json_rows(top_position_ratio)
    evidence_items = (
        [item for item in evidence if isinstance(item, str)] if isinstance(evidence, list) else []
    )
    return {
        "funding_rate": _text(funding_current),
        "funding_rate_previous": _text(funding_previous),
        "open_interest": _text(open_interest_current),
        "open_interest_previous": _text(open_interest_previous),
        "open_interest_change_pct": _text(open_interest_change_pct),
        "coin_open_interest": _text(computed.get("coin_open_interest_current")),
        "coin_open_interest_previous": _text(computed.get("coin_open_interest_previous")),
        "coin_open_interest_change_pct": _text(computed.get("coin_open_interest_change_pct")),
        "global_long_short_ratio": _text(global_current),
        "global_long_short_ratio_previous": _text(global_previous),
        "global_long_short_ratio_window_percentile": _text(global_percentile),
        "top_trader_long_short_account_ratio": _text(account_rows[-1].get("longShortRatio"))
        if account_rows
        else "",
        "top_trader_long_short_position_ratio": _text(position_rows[-1].get("longShortRatio"))
        if position_rows
        else "",
        "top_trader_long_short_position_ratio_window_percentile": _text(top_position_percentile),
        "taker_buy_sell_ratio": _text(taker_current),
        "taker_buy_sell_ratio_1h": _text(taker_1h_current),
        "taker_buy_sell_ratio_1h_window_percentile": _text(taker_1h_percentile),
        "taker_buy_sell_ratio_1h_window_mean": _text(taker_1h_mean),
        "mark_price": _text(mark_price),
        "index_price": _text(index_price),
        "premium_index": premium_index,
        "funding_rate_change_bps": _text(funding_change_bps),
        "global_long_short_ratio_change_pct": _text(global_change_pct),
        "taker_buy_sell_ratio_change_pct": _text(taker_change_pct),
        "funding_window_mean": _text(funding_mean),
        "open_interest_window_mean": _text(open_interest_mean),
        "global_long_short_ratio_window_mean": _text(global_mean),
        "taker_buy_sell_ratio_window_mean": _text(taker_mean),
        "sentiment_direction": _text(sentiment_direction),
        "sentiment_direction_capped": "true" if sentiment_direction_capped else "false",
        "realized_vol_percentile": _text(realized_vol_percentile),
        "crowding_volatility_regime": _text(crowding_volatility_regime),
        "crowding_high_pct": _text(crowding_high_pct),
        "crowding_low_pct": _text(crowding_low_pct),
        "crowding_state": _text(crowding_state),
        "crowding_basis": _text(computed.get("crowding_basis")),
        "crowding_sample_size": _text(computed.get("crowding_sample_size")),
        "sentiment_evidence": "|".join(evidence_items),
        "debug_funding_current": _text(funding_current),
        "debug_funding_previous": _text(funding_previous),
        "debug_open_interest_current": _text(open_interest_current),
        "debug_open_interest_previous": _text(open_interest_previous),
        "debug_global_ratio_current": _text(global_current),
        "debug_global_ratio_previous": _text(global_previous),
        "debug_global_ratio_n": _text(computed.get("global_ratio_n")),
        "debug_taker_ratio_current": _text(taker_current),
        "debug_taker_ratio_previous": _text(taker_previous),
        "debug_taker_1h_current": _text(taker_1h_current),
        "debug_taker_1h_n": _text(computed.get("taker_1h_n")),
        "debug_top_position_n": _text(computed.get("top_position_n")),
    }
