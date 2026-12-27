from __future__ import annotations

from datetime import datetime, timezone

import pytest
from pydantic import ValidationError

from prophex_gateway.contracts.generated import (
    MaFanOrder,
    PriceVsAverage,
    StructureState,
)
from prophex_gateway.models.technical import (
    DerivativeMarketContext,
    IndicatorLineReading,
    IndicatorReading,
    IndicatorSpec,
    MaFan,
    MarketAnalysisSnapshot,
    MarketSnapshotCandle,
    NumericIndicator,
    RangeZone,
    StructureContext,
    TechnicalFacts,
)
from prophex_gateway.services.deterministic import assessments
from prophex_gateway.services.deterministic.trend_readings import (
    ema_stack_topology,
    sentiment_bias,
)
from prophex_gateway.services.technical.indicator_semantics import evaluate_indicators


def _production_ema_summary(closes: list[float]) -> str:
    readings, _ = evaluate_indicators(
        [IndicatorSpec(type="ema", params=[12, 50, 144, 200])],
        opens=closes,
        highs=[c + 1.0 for c in closes],
        lows=[c - 1.0 for c in closes],
        closes=closes,
        volumes=[100.0] * len(closes),
        taker_buy_volumes=[50.0] * len(closes),
        atr_series=[2.0] * len(closes),
    )
    return readings[0].summary


_BULLISH_EMA_STACK = _production_ema_summary([float(80 + i * 0.5) for i in range(240)])
_BEARISH_EMA_STACK = _production_ema_summary([float(220 - i * 0.5) for i in range(240)])
_MIXED_EMA_STACK = _production_ema_summary([float(80 + i * 0.5) for i in range(230)] + [180.0] * 10)


def _num(value: str | None = None) -> NumericIndicator:
    return NumericIndicator(
        value=value, previous=None, direction="flat", available=value is not None
    )


def _snapshot(*, empty: bool = False, timeframe: str = "1d") -> MarketAnalysisSnapshot:
    candle = MarketSnapshotCandle(
        ts=datetime(2026, 8, 13, tzinfo=timezone.utc),
        open="100",
        high="101",
        low="99",
        close="100",
        volume="1000",
    )
    return MarketAnalysisSnapshot(
        symbol="BTCUSDT", timeframe=timeframe, candles=[] if empty else [candle]
    )


def _facts(
    ema_stack: str,
    price_vs_ema200: PriceVsAverage = "above",
    *,
    ema12: str | None = "99",
    ema144: str | None = "98",
    ema169: str | None = "97",
    ema200: str | None = "96",
    price: str | None = "100",
    timeframe: str = "1d",
    state_code: StructureState = "range",
    include_ema: bool = True,
) -> TechnicalFacts:
    zone = RangeZone(lower="95", upper="108")
    topology = ema_stack_topology(ema_stack)
    fan_order: MaFanOrder = (
        "stacked_up"
        if topology == "bullish"
        else "stacked_down"
        if topology == "bearish"
        else "mixed"
    )
    lines = [
        IndicatorLineReading(
            name="ema12",
            value=ema12,
            direction="flat",
            price_vs_line="above" if ema12 is not None else "unknown",
            available=ema12 is not None,
        ),
        IndicatorLineReading(
            name="ema144",
            value=ema144,
            direction="flat",
            price_vs_line="above" if ema144 is not None else "unknown",
            available=ema144 is not None,
        ),
        IndicatorLineReading(
            name="ema169",
            value=ema169,
            direction="flat",
            price_vs_line="above" if ema169 is not None else "unknown",
            available=ema169 is not None,
        ),
        IndicatorLineReading(
            name="ema200",
            value=ema200,
            direction="flat",
            price_vs_line=price_vs_ema200 if ema200 is not None else "unknown",
            available=ema200 is not None,
        ),
    ]
    avail = all(line.available for line in lines)
    readings = (
        [
            IndicatorReading(
                type="ema",
                params=[12, 144, 169, 200],
                label="EMA(12,144,169,200)",
                group="trend",
                pane="main",
                available=avail,
                warmup_bars=600,
                bias="bullish"
                if topology == "bullish"
                else "bearish"
                if topology == "bearish"
                else "neutral",
                state=fan_order if avail else "warming_up",
                summary=ema_stack,
                lines=lines,
                fan=MaFan(order=fan_order, available=avail),
            )
        ]
        if include_ema
        else []
    )
    return TechnicalFacts(
        symbol="BTCUSDT",
        timeframe=timeframe,
        generated_at=datetime(2026, 8, 13, tzinfo=timezone.utc),
        price=price or "0",
        atr=_num("2" if avail or include_ema is False else None),
        atr_pct=_num("0.02" if avail or include_ema is False else None),
        structure_context=StructureContext(
            state="range",
            state_code=state_code,
            support_zone=zone,
            resistance_zone=zone,
        ),
        multi_window_structure=[],
        indicator_readings=readings,
        candle_signals=[],
    )


