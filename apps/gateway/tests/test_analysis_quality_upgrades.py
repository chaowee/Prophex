"""分析质量与提示词瘦身升级的契约断言：

1. 期现订单流对照：精确对齐已收盘 1h 窗口、剥离未收盘 K 线、区分现货主动承接与合约杠杆驱动；
   永续独有标的（HTTP 400）按品种缓存不支持状态并降级为 `spot_available=False`，不阻塞期货主链路。
2. 成交量分布结构区：合并连续高量筹码簇（HVN）、提取双峰间内部流动性真空带（LVN）并排除外侧影线；
   突出 POC 筹码墙拦截目标位时触发结构降档。
3. 时段主动流与被动吸收：日内周期拆分亚/欧/美三大交易时段主动买占比（日线及以上缺席）；
   放量上涨却伴随主动卖盘主导时识别为被动挂单吸收，量能确认收紧为 `mixed`。
4. 确定性图表结构接入：主周期识别结果浓缩进入 `market_facts.recognized_structures`，不带前端草稿坐标，不混入人工画布层。
5. 提示词受众隔离、裁判摘要保真、终稿/评估器精简输出契约与新增微观结构信号事件。
"""

from __future__ import annotations

import json
import math
import re
from datetime import datetime, timedelta, timezone

import httpx

from prophex_gateway.contracts.generated import DIGEST_UNCOVERED_SENTINEL
from prophex_gateway.json_types import JSONObject
from prophex_gateway.models.prompting import (
    DeterministicAnalysisBundle,
    PersonaKeyPoint,
    PersonaPopAnalysis,
    PriorPersonaSummary,
    PromptBuildRequest,
    SentimentAssessmentBlock,
    TechnicalAssessmentBlock,
)
from prophex_gateway.models.reports import StructuredLevels
from prophex_gateway.models.tasks import TaskCreateRequest, WorkflowConfig
from prophex_gateway.models.technical import (
    DerivativeMarketContext,
    MarketAnalysisSnapshot,
    MarketSnapshotCandle,
    MultiWindowStructure,
    NumericIndicator,
    RangeZone,
    SpotPerpFlowContext,
    StructureContext,
    TechnicalFacts,
)
from prophex_gateway.services.analysis.pop_validator_service import PopValidatorService
from prophex_gateway.services.analysis.recognition_context import (
    MAX_RECOGNIZED_STRUCTURES,
    build_recognized_structures,
)
from prophex_gateway.services.deterministic.assessments import (
    sentiment_assessment,
    technical_assessment,
)
from prophex_gateway.services.deterministic.plan_quality import target_blocked_by_poc_reason
from prophex_gateway.services.deterministic.plans import build_direction_plan
from prophex_gateway.services.deterministic.price_volume import build_volume_profile
from prophex_gateway.services.market.binance_client import BinanceClient
from prophex_gateway.services.market.market_levels import volume_profile_zones
from prophex_gateway.services.market.spot_perp_flow import (
    SpotPerpFlowCollector,
    compute_spot_perp_flow,
)
from prophex_gateway.services.prompt_builder.output_contract import build_output_contract
from prophex_gateway.services.prompt_builder.prompt_builder_service import PromptBuilderService
from prophex_gateway.services.recognition.recognition_service import RecognitionService
from prophex_gateway.services.technical.signal_event_service import build_signal_events

_BASE_TS = datetime(2026, 9, 1, 0, 0, tzinfo=timezone.utc)
_HOUR_MS = 3_600_000


def _kline_row(
    ts_ms: int,
    *,
    volume: str = "100",
    quote_volume: str,
    taker_buy_quote: str,
) -> dict[str, object]:
    return {
        "timestamp": ts_ms,
        "open": "100",
        "high": "101",
        "low": "99",
        "close": "100.5",
        "volume": volume,
        "quote_volume": quote_volume,
        "taker_buy_base_volume": "50",
        "taker_buy_quote_volume": taker_buy_quote,
    }


def _binance_kline_wire(ts_ms: int, quote_vol: str, taker_quote: str) -> list[object]:
    return [
        ts_ms,
        "100.0",
        "101.0",
        "99.0",
        "100.5",
        "100.0",
        ts_ms + _HOUR_MS - 1,
        quote_vol,
        120,
        "50.0",
        taker_quote,
        "0",
    ]


