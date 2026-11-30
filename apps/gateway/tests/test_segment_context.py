from __future__ import annotations

from datetime import UTC, datetime, timedelta

from test_plan_candidates import _facts

from prophex_gateway.models.technical import MarketAnalysisSnapshot, MarketSnapshotCandle
from prophex_gateway.services.deterministic.segment_context import build_segment_context


def _candle(high: float, low: float, close: float, index: int = 0) -> MarketSnapshotCandle:
    return MarketSnapshotCandle(
        ts=datetime(2026, 1, 1, tzinfo=UTC) + timedelta(hours=index),
        open=str(close),
        high=str(high),
        low=str(low),
        close=str(close),
        volume="1",
    )


def _inside(count: int = 30) -> list[MarketSnapshotCandle]:
    return [_candle(109.5, 100.5, 105.0, index) for index in range(count)]


def _snapshot(candles: list[MarketSnapshotCandle], timeframe: str = "1h") -> MarketAnalysisSnapshot:
    return MarketAnalysisSnapshot(symbol="BTCUSDT", timeframe=timeframe, candles=candles)


def test_a_box_inside_price_reports_no_departure() -> None:
    context = build_segment_context(technical_facts=_facts(), snapshot=_snapshot(_inside()))

    assert context.timeframe == "1d"
    assert context.box is not None
    assert context.box.window == 20
    assert (context.box.lower, context.box.upper) == ("100.0000", "110.0000")
    assert context.box.width_atr == "5.00"
    assert context.location == "inside"
    assert context.departure is None
    assert "no_departure" in context.notes


def test_a_held_retest_keeps_the_departure_leg_and_its_extreme() -> None:
    candles = [
        *_inside(),
        _candle(112.0, 110.2, 111.0, 30),
        _candle(110.8, 109.8, 110.5, 31),
    ]

    context = build_segment_context(technical_facts=_facts(), snapshot=_snapshot(candles))

    assert context.departure is not None
    assert context.departure.direction == "long"
    assert context.departure.bars == 1
    assert context.departure.retest == "held"
    assert context.departure.retest_bars == 0
    assert context.departure.close_beyond is True
    assert context.departure.extreme == "112.0000"
    assert context.departure.atr_multiple == "1.00"


def test_a_close_back_inside_reports_a_failed_retest() -> None:
    candles = [
        *_inside(),
        _candle(112.0, 110.2, 111.0, 30),
        _candle(109.8, 109.2, 109.5, 31),
    ]

    context = build_segment_context(technical_facts=_facts(), snapshot=_snapshot(candles))

    assert context.departure is not None
    assert context.departure.direction == "long"
    assert context.departure.retest == "failed"
    assert context.departure.close_beyond is False


def test_a_short_departure_is_mirrored() -> None:
    candles = [
        *_inside(),
        _candle(99.5, 98.0, 99.0, 30),
        _candle(100.2, 99.4, 99.8, 31),
    ]

    context = build_segment_context(technical_facts=_facts(), snapshot=_snapshot(candles))

    assert context.departure is not None
    assert context.departure.direction == "short"
    assert context.departure.retest == "held"
    assert context.departure.close_beyond is True


def test_without_a_structure_window_the_context_says_so() -> None:
    facts = _facts().model_copy(update={"multi_window_structure": []})

    context = build_segment_context(technical_facts=facts, snapshot=_snapshot(_inside()))

    assert context.box is None
    assert context.location == "unknown"
    assert context.departure is None
    assert context.notes == ["insufficient_structure"]


def test_reference_timeframes_report_which_side_price_is_on() -> None:
    history = [_candle(120.0, 110.0, 115.0, index) for index in range(20)]
    reference = _snapshot([*history, _candle(131.0, 125.0, 130.0, 20)], timeframe="1w")

    context = build_segment_context(
        technical_facts=_facts(),
        snapshot=_snapshot(_inside()),
        reference_snapshots=[reference],
    )

    assert [item.timeframe for item in context.reference_positions] == ["1w"]
    assert context.reference_positions[0].location == "above"


def test_lower_reference_timeframes_are_listed_too() -> None:
    """参考集里更低的那几档也在这里：这一块回答"在哪一侧"，不代替分侧投票。"""
    history = [_candle(120.0, 110.0, 115.0, index) for index in range(20)]
    lower = _snapshot([*history, _candle(99.0, 95.0, 96.0, 20)], timeframe="15m")

    context = build_segment_context(
        technical_facts=_facts(),
        snapshot=_snapshot(_inside()),
        reference_snapshots=[lower],
    )

    assert [item.timeframe for item in context.reference_positions] == ["15m"]
    assert context.reference_positions[0].location == "below"


def test_segment_context_extracts_prominent_poc_wall_hvn_and_lvn_zones() -> None:
    candles: list[MarketSnapshotCandle] = []
    for idx in range(12):
        candles.append(
            MarketSnapshotCandle(
                ts=datetime(2026, 1, 1, tzinfo=UTC) + timedelta(hours=idx),
                open="101.0",
                high="101.5",
                low="100.5",
                close="101.0",
                volume="500",
            )
        )
    candles.append(
        MarketSnapshotCandle(
            ts=datetime(2026, 1, 1, tzinfo=UTC) + timedelta(hours=12),
            open="101.5",
            high="108.5",
            low="101.5",
            close="108.5",
            volume="10",
        )
    )
    for idx in range(13, 25):
        candles.append(
            MarketSnapshotCandle(
                ts=datetime(2026, 1, 1, tzinfo=UTC) + timedelta(hours=idx),
                open="109.0",
                high="109.5",
                low="108.5",
                close="109.0",
                volume="420",
            )
        )

    context = build_segment_context(technical_facts=_facts(), snapshot=_snapshot(candles))

    assert context.poc_wall_price is not None
    assert len(context.high_volume_zones) >= 2
    assert context.high_volume_zones[0].share_pct is not None
    assert len(context.low_volume_zones) >= 1
    assert context.low_volume_zones[0].density_ratio is not None
