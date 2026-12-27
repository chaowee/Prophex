from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any, cast

from prophex_gateway.json_types import JSONValue
from prophex_gateway.models.prompting import (
    DeterministicAnalysisBundle,
    MarketFactsBlock,
    PersonaExecutionResult,
    PromptBuildResult,
    SentimentAssessmentBlock,
    TechnicalAssessmentBlock,
)
from prophex_gateway.models.technical import (
    IndicatorLineReading,
    IndicatorReading,
    MarketAnalysisSnapshot,
    MarketSnapshotCandle,
    NumericIndicator,
    RangeZone,
    StructureContext,
    TechnicalFacts,
)
from prophex_gateway.services.analysis.pop_persona_validation import (
    DEGRADED_ANCHOR_CONFIDENCE_CAP,
)
from prophex_gateway.services.analysis.pop_validator_service import PopValidatorService
from prophex_gateway.services.deterministic.assessment_metrics import (
    major_anchor_side,
    momentum_bias,
    trend_bias,
    volatility_regime_with_meta,
)
from prophex_gateway.services.deterministic.assessments import technical_assessment
from prophex_gateway.services.deterministic.plan_levels import structured_levels
from prophex_gateway.services.market.binance_client import BinanceClientError
from prophex_gateway.services.market.sentiment_snapshot import compute_sentiment_window
from prophex_gateway.services.market.sentiment_windows import append_derivative_windows
from prophex_gateway.services.market.spot_perp_flow import SpotPerpFlowCollector
from prophex_gateway.services.report.canvas_account import canvas_readout_summary
from prophex_gateway.services.report.report_number_audit import audit_report_numbers


def _candles(
    count: int, *, amp: float = 1.0, last_amp: float | None = None
) -> list[MarketSnapshotCandle]:
    start = datetime(2026, 6, 1, 0, 0, tzinfo=timezone.utc)
    rows: list[MarketSnapshotCandle] = []
    for idx in range(count):
        cur_amp = last_amp if (last_amp is not None and idx >= count - 15) else amp
        rows.append(
            MarketSnapshotCandle(
                ts=start + timedelta(hours=idx),
                open="100.00",
                high=f"{100.0 + cur_amp:.2f}",
                low=f"{100.0 - cur_amp:.2f}",
                close="100.00",
                volume="1000.0",
            )
        )
    return rows


def test_volatility_regime_uses_rolling_percentile_above_30_bars_and_fixed_fallback_below_30() -> (
    None
):
    short = _candles(20, amp=0.5)
    regime_short, meta_short = volatility_regime_with_meta(
        short,
        state_code="range",
        bandwidth_state="normal",
        squeeze_on=False,
        atr_value=1.0,
        price_value=100.0,
        timeframe="1h",
    )
    assert regime_short == "normal"
    assert meta_short["volatility_basis"] == "fixed_threshold_fallback"

    long_expanded = _candles(60, amp=0.4, last_amp=2.5)
    regime_long, meta_long = volatility_regime_with_meta(
        long_expanded,
        state_code="range",
        bandwidth_state="normal",
        squeeze_on=False,
        atr_value=5.0,
        price_value=100.0,
        timeframe="1h",
    )
    assert regime_long == "expanded"
    assert meta_long["volatility_basis"] == "rolling_percentile"
    assert isinstance(meta_long["volatility_percentile"], int)
    assert meta_long["volatility_percentile"] >= 80


