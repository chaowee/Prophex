"""`market_store.coverage` 的纯推演测试：缺口、根数换算、跨度并集。

这些函数不碰 SQLite 也不联网，所以用例可以完全离线、完全确定——它们正是"缺几根"这个
结论的**唯一**来源（取数路径与 2C 的分析路径都调它们），所以口径必须在这里钉死。
"""

from __future__ import annotations

from collections.abc import Sequence

from prophex_gateway.contracts.generated import TIMEFRAME_MS
from prophex_gateway.models.market_store import CoverageRecord, WindowGap
from prophex_gateway.services.infra.coverage import (
    auto_fill_horizon,
    build_shortfall,
    count_bars,
    is_pending_fill,
    merge_covered_span,
    missing_ranges,
    window_gaps,
)

HOUR_MS = TIMEFRAME_MS["1h"]
START = 1_800_000_000_000  # 毫秒时间轴上的一个任意整点


def _record(
    covered_from: int | None,
    covered_to: int | None,
    *,
    holes: Sequence[tuple[int, int]] = (),
    earliest_known_epoch: int | None = None,
) -> CoverageRecord:
    return CoverageRecord(
        timeframe="1h",
        covered_from=covered_from,
        covered_to=covered_to,
        holes=tuple(holes),
        updated_at="2026-01-01T00:00:00+00:00",
        earliest_known_epoch=earliest_known_epoch,
    )


class TestMissingRanges:
    def test_no_ledger_means_the_whole_window_is_missing(self) -> None:
        """ "从没记过"是整段缺，不是"覆盖为零"——两者结论相同但成因不同，这里钉住前者。"""
        assert missing_ranges(None, START, START + 5 * HOUR_MS) == [(START, START + 5 * HOUR_MS)]

    def test_ledger_without_bounds_is_treated_as_never_recorded(self) -> None:
        """跨度为空的台账（两列都是 NULL）没有可用的信息，等价于"从没记过"。"""
        assert missing_ranges(_record(None, None), START, START + HOUR_MS) == [
            (START, START + HOUR_MS)
        ]

    def test_a_fully_covered_window_has_no_gaps(self) -> None:
        record = _record(START, START + 10 * HOUR_MS)
        assert missing_ranges(record, START + HOUR_MS, START + 5 * HOUR_MS) == []

    def test_only_the_left_edge_is_reported_when_the_right_edge_is_covered(self) -> None:
        record = _record(START + 5 * HOUR_MS, START + 10 * HOUR_MS)
        assert missing_ranges(record, START, START + 6 * HOUR_MS) == [
            (START, START + 5 * HOUR_MS - 1)
        ]

    def test_an_interior_hole_inside_the_window_is_reported(self) -> None:
        """内部空洞——旧实现只看两端，这类洞在它眼里从来不存在。"""
        hole = (START + 3 * HOUR_MS, START + 4 * HOUR_MS)
        record = _record(START, START + 10 * HOUR_MS, holes=[hole])
        assert missing_ranges(record, START, START + 6 * HOUR_MS) == [hole]

    def test_a_hole_outside_the_window_is_not_reported(self) -> None:
        """窗口外的洞不该被算进这次的账——否则每个新窗口都会背上远古的债。"""
        record = _record(START, START + 10 * HOUR_MS, holes=[(START, START + HOUR_MS)])
        assert missing_ranges(record, START + 2 * HOUR_MS, START + 5 * HOUR_MS) == []

    def test_a_inverted_window_has_no_gaps_rather_than_an_error(self) -> None:
        assert missing_ranges(_record(START, START + HOUR_MS), START + 5 * HOUR_MS, START) == []


class TestCountBars:
    def test_a_single_bar_range_counts_as_one(self) -> None:
        """闭区间里恰好一根：`(b-a)//interval + 1`。写成 `(b-a)/interval` 会得 0——
        而"还差一根"正是台账最常见的形态（关盘那根的边界）。"""
        assert count_bars([(START, START)], HOUR_MS) == 1

    def test_both_endpoints_are_inclusive(self) -> None:
        assert count_bars([(START, START + 4 * HOUR_MS)], HOUR_MS) == 5

    def test_ragged_ranges_round_down(self) -> None:
        """不到一整根的尾巴不计——台账的边界本应贴着周期，出现毛边时宁可少算也不多算。"""
        assert count_bars([(START, START + 2 * HOUR_MS + 60_000)], HOUR_MS) == 3

    def test_multiple_ranges_sum_up(self) -> None:
        assert (
            count_bars([(START, START), (START + 5 * HOUR_MS, START + 7 * HOUR_MS)], HOUR_MS) == 4
        )

    def test_an_empty_list_counts_zero(self) -> None:
        assert count_bars([], HOUR_MS) == 0