def test_ema_stack_topology_parser() -> None:
    """均线排列解析函数同时兼容生产中文摘要与语义枚举串。"""
    assert ema_stack_topology(_BULLISH_EMA_STACK) == "bullish"
    assert ema_stack_topology(_BEARISH_EMA_STACK) == "bearish"
    assert ema_stack_topology(_MIXED_EMA_STACK) == "mixed"
    assert ema_stack_topology("mixed") == "mixed"
    assert ema_stack_topology("bullish") == "bullish"


def test_trend_bias_from_production_ema_stack() -> None:
    """生产路径产出的多头均线读数应判出 bullish 趋势偏置。"""
    result = assessments.technical_assessment(
        snapshot=_snapshot(),
        technical_facts=_facts(_BULLISH_EMA_STACK, price_vs_ema200="above"),
        reference_technical_facts=[],
    )
    assert result.trend_bias == "bullish"


def test_timeframe_alignment_from_production_ema_stack() -> None:
    """主周期 1d 时，1w 归背景、4h 归时机，两侧各自读数。"""
    result = assessments.technical_assessment(
        snapshot=_snapshot(),
        technical_facts=_facts(_BULLISH_EMA_STACK, price_vs_ema200="above"),
        reference_technical_facts=[
            _facts(_BULLISH_EMA_STACK, price_vs_ema200="above", timeframe="1w"),
            _facts(_BULLISH_EMA_STACK, price_vs_ema200="above", timeframe="4h"),
        ],
        reference_snapshots=[_snapshot(timeframe="1w"), _snapshot(timeframe="4h")],
    )
    assert result.timeframe_alignment.higher.alignment == "aligned_bullish"
    assert result.timeframe_alignment.higher.score == 1.0
    assert [item.timeframe for item in result.timeframe_alignment.higher.detail] == ["1w"]
    assert [item.side for item in result.timeframe_alignment.lower.detail] == ["lower"]
    assert "higher_timeframe_alignment=aligned_bullish" in result.system_observations
    assert "lower_timeframe_alignment=aligned_bullish" in result.system_observations


def test_a_side_without_references_stays_empty_and_silent() -> None:
    """1d 分析只配了 1w：低周期那一侧结构上不存在，不发观察行、不算不足。"""
    result = assessments.technical_assessment(
        snapshot=_snapshot(),
        technical_facts=_facts(_BULLISH_EMA_STACK, price_vs_ema200="above"),
        reference_technical_facts=[_facts(_BULLISH_EMA_STACK, timeframe="1w")],
        reference_snapshots=[_snapshot(timeframe="1w")],
    )
    assert result.timeframe_alignment.lower.detail == []
    assert not any(
        item.startswith("lower_timeframe_alignment") for item in result.system_observations
    )


def test_only_the_higher_side_disagreement_is_a_contradiction() -> None:
    """低周期之间不一致只作观察，高周期内部冲突才记入 contradictions。"""
    lower_mixed = assessments.technical_assessment(
        snapshot=_snapshot(),
        technical_facts=_facts(_BULLISH_EMA_STACK, price_vs_ema200="above"),
        reference_technical_facts=[
            _facts(_BULLISH_EMA_STACK, timeframe="1w"),
            _facts(_BEARISH_EMA_STACK, price_vs_ema200="below", timeframe="4h"),
        ],
        reference_snapshots=[_snapshot(timeframe="1w"), _snapshot(timeframe="4h")],
    )
    assert lower_mixed.timeframe_alignment.higher.alignment == "aligned_bullish"
    assert lower_mixed.timeframe_alignment.lower.alignment == "aligned_bearish"
    assert "technical.higher_timeframe_alignment=mixed" not in lower_mixed.contradictions

    higher_mixed = assessments.technical_assessment(
        snapshot=_snapshot(),
        technical_facts=_facts(_BULLISH_EMA_STACK, price_vs_ema200="above"),
        reference_technical_facts=[
            _facts(_BULLISH_EMA_STACK, timeframe="1w"),
            _facts(_BEARISH_EMA_STACK, price_vs_ema200="below", timeframe="3d"),
        ],
        reference_snapshots=[_snapshot(timeframe="1w"), _snapshot(timeframe="3d")],
    )
    assert higher_mixed.timeframe_alignment.higher.alignment == "mixed"
    assert "technical.higher_timeframe_alignment=mixed" in higher_mixed.contradictions