# ---------------------------------------------------------------------------
# 1. 期现订单流对照与永续独有标的优雅降级
# ---------------------------------------------------------------------------


def test_spot_perp_flow_aligns_closed_bars_and_separates_spot_absorption_from_perp_leverage() -> (
    None
):
    base_ms = int(_BASE_TS.timestamp() * 1000)
    now_ms = base_ms + 6 * _HOUR_MS + 900_000  # 第 6 根正在形成，前 6 根（0..5）已收盘

    # 现货主动买占比 60%，永续主动买占比 47%；第 6 根未收盘灌入极端反向值验证过滤生效。
    spot_rows = [
        _kline_row(base_ms + i * _HOUR_MS, quote_volume="4000", taker_buy_quote="2400")
        for i in range(6)
    ] + [_kline_row(base_ms + 6 * _HOUR_MS, quote_volume="90000", taker_buy_quote="0")]
    perp_rows = [
        _kline_row(base_ms + i * _HOUR_MS, quote_volume="10000", taker_buy_quote="4700")
        for i in range(6)
    ] + [_kline_row(base_ms + 6 * _HOUR_MS, quote_volume="90000", taker_buy_quote="90000")]

    spot_led = compute_spot_perp_flow(spot_rows, perp_rows, timeframe="1h", now_ms=now_ms)
    assert spot_led.spot_available is True
    assert spot_led.window_bars == 6
    assert spot_led.spot_taker_buy_ratio == "0.6000"
    assert spot_led.perp_taker_buy_ratio == "0.4700"
    assert spot_led.taker_buy_spread == "+0.1300"
    assert spot_led.spot_to_perp_volume_ratio == "0.4000"
    assert spot_led.flow_divergence_state == "spot_leading_buy"

    # 反向：现货偏弱（46%），永续高杠杆强力主动追多（58%）⇒ perp_leverage_buy，确定性情绪评估产出警示。
    perp_led_spot = [
        _kline_row(base_ms + i * _HOUR_MS, quote_volume="3000", taker_buy_quote="1380")
        for i in range(6)
    ]
    perp_led_perp = [
        _kline_row(base_ms + i * _HOUR_MS, quote_volume="15000", taker_buy_quote="8700")
        for i in range(6)
    ]
    perp_led = compute_spot_perp_flow(perp_led_spot, perp_led_perp, timeframe="1h", now_ms=now_ms)
    assert perp_led.flow_divergence_state == "perp_leverage_buy"

    assessment = sentiment_assessment(
        derivatives_context=DerivativeMarketContext(
            symbol="BTCUSDT",
            collected_at=_BASE_TS,
            funding_rate="0.0001",
            spot_perp_context=perp_led,
        )
    )
    assert "sentiment.spot_perp_divergence=perp_leverage_buy" in assessment.warnings


def test_perp_only_contract_spot_400_is_cached_and_leaves_futures_healthy() -> None:
    base_ms = int(_BASE_TS.timestamp() * 1000)
    spot_calls: list[str] = []
    futures_calls: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.host in {"data-api.binance.vision", "api.binance.com"}:
            spot_calls.append(str(request.url))
            return httpx.Response(
                400,
                content=json.dumps({"code": -1121, "msg": "Invalid symbol."}).encode(),
            )
        futures_calls.append(str(request.url))
        return httpx.Response(
            200,
            content=json.dumps([_binance_kline_wire(base_ms, "10000", "5200")]).encode(),
        )

    client = BinanceClient(
        client_factory=lambda: httpx.Client(transport=httpx.MockTransport(handler))
    )
    try:
        perp_rows = [
            _kline_row(base_ms + i * _HOUR_MS, quote_volume="10000", taker_buy_quote="5200")
            for i in range(6)
        ]
        collector = SpotPerpFlowCollector(
            binance_client=client,
            now_ms=lambda: base_ms + 7 * _HOUR_MS,
        )

        first = collector.collect("1000PEPEUSDT", perp_1h_rows=perp_rows)
        assert first is not None
        assert first.spot_available is False
        assert first.flow_divergence_state == "unavailable"
        assert len(spot_calls) == 1

        # 再次直接调用底层 get_spot_klines 时命中不支持交易对缓存，直接返回空列表且不再请求网络。
        assert client.get_spot_klines("1000PEPEUSDT", interval="1h", limit=5) == []
        assert len(spot_calls) == 1

        # 期货主链路未被熔断或退避污染，照常返回 K 线。
        klines = client.get_klines("1000PEPEUSDT", interval="1h", limit=5)
        assert len(klines) == 1
        assert len(futures_calls) == 1
    finally:
        client.shutdown()


