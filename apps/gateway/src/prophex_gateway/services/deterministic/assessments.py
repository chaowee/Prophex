"""技术面 / 情绪面的确定性评估纯函数。

支持「默认方案」与「跟随图表」（含自定义参数与 0 指标纯裸 K）统一输入：
- 趋势偏置融合价格摆动结构与当前激活趋势指标投票，避免顺势回踩误退中性；
- 参考周期共振在长均线预热不足（如次新币周线）或裸 K 模式下自动回退至该周期摆动结构；
- 突破有效性结合宏观窗口量变与当根突破放量（>=1.3x 20 根均量且主动流同向）；
- 波动分档识别 `BOLL` / `KC` 挤压蓄势并在系统观察中显式标注。
"""

from __future__ import annotations

from typing import Any, cast

from prophex_gateway._utils import safe_float
from prophex_gateway.models.prompting import (
    AssessmentKeyLevels,
    BiasDirection,
    BreakoutValidity,
    CrowdingRisk,
    DataQuality,
    FlowConfirmation,
    PriceOiState,
    SentimentAssessmentBlock,
    TechnicalAssessmentBlock,
    VolatilityRegime,
    VolumeConfirmation,
)
from prophex_gateway.models.reports import (
    AlignmentReading,
    AlignmentSide,
    AlignmentTimeframe,
    AlignmentVsMain,
    ReferenceAlignment,
    TimeframeAlignment,
)
from prophex_gateway.models.tasks import timeframe_rank
from prophex_gateway.models.technical import (
    DerivativeMarketContext,
    MarketAnalysisSnapshot,
    StructureContext,
    TechnicalFacts,
)
from prophex_gateway.services.deterministic.assessment_metrics import (
    major_anchor_side,
    volatility_regime_with_meta,
)
from prophex_gateway.services.deterministic.assessment_metrics import (
    momentum_bias as _metric_momentum_bias,
)
from prophex_gateway.services.deterministic.assessment_metrics import (
    trend_bias as _metric_trend_bias,
)
from prophex_gateway.services.deterministic.data_profile import (
    calc_context_freshness,
    calc_coverage_end,
    calc_freshness,
    list_available_sentiment_sources,
    list_available_tech_sources,
    list_missing_sentiment_sources,
    list_missing_tech_sources,
)
from prophex_gateway.services.deterministic.helpers import (
    avg_trade_size_reading,
    facts_trend_topology,
    flow_confirmation,
    price_oi_state,
    sentiment_bias,
    taker_flow_reading,
)
from prophex_gateway.services.deterministic.values import to_float
from prophex_gateway.services.market.market_sentiment import (
    CROWDING_HIGH_PCT,
    CROWDING_LOW_PCT,
    describe_sentiment,
)


def _major_anchor_side(facts: TechnicalFacts) -> str:
    return major_anchor_side(facts)


def _trend_bias(facts: TechnicalFacts) -> str:
    return _metric_trend_bias(facts)


def _momentum_bias(facts: TechnicalFacts) -> str:
    return _metric_momentum_bias(facts)


def _volume_confirmation(volume_change: float | None, trade_change: float | None) -> str:
    """窗口宏观量能确认：量变与笔数变化同向为正才判 confirmed。"""
    votes = [value for value in (volume_change, trade_change) if value is not None]
    if not votes:
        return "unavailable"
    if all(value > 0 for value in votes):
        return "confirmed"
    if all(value < 0 for value in votes):
        return "unconfirmed"
    return "mixed"