def test_an_all_neutral_reference_side_does_not_lower_data_quality() -> None:
    """参考周期全中性是行情读数，不是数据缺失。"""
    result = assessments.technical_assessment(
        snapshot=_snapshot(),
        technical_facts=_facts(_BULLISH_EMA_STACK, price_vs_ema200="above"),
        reference_technical_facts=[
            _facts(_MIXED_EMA_STACK, ema144="99", ema169="97", ema200="98", timeframe="1w")
        ],
        reference_snapshots=[_snapshot(timeframe="1w")],
    )
    assert result.timeframe_alignment.higher.alignment == "insufficient"
    assert result.data_quality == "medium"


def test_trend_context_topology_outputs_semantic_enum() -> None:
    """trend_context['ema_stack']['topology'] 输出稳定语义枚举。"""
    result = assessments.technical_assessment(
        snapshot=_snapshot(),
        technical_facts=_facts(_BULLISH_EMA_STACK, price_vs_ema200="above"),
        reference_technical_facts=[],
    )
    assert result.trend_context is not None
    topology = result.trend_context["ema_stack"]["topology"]
    assert topology == "bullish"


def test_trend_bias_is_neutral_when_price_sits_on_ema200() -> None:
    """多头排列顺势贴靠慢速核心锚点（at）保留多头回踩偏置；纠缠震荡贴线保持 neutral。"""
    pullback = assessments.technical_assessment(
        snapshot=_snapshot(),
        technical_facts=_facts(_BULLISH_EMA_STACK, price_vs_ema200="at"),
        reference_technical_facts=[],
    )
    assert pullback.trend_bias == "bullish"
    trend_context = pullback.trend_context
    assert trend_context is not None
    assert trend_context["price_vs_key_levels"]["vs_ema200"]["position"] == "at"

    mixed = assessments.technical_assessment(
        snapshot=_snapshot(),
        technical_facts=_facts(_MIXED_EMA_STACK, price_vs_ema200="at", state_code="range"),
        reference_technical_facts=[],
    )
    assert mixed.trend_bias == "neutral"


def test_pullback_in_rising_structure_above_slow_anchor_keeps_bullish_bias() -> None:
    """顺势健康回踩导致快均线短暂纠缠时，只要价格仍守住核心慢线且大结构为 HH+HL，维持多头偏置。"""
    pullback_facts = _facts(
        _MIXED_EMA_STACK,
        price_vs_ema200="above",
        ema12="97",
        ema144="99",
        ema169="98",
        ema200="95",
        state_code="rising_structure",
    )
    result = assessments.technical_assessment(
        snapshot=_snapshot(),
        technical_facts=pullback_facts,
        reference_technical_facts=[],
    )
    assert result.trend_bias == "bullish"


def test_naked_k_and_short_history_reference_fallback_to_swing_structure() -> None:
    """无均线或周线预热不足时，参考周期自动回退该周期摆动结构参与多周期对齐。"""
    main_naked = _facts(_MIXED_EMA_STACK, state_code="rising_structure", include_ema=False)
    ref_weekly = _facts(
        _MIXED_EMA_STACK,
        ema12="99",
        ema144=None,
        ema169=None,
        ema200=None,
        timeframe="1w",
        state_code="rising_structure",
    )
    result = assessments.technical_assessment(
        snapshot=_snapshot(timeframe="1d"),
        technical_facts=main_naked,
        reference_technical_facts=[ref_weekly],
        reference_snapshots=[_snapshot(timeframe="1w")],
    )
    assert result.trend_bias == "bullish"
    assert result.timeframe_alignment.higher.alignment == "aligned_bullish"
    assert result.timeframe_alignment.higher.score == 1.0


def test_single_bar_volume_surge_confirms_breakout_attempt() -> None:
    """宏观窗口量变尚未翻正时，突破当根成交量 >=1.3x 20 根均量且主动买盘占优即可确认真突破。"""
    prior = [
        MarketSnapshotCandle(
            ts=datetime(2026, 8, 1, tzinfo=timezone.utc),
            open="100",
            high="101",
            low="99",
            close="100",
            volume="100",
            taker_buy_base_volume="50",
        )
        for _ in range(20)
    ]
    breakout_bar = MarketSnapshotCandle(
        ts=datetime(2026, 8, 21, tzinfo=timezone.utc),
        open="100.5",
        high="105",
        low="100.2",
        close="104.8",
        volume="180",
        taker_buy_base_volume="120",
    )
    snap = MarketAnalysisSnapshot(
        symbol="BTCUSDT",
        timeframe="4h",
        candles=[*prior, breakout_bar],
        volume_change_pct_window="-5.0",
    )
    facts = _facts(
        _BULLISH_EMA_STACK, price_vs_ema200="above", timeframe="4h", state_code="breakout_attempt"
    )
    result = assessments.technical_assessment(
        snapshot=snap,
        technical_facts=facts,
        reference_technical_facts=[],
    )
    assert result.breakout_validity == "confirmed_breakout"
    assert "technical.breakout_bar_volume_surge=confirmed" in result.system_observations


