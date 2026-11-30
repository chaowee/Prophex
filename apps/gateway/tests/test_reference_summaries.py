"""参考周期摘要：量比、主动买占比，以及"占位价与横平窗口不再编位置"。

这三件事同住 `payloads.reference_summaries`：主周期有的量价事实，参考档至少要有可比的
两个标量；而区间位置只吃能解析的价格、整窗横平时给 None。
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

from prophex_gateway.models.technical import MarketAnalysisSnapshot, MarketSnapshotCandle
from prophex_gateway.services.prompt_builder.payloads import reference_summaries
from prophex_gateway.services.technical.technical_analysis_service import TechnicalAnalysisService


def _candle(
    index: int,
    *,
    close: str,
    high: str | None = None,
    low: str | None = None,
    volume: str = "1000",
    taker: str | None = "600",
) -> MarketSnapshotCandle:
    return MarketSnapshotCandle(
        ts=datetime(2026, 1, 1, tzinfo=timezone.utc) + timedelta(hours=index),
        open=close,
        high=high if high is not None else close,
        low=low if low is not None else close,
        close=close,
        volume=volume,
        taker_buy_base_volume=taker,
    )


def _summary(candles: list[MarketSnapshotCandle]) -> dict[str, object]:
    snapshot = MarketAnalysisSnapshot(symbol="BTCUSDT", timeframe="4h", candles=candles)
    facts = TechnicalAnalysisService().compute(snapshot)
    return reference_summaries([snapshot], [facts])[0]


def test_reference_summary_carries_a_volume_ratio_and_a_taker_ratio() -> None:
    candles = [
        _candle(index, close=str(100 + index), high=str(101 + index), low=str(99 + index))
        for index in range(39)
    ]
    candles.append(_candle(39, close="139", high="140", low="138", volume="2000", taker="1200"))

    summary = _summary(candles)

    assert summary["volume_vs_avg_ratio"] == 1.95
    assert summary["taker_buy_ratio"] == "0.6000"
    assert summary["position_in_range_pct"] is not None


def test_a_flat_window_reports_no_position_instead_of_a_fake_fifty() -> None:
    candles = [_candle(index, close="100.0") for index in range(30)]

    summary = _summary(candles)

    assert summary["position_in_range_pct"] is None
    assert summary["range_amplitude_pct"] == 0.0


def test_a_zero_price_placeholder_cannot_drag_the_range_to_zero() -> None:
    """占位行存的是 `"0"`；它既不是低点也不是收盘价，不能参与区间。"""
    candles = [_candle(0, close="0", high="0", low="0")]
    candles += [
        _candle(index, close=str(100 + index), high=str(101 + index), low=str(99 + index))
        for index in range(1, 30)
    ]

    summary = _summary(candles)

    # 有效价格的区间是 99+1=100 .. 101+29=130；价格 129 落在 (129-100)/(130-100)=96.7%。
    assert summary["position_in_range_pct"] == 96.7
    assert summary["range_amplitude_pct"] == round(30 / 101 * 100, 2)