class TestBuildShortfall:
    def test_a_fully_covered_window_is_covered(self) -> None:
        report = build_shortfall(
            _record(START, START + 10 * HOUR_MS), START, START + 9 * HOUR_MS, HOUR_MS, 10
        )
        assert (report.requested_bars, report.missing_bars, report.available_bars) == (10, 0, 10)
        assert report.covered is True

    def test_missing_bars_is_clamped_to_the_requested_bars(self) -> None:
        """台账的缺口按整段算、窗口只有 limit 根，所以必须钳到 limit——
        否则一个空库会报出比请求还大的数字。"""
        report = build_shortfall(None, START, START + 9 * HOUR_MS, HOUR_MS, 10)
        assert report.missing_bars == 10
        assert report.available_bars == 0

    def test_available_and_missing_always_add_up_to_requested(self) -> None:
        """三个数必须自洽：调用方会把它们一起显示，对不上就是自相矛盾。"""
        record = _record(START + 6 * HOUR_MS, START + 20 * HOUR_MS)
        report = build_shortfall(record, START, START + 9 * HOUR_MS, HOUR_MS, 10)
        assert report.available_bars + report.missing_bars == report.requested_bars

    def test_the_boundary_splits_the_gap_into_actionable_and_unreachable(self) -> None:
        """判据认边界——落在上游最早那根之前的缺口是"不可及"的，不进可行动的那部分。"""
        boundary = START + 40 * HOUR_MS
        record = _record(boundary, START + 100 * HOUR_MS, earliest_known_epoch=boundary)
        report = build_shortfall(
            record, START, START + 99 * HOUR_MS, HOUR_MS, 100, earliest_known_epoch=boundary
        )
        assert report.missing_bars == 40
        assert report.unreachable_bars == 40
        assert report.actionable_missing_bars == 0
        assert report.available_bars == 60, "实得仍是库里的账，不因边界而变"
        assert report.covered is False, "`covered` 说的是库里的账，与能不能补是两件事"

    def test_a_gap_inside_the_boundary_stays_actionable(self) -> None:
        """边界以内缺的根永远可行动（上游有、能取）——前面还压着一段不可及的也一样。"""
        boundary = START + 20 * HOUR_MS
        record = _record(START + 60 * HOUR_MS, START + 100 * HOUR_MS, earliest_known_epoch=boundary)
        report = build_shortfall(
            record, START, START + 99 * HOUR_MS, HOUR_MS, 100, earliest_known_epoch=boundary
        )
        assert report.missing_bars == 60
        assert report.unreachable_bars == 20
        assert report.actionable_missing_bars == 40

    def test_the_boundary_bar_itself_is_not_unreachable(self) -> None:
        """边界那一根**是可取的**（它就是"上游最早一根"）——差一格就会把它错算成不可及。"""
        boundary = START + 10 * HOUR_MS
        report = build_shortfall(
            _record(None, None),
            START,
            START + 19 * HOUR_MS,
            HOUR_MS,
            20,
            earliest_known_epoch=boundary,
        )
        assert report.unreachable_bars == 10
        assert report.actionable_missing_bars == 10

    def test_an_unknown_boundary_keeps_every_gap_actionable(self) -> None:
        """没探测过（`None`）时不可及恒为 0：不知道不许假定"上游没有更旧的"（同一条规矩）。"""
        report = build_shortfall(
            _record(START + 40 * HOUR_MS, START + 100 * HOUR_MS),
            START,
            START + 99 * HOUR_MS,
            HOUR_MS,
            100,
        )
        assert report.unreachable_bars == 0
        assert report.actionable_missing_bars == report.missing_bars == 40