# ---------------------------------------------------------------------------
# 2. 双峰筹码簇（HVN）、内部流动性真空带（LVN）与突出 POC 筹码墙扣分
# ---------------------------------------------------------------------------


def _candle(
    index: int,
    *,
    low: str,
    high: str,
    open_price: str | None = None,
    close: str | None = None,
    volume: str = "10",
    taker_buy_base: str | None = None,
    step: timedelta = timedelta(hours=1),
) -> MarketSnapshotCandle:
    return MarketSnapshotCandle(
        ts=_BASE_TS + step * index,
        open=open_price if open_price is not None else low,
        high=high,
        low=low,
        close=close if close is not None else high,
        volume=volume,
        taker_buy_base_volume=taker_buy_base,
    )


def test_volume_profile_zones_extracts_internal_lvn_between_hvn_peaks_and_ignores_outer_tails() -> (
    None
):
    candles = [
        _candle(0, low="99.0", high="99.9", volume="2"),
        _candle(1, low="100.0", high="100.9", volume="2"),
        _candle(2, low="101.0", high="101.9", volume="60"),
        _candle(3, low="102.0", high="102.9", volume="80"),
        _candle(4, low="103.0", high="103.9", volume="4"),
        _candle(5, low="104.0", high="104.9", volume="4"),
        _candle(6, low="105.0", high="105.9", volume="4"),
        _candle(7, low="106.0", high="106.9", volume="50"),
        _candle(8, low="107.0", high="107.9", volume="50"),
        _candle(9, low="108.0", high="108.9", volume="2"),
    ]
    zones = volume_profile_zones(candles, reference_range=5.0)

    assert len(zones.high_volume_clusters) == 2
    cluster_ranges = {str(item["range"]) for item in zones.high_volume_clusters}
    assert "101.0000-103.0000" in cluster_ranges
    assert "106.0000-108.0000" in cluster_ranges

    assert len(zones.low_volume_zones) == 1
    lvn = zones.low_volume_zones[0]
    assert lvn["range"] == "103.0000-106.0000"
    assert not any(str(item["range"]).startswith("99.") for item in zones.low_volume_zones)
    assert not any(str(item["range"]).endswith("109.0000") for item in zones.low_volume_zones)
    assert zones.poc_wall_price == "102.5"

    uniform = [
        _candle(idx, low=str(100 + idx), high=f"{100 + idx}.9", volume="20") for idx in range(6)
    ]
    assert volume_profile_zones(uniform, reference_range=5.0).poc_wall_price is None