def test_momentum_bias_three_family_prevents_oscillator_collinearity() -> None:
    # 3 collinear bearish oscillators (RSI, KDJ, CCI) vs bullish MACD (trend-momentum) + bullish CVD (orderflow)
    # 3-family voting gives: trend_momentum(+1) + oscillator(-1) + orderflow(+1) = +1 => bullish!
    facts = TechnicalFacts(
        symbol="BTCUSDT",
        timeframe="1h",
        price="100.00",
        generated_at=datetime(2026, 6, 2, 0, 0, tzinfo=timezone.utc),
        atr=NumericIndicator(value="1.0", previous="1.0", direction="flat"),
        atr_pct=NumericIndicator(value="1.0", previous="1.0", direction="flat"),
        structure_context=StructureContext(
            state="震荡",
            state_code="range",
            support_zone=RangeZone(lower="95.0", upper="97.0"),
            resistance_zone=RangeZone(lower="103.0", upper="105.0"),
        ),
        indicator_readings=[
            IndicatorReading(
                type="macd",
                label="MACD",
                group="oscillator",
                pane="sub",
                bias="bullish",
                macd_zero_axis="above_zero",
            ),
            IndicatorReading(
                type="cvd",
                label="CVD",
                group="volume",
                pane="sub",
                bias="bullish",
            ),
            IndicatorReading(
                type="rsi",
                label="RSI",
                group="oscillator",
                pane="sub",
                bias="bearish",
                rsi_regime="bear_range",
            ),
            IndicatorReading(
                type="kdj",
                label="KDJ",
                group="oscillator",
                pane="sub",
                bias="bearish",
            ),
            IndicatorReading(
                type="cci",
                label="CCI",
                group="oscillator",
                pane="sub",
                bias="bearish",
            ),
        ],
    )
    assert momentum_bias(facts) == "bullish"


def test_major_anchor_picks_largest_period_and_preserves_at_pullback_and_symmetric_short_target() -> (
    None
):
    facts = TechnicalFacts(
        symbol="BTCUSDT",
        timeframe="1h",
        price="100.00",
        generated_at=datetime(2026, 6, 2, 0, 0, tzinfo=timezone.utc),
        atr=NumericIndicator(value="1.0", previous="1.0", direction="flat"),
        atr_pct=NumericIndicator(value="1.0", previous="1.0", direction="flat"),
        structure_context=StructureContext(
            state="下跌结构",
            state_code="falling_structure",
            support_zone=RangeZone(lower="90.00", upper="93.00"),
            resistance_zone=RangeZone(lower="104.00", upper="108.00"),
        ),
        indicator_readings=[
            IndicatorReading(
                type="ma",
                params=[20],
                label="MA(20)",
                group="trend",
                pane="main",
                bias="bullish",
                lines=[IndicatorLineReading(name="ma20", value="98.0", price_vs_line="above")],
            ),
            IndicatorReading(
                type="ema",
                params=[50, 200],
                label="EMA(50,200)",
                group="trend",
                pane="main",
                bias="bearish",
                lines=[
                    IndicatorLineReading(name="ema50", value="99.0", price_vs_line="above"),
                    IndicatorLineReading(name="ema200", value="100.0", price_vs_line="at"),
                ],
            ),
        ],
    )
    assert major_anchor_side(facts) == "at"
    assert trend_bias(facts) == "bearish"

    levels = structured_levels(facts, None, trend_bias="bearish", output_language="zh-CN")
    assert levels.target_level == "93.00"
    assert levels.invalidation_level == "108.00"

    snapshot = MarketAnalysisSnapshot(symbol="BTCUSDT", timeframe="1h", candles=_candles(20))
    assessed = technical_assessment(
        snapshot=snapshot, technical_facts=facts, reference_technical_facts=[]
    )
    assert assessed.key_levels.target_level == "93.00"


