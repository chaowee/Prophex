"""提示词的**载荷构造**：从请求里取出各块，定形成进 prompt 的 JSON。

从 `prompt_builder_service` 拆出来的（那支文件撞了 750 行预算）。这里全是纯函数：
输入 `PromptBuildRequest`，输出一个块；不碰渲染、不碰层序、不读库。
`PromptBuilderService` 保留同名薄委托，调用点与既有用例面不变。

 删掉了 `kline_summary` 那一族（`KlineSummaryBlock` 与 `recent_key_level_tests`）：
八个字段里只有 `latest_volume` 一个真的进过提示词，其余七个算了从不渲染，而那个唯一有读者的
字段换来的是一句"最新成交量"——同一份快照里的 `volume_profile` 已经说了量的事，那一句是重复。
"""

from __future__ import annotations

from collections.abc import Sequence

from prophex_gateway.localization import normalize_output_language
from prophex_gateway.models.prompting import (
    DeterministicAnalysisBundle,
    MarketBackgroundBlock,
    MarketFactsBlock,
    PromptBuildRequest,
    SentimentFactsPlaceholder,
    SharedPromptInputs,
    TechnicalFactsPromptBlock,
)
from prophex_gateway.models.technical import (
    DerivativeMarketContext,
    MarketAnalysisSnapshot,
    TechnicalFacts,
)
from prophex_gateway.services.deterministic.helpers import facts_trend_topology
from prophex_gateway.services.deterministic.price_volume import (
    build_price_action,
    build_volume_profile,
    taker_flow_reading,
)
from prophex_gateway.services.infra.price_metrics import finite_price
from prophex_gateway.services.market.forming_bar import build_forming_bar_context
from prophex_gateway.services.market.helpers import price_is_usable


def sentiment_evidence_lines(context: DerivativeMarketContext, language: str) -> list[str]:
    """情绪附录的证据行，按输出语言现造（EN 运行拿英文行，ZH 运行与采集面同句）。

    采集层持久化进行情库的 `sentiment_evidence` 是中文面——行情库与某一次运行的
    输出语言无关，存储的语言不能跟着运行走。所以提示词与报告快照（同一份定形，
    ）在**构建时**从结构化读数重建这一列：中文面与 `build_sentiment_evidence`
    的既有句子逐字一致（zh 运行不变），英文面是它的镜像。缺格不造行（与采集层
    同一判据：没有的读数不假装有）；分位缺失时整个后缀不发，不写"无分位"。
    """
    english = normalize_output_language(language) == "en-US"

    def percentile_suffix(field: str | None) -> str:
        if not field:
            return ""
        rank = f"p{field}"
        return f"，自身分位 {rank}" if not english else f", self percentile {rank}"

    lines: list[str] = []
    if context.funding_rate:
        change = context.funding_rate_change_bps or "--"
        lines.append(
            f"资金费率当前为 {context.funding_rate}，变化 {change}"
            if not english
            else f"Current funding rate {context.funding_rate}, change {change}"
        )
    if context.open_interest_change_pct:
        lines.append(
            f"持仓量窗口变化 {context.open_interest_change_pct}"
            if not english
            else f"Open interest window change {context.open_interest_change_pct}"
        )
    if context.global_long_short_ratio:
        change = context.global_long_short_ratio_change_pct or "--"
        lines.append(
            f"全市场多空比 {context.global_long_short_ratio}，变化 {change}"
            f"{percentile_suffix(context.global_long_short_ratio_window_percentile)}"
            if not english
            else f"Global long/short ratio {context.global_long_short_ratio}, change {change}"
            f"{percentile_suffix(context.global_long_short_ratio_window_percentile)}"
        )
    if context.taker_buy_sell_ratio:
        change = context.taker_buy_sell_ratio_change_pct or "--"
        lines.append(
            f"主动买卖比(5m) {context.taker_buy_sell_ratio}，变化 {change}"
            if not english
            else f"Taker buy/sell ratio (5m) {context.taker_buy_sell_ratio}, change {change}"
        )
    if context.taker_buy_sell_ratio_1h:
        lines.append(
            f"主动买卖比(1h) {context.taker_buy_sell_ratio_1h}"
            f"{percentile_suffix(context.taker_buy_sell_ratio_1h_window_percentile)}"
            if not english
            else f"Taker buy/sell ratio (1h) {context.taker_buy_sell_ratio_1h}"
            f"{percentile_suffix(context.taker_buy_sell_ratio_1h_window_percentile)}"
        )
    return lines