def test_prominent_poc_wall_between_entry_and_target_downgrades_plan_grade_by_one_step() -> None:
    assert (
        target_blocked_by_poc_reason(direction="long", entry=92.0, target=110.0, poc=101.0, atr=5.0)
        == "plan.structure.target_crosses_poc:101.0000"
    )
    assert (
        target_blocked_by_poc_reason(direction="long", entry=92.0, target=110.0, poc=90.0, atr=5.0)
        is None
    )
    assert (
        target_blocked_by_poc_reason(direction="long", entry=92.0, target=110.0, poc=110.0, atr=5.0)
        is None
    )

    support = RangeZone(lower="90", upper="92")
    resistance = RangeZone(lower="110", upper="112")
    window = MultiWindowStructure(
        window=20,
        role="near",
        support_zone=support,
        resistance_zone=resistance,
        range_position_pct="50",
        atr="5",
        volatility_buffer="2",
        breakout_state="inside_range",
    )
    base_facts = TechnicalFacts(
        symbol="BTCUSDT",
        timeframe="1h",
        generated_at=_BASE_TS,
        price="93",
        atr=NumericIndicator(value="5", previous=None, direction="flat", available=True),
        atr_pct=NumericIndicator(value="0.05", previous=None, direction="flat", available=True),
        structure_context=StructureContext(
            state="上升趋势",
            state_code="rising_structure",
            support_zone=support,
            resistance_zone=resistance,
            poc_wall_price=None,
        ),
        multi_window_structure=[window],
    )
    tech_bias = TechnicalAssessmentBlock.model_construct(
        trend_bias="bullish",
        momentum_bias="bullish",
        data_quality="high",
        contradictions=[],
    )
    sent_quiet = SentimentAssessmentBlock.model_construct(
        flow_confirmation="mixed",
        crowding_longs_risk="unknown",
        crowding_shorts_risk="unknown",
    )

    unblocked = build_direction_plan(
        direction="long",
        technical_facts=base_facts,
        technical_assessment=tech_bias,
        sentiment_assessment=sent_quiet,
    )
    blocked_facts = base_facts.model_copy(
        update={
            "structure_context": base_facts.structure_context.model_copy(
                update={"poc_wall_price": "101"}
            )
        }
    )
    blocked = build_direction_plan(
        direction="long",
        technical_facts=blocked_facts,
        technical_assessment=tech_bias,
        sentiment_assessment=sent_quiet,
    )

    assert unblocked.grade == "A"
    assert blocked.grade == "B"
    assert blocked.status == "actionable"
    assert blocked.structure_penalty is not None
    assert blocked.structure_penalty.action == "downgrade"
    assert any(
        r.kind == "target_crosses_poc" and r.poc_price == "101.0000"
        for r in blocked.structure_penalty.reasons
    )


# ---------------------------------------------------------------------------
# 3. 亚欧美时段主动流切分与放量被动吸收识别
# ---------------------------------------------------------------------------


def test_session_taker_flow_splits_intraday_sessions_and_omits_daily_bars() -> None:
    intraday_candles = [
        *[
            _candle(hour, low="100", high="101", volume="100", taker_buy_base="30")
            for hour in range(0, 4)
        ],
        *[
            _candle(hour, low="100", high="101", volume="100", taker_buy_base="50")
            for hour in range(8, 12)
        ],
        *[
            _candle(hour, low="100", high="101", volume="100", taker_buy_base="72")
            for hour in range(14, 18)
        ],
    ]
    intraday_profile = build_volume_profile(
        MarketAnalysisSnapshot(symbol="BTCUSDT", timeframe="1h", candles=intraday_candles)
    )
    sessions = intraday_profile["session_taker_flow"]
    assert isinstance(sessions, dict)
    assert sessions["asia_00_08"]["taker_buy_ratio"] == 0.3
    assert sessions["europe_08_13"]["taker_buy_ratio"] == 0.5
    assert sessions["us_13_21"]["taker_buy_ratio"] == 0.72

    daily_candles = [
        _candle(
            day,
            low="100",
            high="105",
            volume="1000",
            taker_buy_base="600",
            step=timedelta(days=1),
        )
        for day in range(8)
    ]
    daily_profile = build_volume_profile(
        MarketAnalysisSnapshot(symbol="BTCUSDT", timeframe="1d", candles=daily_candles)
    )
    assert "session_taker_flow" not in daily_profile


