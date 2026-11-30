"""提示词里不许出现"没测过、却长得像测过"的值，且价格×持仓互动以币本位持仓为准。

核心约束：
- RSI 读数只保留实测当前值，不注入未经统计的分位字段（`zone_14d_percentile`）。
- 情绪侧 `data_freshness_minutes` 从 `collected_at` 计算，未来时间戳钳制在 `0.0`。
- 技术侧 `data_freshness_minutes` 从末根已收盘 K 线的收盘边界（开盘 + 周期时长）起算；未知周期或空快照直接缺席。
- `price_oi_interaction` 只配对双腿齐全的 `1h` / `4h` 窗口，死区内按 `flat` 处理，优先采用币本位持仓增速消除价格共线性。
"""

import json
from datetime import datetime, timedelta, timezone
from typing import Any, cast

from prophex_gateway.models.prompting import (
    DeterministicAnalysisBundle,
    PromptBuildRequest,
)
from prophex_gateway.models.tasks import TaskCreateRequest, WorkflowConfig
from prophex_gateway.models.technical import (
    DerivativeMarketContext,
    IndicatorLineReading,
    IndicatorReading,
    MarketAnalysisSnapshot,
    MarketSnapshotCandle,
    NumericIndicator,
    RangeZone,
    StructureContext,
    TechnicalFacts,
)
from prophex_gateway.services.deterministic.assessments import (
    sentiment_assessment,
    technical_assessment,
)
from prophex_gateway.services.deterministic.data_profile import (
    calc_coverage_end,
    calc_freshness,
)
from prophex_gateway.services.prompt_builder.prompt_builder_service import PromptBuilderService


def _snapshot(timeframe: str, *, last_open_age_hours: float) -> MarketAnalysisSnapshot:
    """末根开盘在 `last_open_age_hours` 小时前的一根 K 线快照（已收盘语义）。"""
    ts = datetime.now(timezone.utc) - timedelta(hours=last_open_age_hours)
    return MarketAnalysisSnapshot(
        symbol="BTCUSDT",
        timeframe=timeframe,
        candles=[
            MarketSnapshotCandle(
                ts=ts,
                open="100",
                high="101",
                low="99",
                close="100",
                volume="10",
            )
        ],
    )


def _facts(
    timeframe: str = "1d",
    *,
    indicator_readings: list[IndicatorReading] | None = None,
) -> TechnicalFacts:
    zone = RangeZone(lower="95", upper="105")
    return TechnicalFacts(
        symbol="BTCUSDT",
        timeframe=timeframe,
        generated_at=datetime.now(timezone.utc),
        price="100",
        atr=NumericIndicator(value="2", previous=None, direction="flat", available=True),
        atr_pct=NumericIndicator(value="0.02", previous=None, direction="flat", available=True),
        structure_context=StructureContext(
            state="区间震荡",
            state_code="range",
            support_zone=zone,
            resistance_zone=zone,
        ),
        indicator_readings=indicator_readings or [],
    )


def test_the_rsi_reading_keeps_the_measured_value_and_omits_unmeasured_percentile() -> None:
    snapshot = _snapshot("1d", last_open_age_hours=26.0)
    facts = _facts(
        "1d",
        indicator_readings=[
            IndicatorReading(
                type="rsi",
                params=[14],
                label="RSI(14)",
                group="oscillator",
                pane="sub",
                available=True,
                lines=[
                    IndicatorLineReading(
                        name="rsi",
                        value="61.2",
                        previous="59.0",
                        direction="rising",
                        available=True,
                    )
                ],
                bias="bullish",
                rsi_zone_state="upper_neutral",
                rsi_regime="bull_range",
            )
        ],
    )
    block = technical_assessment(
        snapshot=snapshot,
        technical_facts=facts,
        reference_technical_facts=[],
    )
    trend_ctx = cast(dict[str, Any], block.trend_context)
    rsi_entry = trend_ctx["momentum_indicators"]["rsi"]

    assert rsi_entry["value"] == "61.2"
    assert "zone_14d_percentile" not in rsi_entry
    assert "percentile" not in json.dumps(trend_ctx, ensure_ascii=False)


def test_the_sentiment_profile_age_comes_from_collected_at() -> None:
    collected_at = datetime.now(timezone.utc) - timedelta(minutes=7)
    derivatives = DerivativeMarketContext(symbol="BTCUSDT", collected_at=collected_at)
    block = sentiment_assessment(derivatives_context=derivatives)
    profile = cast(dict[str, Any], block.data_profile)
    freshness = profile["data_freshness_minutes"]

    assert isinstance(freshness, float)
    assert 6.5 <= freshness <= 7.5, "情绪侧的「距今」必须来自 collected_at，而不是写死的 0.0"

    snapshot = _snapshot("1d", last_open_age_hours=26.0)
    facts = _facts("1d")
    tech_block = technical_assessment(
        snapshot=snapshot,
        technical_facts=facts,
        reference_technical_facts=[],
    )
    built = PromptBuilderService().build(
        PromptBuildRequest(
            persona="Sentiment",
            output_language="zh-CN",
            task=TaskCreateRequest(
                symbol="BTCUSDT",
                timeframe="1d",
                workflow=WorkflowConfig(core_steps=["sentiment"]),
            ),
            snapshot=snapshot,
            technical_facts=facts,
            deterministic_analysis=DeterministicAnalysisBundle(
                technical_assessment=tech_block,
                sentiment_assessment=block,
            ),
            derivatives_context=derivatives,
        )
    )
    assert '"data_freshness_minutes":' in built.full_prompt