class TestMergeCoveredSpan:
    def test_the_first_write_defines_the_span(self) -> None:
        assert merge_covered_span(None, None, (), START, START + HOUR_MS, HOUR_MS) == (
            START,
            START + HOUR_MS,
            (),
        )

    def test_two_spans_one_bar_apart_are_contiguous(self) -> None:
        """只差一根 = 连续（图表往前补一屏正是这个形状），不该被记成空洞。"""
        covered_from, covered_to, holes = merge_covered_span(
            START + HOUR_MS,
            START + 5 * HOUR_MS,
            (),
            START,
            START,
            HOUR_MS,
        )
        assert (covered_from, covered_to, holes) == (START, START + 5 * HOUR_MS, ())

    def test_two_spans_further_apart_leave_a_hole(self) -> None:
        """差两根以上就必须如实记成空洞，否则台账在替不存在的数据背书。"""
        covered_from, covered_to, holes = merge_covered_span(
            START + 5 * HOUR_MS,
            START + 9 * HOUR_MS,
            (),
            START,
            START + HOUR_MS,
            HOUR_MS,
        )
        assert covered_from == START
        assert covered_to == START + 9 * HOUR_MS
        assert holes == ((START + 2 * HOUR_MS, START + 4 * HOUR_MS),)

    def test_writing_over_a_hole_subtracts_it(self) -> None:
        """补上多少就销多少账——不销，下载流程会照着那个洞反复重取同一段。"""
        hole = (START + 2 * HOUR_MS, START + 4 * HOUR_MS)
        _, _, holes = merge_covered_span(
            START, START + 9 * HOUR_MS, (hole,), START + 2 * HOUR_MS, START + 4 * HOUR_MS, HOUR_MS
        )
        assert holes == ()

    def test_writing_over_part_of_a_hole_keeps_the_remainder(self) -> None:
        """只补了洞的前半 → 剩下的后半必须还在账上。"""
        hole = (START + 2 * HOUR_MS, START + 6 * HOUR_MS)
        _, _, holes = merge_covered_span(
            START, START + 9 * HOUR_MS, (hole,), START + 2 * HOUR_MS, START + 4 * HOUR_MS, HOUR_MS
        )
        assert holes == ((START + 5 * HOUR_MS, START + 6 * HOUR_MS),)

    def test_a_hole_outside_the_written_range_survives(self) -> None:
        hole = (START + 20 * HOUR_MS, START + 22 * HOUR_MS)
        _, _, holes = merge_covered_span(
            START, START + 9 * HOUR_MS, (hole,), START + 2 * HOUR_MS, START + 4 * HOUR_MS, HOUR_MS
        )
        assert holes == (hole,)