def test_sentiment_window_percentile_fallback_and_oi_timestamp_alignment() -> None:
    short_global: list[JSONValue] = [{"longShortRatio": "2.40"} for _ in range(10)]
    computed_short = compute_sentiment_window({"global_ratio": short_global})
    assert computed_short["global_percentile"] is None
    assert computed_short["crowding_basis"] == "fixed_threshold_fallback"
    assert computed_short["crowding_state"] == "crowded_longs"

    long_global: list[JSONValue] = [{"longShortRatio": f"{1.0 + i * 0.01:.2f}"} for i in range(35)]
    computed_long = compute_sentiment_window({"global_ratio": long_global})
    assert computed_long["global_percentile"] == "100"
    assert computed_long["crowding_basis"] == "rolling_percentile"
    assert computed_long["crowding_state"] == "crowded_longs"

    # OI timestamps lag behind the latest price kline by 2 hours: must align to OI timestamps, not [-1]/[-2]
    base_dt = datetime(2026, 6, 1, 0, 0, tzinfo=timezone.utc)
    oi_1h: list[JSONValue] = [
        {
            "timestamp": int((base_dt + timedelta(hours=2)).timestamp() * 1000),
            "sumOpenInterestValue": "1000",
            "sumOpenInterest": "10",
        },
        {
            "timestamp": int((base_dt + timedelta(hours=3)).timestamp() * 1000),
            "sumOpenInterestValue": "1100",
            "sumOpenInterest": "11",
        },
    ]
    price_1h: list[JSONValue] = [
        {"ts": (base_dt + timedelta(hours=1)).isoformat(), "close": "100.0"},
        {"ts": (base_dt + timedelta(hours=2)).isoformat(), "close": "110.0"},
        {"ts": (base_dt + timedelta(hours=3)).isoformat(), "close": "110.0"},
        {"ts": (base_dt + timedelta(hours=4)).isoformat(), "close": "80.0"},
        {"ts": (base_dt + timedelta(hours=5)).isoformat(), "close": "50.0"},
    ]
    out: dict[str, str] = {}
    append_derivative_windows(
        out,
        {"oi_stats_1h": oi_1h, "price_klines_1h": price_1h},
        now_ms=int((base_dt + timedelta(hours=5, minutes=30)).timestamp() * 1000),
    )
    # Aligned to 2h close (100->110 is +10.00%), NOT unaligned 4h->3h (-27.27%)
    assert out["price_change_1h"] == "+10.00%"

    # Funding 24h mean uses strict > cutoff (3 settlements in 24h), change uses >= cutoff (4 points)
    t0 = int(base_dt.timestamp() * 1000)
    funding: list[JSONValue] = [
        {"fundingTime": t0, "fundingRate": "0.0010"},
        {"fundingTime": t0 + 8 * 3600 * 1000, "fundingRate": "0.0002"},
        {"fundingTime": t0 + 16 * 3600 * 1000, "fundingRate": "0.0002"},
        {"fundingTime": t0 + 24 * 3600 * 1000, "fundingRate": "0.0002"},
    ]
    out_funding: dict[str, str] = {}
    append_derivative_windows(out_funding, {"funding": funding}, now_ms=t0 + 25 * 3600 * 1000)
    assert out_funding["funding_rate_24h_mean"] == "0.000200"
    assert out_funding["funding_rate_24h_change_bps"] == "-8.0bps"


def test_spot_perp_collector_does_not_negative_cache_transient_errors() -> None:
    calls = 0

    class _FlakyClient:
        def get_spot_klines(
            self, symbol: str, *, interval: str, limit: int
        ) -> list[dict[str, object]]:
            nonlocal calls
            calls += 1
            if calls == 1:
                raise BinanceClientError("network_error", "temporary blip")
            raise BinanceClientError("http_400", "Invalid symbol -1121")

    base_ms = int(datetime(2026, 6, 1, 10, 0, tzinfo=timezone.utc).timestamp() * 1000)
    perp_rows = [
        {"ts_ms": base_ms - 3600_000 * i, "volume": "100", "taker_buy_base_volume": "55"}
        for i in range(6, 0, -1)
    ]
    collector = SpotPerpFlowCollector(
        binance_client=cast(Any, _FlakyClient()),
        now_ms=lambda: base_ms + 60_000,
    )
    first = collector.collect("FOOUSDT", perp_1h_rows=perp_rows)
    assert first is not None and first.spot_available is False
    # Second call retries because first was transient network_error
    second = collector.collect("FOOUSDT", perp_1h_rows=perp_rows)
    assert second is not None and second.spot_available is False
    assert calls == 2
    # Third call hits negative cache because second was permanent -1121 invalid symbol
    collector.collect("FOOUSDT", perp_1h_rows=perp_rows)
    assert calls == 2