def test_expanding_up_volume_with_aggressive_taker_selling_flags_passive_absorption() -> None:
    # 40 根满足双 20 根窗口覆盖；后 20 根单笔均额显著放大，而主动买仅占 25%（主动卖盘砸进被动买墙）。
    candles: list[MarketSnapshotCandle] = []
    for idx in range(40):
        base = 100.0 + idx * 0.5
        vol = 120.0 if idx < 20 else 240.0
        quote_vol = vol * base
        trades = 120 if idx < 20 else 150  # 单笔名义额放大 >1.25x
        candles.append(
            MarketSnapshotCandle(
                ts=_BASE_TS + timedelta(hours=idx),
                open=f"{base:.2f}",
                high=f"{base + 0.8:.2f}",
                low=f"{base - 0.3:.2f}",
                close=f"{base + 0.5:.2f}",
                volume=f"{vol:.1f}",
                quote_volume=f"{quote_vol:.1f}",
                trade_count=trades,
                taker_buy_base_volume=f"{vol * 0.25:.1f}",
            )
        )
    snapshot = MarketAnalysisSnapshot(
        symbol="BTCUSDT",
        timeframe="1h",
        candles=candles,
        volume_change_pct_window="32.0",
        trade_count_change_pct_window="18.0",
        price_change_pct_window="6.5",
        quote_volume_24h="50000000",
        trade_count_24h="25000",
    )
    zone = RangeZone(lower="100", upper="125")
    facts = TechnicalFacts(
        symbol="BTCUSDT",
        timeframe="1h",
        generated_at=_BASE_TS,
        price="120.00",
        atr=NumericIndicator(value="1.5", previous=None, direction="flat", available=True),
        atr_pct=NumericIndicator(value="0.013", previous=None, direction="flat", available=True),
        structure_context=StructureContext(
            state="上升趋势",
            state_code="rising_structure",
            support_zone=zone,
            resistance_zone=zone,
        ),
    )
    assessment = technical_assessment(
        snapshot=snapshot,
        technical_facts=facts,
        reference_technical_facts=[],
    )
    assert assessment.volume_confirmation == "mixed"
    assert "technical.volume_flow_divergence=passive_absorption" in assessment.system_observations
    assert any(
        obs.startswith("technical.taker_flow=aggressive_selling")
        for obs in assessment.system_observations
    )
    assert any(
        obs.startswith("technical.avg_trade_size=expanding")
        for obs in assessment.system_observations
    )


# ---------------------------------------------------------------------------
# 4. 确定性图表结构接入 market_facts.recognized_structures
# ---------------------------------------------------------------------------


def test_recognized_structures_compact_deterministic_scans_without_draft_coordinates() -> None:
    candles: list[MarketSnapshotCandle] = []
    for idx in range(180):
        wave = 18.0 * math.sin(idx / 5.5) + 0.12 * idx
        mid = 200.0 + wave
        candles.append(
            MarketSnapshotCandle(
                ts=_BASE_TS + timedelta(hours=idx),
                open=f"{mid - 1.2:.2f}",
                high=f"{mid + 2.5:.2f}",
                low=f"{mid - 2.5:.2f}",
                close=f"{mid + 1.1:.2f}",
                volume=f"{500 + (idx % 9) * 60}",
            )
        )
    snapshot = MarketAnalysisSnapshot(symbol="BTCUSDT", timeframe="1h", candles=candles)
    request = TaskCreateRequest(
        symbol="BTCUSDT",
        timeframe="1h",
        workflow=WorkflowConfig(core_steps=["technical"]),
    )
    structures = build_recognized_structures(
        RecognitionService(),
        snapshot=snapshot,
        request=request,
    )
    assert 1 <= len(structures) <= MAX_RECOGNIZED_STRUCTURES
    for entry in structures:
        assert "preview_draft" not in entry
        assert "adopt_draft" not in entry
        assert {"item_id", "category", "family", "direction", "title", "evidence"} <= set(entry)


# ---------------------------------------------------------------------------
# 5. 提示词受众隔离、裁判摘要保真、精简输出契约与新增信号事件
# ---------------------------------------------------------------------------