def _breakout_bar_surge(snapshot: MarketAnalysisSnapshot, state_code: str) -> bool:
    """当根突破量比判据：末根成交量 >= 前 20 根均量 1.3 倍，且主动买卖方向（或实体方向）与突破一致。"""
    if state_code not in {"breakout_attempt", "breakdown_attempt"} or len(snapshot.candles) < 6:
        return False
    prior_candles = snapshot.candles[-21:-1]
    prior_vols = [safe_float(c.volume) for c in prior_candles]
    usable_prior = [float(v) for v in prior_vols if v is not None and v > 0]
    last_bar = snapshot.candles[-1]
    cur_vol = safe_float(last_bar.volume)
    if not usable_prior or cur_vol is None or cur_vol <= 0:
        return False
    avg_vol = sum(usable_prior) / len(usable_prior)
    if avg_vol <= 0 or cur_vol < avg_vol * 1.3:
        return False
    taker_buy = safe_float(last_bar.taker_buy_base_volume)
    if taker_buy is not None and cur_vol > 0:
        buy_ratio = taker_buy / cur_vol
        return buy_ratio >= 0.52 if state_code == "breakout_attempt" else buy_ratio <= 0.48
    cur_open = safe_float(last_bar.open)
    cur_close = safe_float(last_bar.close)
    if cur_open is None or cur_close is None:
        return False
    return cur_close > cur_open if state_code == "breakout_attempt" else cur_close < cur_open


def _channel_volatility_signals(facts: TechnicalFacts) -> tuple[str, bool, bool]:
    """提取激活通道指标（BOLL / KC）的带宽状态、挤压标志与精确 TTM 挤压标志。"""
    bandwidth_state = "unknown"
    squeeze_on = False
    ttm_squeeze = False
    for reading in facts.indicator_readings:
        if not reading.available or reading.type not in {"boll", "kc"}:
            continue
        if reading.squeeze_on:
            squeeze_on = True
        if reading.extra.get("ttm_squeeze") is True:
            ttm_squeeze = True
        if reading.type == "boll" and reading.bandwidth_state:
            bandwidth_state = reading.bandwidth_state
        elif bandwidth_state == "unknown" and reading.bandwidth_state:
            bandwidth_state = reading.bandwidth_state
    return bandwidth_state, squeeze_on, ttm_squeeze


def _volatility_regime(
    state_code: str,
    bandwidth_state: str,
    squeeze_on: bool,
    atr_value: float | None,
    price_value: float | None,
    timeframe: str = "1h",
    candles: list[Any] | None = None,
) -> str:
    regime, _meta = volatility_regime_with_meta(
        candles or [],
        state_code=state_code,
        bandwidth_state=bandwidth_state,
        squeeze_on=squeeze_on,
        atr_value=atr_value,
        price_value=price_value,
        timeframe=timeframe,
    )
    return regime


def _timeframe_alignment(
    reference_facts: list[TechnicalFacts],
    reference_snapshots: list[MarketAnalysisSnapshot] | None,
    trend_bias: str,
    timeframe: str,
) -> TimeframeAlignment:
    """按主周期切分更高档背景与更低档时机；长均线预热不足或裸 K 时自动回退参考周期摆动结构。"""
    main_rank = timeframe_rank(timeframe)
    buckets: dict[AlignmentSide, list[AlignmentTimeframe]] = {"higher": [], "lower": []}
    for index, item in enumerate(reference_facts):
        reference_timeframe = (
            reference_snapshots[index].timeframe
            if reference_snapshots and index < len(reference_snapshots)
            else item.timeframe or "unknown"
        )
        side = _alignment_side(reference_timeframe, main_rank)
        if side is None:
            continue
        topology = facts_trend_topology(item)
        aligned = _alignment_vs_main(trend_bias, topology)
        buckets[side].append(
            AlignmentTimeframe(
                timeframe=reference_timeframe,
                side=side,
                ema_topology=topology,
                alignment_vs_main=aligned,
            )
        )
    return TimeframeAlignment(
        higher=_alignment_reading(buckets["higher"]),
        lower=_alignment_reading(buckets["lower"]),
    )


def _alignment_side(reference_timeframe: str, main_rank: int | None) -> AlignmentSide | None:
    rank = timeframe_rank(reference_timeframe)
    if rank is None or main_rank is None or rank == main_rank:
        return None
    return "higher" if rank > main_rank else "lower"


