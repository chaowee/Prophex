from __future__ import annotations

from typing import Any, cast

from prophex_gateway.json_types import JSONValue
from prophex_gateway.services.market.sentiment_snapshot import (
    compute_sentiment_window,
    format_sentiment_window,
)


def _high_volatility_results() -> dict[str, Any]:
    closes = [100.0] * 480
    for index in range(20):
        closes.append(100.0 + (5.0 if index % 2 else -5.0))
    return {
        "funding": [{"fundingRate": "0.0001", "fundingTime": "1"}],
        "oi_stats": [{"sumOpenInterestValue": "1000", "timestamp": "1"}],
        "global_ratio": [
            {"longShortRatio": str(1.0 + index / 1000), "timestamp": str(index)}
            for index in range(499)
        ]
        + [{"longShortRatio": "2.0", "timestamp": "499"}],
        "taker_ratio": [{"buySellRatio": "1.2", "timestamp": "1"}],
        "taker_ratio_1h": [{"buySellRatio": "1.2", "timestamp": "1"}],
        "price_klines_1h": [
            {"close": str(value), "timestamp": str(index)} for index, value in enumerate(closes)
        ],
        "premium": {"markPrice": "101", "indexPrice": "100"},
    }


def test_high_volatility_tightens_crowding_thresholds_and_caps_direction() -> None:
    result = compute_sentiment_window(cast(dict[str, JSONValue], _high_volatility_results()))

    assert result["realized_vol_percentile"] == "100"
    assert result["crowding_volatility_regime"] == "high"
    assert result["crowding_high_pct"] == "90"
    assert result["crowding_low_pct"] == "10"
    assert result["crowding_state"] == "crowded_longs"
    assert result["sentiment_direction"] == "neutral"
    assert result["sentiment_direction_capped"] is True
    formatted = format_sentiment_window(result)
    assert formatted["crowding_state"] == "crowded_longs"
    assert formatted["sentiment_direction_capped"] == "true"