def test_prompt_diet_isolates_sentiment_strips_debug_and_preserves_judge_verdict() -> None:
    zone = RangeZone(lower="95", upper="105")
    candles = [
        _candle(idx, low=str(100 + idx * 0.2), high=str(101 + idx * 0.2), volume="120")
        for idx in range(30)
    ]
    snapshot = MarketAnalysisSnapshot(symbol="BTCUSDT", timeframe="1h", candles=candles)
    facts = TechnicalFacts(
        symbol="BTCUSDT",
        timeframe="1h",
        generated_at=_BASE_TS,
        price="106",
        atr=NumericIndicator(value="1.5", previous=None, direction="flat", available=True),
        atr_pct=NumericIndicator(value="0.014", previous=None, direction="flat", available=True),
        structure_context=StructureContext(
            state="上升结构",
            state_code="rising_structure",
            support_zone=zone,
            resistance_zone=zone,
        ),
    )
    derivatives = DerivativeMarketContext(
        symbol="BTCUSDT",
        collected_at=_BASE_TS,
        funding_rate="0.0001",
        open_interest="80000000",
        coin_open_interest="800",
        coin_open_interest_change_pct="+2.50%",
        sentiment_debug={"internal_probe_latency_ms": "42"},
    )
    bundle = DeterministicAnalysisBundle(
        technical_assessment=technical_assessment(
            snapshot=snapshot,
            technical_facts=facts,
            reference_technical_facts=[],
        ),
        sentiment_assessment=sentiment_assessment(derivatives_context=derivatives),
        structured_levels=StructuredLevels(
            observation_zone="98 - 100",
            invalidation_level="95",
            target_level="112",
            entry_hint="99",
        ),
    )
    judge_summary = PriorPersonaSummary(
        persona="Judge",
        analysis=PersonaPopAnalysis(
            direction="long",
            confidence=0.72,
            key_points=[PersonaKeyPoint(point="结构与资金流同向", evidence="market_facts")],
            risks=["跌破 95 结构失效"],
        ),
        summary_short="裁决采纳多头方案。",
        winner="long",
        selected_plan="long",
        reasoning="多头盈亏比与现货主动承接显著占优。",
        generated_at=_BASE_TS,
    )
    base_req = PromptBuildRequest(
        persona="Sentiment",
        output_language="zh-CN",
        task=TaskCreateRequest(
            symbol="BTCUSDT",
            timeframe="1h",
            workflow=WorkflowConfig(core_steps=["technical", "sentiment", "debate", "judge"]),
        ),
        snapshot=snapshot,
        technical_facts=facts,
        deterministic_analysis=bundle,
        derivatives_context=derivatives,
        prior_persona_summaries=[judge_summary],
        chart_content=[{"asset_id": "manual_1"}],
        recognized_structures=[{"item_id": "rec_1", "title": "双底颈线"}],
    )
    builder = PromptBuilderService()

    sentiment_prompt = builder.build(base_req).full_prompt
    assert "=== 结构化价位 ===" not in sentiment_prompt
    assert "=== 执行方案 ===" not in sentiment_prompt
    assert "=== 图表内容 ===" not in sentiment_prompt
    assert "internal_probe_latency_ms" not in sentiment_prompt
    assert '"sentiment_debug"' not in sentiment_prompt

    technical_prompt = builder.build(
        base_req.model_copy(update={"persona": "Technical"})
    ).full_prompt
    assert "=== 结构化价位 ===" in technical_prompt
    assert "=== 技术附录 ===" in technical_prompt
    assert "=== 执行方案 ===" not in technical_prompt
    assert "rec_1" in technical_prompt

    fr_prompt = builder.build(base_req.model_copy(update={"persona": "FinalReporter"})).full_prompt
    assert '"winner":"long"' in fr_prompt
    assert '"selected_plan":"long"' in fr_prompt
    assert "多头盈亏比与现货主动承接显著占优。" in fr_prompt


def test_lean_final_reporter_and_evaluator_contracts_validate_without_degradation() -> None:
    fr_contract = build_output_contract("FinalReporter", "zh-CN")
    assert '"report_digest"' in fr_contract
    assert '"market_structure"' in fr_contract
    assert '"execution_and_risk"' in fr_contract
    assert '"narrative":' not in fr_contract
    assert '"sections":' not in fr_contract
    assert '"report_structured_levels":' not in fr_contract
    assert '"report_facts":' not in fr_contract
    assert '"chart_suggestions":' not in fr_contract

    ev_contract = build_output_contract("Evaluator", "zh-CN")
    assert '"overall_score"' in ev_contract
    assert '"analysis":' not in ev_contract
    assert '"narrative":' not in ev_contract
    assert '"sections":' not in ev_contract

    validator = PopValidatorService()
    fr_payload: JSONObject = {
        "persona": "FinalReporter",
        "analysis": {
            "direction": "long",
            "confidence": 0.68,
            "cited_asset_ids": [],
        },
        "summary_short": "多头回踩承接有效，按计划执行。",
        "data_gaps": [],
        "data_sources_used": ["market_facts"],
        "report_summary_thesis": "价格回踩支撑带获现货主动买盘承接，维持做多计划。",
        "report_digest": {
            "market_structure": ["上升结构完整，支撑带 98-100 未破。"],
            "flow_and_positioning": ["现货主动买占比领先永续。"],
            "ic_verdict": [DIGEST_UNCOVERED_SENTINEL],
            "execution_and_risk": ["回踩 99 观察入场，跌破 95 结构作废。"],
            "historical_comparison_summary": None,
        },
        "generated_at": "2026-09-01T00:00:00+00:00",
    }
    fr_result = validator.validate(fr_payload)
    assert fr_result.degraded_reason is None
    assert fr_result.pop.summary_short == "多头回踩承接有效，按计划执行。"

    ev_payload: JSONObject = {
        "persona": "Evaluator",
        "summary_short": "终稿数值与系统计划一致，予以放行。",
        "data_gaps": [],
        "data_sources_used": ["market_facts", "final_report"],
        "overall_score": 0.88,
        "consistency": 0.9,
        "data_accuracy": 0.9,
        "actionability": 0.85,
        "is_passed": True,
        "evaluation_summary": "逻辑闭环且点位与授权结构一致。",
        "issues": [],
        "repair_suggestions": [],
        "generated_at": "2026-09-01T00:00:00+00:00",
    }
    ev_result = validator.validate(ev_payload)
    assert ev_result.degraded_reason is None
    assert ev_result.pop.is_passed is True