def _alignment_vs_main(trend_bias: str, topology: str) -> AlignmentVsMain:
    if trend_bias not in {"bullish", "bearish"} or topology not in {"bullish", "bearish"}:
        return "neutral"
    return "aligned" if trend_bias == topology else "divergent"


def _alignment_reading(entries: list[AlignmentTimeframe]) -> AlignmentReading:
    topologies = {item.ema_topology for item in entries}
    if "bullish" in topologies and "bearish" in topologies:
        alignment: ReferenceAlignment = "mixed"
    elif "bullish" in topologies:
        alignment = "aligned_bullish"
    elif "bearish" in topologies:
        alignment = "aligned_bearish"
    else:
        alignment = "insufficient"
    votes = [item for item in entries if item.alignment_vs_main in {"aligned", "divergent"}]
    score = (
        round(sum(item.alignment_vs_main == "aligned" for item in votes) / len(votes), 2)
        if votes
        else None
    )
    return AlignmentReading(alignment=alignment, score=score, detail=entries)


def _breakout_validity(
    state_code: str, volume_confirmation: str, *, bar_surge_confirmed: bool = False
) -> str:
    """突破有效性：宏观量变确认或当根突破放量达标即判 confirmed，区间/压缩判 range_bound。"""
    confirmed = volume_confirmation == "confirmed" or bar_surge_confirmed
    if state_code == "breakout_attempt":
        return "confirmed_breakout" if confirmed else "attempt_only"
    if state_code == "breakdown_attempt":
        return "confirmed_breakdown" if confirmed else "attempt_only"
    if state_code in {"range", "compression"}:
        return "range_bound"
    return "unclear"


def _contradictions(
    trend_bias: str,
    momentum_bias: str,
    timeframe_alignment: TimeframeAlignment,
    breakout_validity: str,
) -> list[str]:
    contradictions: list[str] = []
    if trend_bias == "bullish" and momentum_bias == "bearish":
        contradictions.append("technical.momentum_bias opposes technical.trend_bias")
    if trend_bias == "bearish" and momentum_bias == "bullish":
        contradictions.append("technical.momentum_bias opposes technical.trend_bias")
    if timeframe_alignment.higher.alignment == "mixed":
        contradictions.append("technical.higher_timeframe_alignment=mixed")
    if breakout_validity == "attempt_only":
        contradictions.append("technical.breakout_validity=attempt_only")
    return contradictions


def _data_quality(volume_confirmation: str, atr_value: float | None, has_candles: bool) -> str:
    score = 3
    if volume_confirmation == "unavailable":
        score -= 1
    if atr_value is None:
        score -= 1
    if not has_candles:
        score -= 1
    return "high" if score >= 3 else "medium" if score == 2 else "low"