def market_facts(
    snapshot: MarketAnalysisSnapshot,
    backgrounds: Sequence[MarketBackgroundBlock],
    recognized_structures: Sequence[dict[str, object]] = (),
    *,
    technical_facts: TechnicalFacts | None = None,
    output_language: str = "zh-CN",
) -> MarketFactsBlock:
    """5. 市场事实那一块：行情快照、派生价量、按周期背景、盘中只读旁轨与主周期确定性识别结构。

    `live_price` 取快照冻结的实时价（按下分析那一刻）；末根收盘价不在这里重复——
    技术评估层的 `trend_context.price` 是它唯一的声明处。同一份定形既给提示词，
    也给报告输入快照；两处不各拼一遍。
    """
    return MarketFactsBlock(
        symbol=snapshot.symbol,
        timeframe=snapshot.timeframe,
        live_price=snapshot.live_price,
        live_price_at=snapshot.live_price_at,
        quote_volume_24h=snapshot.quote_volume_24h,
        trade_count_24h=snapshot.trade_count_24h,
        price_action=build_price_action(snapshot, output_language=output_language),
        volume_profile=build_volume_profile(snapshot),
        backgrounds=list(backgrounds),
        recognized_structures=[dict(item) for item in recognized_structures],
        forming_bar_context=build_forming_bar_context(
            snapshot,
            technical_facts=technical_facts,
            language=output_language,
        ),
    )


def technical_appendix(facts: TechnicalFacts) -> TechnicalFactsPromptBlock:
    """构造统一技术附录载荷块（客观价格结构底座 + 本次激活指标读数 + 同源常规背离）。"""
    return TechnicalFactsPromptBlock(
        price_structure={
            "indicator_mode": facts.indicator_mode,
            "price": facts.price,
            "atr": facts.atr.model_dump(mode="json"),
            "atr_pct": facts.atr_pct.model_dump(mode="json"),
            "structure_context": facts.structure_context.model_dump(mode="json"),
        },
        multi_window_structure=[
            item.model_dump(mode="json") for item in facts.multi_window_structure
        ],
        indicator_readings=[item.model_dump(mode="json") for item in facts.indicator_readings],
        divergence_readings=[item.model_dump(mode="json") for item in facts.divergence_readings],
    )


def sentiment_appendix(
    request: PromptBuildRequest,
) -> SentimentFactsPlaceholder:
    """情绪附录：把衍生品上下文摊平成一块。

    `available` 判据是"四个主来源有没有一个非空"；都空时 `source` 落回 `placeholder`，
    并带一条 `sentiment_facts_partially_available` 说明——**不假装有数据**。
    """
    return sentiment_appendix_from(
        request.derivatives_context,
        quote_volume_24h=request.snapshot.quote_volume_24h,
        trade_count_24h=request.snapshot.trade_count_24h,
        output_language=request.output_language,
    )


