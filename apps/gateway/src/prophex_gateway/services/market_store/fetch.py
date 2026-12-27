"""按给定缺口向上游分页取数并落库：本库的"取"这一半。

`fill_gaps` 是本仓唯一的取数引擎——`MarketDataStore.ensure_range` 只负责同键去重与并发编排，
真正"缺哪段、从后往前分页、取到就落库、取够了停"的循环在这里。

**职责边界**：这个循环与连接管理、文件布局、schema 都无关，只依赖
"可补区间从哪来、向上游取一页、把这一页落库"三件事；落点与取数分开，避免同一文件承担两种变化原因。

**边界刻意收在回调上**：本模块不持有 `MarketDataStore`，也不碰它的私有成员——只接受显式
回调（`read_gaps`、`fetch_and_store`、`report_upstream_end`、`report_upstream_empty`）。
上游的形状、失败日志、落库顺序归 `store` 管，本模块只编排"取几次、每次取多少"。

**空页必须复核**：K 线端点把 `[]` 读作"这个窗口里上游一根都没有"，但一次空页也可能来自
代理/上游抖动。因此某段缺口的**第一页为空**时，同一段再取一次；两次都空才报告
`report_upstream_empty`。确认请求计入页预算、也遵守 `should_stop`。
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass
from typing import Literal

from prophex_gateway.contracts.generated import TIMEFRAME_MS
from prophex_gateway.services.infra.coverage import grid_floor
from prophex_gateway.services.infra.time_utils import iso_to_epoch_ms

#: 单次向上游取的页大小上限（Binance 合约 K 线单次上限，一页 ≤5 权重）。
MAX_PAGE_SIZE = 1000

#: 取一页并落库：收 `(end_epoch, limit, start_epoch?)`，返回该页 K 线（空列表 = 区间内无 K 线）。
FetchAndStore = Callable[[int, int, int | None], list[dict[str, object]]]

#: 本次要补的缺口（epoch ms，闭区间，格点上的 K 线开盘时间）。
GapReader = Callable[[], Sequence[tuple[int, int]]]

#: 报告"上游历史到头了"：收那一页**最旧一根**的 epoch ms。
#:
#: 当一页的最旧一根严格晚于预期左界（`oldest > expected_start`）且向更早一格复核（`limit=1`）
#: 确认返回空列表时调用；若仅因本机时钟快漂导致最右端未收盘 K 线被裁掉（`oldest <= expected_start`），
#: 或复核发现更早仍有历史（中间为交易所停盘断档），绝不误报上游边界。
ReportUpstreamEnd = Callable[[int], None]

#: 报告某段**经复核确认**上游没有 K 线的空区间 `[start_epoch, end_epoch]`。
#:
#: 它只记事实，不改变本地覆盖跨度；记录后该段在声明里得到 `upstream_empty` 理由，
#: 本地洞仍然保留（"本地没有"与"上游也没有"是两个事实）。
ReportUpstreamEmpty = Callable[[int, int], None]

#: 问一句"该收工了吗"：返回 True 即停止取数。
#:
#: **只在页与页之间被问**（见 `fill_gaps`）：它不会打断正在飞的那一次上游请求，只决定"取完这一页
#: 还要不要再取下一页"。
ShouldStop = Callable[[], bool]


#: 每完成一次分页取数后的进度回调（收当前累计页数）。
OnPageFetched = Callable[[int], None]


@dataclass
class _GapFillRun:
    fetch_and_store: FetchAndStore
    report_upstream_end: ReportUpstreamEnd
    report_upstream_empty: ReportUpstreamEmpty | None
    should_stop: ShouldStop | None
    on_page: OnPageFetched | None
    max_pages: int | None
    interval_ms: int
    pages: int = 0
    fetched_any: bool = False

    def has_budget(self) -> bool:
        return self.max_pages is None or self.pages < self.max_pages

    def is_stopped(self) -> bool:
        return self.should_stop is not None and self.should_stop()

    def fetch(
        self, cursor: int, needed: int, expected_start: int | None
    ) -> list[dict[str, object]]:
        fetched = self.fetch_and_store(cursor, needed, expected_start)
        self.pages += 1
        if self.on_page is not None:
            self.on_page(self.pages)
        return fetched


@dataclass(frozen=True)
class _PriorProbeOutcome:
    action: Literal["continue", "break", "return"]
    next_cursor: int | None = None
    last_oldest: int | None = None


def _probe_prior_history(
    run: _GapFillRun,
    *,
    anchor_oldest: int,
    gap_start: int,
    cursor: int,
    expected_start_guard: int | None = None,
) -> _PriorProbeOutcome:
    before_anchor = anchor_oldest - run.interval_ms
    if before_anchor < 0 or (expected_start_guard is not None and expected_start_guard <= 0):
        run.report_upstream_end(anchor_oldest)
        return _PriorProbeOutcome(action="break")
    if not run.has_budget() or run.is_stopped():
        return _PriorProbeOutcome(action="return")
    prior = run.fetch(before_anchor, 1, None)
    if not prior:
        run.report_upstream_end(anchor_oldest)
        return _PriorProbeOutcome(action="break")
    run.fetched_any = True
    prior_oldest = iso_to_epoch_ms(str(prior[0]["ts"]))
    if run.report_upstream_empty is not None and prior_oldest + run.interval_ms <= before_anchor:
        run.report_upstream_empty(max(gap_start, prior_oldest + run.interval_ms), before_anchor)
    next_cursor = prior_oldest - run.interval_ms
    if next_cursor >= cursor:
        return _PriorProbeOutcome(action="break")
    return _PriorProbeOutcome(action="continue", next_cursor=next_cursor, last_oldest=prior_oldest)


def fill_gaps(
    *,
    symbol: str,
    timeframe: str,
    start_epoch: int,
    end_epoch: int,
    max_pages: int | None,
    read_gaps: GapReader,
    fetch_and_store: FetchAndStore,
    report_upstream_end: ReportUpstreamEnd,
    report_upstream_empty: ReportUpstreamEmpty | None = None,
    should_stop: ShouldStop | None = None,
    on_page: OnPageFetched | None = None,
) -> bool:
    """按给定缺口取数落库；返回**这次是否真的取到了数据**。

    每页同时携带预期左界 `expected_start`，防止本机时钟快漂滤掉右端未收盘 K 线时将 999 根误判为
    历史耗尽；仅当 `oldest > expected_start` 且向 `oldest - interval_ms` 复核为空时才登记上游起点。
    """
    _ = symbol
    interval_ms = TIMEFRAME_MS[timeframe]
    run = _GapFillRun(
        fetch_and_store=fetch_and_store,
        report_upstream_end=report_upstream_end,
        report_upstream_empty=report_upstream_empty,
        should_stop=should_stop,
        on_page=on_page,
        max_pages=max_pages,
        interval_ms=interval_ms,
    )
    for raw_gap_start, raw_gap_end in read_gaps():
        floored_start = grid_floor(raw_gap_start, timeframe)
        gap_start = floored_start if floored_start == raw_gap_start else floored_start + interval_ms
        cursor = raw_gap_end
        last_fetched_oldest: int | None = None
        while cursor >= gap_start:
            if not run.has_budget() or run.is_stopped():
                return run.fetched_any
            aligned_cursor = grid_floor(cursor, timeframe)
            if aligned_cursor < gap_start:
                break
            needed = min((aligned_cursor - gap_start) // interval_ms + 1, MAX_PAGE_SIZE)
            if needed <= 0:
                break
            expected_start = max(gap_start, aligned_cursor - (needed - 1) * interval_ms)
            fetched = run.fetch(cursor, needed, expected_start)
            if not fetched and last_fetched_oldest is None:
                if not run.has_budget() or run.is_stopped():
                    break
                fetched = run.fetch(cursor, needed, expected_start)
            if not fetched:
                if last_fetched_oldest is not None:
                    outcome = _probe_prior_history(
                        run,
                        anchor_oldest=last_fetched_oldest,
                        gap_start=gap_start,
                        cursor=cursor,
                        expected_start_guard=expected_start,
                    )
                    if outcome.action == "return":
                        return run.fetched_any
                    if outcome.action == "break":
                        break
                    assert outcome.next_cursor is not None and outcome.last_oldest is not None
                    cursor = outcome.next_cursor
                    last_fetched_oldest = outcome.last_oldest
                    continue
                if run.report_upstream_empty is not None:
                    run.report_upstream_empty(expected_start, aligned_cursor)
                break
            run.fetched_any = True
            oldest = iso_to_epoch_ms(str(fetched[0]["ts"]))
            last_fetched_oldest = oldest
            if len(fetched) < needed and oldest > expected_start:
                outcome = _probe_prior_history(
                    run,
                    anchor_oldest=oldest,
                    gap_start=gap_start,
                    cursor=cursor,
                )
                if outcome.action == "return":
                    return run.fetched_any
                if outcome.action == "break":
                    break
                assert outcome.next_cursor is not None and outcome.last_oldest is not None
                cursor = outcome.next_cursor
                last_fetched_oldest = outcome.last_oldest
                continue
            next_cursor = oldest - interval_ms
            if next_cursor >= cursor:
                break
            cursor = next_cursor
    return run.fetched_any