def test_coin_oi_and_spot_perp_signal_events_render_cleanly_in_both_languages() -> None:
    zone = RangeZone(lower="95", upper="105")
    snapshot = MarketAnalysisSnapshot(
        symbol="BTCUSDT",
        timeframe="1h",
        candles=[_candle(0, low="99", high="101", volume="500")],
    )
    facts = TechnicalFacts(
        symbol="BTCUSDT",
        timeframe="1h",
        generated_at=_BASE_TS,
        price="100",
        atr=NumericIndicator(value="2", previous=None, direction="flat", available=True),
        atr_pct=NumericIndicator(value="0.02", previous=None, direction="flat", available=True),
        structure_context=StructureContext(
            state="上升结构",
            state_code="rising_structure",
            support_zone=zone,
            resistance_zone=zone,
        ),
    )
    derivatives = DerivativeMarketContext(
        symbol="BTCUSDT",
        collected_at=_BASE_TS,
        coin_open_interest="1250",
        coin_open_interest_change_pct="+3.40%",
        coin_open_interest_horizons={"1h": "+3.40%", "4h": "+4.10%"},
        price_change_horizons={"1h": "+1.80%", "4h": "+2.50%"},
        spot_perp_context=SpotPerpFlowContext(
            spot_available=True,
            timeframe="1h",
            window_bars=12,
            spot_taker_buy_ratio="0.5700",
            perp_taker_buy_ratio="0.4800",
            taker_buy_spread="+0.0900",
            spot_to_perp_volume_ratio="0.4500",
            flow_divergence_state="spot_leading_buy",
        ),
    )
    bundle = DeterministicAnalysisBundle(
        technical_assessment=TechnicalAssessmentBlock(
            trend_bias="bullish",
            structure_state="上升结构",
            momentum_bias="bullish",
            volume_confirmation="confirmed",
            volatility_regime="normal",
            breakout_validity="range_bound",
            data_quality="high",
        ),
        sentiment_assessment=SentimentAssessmentBlock(
            sentiment_bias="bullish",
            price_oi_state="new_longs",
            crowding_longs_risk="low",
            crowding_shorts_risk="low",
            flow_confirmation="confirmed_buying",
            data_quality="high",
        ),
    )

    for language in ("zh-CN", "en-US"):
        events = {
            ev.indicator: ev
            for ev in build_signal_events(
                snapshot=snapshot,
                technical_facts=facts,
                derivatives_context=derivatives,
                deterministic_analysis=bundle,
                language=language,
            )
        }
        assert events["coin_oi_regime"].direction == "bullish"
        assert events["spot_perp_flow"].direction == "bullish"
        assert events["spot_perp_flow"].strength == "strong"
        if language == "en-US":
            assert not re.search(r"[\u4e00-\u9fff]", events["coin_oi_regime"].basis)
            assert not re.search(r"[\u4e00-\u9fff]", events["spot_perp_flow"].basis)
