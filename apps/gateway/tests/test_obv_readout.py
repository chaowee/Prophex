"""OBV 与 CVD 订单流读数必须包含窗口成交量归一化比值，确保跨窗口长度尺度不变。"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

from prophex_gateway.models.technical import (
    IndicatorLineReading,
    IndicatorSpec,
    MarketAnalysisSnapshot,
    MarketSnapshotCandle,
)
from prophex_gateway.services.technical.technical_analysis_service import TechnicalAnalysisService

_TS = datetime(2026, 5, 1, tzinfo=timezone.utc)
_FLOW_WINDOW = 20


def _snapshot(bars: int, *, up: bool) -> MarketAnalysisSnapshot:
    candles = []
    for index in range(bars):
        base = 100.0 + (index if up else -index)
        candles.append(
            MarketSnapshotCandle(
                ts=_TS + timedelta(hours=index),
                open=f"{base:.2f}",
                high=f"{base + 0.5:.2f}",
                low=f"{base - 0.5:.2f}",
                close=f"{base:.2f}",
                volume="100",
                taker_buy_base_volume="80" if up else "20",
            )
        )
    return MarketAnalysisSnapshot(symbol="BTCUSDT", timeframe="1d", candles=candles)


def _obv_ratio(snapshot: MarketAnalysisSnapshot) -> IndicatorLineReading:
    facts = TechnicalAnalysisService().compute(
        snapshot, indicators=[IndicatorSpec(type="obv", params=[30])]
    )
    reading = facts.find_reading("obv")
    assert reading is not None
    line = reading.line("obv_window_ratio")
    assert line is not None
    return line


def test_a_rising_stretch_reads_positive_and_a_falling_one_negative() -> None:
    rising = _obv_ratio(_snapshot(_FLOW_WINDOW * 3, up=True))
    falling = _obv_ratio(_snapshot(_FLOW_WINDOW * 3, up=False))

    assert rising.available is True and falling.available is True
    assert float(rising.value or 0) > 0
    assert float(falling.value or 0) < 0


def test_the_same_stretch_reads_the_same_under_a_longer_window() -> None:
    short = _obv_ratio(_snapshot(_FLOW_WINDOW * 3, up=True))
    long = _obv_ratio(_snapshot(_FLOW_WINDOW * 30, up=True))

    assert short.value == long.value
    assert short.previous == long.previous


def test_a_window_too_short_for_two_stretches_reports_missing_instead_of_zero() -> None:
    thin = _obv_ratio(_snapshot(_FLOW_WINDOW, up=True))

    assert thin.available is False
    assert thin.value is None


def test_cvd_without_taker_buy_volume_honestly_reports_unavailable_without_tick_rule_fake() -> None:
    no_taker = MarketAnalysisSnapshot(
        symbol="BTCUSDT",
        timeframe="1h",
        candles=[
            MarketSnapshotCandle(
                ts=_TS + timedelta(hours=i),
                open="100",
                high="105",
                low="99",
                close="104",
                volume="500",
                taker_buy_base_volume=None,
            )
            for i in range(60)
        ],
    )
    facts = TechnicalAnalysisService().compute(
        no_taker, indicators=[IndicatorSpec(type="cvd", params=[20])]
    )
    cvd_r = facts.find_reading("cvd")
    assert cvd_r is not None
    assert cvd_r.available is False
    assert cvd_r.state == "missing_taker_volume"