def sentiment_appendix_from(
    context: DerivativeMarketContext,
    *,
    quote_volume_24h: str | None,
    trade_count_24h: str | None,
    output_language: str,
) -> SentimentFactsPlaceholder:
    """`sentiment_appendix` 的纯构造体：共享包与旧路径共用这一份。"""
    available = bool(
        context.funding_rate
        or context.open_interest
        or context.global_long_short_ratio
        or context.taker_buy_sell_ratio
    )
    return SentimentFactsPlaceholder(
        available=available,
        source="derivatives_context" if available else "placeholder",
        timeframe=None,
        funding_rate=context.funding_rate,
        open_interest=context.open_interest,
        funding_rate_previous=context.funding_rate_previous,
        open_interest_previous=context.open_interest_previous,
        open_interest_change_pct=context.open_interest_change_pct,
        global_long_short_ratio=context.global_long_short_ratio,
        global_long_short_ratio_previous=context.global_long_short_ratio_previous,
        top_trader_long_short_account_ratio=context.top_trader_long_short_account_ratio,
        top_trader_long_short_position_ratio=context.top_trader_long_short_position_ratio,
        taker_buy_sell_ratio=context.taker_buy_sell_ratio,
        mark_price=context.mark_price,
        index_price=context.index_price,
        premium_index=context.premium_index,
        quote_volume_24h=quote_volume_24h,
        trade_count_24h=trade_count_24h,
        funding_rate_change_bps=context.funding_rate_change_bps,
        global_long_short_ratio_change_pct=context.global_long_short_ratio_change_pct,
        taker_buy_sell_ratio_change_pct=context.taker_buy_sell_ratio_change_pct,
        funding_window_mean=context.funding_window_mean,
        open_interest_window_mean=context.open_interest_window_mean,
        global_long_short_ratio_window_mean=context.global_long_short_ratio_window_mean,
        taker_buy_sell_ratio_window_mean=context.taker_buy_sell_ratio_window_mean,
        sentiment_direction=context.sentiment_direction,
        realized_vol_percentile=context.realized_vol_percentile,
        crowding_volatility_regime=context.crowding_volatility_regime,
        crowding_high_pct=context.crowding_high_pct,
        crowding_low_pct=context.crowding_low_pct,
        crowding_state=context.crowding_state,
        sentiment_data_completeness=context.sentiment_data_completeness,
        # 证据行按输出语言现造（存储面保持中文，见本函数的 docstring）。
        evidence=sentiment_evidence_lines(context, output_language),
        debug=dict(context.sentiment_debug),
        notes=[] if available else ["sentiment_facts_partially_available"],
    )