def _trend_context_block(facts: TechnicalFacts, price_value: float | None) -> dict[str, Any]:
    """将本次激活指标压缩为全角色可读的结构化速览（不编造未启用指标）。"""
    topology = facts_trend_topology(facts)
    ema_or_ma = next(
        (item for item in facts.indicator_readings if item.type in {"ema", "ma"} and item.lines),
        None,
    )
    ema_stack_block: dict[str, Any] = {}
    price_vs_levels: dict[str, Any] = {}
    if ema_or_ma is not None:
        ema_stack_block = {
            "description": ema_or_ma.summary,
            "topology": topology,
        }
        for line in (ema_or_ma.lines[0], ema_or_ma.lines[-1]):
            line_val = to_float(line.value)
            spread_pct = (
                round((price_value - line_val) / line_val * 100, 2)
                if price_value is not None and line_val is not None and line_val != 0
                else None
            )
            price_vs_levels[f"vs_{line.name}"] = {
                "value": line.value,
                "spread_pct": spread_pct,
                "position": line.price_vs_line,
            }

    for item in facts.indicator_readings:
        if (
            not item.available
            or item.type in {"ema", "ma"}
            or item.pane != "main"
            or not item.lines
        ):
            continue
        anchor_line = item.lines[1] if len(item.lines) >= 3 else item.lines[0]
        lv = to_float(anchor_line.value)
        spread = (
            round((price_value - lv) / lv * 100, 2)
            if price_value is not None and lv is not None and lv != 0
            else None
        )
        price_vs_levels[f"vs_{anchor_line.name}"] = {
            "value": anchor_line.value,
            "spread_pct": spread,
            "position": anchor_line.price_vs_line,
        }

    momentum_block: dict[str, Any] = {}
    macd_r = facts.find_reading("macd")
    if macd_r is not None and macd_r.available:
        hist_l = macd_r.line("macd_histogram")
        sig_l = macd_r.line("macd_signal")
        momentum_block["macd"] = {
            "histogram": hist_l.value if hist_l else None,
            "signal_line": sig_l.value if sig_l else None,
            "position_to_zero": macd_r.macd_zero_axis,
        }
    rsi_r = facts.find_reading("rsi")
    if rsi_r is not None and rsi_r.available and rsi_r.lines:
        momentum_block["rsi"] = {"value": rsi_r.lines[0].value, "label": rsi_r.label}
    dmi_r = facts.find_reading("dmi")
    if dmi_r is not None and dmi_r.available:
        adx_l = dmi_r.line("adx")
        momentum_block["adx"] = {
            "value": adx_l.value if adx_l else None,
            "description": dmi_r.summary,
        }

    active_summaries = [
        {"label": item.label, "bias": item.bias, "state": item.state, "summary": item.summary}
        for item in facts.indicator_readings
        if item.available
    ]
    return {
        "price": facts.price,
        "indicator_mode": facts.indicator_mode,
        "ema_stack": ema_stack_block,
        "price_vs_key_levels": price_vs_levels,
        "momentum_indicators": momentum_block,
        "active_indicators": active_summaries,
    }


def _technical_data_profile(snapshot: MarketAnalysisSnapshot) -> dict[str, Any]:
    available_sources = list_available_tech_sources(snapshot)
    missing_sources = list_missing_tech_sources(snapshot)
    total_count = 3
    available_count = len(available_sources)
    profile: dict[str, Any] = {
        "available_sources": available_sources,
        "missing_sources": missing_sources,
        "completeness": f"{available_count}/{total_count}",
        "completeness_pct": round(available_count / max(total_count, 1), 2),
    }
    freshness_minutes = calc_freshness(snapshot)
    if freshness_minutes is not None:
        profile["data_freshness_minutes"] = freshness_minutes
        coverage_end = calc_coverage_end(snapshot)
        if coverage_end is not None:
            profile["coverage_end"] = coverage_end
    return profile


def _key_levels(trend_bias: str, structure: StructureContext) -> tuple[str, str]:
    if trend_bias == "bearish":
        return structure.resistance_zone.upper, structure.support_zone.upper
    return structure.support_zone.lower, structure.resistance_zone.lower