def test_number_audit_handles_crypto_suffixes_and_evaluator_rounding_veto_and_confidence_cap() -> (
    None
):
    findings = audit_report_numbers(
        payload={
            "report_summary_thesis": "价格站稳 65000USDT，量能 1.2M，无中生有价 99999USDT。",
            "report_digest": None,
        },
        source_text='{"live_price":"65000","quote_volume_24h":"1200000"}',
    )
    assert [f.number for f in findings] == ["99999"]
    assert findings[0].severity == "warning"

    # Canvas rectangle inside copy says 区间内, channel says 通道内
    rect_summary = canvas_readout_summary(
        "rectangle",
        {
            "readout_status": "ok",
            "values": {"upper_price": "105", "lower_price": "95", "position": "inside"},
        },
        "zh-CN",
    )
    assert rect_summary is not None and "区间内" in rect_summary and "通道内" not in rect_summary
    chan_summary = canvas_readout_summary(
        "parallel_channel",
        {
            "readout_status": "ok",
            "values": {"base_line_price": "105", "parallel_line_price": "95", "position": "inside"},
        },
        "zh-CN",
    )
    assert chan_summary is not None and "通道内" in chan_summary

    validator = PopValidatorService()
    # Evaluator veto: score 0.896 rounds to 90, is_passed=False is legitimate veto (no threshold violation)
    eval_validation = validator.validate(
        {
            "persona": "Evaluator",
            "analysis": {"direction": "neutral", "confidence": 0.9},
            "consistency": 0.896,
            "data_accuracy": 0.896,
            "actionability": 0.896,
            "overall_score": 0.896,
            "is_passed": False,
            "evaluation_summary": "Explicit compliance veto.",
            "issues": [],
            "warnings": [],
            "repair_suggestions": [],
            "data_sources_used": ["final_report"],
            "data_gaps": [],
            "generated_at": datetime(2026, 6, 2, 0, 0, tzinfo=timezone.utc).isoformat(),
        }
    )
    assert "is_passed_threshold_violation" not in (eval_validation.degraded_reason or "")
    score = validator.compute_quality_score(
        [
            PersonaExecutionResult(
                persona="Evaluator",
                prompt=PromptBuildResult(
                    persona="Evaluator",
                    market_facts=MarketFactsBlock(symbol="BTCUSDT", timeframe="1h"),
                    deterministic_analysis=DeterministicAnalysisBundle(
                        technical_assessment=TechnicalAssessmentBlock(
                            trend_bias="neutral",
                            structure_state="range",
                            momentum_bias="neutral",
                            volume_confirmation="unavailable",
                            volatility_regime="normal",
                            breakout_validity="unclear",
                            data_quality="high",
                        ),
                        sentiment_assessment=SentimentAssessmentBlock(
                            sentiment_bias="neutral",
                            price_oi_state="insufficient",
                            crowding_longs_risk="unknown",
                            crowding_shorts_risk="unknown",
                            flow_confirmation="unavailable",
                            data_quality="high",
                        ),
                    ),
                ),
                validation=eval_validation,
            )
        ]
    )
    assert score is not None and score.overall == 90

    # Anchor conflict confidence cap
    conflict_bundle = DeterministicAnalysisBundle(
        technical_assessment=TechnicalAssessmentBlock(
            trend_bias="bearish",
            structure_state="falling",
            momentum_bias="bearish",
            volume_confirmation="confirmed",
            volatility_regime="normal",
            breakout_validity="confirmed_breakdown",
            data_quality="high",
        ),
        sentiment_assessment=SentimentAssessmentBlock(
            sentiment_bias="neutral",
            price_oi_state="insufficient",
            crowding_longs_risk="unknown",
            crowding_shorts_risk="unknown",
            flow_confirmation="unavailable",
            data_quality="high",
        ),
    )
    tech_val = validator.validate(
        {
            "persona": "Technical",
            "analysis": {
                "direction": "long",
                "confidence": 0.92,
                "key_points": [{"point": "Rebound", "evidence": "market_facts.live_price"}],
                "risks": ["Trend bearish"],
            },
            "summary_short": "Counter-trend long.",
            "data_sources_used": ["market_facts"],
            "data_gaps": [],
            "generated_at": datetime(2026, 6, 2, 0, 0, tzinfo=timezone.utc).isoformat(),
        },
        deterministic_analysis=conflict_bundle,
    )
    assert "direction_anchor_conflict" in (tech_val.degraded_reason or "")
    assert tech_val.pop.analysis.confidence == DEGRADED_ANCHOR_CONFIDENCE_CAP