def test_a_zero_ema_value_yields_none_spread_instead_of_dividing_by_zero() -> None:
    """对均线值等于 0 的护栏：不除零、不抛错，价差如实给 None。"""
    result = assessments.technical_assessment(
        snapshot=_snapshot(),
        technical_facts=_facts(_MIXED_EMA_STACK, ema144="99", ema169="97", ema200="0"),
        reference_technical_facts=[],
    )
    trend_context = result.trend_context
    assert trend_context is not None
    assert trend_context["price_vs_key_levels"]["vs_ema200"]["spread_pct"] is None
    assert trend_context["price_vs_key_levels"]["vs_ema12"]["spread_pct"] is not None


def test_nan_price_does_not_crash_the_assessment() -> None:
    """价格为 NaN 时评估照常完成并给出 neutral 偏置。"""
    result = assessments.technical_assessment(
        snapshot=_snapshot(),
        technical_facts=_facts(
            _MIXED_EMA_STACK, ema144="99", ema169="97", ema200="98", price="NaN"
        ),
        reference_technical_facts=[],
    )
    assert result.trend_bias == "neutral"
    trend_context = result.trend_context
    assert trend_context is not None
    assert trend_context["price"] == "NaN"
    assert trend_context["price_vs_key_levels"]["vs_ema200"]["value"] == "98"
    assert trend_context["price_vs_key_levels"]["vs_ema200"]["spread_pct"] is None


def test_an_empty_window_with_all_none_indicators_is_reported_as_low_quality() -> None:
    """空蜡烛 + 全 None 指标数值时，报告最低数据质量而不崩溃。"""
    result = assessments.technical_assessment(
        snapshot=_snapshot(empty=True),
        technical_facts=_facts(_MIXED_EMA_STACK, ema12=None, ema144=None, ema169=None, ema200=None),
        reference_technical_facts=[],
    )
    assert result.data_quality == "low"
    data_profile = result.data_profile
    assert data_profile is not None
    assert data_profile["completeness"] == "0/3"
    trend_context = result.trend_context
    assert trend_context is not None
    assert trend_context["price_vs_key_levels"]["vs_ema200"]["spread_pct"] is None


def test_the_technical_profile_carries_freshness_with_its_coverage_boundary() -> None:
    """技术侧 data_profile 的时效与覆盖终点成对出现；空蜡烛时整对缺席。"""
    from prophex_gateway.services.deterministic.data_profile import (
        calc_coverage_end,
        calc_freshness,
    )

    snapshot = _snapshot()
    result = assessments.technical_assessment(
        snapshot=snapshot,
        technical_facts=_facts(_BULLISH_EMA_STACK, price_vs_ema200="above"),
        reference_technical_facts=[],
    )
    data_profile = result.data_profile
    assert data_profile is not None
    assert data_profile["data_freshness_minutes"] == calc_freshness(snapshot)
    assert data_profile["coverage_end"] == calc_coverage_end(snapshot)

    empty = assessments.technical_assessment(
        snapshot=_snapshot(empty=True),
        technical_facts=_facts(_MIXED_EMA_STACK, ema12=None, ema144=None, ema169=None, ema200=None),
        reference_technical_facts=[],
    )
    empty_profile = empty.data_profile
    assert empty_profile is not None
    assert "data_freshness_minutes" not in empty_profile
    assert "coverage_end" not in empty_profile


def test_the_derived_sentiment_direction_is_already_guarded_by_its_own_declaration() -> None:
    """DerivativeMarketContext.sentiment_direction 通过闭集字面量校验拒绝非法值。"""
    collected = datetime(2026, 9, 22, tzinfo=timezone.utc)
    with pytest.raises(ValidationError):
        DerivativeMarketContext.model_validate(
            {
                "symbol": "BTCUSDT",
                "collected_at": collected,
                "sentiment_direction": "up",
            }
        )
    context = DerivativeMarketContext.model_validate(
        {
            "symbol": "BTCUSDT",
            "collected_at": collected,
            "sentiment_direction": "bearish",
        }
    )
    assert context.sentiment_direction == "bearish"
    assert sentiment_bias(context) == "bearish"