class TestWindowGaps:
    """一段窗口缺什么、为什么缺：三档理由的判据与切边。

    这份判据同时驱动两件事——读路径该不该去补（`_needs_fill`），以及交给前端的完整性声明
    （`MarketChartCoverage`）。**它们是同一份判据**，所以口径必须在这里钉死。
    """

    def test_a_covered_window_has_no_gaps(self) -> None:
        record = _record(START, START + 10 * HOUR_MS)
        gaps = window_gaps(
            record,
            start_epoch=START,
            end_epoch=START + 10 * HOUR_MS,
            timeframe="1h",
            auto_fill_horizon=START,
        )
        assert gaps == []

    def test_an_interior_hole_is_a_pending_fill(self) -> None:
        hole = (START + 3 * HOUR_MS, START + 4 * HOUR_MS)
        record = _record(START, START + 10 * HOUR_MS, holes=[hole])
        gaps = window_gaps(
            record,
            start_epoch=START,
            end_epoch=START + 10 * HOUR_MS,
            timeframe="1h",
            auto_fill_horizon=START,
        )
        assert gaps == [WindowGap(hole[0], hole[1], "pending_fill")]
        assert any(is_pending_fill(gap.reason) for gap in gaps) is True

    def test_a_hole_before_the_upstream_boundary_is_not_pending(self) -> None:
        """早于"上游最早一根"的缺口：再取一万次也是同一个结果——它是世界的边界，不是欠账。"""
        hole = (START, START + 2 * HOUR_MS)
        record = _record(
            START, START + 10 * HOUR_MS, holes=[hole], earliest_known_epoch=START + 3 * HOUR_MS
        )
        gaps = window_gaps(
            record,
            start_epoch=START,
            end_epoch=START + 10 * HOUR_MS,
            timeframe="1h",
            auto_fill_horizon=START,
        )
        assert gaps == [WindowGap(hole[0], hole[1], "beyond_upstream")]
        assert any(is_pending_fill(gap.reason) for gap in gaps) is False

    def test_a_hole_spanning_the_boundary_splits_into_two_reasons(self) -> None:
        """跨边界的缺口按边切开：一段一个理由，调用方不必再解释（可及的在后、不可及的在先）。"""
        hole = (START, START + 5 * HOUR_MS)
        boundary = START + 3 * HOUR_MS
        record = _record(START, START + 10 * HOUR_MS, holes=[hole], earliest_known_epoch=boundary)
        gaps = window_gaps(
            record,
            start_epoch=START,
            end_epoch=START + 10 * HOUR_MS,
            timeframe="1h",
            auto_fill_horizon=START,
        )
        assert gaps == [
            WindowGap(START, boundary - HOUR_MS, "beyond_upstream"),
            WindowGap(boundary, START + 5 * HOUR_MS, "pending_fill"),
        ]

    def test_a_hole_older_than_the_auto_fill_horizon_is_not_pending(self) -> None:
        """比自动补数追溯上限更早：图表这条自动路不会去补（要用显式下载）——不许说成"还会补"。"""
        hole = (START, START + 2 * HOUR_MS)
        record = _record(START, START + 10 * HOUR_MS, holes=[hole])
        gaps = window_gaps(
            record,
            start_epoch=START,
            end_epoch=START + 10 * HOUR_MS,
            timeframe="1h",
            auto_fill_horizon=START + 3 * HOUR_MS,
        )
        assert gaps == [WindowGap(START, START + 2 * HOUR_MS, "outside_auto_fill")]
        assert any(is_pending_fill(gap.reason) for gap in gaps) is False

    def test_without_a_probed_boundary_nothing_is_called_upstream_missing(self) -> None:
        """不知道边界就不许假定"上游没有了"：那一档**不产**（三态里的"不知道"不许被洗成结论）。"""
        hole = (START, START + 2 * HOUR_MS)
        record = _record(START, START + 10 * HOUR_MS, holes=[hole])
        gaps = window_gaps(
            record,
            start_epoch=START,
            end_epoch=START + 10 * HOUR_MS,
            timeframe="1h",
            auto_fill_horizon=None,
        )
        assert gaps == [WindowGap(START, START + 2 * HOUR_MS, "pending_fill")]

    def test_the_upstream_boundary_outranks_the_auto_fill_horizon(self) -> None:
        """两条边界同时在段里时，先报上游那条：物理上给不出的比"这条路够不着"更靠前。"""
        hole = (START, START + 4 * HOUR_MS)
        record = _record(
            START, START + 10 * HOUR_MS, holes=[hole], earliest_known_epoch=START + 1 * HOUR_MS
        )
        gaps = window_gaps(
            record,
            start_epoch=START,
            end_epoch=START + 10 * HOUR_MS,
            timeframe="1h",
            auto_fill_horizon=START + 2 * HOUR_MS,
        )
        assert gaps == [
            WindowGap(START, START, "beyond_upstream"),
            WindowGap(START + HOUR_MS, START + HOUR_MS, "outside_auto_fill"),
            WindowGap(START + 2 * HOUR_MS, START + 4 * HOUR_MS, "pending_fill"),
        ]

    def test_no_ledger_at_all_is_one_pending_gap(self) -> None:
        """从没记过台账 = 整段缺，而理由是"还会补"（第一次打开一个新交易对正是这个形状）。"""
        gaps = window_gaps(
            None,
            start_epoch=START,
            end_epoch=START + 3 * HOUR_MS,
            timeframe="1h",
            auto_fill_horizon=START,
        )
        assert gaps == [WindowGap(START, START + 3 * HOUR_MS, "pending_fill")]

    def test_a_window_that_ends_inside_a_bar_reports_grid_aligned_edges(self) -> None:
        """毫秒边缘必须贴回**格点**（K 线开盘时间）：前端要按它数根数、显示时刻。

        `missing_ranges` 的边缘是"哪一刻开始没有数据"（覆盖右端 +1ms），照原样交出去，
        前端算出来的根数与时刻都会差一格。
        """
        record = _record(START, START + HOUR_MS)  # 覆盖到 START+1h
        gaps = window_gaps(
            record,
            start_epoch=START,
            end_epoch=START + 4 * HOUR_MS,
            timeframe="1h",
            auto_fill_horizon=START,
        )
        assert gaps == [WindowGap(START + 2 * HOUR_MS, START + 4 * HOUR_MS, "pending_fill")]

    def test_the_auto_fill_horizon_is_anchored_to_now_not_to_the_window_end(self) -> None:
        """上限锚在**现在**：否则给一个久远的窗口终点就能把自动补数上限绕开。"""
        now = START + 100 * HOUR_MS
        assert auto_fill_horizon(now, "1h", auto_fill_limit=10) == START + 91 * HOUR_MS
        assert (
            auto_fill_horizon(now - 50 * HOUR_MS, "1h", auto_fill_limit=10) == START + 41 * HOUR_MS
        )


def test_the_supported_timeframe_intervals_are_exactly_the_documented_grid() -> None:
    """整张表钉成字面量，而不是遍历被断言的那个字典。

    此前的写法是 `parametrize(sorted(TIMEFRAME_MS))` + `TIMEFRAME_MS[tf] > 0`：迭代的就是被检查
    的对象，加一个周期它就自动多跑一格、永远绿，还把门禁的"通过数"每次抬 11 条。这张表是覆盖
    判定与时间算术的分母，改它必须是一次看得见的决定（前端那张词表与网关档位要跟着改）。
    """
    assert TIMEFRAME_MS == {
        "15m": 900_000,
        "30m": 1_800_000,
        "1h": 3_600_000,
        "2h": 7_200_000,
        "4h": 14_400_000,
        "6h": 21_600_000,
        "8h": 28_800_000,
        "12h": 43_200_000,
        "1d": 86_400_000,
        "3d": 259_200_000,
        "1w": 604_800_000,
    }