def technical_assessment(
    *,
    snapshot: MarketAnalysisSnapshot,
    technical_facts: TechnicalFacts,
    reference_technical_facts: list[TechnicalFacts],
    reference_snapshots: list[MarketAnalysisSnapshot] | None = None,
) -> TechnicalAssessmentBlock:
    structure = technical_facts.structure_context
    volume_change = to_float(snapshot.volume_change_pct_window)
    trade_change = to_float(snapshot.trade_count_change_pct_window)
    price_change = to_float(snapshot.price_change_pct_window)
    atr_value = to_float(technical_facts.atr.value)
    price_value = to_float(technical_facts.price)
    taker_flow = taker_flow_reading(snapshot.candles)
    avg_trade = avg_trade_size_reading(snapshot.candles)
    taker_buy_share = (
        to_float(taker_flow.get("value")) if taker_flow.get("available") is True else None
    )

    bandwidth_state, squeeze_on, ttm_squeeze = _channel_volatility_signals(technical_facts)
    trend_bias = _trend_bias(technical_facts)
    momentum_bias = _momentum_bias(technical_facts)
    volume_confirmation = _volume_confirmation(volume_change, trade_change)
    flow_absorption = False
    if (
        volume_confirmation == "confirmed"
        and price_change is not None
        and taker_buy_share is not None
    ):
        if (price_change > 0.1 and taker_buy_share <= 0.47) or (
            price_change < -0.1 and taker_buy_share >= 0.53
        ):
            volume_confirmation = "mixed"
            flow_absorption = True
    bar_surge = _breakout_bar_surge(snapshot, structure.state_code)
    volatility_regime, volatility_meta = volatility_regime_with_meta(
        snapshot.candles,
        state_code=structure.state_code,
        bandwidth_state=bandwidth_state,
        squeeze_on=squeeze_on,
        atr_value=atr_value,
        price_value=price_value,
        timeframe=technical_facts.timeframe,
    )
    timeframe_alignment = _timeframe_alignment(
        reference_technical_facts, reference_snapshots, trend_bias, technical_facts.timeframe
    )
    breakout_validity = _breakout_validity(
        structure.state_code, volume_confirmation, bar_surge_confirmed=bar_surge
    )
    contradictions = _contradictions(
        trend_bias, momentum_bias, timeframe_alignment, breakout_validity
    )
    data_quality = _data_quality(volume_confirmation, atr_value, bool(snapshot.candles))

    system_observations: list[str] = [
        f"trend_bias={trend_bias}",
        f"momentum_bias={momentum_bias}",
        f"volume_confirmation={volume_confirmation}",
        f"volatility_regime={volatility_regime}",
        f"breakout_validity={breakout_validity}",
    ]
    if ttm_squeeze:
        system_observations.append("technical.ttm_squeeze=active")
    elif squeeze_on:
        system_observations.append("technical.volatility_squeeze=active")
    if bar_surge and volume_confirmation != "confirmed":
        system_observations.append("technical.breakout_bar_volume_surge=confirmed")
    if flow_absorption:
        system_observations.append("technical.volume_flow_divergence=passive_absorption")
    if taker_buy_share is not None:
        if taker_buy_share >= 0.53:
            system_observations.append(
                f"technical.taker_flow=aggressive_buying({taker_buy_share:.3f})"
            )
        elif taker_buy_share <= 0.47:
            system_observations.append(
                f"technical.taker_flow=aggressive_selling({taker_buy_share:.3f})"
            )
    if avg_trade.get("available") is True:
        cur_size = to_float(avg_trade.get("value"))
        prev_size = to_float(avg_trade.get("previous"))
        if cur_size is not None and prev_size is not None and prev_size > 0:
            size_ratio = cur_size / prev_size
            if size_ratio >= 1.25:
                system_observations.append(f"technical.avg_trade_size=expanding({size_ratio:.2f}x)")
            elif size_ratio <= 0.75:
                system_observations.append(
                    f"technical.avg_trade_size=contracting({size_ratio:.2f}x)"
                )
    for side, reading in (
        ("higher", timeframe_alignment.higher),
        ("lower", timeframe_alignment.lower),
    ):
        if not reading.detail:
            continue
        system_observations.append(f"{side}_timeframe_alignment={reading.alignment}")
        if reading.score is not None:
            system_observations.append(f"{side}_timeframe_alignment_score={reading.score}")
    system_observations.extend(contradictions)

    multi_window_structure_summary = [
        {
            "window": item.window,
            "role": item.role,
            "breakout_state": item.breakout_state,
            "range_position_pct": item.range_position_pct,
            "support_zone": item.support_zone.model_dump(mode="json"),
            "resistance_zone": item.resistance_zone.model_dump(mode="json"),
        }
        for item in technical_facts.multi_window_structure
    ]

    support_zone = f"{structure.support_zone.lower} - {structure.support_zone.upper}"
    resistance_zone = f"{structure.resistance_zone.lower} - {structure.resistance_zone.upper}"

    trend_context = _trend_context_block(technical_facts, price_value)
    trend_context.update(volatility_meta)
    data_profile = _technical_data_profile(snapshot)
    invalidation_level, target_level = _key_levels(trend_bias, structure)

    return TechnicalAssessmentBlock(
        trend_bias=cast(BiasDirection, trend_bias),
        structure_state=structure.state,
        momentum_bias=cast(BiasDirection, momentum_bias),
        volume_confirmation=cast(VolumeConfirmation, volume_confirmation),
        volatility_regime=cast(VolatilityRegime, volatility_regime),
        breakout_validity=cast(BreakoutValidity, breakout_validity),
        timeframe_alignment=timeframe_alignment,
        key_levels=AssessmentKeyLevels(
            support_zone=support_zone,
            resistance_zone=resistance_zone,
            observation_zone=resistance_zone if trend_bias == "bearish" else support_zone,
            invalidation_level=invalidation_level,
            target_level=target_level,
            entry_hint=technical_facts.price,
        ),
        contradictions=contradictions,
        data_quality=cast(DataQuality, data_quality),
        system_observations=system_observations,
        trend_context=trend_context,
        data_profile=data_profile,
        multi_window_structure_summary=multi_window_structure_summary,
    )


