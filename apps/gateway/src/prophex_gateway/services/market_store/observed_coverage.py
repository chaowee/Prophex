"""以实际 K 线为准的窗口缺口派生：台账是缓存，数据是事实。

`coverage.missing_ranges` 回答"台账说还缺哪几段"；本模块回答"**这一屏实际缺哪几根**"。
两者用途不同：图表声明、补数判据、分析窗口都以本模块为准；显式下载与设置页进度仍可用台账
缓存（由一次性对账修正）。所有函数都是纯逻辑：不读时钟、不碰 SQLite、不联网。

窗口右端必须由调用方用"已收盘那一格"收口（`coverage.closed_boundary`），否则正在形成的那根
会被算成缺口。
"""

from __future__ import annotations

from collections.abc import Sequence

from prophex_gateway.contracts.generated import TIMEFRAME_MS
from prophex_gateway.models.market_store import ShortfallReport, WindowGap
from prophex_gateway.services.infra.coverage import (
    contiguous_epoch_spans,
    count_bars,
    grid_floor,
    is_pending_fill,
    window_gaps_from_ranges,
)


def observed_missing_runs(
    opens: Sequence[int], start_epoch: int, end_epoch: int, timeframe: str
) -> list[tuple[int, int]]:
    """窗口 `[start_epoch, end_epoch]` 内实际缺的连续段（格点闭区间）。

    只看格点：一根时间戳不在该周期网格上的 K 线不能替某一格作证。首/尾/中间都算——
    图表可以缺左边界，也可以缺右边界，不只是中间两个实际点之间。
    """
    interval_ms = TIMEFRAME_MS[timeframe]
    first_open = grid_floor(start_epoch, timeframe)
    if first_open != start_epoch:
        first_open += interval_ms
    last_open = grid_floor(end_epoch, timeframe)
    if last_open < first_open:
        return []
    actual = sorted(
        {
            int(open_epoch)
            for open_epoch in opens
            if first_open <= int(open_epoch) <= last_open
            and grid_floor(int(open_epoch), timeframe) == int(open_epoch)
        }
    )
    runs: list[tuple[int, int]] = []
    cursor = first_open
    for open_epoch in actual:
        if open_epoch > cursor:
            runs.append((cursor, open_epoch - interval_ms))
        cursor = open_epoch + interval_ms
    if cursor <= last_open:
        runs.append((cursor, last_open))
    return runs


def observed_window_gaps(
    opens: Sequence[int],
    *,
    start_epoch: int,
    end_epoch: int,
    timeframe: str,
    earliest_known_epoch: int | None,
    empty_spans: Sequence[tuple[int, int]] = (),
    auto_fill_horizon: int | None,
) -> list[WindowGap]:
    """实际缺口 + 理由：先由 K 线求缺口，再走与台账相同的理由切分。"""
    return window_gaps_from_ranges(
        observed_missing_runs(opens, start_epoch, end_epoch, timeframe),
        start_epoch=start_epoch,
        end_epoch=end_epoch,
        timeframe=timeframe,
        earliest_known_epoch=earliest_known_epoch,
        empty_spans=empty_spans,
        auto_fill_horizon=auto_fill_horizon,
    )


def coverage_from_opens(
    opens: Sequence[int], timeframe: str
) -> tuple[int | None, int | None, tuple[tuple[int, int], ...]]:
    """从全部 K 线开盘时间反推台账跨度与洞（一次性对账用）。

    与 `store.write_range` 的连续段算法共用 `contiguous_epoch_spans`：台账缓存和实际数据
    用同一套"什么算连续"的判据，不会各写一份。
    """
    interval_ms = TIMEFRAME_MS[timeframe]
    epochs = sorted({int(open_epoch) for open_epoch in opens})
    if not epochs:
        return None, None, ()
    spans = contiguous_epoch_spans(epochs, interval_ms)
    holes: list[tuple[int, int]] = []
    for (_, previous_end), (next_start, _) in zip(spans, spans[1:], strict=False):
        hole_start = previous_end + interval_ms
        hole_end = next_start - interval_ms
        if hole_start <= hole_end:
            holes.append((hole_start, hole_end))
    return spans[0][0], spans[-1][1], tuple(holes)


def upstream_empty_bar_count(
    empty_spans: Sequence[tuple[int, int]],
    start_epoch: int,
    end_epoch: int,
    interval_ms: int,
) -> int:
    """已核实空段在 `[start_epoch, end_epoch]` 内覆盖的根数（闭区间、按格点）。"""
    total = 0
    for empty_start, empty_end in empty_spans:
        overlap_start = max(empty_start, start_epoch)
        overlap_end = min(empty_end, end_epoch)
        if overlap_start <= overlap_end:
            total += (overlap_end - overlap_start) // interval_ms + 1
    return total


def shortfall_from_gaps(
    gaps: Sequence[WindowGap],
    *,
    interval_ms: int,
    requested_bars: int,
    window_start: int,
    window_end: int,
) -> ShortfallReport:
    """按实测缺口算完整性：`missing_bars` 是本地缺的，`unreachable_bars` 是非 pending 的。

    `missing_bars` 仍钳到 `requested_bars`：一个从没下过数据的窗口，用户只需要知道
    "这 N 根里一根都没有"，不需要一个比窗口还大的数字。
    """
    missing = min(
        sum(count_bars([(gap.start, gap.end)], interval_ms) for gap in gaps),
        requested_bars,
    )
    unreachable = min(
        sum(
            count_bars([(gap.start, gap.end)], interval_ms)
            for gap in gaps
            if not is_pending_fill(gap.reason)
        ),
        missing,
    )
    upstream_empty = min(
        sum(
            count_bars([(gap.start, gap.end)], interval_ms)
            for gap in gaps
            if gap.reason == "upstream_empty"
        ),
        missing,
    )
    return ShortfallReport(
        requested_bars=requested_bars,
        available_bars=max(0, requested_bars - missing),
        missing_bars=missing,
        covered=missing == 0,
        window_start=window_start,
        window_end=window_end,
        unreachable_bars=unreachable,
        upstream_empty_bars=upstream_empty,
    )
