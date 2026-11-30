from __future__ import annotations

from prophex_gateway.models.market_store import CoverageRecord, WindowGap
from prophex_gateway.services.market_store.coverage import window_gaps
from prophex_gateway.services.market_store.observed_coverage import (
    coverage_from_opens,
    observed_missing_runs,
    observed_window_gaps,
    shortfall_from_gaps,
    upstream_empty_bar_count,
)

HOUR_MS = 60 * 60 * 1000
START = 1_767_225_600_000  # 2026-01-01T00:00:00Z，格点上


def test_observed_missing_runs_reports_one_bar_holes_and_boundaries() -> None:
    opens = [START, START + HOUR_MS, START + 3 * HOUR_MS, START + 4 * HOUR_MS]

    assert observed_missing_runs(opens, START, START + 4 * HOUR_MS, "1h") == [
        (START + 2 * HOUR_MS, START + 2 * HOUR_MS)
    ]
    assert observed_missing_runs([START + 2 * HOUR_MS], START, START + 4 * HOUR_MS, "1h") == [
        (START, START + HOUR_MS),
        (START + 3 * HOUR_MS, START + 4 * HOUR_MS),
    ]
    assert observed_missing_runs(
        [START, START + 2 * HOUR_MS], START, START + 2 * HOUR_MS, "1h"
    ) == [(START + HOUR_MS, START + HOUR_MS)]


def test_observed_missing_runs_ignores_off_grid_opens_and_empty_windows() -> None:
    assert observed_missing_runs([], START, START + 2 * HOUR_MS, "1h") == [
        (START, START + 2 * HOUR_MS)
    ]
    # 半格上的时间戳不能替格点作证。
    assert observed_missing_runs([START + HOUR_MS // 2], START, START + HOUR_MS, "1h") == [
        (START, START + HOUR_MS)
    ]


def test_coverage_from_opens_and_missing_ranges_agree() -> None:
    opens = [START, START + HOUR_MS, START + 3 * HOUR_MS, START + 4 * HOUR_MS]
    covered_from, covered_to, holes = coverage_from_opens(opens, "1h")

    assert (covered_from, covered_to) == (START, START + 4 * HOUR_MS)
    assert holes == ((START + 2 * HOUR_MS, START + 2 * HOUR_MS),)
    record = CoverageRecord(
        timeframe="1h",
        covered_from=covered_from,
        covered_to=covered_to,
        holes=holes,
        updated_at="2026-01-01T00:00:00+00:00",
    )
    cache_gaps = window_gaps(
        record,
        start_epoch=START - HOUR_MS,
        end_epoch=START + 5 * HOUR_MS,
        timeframe="1h",
        auto_fill_horizon=None,
    )
    data_gaps = observed_window_gaps(
        opens,
        start_epoch=START - HOUR_MS,
        end_epoch=START + 5 * HOUR_MS,
        timeframe="1h",
        earliest_known_epoch=None,
        auto_fill_horizon=None,
    )
    assert [(gap.start, gap.end, gap.reason) for gap in cache_gaps] == [
        (gap.start, gap.end, gap.reason) for gap in data_gaps
    ]


def test_window_gaps_split_reasons_by_boundary_empty_and_horizon() -> None:
    beyond = observed_window_gaps(
        [START + i * HOUR_MS for i in range(5) if i != 1],
        start_epoch=START,
        end_epoch=START + 4 * HOUR_MS,
        timeframe="1h",
        earliest_known_epoch=START + 3 * HOUR_MS,
        auto_fill_horizon=None,
    )
    assert [(gap.start, gap.end, gap.reason) for gap in beyond] == [
        (START + HOUR_MS, START + HOUR_MS, "beyond_upstream"),
    ]

    split = observed_window_gaps(
        [START, START + HOUR_MS, START + 3 * HOUR_MS, START + 4 * HOUR_MS],
        start_epoch=START,
        end_epoch=START + 4 * HOUR_MS,
        timeframe="1h",
        earliest_known_epoch=None,
        empty_spans=((START + 2 * HOUR_MS, START + 2 * HOUR_MS),),
        auto_fill_horizon=None,
    )
    assert [(gap.start, gap.end, gap.reason) for gap in split] == [
        (START + 2 * HOUR_MS, START + 2 * HOUR_MS, "upstream_empty")
    ]

    with_horizon = observed_window_gaps(
        [START, START + HOUR_MS],
        start_epoch=START,
        end_epoch=START + 4 * HOUR_MS,
        timeframe="1h",
        earliest_known_epoch=None,
        empty_spans=((START + 2 * HOUR_MS, START + 2 * HOUR_MS),),
        auto_fill_horizon=START + 3 * HOUR_MS,
    )
    assert [(gap.start, gap.end, gap.reason) for gap in with_horizon] == [
        (START + 2 * HOUR_MS, START + 2 * HOUR_MS, "upstream_empty"),
        (START + 3 * HOUR_MS, START + 4 * HOUR_MS, "pending_fill"),
    ]


def test_shortfall_counts_empty_as_unreachable_and_pending_as_actionable() -> None:
    gaps = [
        WindowGap(START, START, "pending_fill"),
        WindowGap(START + HOUR_MS, START + HOUR_MS, "pending_fill"),
        WindowGap(START + 2 * HOUR_MS, START + 2 * HOUR_MS, "upstream_empty"),
        WindowGap(START + 3 * HOUR_MS, START + 3 * HOUR_MS, "beyond_upstream"),
    ]
    report = shortfall_from_gaps(
        gaps,
        interval_ms=HOUR_MS,
        requested_bars=4,
        window_start=START,
        window_end=START + 3 * HOUR_MS,
    )

    assert (report.missing_bars, report.unreachable_bars, report.upstream_empty_bars) == (4, 2, 1)
    assert report.actionable_missing_bars == 2
    assert report.covered is False
    assert (
        upstream_empty_bar_count(((START, START + HOUR_MS),), START, START + 2 * HOUR_MS, HOUR_MS)
        == 2
    )
