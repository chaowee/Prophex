from __future__ import annotations

from datetime import UTC, datetime, timedelta

from prophex_gateway.contracts.generated import (
    StructureRole,
)
from prophex_gateway.models.technical import (
    MarketAnalysisSnapshot,
    MarketSnapshotCandle,
    MultiWindowStructure,
    RangeZone,
    SwingPoint,
)
from prophex_gateway.services.deterministic.wide_targets import (
    TargetCandidate,
    build_target_ladder,
    invalidation_candidates,
    major_swings,
    measured_moves,
    round_levels,
    slow_swing_width,
    wide_targets,
)


def _snapshot(timeframe: str = "1d", *, length: int = 600) -> MarketAnalysisSnapshot:
    start = datetime(2024, 1, 1, tzinfo=UTC)
    candles: list[MarketSnapshotCandle] = []
    for index in range(length):
        # 单调基线没有内部极值；两处尖峰与一处低点才是慢摆动要抓的东西。
        high = 100.0 + index * 0.01
        low = 99.0 + index * 0.01
        if index == 500:
            high = 130.0
        if index == 550:
            high = 200.0
        if index == 520:
            low = 50.0
        candles.append(
            MarketSnapshotCandle(
                ts=start + timedelta(days=index),
                open="105",
                high=str(high),
                low=str(low),
                close="105",
                volume="1",
            )
        )
    return MarketAnalysisSnapshot(symbol="BTCUSDT", timeframe=timeframe, candles=candles)


def _window(
    window: int, support: tuple[str, str], resistance: tuple[str, str]
) -> MultiWindowStructure:
    role: StructureRole = "near" if window == 20 else "mid"
    return MultiWindowStructure(
        window=window,
        role=role,
        support_zone=RangeZone(lower=support[0], upper=support[1]),
        resistance_zone=RangeZone(lower=resistance[0], upper=resistance[1]),
        range_position_pct="50.00",
        atr="2.0",
        volatility_buffer="0.6",
        breakout_state="inside_range",
        swing_highs=[SwingPoint(price=resistance[1], index_offset=1)],
        swing_lows=[SwingPoint(price=support[0], index_offset=1)],
    )


def test_slow_swing_width_gets_wider_with_the_window() -> None:
    assert slow_swing_width(600) == 10
    assert slow_swing_width(120) == 5


def test_major_swings_scan_the_whole_window() -> None:
    swings = major_swings(_snapshot(), source="wide_structure")

    assert {item.price for item in swings} >= {50.0, 130.0, 200.0}
    assert all(item.source == "wide_structure" for item in swings)


def test_measured_moves_project_the_box_height() -> None:
    windows = [_window(50, ("90", "100"), ("110", "115"))]

    moves = measured_moves(_snapshot(), windows)

    prices = {item.price for item in moves}
    assert 140.0 in prices  # 115 + (115 - 90)
    assert 65.0 in prices  # 90 - (115 - 90)
    assert all(item.source == "measured_move" for item in moves)
    assert all(item.note == "50-bar box" for item in moves)


def test_measured_moves_drop_non_positive_projections() -> None:
    # 宽箱体的 low - height 可能穿过零轴：负价格不是目标，不能进入阶梯或 runner。
    moves = measured_moves(_snapshot(), ())

    prices = {item.price for item in moves}
    assert prices
    assert all(price > 0 for price in prices)
    assert -100.0 not in prices


def test_round_levels_follow_the_price_magnitude() -> None:
    levels = round_levels([81_000.0])

    prices = {item.price for item in levels}
    assert 80_000.0 in prices
    assert 81_000.0 in prices
    assert 82_000.0 in prices
    assert all(item.source == "round_number" for item in levels)


def test_build_target_ladder_mixes_sources_and_dedupes() -> None:
    snapshot = _snapshot()
    windows = [_window(50, ("90", "100"), ("110", "115"))]

    ladder = build_target_ladder(snapshot=snapshot, windows=windows, atr=2.0)

    prices = [item.price for item in ladder]
    assert 200.0 in prices
    assert 140.0 in prices
    assert prices == sorted(prices)
    # 同一个价位只留优先级最高的来源（结构 > 量度 > 整数关）。
    duplicates = [
        item
        for item in ladder
        if sum(1 for other in ladder if abs(other.price - item.price) < 1e-9) > 1
    ]
    assert duplicates == []


def test_reference_snapshots_are_labelled_with_their_timeframe() -> None:
    main = _snapshot("1d")
    reference = _snapshot("1w")

    ladder = build_target_ladder(snapshot=main, windows=[], references=[reference], atr=2.0)

    reference_levels = [item for item in ladder if item.source == "reference_timeframe"]
    assert reference_levels
    assert {item.timeframe for item in reference_levels} == {"1w"}


def test_wide_targets_skip_the_near_range_and_prefer_structure() -> None:
    ladder = [
        TargetCandidate(110.0, "round_number", "level", ""),
        TargetCandidate(120.0, "wide_structure", "high", "1d"),
        TargetCandidate(130.0, "measured_move", "high", "1d", "50-bar box"),
    ]

    targets = wide_targets(ladder, direction="long", entry=105.0, atr=2.0, near_distance=5.0)

    assert [item.price for item in targets] == [120.0, 130.0]
    assert targets[0].source == "wide_structure"


def test_wide_targets_require_both_distance_measures() -> None:
    ladder = [TargetCandidate(112.0, "wide_structure", "high", "1d")]

    # 近端 5 → 1.5× = 7.5；ATR 2 → 2× = 4；112 只走 7，不够宽。
    assert wide_targets(ladder, direction="long", entry=105.0, atr=2.0, near_distance=5.0) == []


def test_invalidation_candidates_stay_inside_the_atr_band() -> None:
    ladder = [
        TargetCandidate(101.0, "wide_structure", "low", "1d"),
        TargetCandidate(90.0, "wide_structure", "low", "1d"),
    ]

    stops = invalidation_candidates(ladder, direction="long", entry=105.0, atr=2.0, buffer=0.5)

    # 101 - 0.5 = 100.5，距入场 4.5（0.6–6 ATR 内）；90 - 0.5 太远。
    assert [item.price for item in stops] == [101.0]


def test_invalidation_candidates_respect_zone_outer_and_measured_moves_cap_runaway_projections() -> (
    None
):
    ladder = [
        TargetCandidate(57840.0, "wide_structure", "low", "1d"),
        TargetCandidate(54220.0, "wide_structure", "low", "1d"),
    ]
    # 多头观察区 55126.70 - 58915.00：57840 落在区间内部，必须被 zone_outer=55126.70 过滤掉
    stops = invalidation_candidates(
        ladder,
        direction="long",
        entry=58915.0,
        atr=2000.0,
        buffer=200.0,
        zone_outer=55126.70,
    )
    assert [item.price for item in stops] == [54220.0]

    # 极端宽幅箱体（low=10, high=100, height=90）：上行翻倍 190 > 100 * 1.65，不进入量度目标
    extreme_window = [_window(100, ("10", "20"), ("95", "100"))]
    moves = measured_moves(_snapshot(length=120), extreme_window)
    assert 190.0 not in {item.price for item in moves}