def test_a_future_timestamp_is_not_reported_as_a_negative_age() -> None:
    block = sentiment_assessment(
        derivatives_context=DerivativeMarketContext(
            symbol="BTCUSDT", collected_at=datetime.now(timezone.utc) + timedelta(minutes=9)
        )
    )
    assert cast(dict[str, Any], block.data_profile)["data_freshness_minutes"] == 0.0


def test_the_daily_freshness_measures_from_the_close_boundary_not_the_open_time() -> None:
    """日线快照的时效必须从收盘边界（开盘 + 周期时长）起算。"""
    snapshot = _snapshot("1d", last_open_age_hours=27.4)
    freshness = calc_freshness(snapshot)

    assert freshness is not None
    assert 200 <= freshness <= 215, "时效必须从收盘边界（开盘 + 周期时长）起算"
    assert calc_coverage_end(snapshot) == (snapshot.candles[-1].ts + timedelta(days=1)).isoformat()


def test_an_unrecognized_timeframe_omits_the_freshness_field_instead_of_inventing_it() -> None:
    """周期不在 `TIMEFRAME_MS` 里或快照没有 K 线时，时效返回 None 且不写入数据画像。"""
    unrecognized = _snapshot("5m", last_open_age_hours=0.1)
    assert calc_freshness(unrecognized) is None
    assert calc_coverage_end(unrecognized) is None
    assert calc_freshness(_snapshot("1d", last_open_age_hours=0.0)) is not None

    empty = _snapshot("1d", last_open_age_hours=3.4)
    empty.candles = []
    assert calc_freshness(empty) is None

    block = technical_assessment(
        snapshot=unrecognized,
        technical_facts=_facts("5m"),
        reference_technical_facts=[],
    )
    profile = cast(dict[str, Any], block.data_profile)
    assert "data_freshness_minutes" not in profile


def test_price_oi_interaction_is_built_from_paired_horizons_only() -> None:
    collected_at = datetime.now(timezone.utc) - timedelta(minutes=2)
    block = sentiment_assessment(
        derivatives_context=DerivativeMarketContext(
            symbol="BTCUSDT",
            collected_at=collected_at,
            global_long_short_ratio="1.47",
            taker_buy_sell_ratio="0.35",
            open_interest_change_pct="+0.10%",
            open_interest_horizons={"5m": "+0.10%", "1h": "-0.20%", "4h": "+0.04%"},
            price_change_horizons={"5m": "+0.30%", "1h": "+0.50%", "4h": "+0.90%"},
        )
    )
    context = cast(dict[str, Any], block.sentiment_context)
    interaction = context["price_oi_interaction"]

    assert set(interaction) == {"1h", "4h"}, "5m 噪声档与单腿窗口都不进 interaction"
    assert interaction["1h"]["current_relation"] == "price_up_oi_down"
    assert interaction["4h"]["current_relation"] == "price_up_oi_up"
    assert "None" not in json.dumps(interaction, ensure_ascii=False)


def test_coin_denominated_oi_prevents_price_collinearity_false_liquidation() -> None:
    """价格下跌 5%、真实币本位持仓上升 3%（USD 名义持仓因跌价显得下降 2.15%）时，必须判为新增空头建仓而非多头出清。"""
    collected_at = datetime.now(timezone.utc) - timedelta(minutes=2)
    block = sentiment_assessment(
        derivatives_context=DerivativeMarketContext(
            symbol="BTCUSDT",
            collected_at=collected_at,
            open_interest="97850000",
            open_interest_change_pct="-2.15%",
            coin_open_interest="1030",
            coin_open_interest_change_pct="+3.00%",
            open_interest_horizons={"1h": "-2.15%", "4h": "-2.15%"},
            coin_open_interest_horizons={"1h": "+3.00%", "4h": "+3.00%"},
            price_change_horizons={"1h": "-5.00%", "4h": "-5.00%"},
        )
    )
    assert block.price_oi_state == "insufficient"
    context = cast(dict[str, Any], block.sentiment_context)
    interaction = context["price_oi_interaction"]
    assert interaction["1h"]["current_relation"] == "price_down_oi_up"
    assert interaction["1h"]["oi_change_pct"] == 3.0
    assert interaction["1h"]["notional_oi_change_pct"] == -2.15


def test_a_price_change_inside_the_dead_band_counts_as_flat() -> None:
    """死区（±0.1%）方向不可判，按 flat 处理。"""
    collected_at = datetime.now(timezone.utc) - timedelta(minutes=2)
    block = sentiment_assessment(
        derivatives_context=DerivativeMarketContext(
            symbol="BTCUSDT",
            collected_at=collected_at,
            open_interest_horizons={"1h": "+0.10%", "4h": "+0.20%"},
            price_change_horizons={"1h": "+0.05%", "4h": "+0.90%"},
        )
    )
    context = cast(dict[str, Any], block.sentiment_context)
    interaction = context["price_oi_interaction"]

    assert interaction["1h"]["price_direction"] == "flat"
    assert interaction["1h"]["current_relation"] == "price_flat_oi_up"
    assert interaction["4h"]["price_direction"] == "up"