def reference_summaries(
    reference_snapshots: Sequence[MarketAnalysisSnapshot],
    reference_technical_facts: Sequence[TechnicalFacts],
) -> list[dict[str, object]]:
    """参考周期的**摘要**（不是附录）：每个周期一段紧凑的事实。

    `zip(..., strict=True)`：两份清单长度不齐是调用方把账拼错了，这里直接炸，
    不静默少送一个周期。

    区间位置与振幅只吃**能解析的价格**：占位价（`"0"`）混进来会把最低价拉成 0，整段"位置"
    就变成一个不存在的读数。整窗横平时位置给 `None`，不再用 `max(振幅, 0.01)` 兜出
    一个假的 50%。
    """
    summaries: list[dict[str, object]] = []
    for snapshot, facts in zip(reference_snapshots, reference_technical_facts, strict=True):
        valid_rows: list[tuple[float, float, float]] = []
        for candle in snapshot.candles:
            high = finite_price(candle.high)
            low = finite_price(candle.low)
            close = finite_price(candle.close)
            if (
                high is not None
                and low is not None
                and close is not None
                and price_is_usable(high)
                and price_is_usable(low)
                and price_is_usable(close)
            ):
                valid_rows.append((high, low, close))
        if valid_rows:
            highs = [row[0] for row in valid_rows]
            lows = [row[1] for row in valid_rows]
            closes = [row[2] for row in valid_rows]
            period_high = max(highs)
            period_low = min(lows)
            latest_close = closes[-1]
            first_close = closes[0]
            range_size = period_high - period_low
            position_pct = (
                round((latest_close - period_low) / range_size * 100, 1) if range_size > 0 else None
            )
            range_pct = round(range_size / first_close * 100, 2) if first_close > 0 else None
        else:
            position_pct = None
            range_pct = None

        volumes = [finite_price(candle.volume) for candle in snapshot.candles]
        usable_volumes = [volume for volume in volumes if volume is not None]
        avg_volume = sum(usable_volumes) / len(usable_volumes) if usable_volumes else None
        latest_volume = usable_volumes[-1] if usable_volumes else None
        volume_ratio = (
            round(latest_volume / avg_volume, 2)
            if latest_volume is not None and avg_volume is not None and avg_volume > 0
            else None
        )
        taker_flow = taker_flow_reading(snapshot.candles)

        macd_r = facts.find_reading("macd")
        rsi_r = facts.find_reading("rsi")
        dmi_r = facts.find_reading("dmi")
        summary: dict[str, object] = {
            "timeframe": snapshot.timeframe,
            "price": facts.price,
            "trend_topology": facts_trend_topology(facts),
            "structure_state": facts.structure_context.state,
            "support_zone": facts.structure_context.support_zone.model_dump(mode="json"),
            "resistance_zone": facts.structure_context.resistance_zone.model_dump(mode="json"),
            "macd_zero_axis": macd_r.macd_zero_axis if macd_r and macd_r.available else "unknown",
            "rsi_regime": rsi_r.rsi_regime if rsi_r and rsi_r.available else "unknown",
            "adx_trend_bias": dmi_r.bias if dmi_r and dmi_r.available else "unknown",
            "active_indicators": [
                {"label": item.label, "bias": item.bias, "state": item.state}
                for item in facts.indicator_readings
                if item.available
            ],
            "latest_volume": snapshot.candles[-1].volume if snapshot.candles else None,
            "volume_vs_avg_ratio": volume_ratio,
            "taker_buy_ratio": taker_flow.get("value"),
            "position_in_range_pct": position_pct,
            "range_amplitude_pct": range_pct,
            "candle_count": len(snapshot.candles),
        }
        summaries.append(summary)
    return summaries


def reference_timeframe_summaries(request: PromptBuildRequest) -> list[dict[str, object]]:
    """请求入口的薄包装；快照构造直接调 `reference_summaries` 吃原始两表。"""
    return reference_summaries(request.reference_snapshots, request.reference_technical_facts)


def build_shared_inputs(
    *,
    snapshot: MarketAnalysisSnapshot,
    technical_facts: TechnicalFacts,
    deterministic_analysis: DeterministicAnalysisBundle,
    derivatives_context: DerivativeMarketContext,
    backgrounds: Sequence[MarketBackgroundBlock],
    reference_snapshots: Sequence[MarketAnalysisSnapshot],
    reference_technical_facts: Sequence[TechnicalFacts],
    output_language: str,
    recognized_structures: Sequence[dict[str, object]] = (),
) -> SharedPromptInputs:
    """一次分析只构造一次的五条共享输入。

    五条内容对所有角色是同一份事实；`PromptBuilderService` 仍按 `persona_layers`
    的受众表把它们投影给不同角色。`deterministic_analysis` 做深拷贝：方案选择会改
    context 上那一份，编排层用清缓存的方式让后续角色重新拿最新版。
    """
    return SharedPromptInputs(
        market_facts=market_facts(
            snapshot,
            backgrounds,
            recognized_structures,
            technical_facts=technical_facts,
            output_language=output_language,
        ),
        technical_facts=technical_appendix(technical_facts),
        reference_timeframe_summaries=reference_summaries(
            reference_snapshots, reference_technical_facts
        ),
        deterministic_analysis=deterministic_analysis.model_copy(deep=True),
        sentiment_facts=sentiment_appendix_from(
            derivatives_context,
            quote_volume_24h=snapshot.quote_volume_24h,
            trade_count_24h=snapshot.trade_count_24h,
            output_language=output_language,
        ),
    )