def sentiment_assessment(
    *, derivatives_context: DerivativeMarketContext
) -> SentimentAssessmentBlock:
    bias = sentiment_bias(derivatives_context)
    oi_state = price_oi_state(derivatives_context)
    public_pct = to_float(derivatives_context.global_long_short_ratio_window_percentile)
    crowding_high = to_float(derivatives_context.crowding_high_pct) or CROWDING_HIGH_PCT
    crowding_low = to_float(derivatives_context.crowding_low_pct) or CROWDING_LOW_PCT
    crowding_longs = (
        "high"
        if public_pct is not None and public_pct >= crowding_high
        else "low"
        if public_pct is not None
        else "unknown"
    )
    crowding_shorts = (
        "high"
        if public_pct is not None and public_pct <= crowding_low
        else "low"
        if public_pct is not None
        else "unknown"
    )
    flow = flow_confirmation(derivatives_context)

    data_quality = "low"
    completeness = derivatives_context.sentiment_data_completeness
    if completeness is not None:
        if completeness >= 0.75:
            data_quality = "high"
        elif completeness >= 0.45:
            data_quality = "medium"
    else:
        evidence_points = sum(
            1
            for value in (
                derivatives_context.funding_rate,
                derivatives_context.open_interest,
                derivatives_context.global_long_short_ratio,
                derivatives_context.taker_buy_sell_ratio,
            )
            if value is not None
        )
        if evidence_points >= 3:
            data_quality = "high"
        elif evidence_points >= 2:
            data_quality = "medium"

    warnings: list[str] = []
    if flow == "unavailable":
        warnings.append("sentiment.flow_confirmation=unavailable")
    if data_quality == "low":
        warnings.append("sentiment.data_quality=low")
    spot_perp = derivatives_context.spot_perp_context
    if spot_perp is not None and spot_perp.flow_divergence_state in {
        "perp_leverage_buy",
        "perp_leverage_sell",
    }:
        warnings.append(f"sentiment.spot_perp_divergence={spot_perp.flow_divergence_state}")

    available_sentiment_sources = list_available_sentiment_sources(derivatives_context)
    missing_sentiment_sources = list_missing_sentiment_sources(derivatives_context)
    sentiment_total_count = 6
    sentiment_available_count = len(available_sentiment_sources)
    data_profile = {
        "available_sources": available_sentiment_sources,
        "missing_sources": missing_sentiment_sources,
        "completeness": f"{sentiment_available_count}/{sentiment_total_count}",
        "completeness_pct": round(sentiment_available_count / max(sentiment_total_count, 1), 2),
        "data_freshness_minutes": calc_context_freshness(derivatives_context.collected_at),
    }

    price_oi_horizons: dict[str, dict[str, float | None]] = {}
    for horizon in ("1h", "4h"):
        coin_change = derivatives_context.coin_open_interest_horizons.get(horizon)
        usd_change = derivatives_context.open_interest_horizons.get(horizon)
        price_change = derivatives_context.price_change_horizons.get(horizon)
        coin_val = to_float(coin_change) if coin_change else None
        usd_val = to_float(usd_change) if usd_change else None
        oi_value = coin_val if coin_val is not None else usd_val
        price_value = to_float(price_change) if price_change else None
        if oi_value is None or price_value is None:
            continue
        horizon_pair: dict[str, float | None] = {
            "price_change_pct": price_value,
            "oi_change_pct": oi_value,
        }
        if coin_val is not None and usd_val is not None:
            horizon_pair["notional_oi_change_pct"] = usd_val
        price_oi_horizons[horizon] = horizon_pair

    spot_perp_payload: dict[str, Any] | None = None
    if spot_perp is not None:
        spot_perp_payload = (
            spot_perp.model_dump(mode="json")
            if spot_perp.spot_available
            else {"spot_available": False, "flow_divergence_state": "unavailable"}
        )

    sentiment_context = describe_sentiment(
        funding_rate=to_float(derivatives_context.funding_rate),
        funding_window_mean=to_float(derivatives_context.funding_window_mean),
        global_long_short_ratio=to_float(derivatives_context.global_long_short_ratio),
        global_ratio_window_mean=to_float(derivatives_context.global_long_short_ratio_window_mean),
        global_ratio_window_percentile=to_float(
            derivatives_context.global_long_short_ratio_window_percentile
        ),
        taker_buy_sell_ratio=to_float(derivatives_context.taker_buy_sell_ratio),
        taker_window_mean=to_float(derivatives_context.taker_buy_sell_ratio_window_mean),
        taker_1h_value=to_float(derivatives_context.taker_buy_sell_ratio_1h),
        taker_1h_window_percentile=to_float(
            derivatives_context.taker_buy_sell_ratio_1h_window_percentile
        ),
        open_interest_change_pct=to_float(derivatives_context.open_interest_change_pct),
        coin_open_interest_change_pct=to_float(derivatives_context.coin_open_interest_change_pct),
        oi_window_mean=to_float(derivatives_context.open_interest_window_mean),
        price_oi_horizons=price_oi_horizons,
        spot_perp_flow=spot_perp_payload,
        top_trader_position_ratio=to_float(
            derivatives_context.top_trader_long_short_position_ratio
        ),
        top_trader_position_ratio_window_percentile=to_float(
            derivatives_context.top_trader_long_short_position_ratio_window_percentile
        ),
        realized_vol_percentile=to_float(derivatives_context.realized_vol_percentile),
        crowding_volatility_regime=derivatives_context.crowding_volatility_regime,
        crowding_high_pct=to_float(derivatives_context.crowding_high_pct),
        crowding_low_pct=to_float(derivatives_context.crowding_low_pct),
        crowding_state=derivatives_context.crowding_state,
        completeness=completeness,
    )

    return SentimentAssessmentBlock(
        sentiment_bias=bias,
        price_oi_state=cast(PriceOiState, oi_state),
        crowding_longs_risk=cast(CrowdingRisk, crowding_longs),
        crowding_shorts_risk=cast(CrowdingRisk, crowding_shorts),
        flow_confirmation=cast(FlowConfirmation, flow),
        data_quality=cast(DataQuality, data_quality),
        warnings=warnings,
        sentiment_context=sentiment_context,
        data_profile=data_profile,
    )
