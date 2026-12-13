"""覆盖台账与缺口计算：本库的"账"这一半。

这里只放**不碰 SQLite、不联网**的纯函数与它们的入参类型。台账的读写仍在
`store.MarketDataStore`（它掌握连接与文件布局），但从"这段窗口还缺哪些根"到
"补上多少就销多少账"的全部推演都在本模块内完成——这部分是纯逻辑，正是最该被
单测直接盯住的地方。

**为什么缺口算在这里而不是取数里**：台账与取数是两件事，但"缺什么"的判据只有一份。
`missing_ranges` 是本仓唯一的缺口算法：取数路径（`ensure_range`/`_fill_gaps`）与分析窗口的
补数判据 `coverage_shortfall` 都调它，谁都不许另写一份——两份判据就是两份账。
"""

from __future__ import annotations

from collections.abc import Sequence

from prophex_gateway.models.market_store import (
    CoverageRecord,
    ShortfallReport,
    WindowGap,
    WindowGapReason,
)

#: 支持的周期与各自的毫秒数。相邻性判定要靠它（见 `merge_covered_span`）。
TIMEFRAME_MS: dict[str, int] = {
    "15m": 15 * 60 * 1000,
    "30m": 30 * 60 * 1000,
    "1h": 60 * 60 * 1000,
    "2h": 2 * 60 * 60 * 1000,
    "4h": 4 * 60 * 60 * 1000,
    "6h": 6 * 60 * 60 * 1000,
    "8h": 8 * 60 * 60 * 1000,
    "12h": 12 * 60 * 60 * 1000,
    "1d": 24 * 60 * 60 * 1000,
    "3d": 3 * 24 * 60 * 60 * 1000,
    "1w": 7 * 24 * 60 * 60 * 1000,
}

#: 每个周期在 epoch 毫秒轴上的**网格原点**：真实开盘时间 = 原点 + n × 间隔。
#:
#: 为什么不能统一写成 `epoch - epoch % interval`：那等于假设所有周期都锚在 1970-01-01，而那天
#: 是**周四**。上游并不都这样——周 K 开在**周一** 00:00 UTC。于是 7 天取整永远得到周四，台账里
#: 记的却是上游返回的周一，两侧永不重合、缺口永不闭合：1w 的 `covered` 恒为假。后果是
#: "研究分析"那一档被永久拒绝、默认档每次白跑一趟不限页补数再谎报数据不完整。
#: 1w 现在走"客观边界"分支（补也不齐，但不拦）。这条假设本仓吃过一次亏。
#:
#: **每一项都必须显式列出，刻意不给默认值**：新增周期时被迫做一次有意识的决定，而不是悄悄
#: 继承"算得出来"的假设。键集与 `TIMEFRAME_MS` 必须一致（有测试钉住）。
TIMEFRAME_GRID_ORIGIN_MS: dict[str, int] = {
    "15m": 0,
    "30m": 0,
    "1h": 0,
    "2h": 0,
    "4h": 0,
    "6h": 0,
    "8h": 0,
    "12h": 0,
    "1d": 0,
    # 3d：**1 天**——实测，不再是假定。上游对固定间隔的周期按 epoch 切分，按 epoch 对齐（`0`）
    # 取整会把真实开盘取成前一天、差一天，live 用例对着真实开盘否掉了它。全历史 860 根实测出
    # 两段：**较近的 379 根落在 1 天这个锚上**（现行），更早的 480 根在**另一个锚**（2 天）上
    # ——上游自己换过锚，而一个周期只能有一个原点。代价如实记：回补换锚之前那一段时，
    # 台账记的是上游返回值、取整却走现行锚，两者会差一天。
    "3d": 24 * 60 * 60 * 1000,
    # 1w：周一 00:00 UTC。epoch 是周四，所以原点是 **4 天**而不是 0。
    # **整张表**都有一条 live 用例对着**真实上游**逐周期核对（`tests/test_timeframe_grid.py`，
    # 默认不跑）；用户决策表里也有对应一行（"周期网格的取整只有一份"）。
    "1w": 4 * 24 * 60 * 60 * 1000,
}


def grid_floor(epoch_ms: int, timeframe: str) -> int:
    """把时刻回退到它所在那一格的**真实开盘时间**（按该周期的网格，不是按 epoch 取模）。

    这是本仓唯一的周期取整口径。`coverage_shortfall`、`get_window`、`_last_closed_epoch`
    若各写一遍 `epoch - epoch % interval`，就是三份账——它们在 1w 上会一起错（见上表注释）。

    只做网格算术：**不读时钟、不做格式转换**，所以它仍属纯逻辑层（与 `coverage` 的定位一致，
    见 `time_utils` 的分层说明）。Python 的 `%` 是 floor 语义，负数输入也落在格点上。
    """
    interval_ms = TIMEFRAME_MS[timeframe]
    origin = TIMEFRAME_GRID_ORIGIN_MS[timeframe]
    shifted = epoch_ms - origin
    return shifted - (shifted % interval_ms) + origin


def last_closed_epoch(now_ms: int, timeframe: str) -> int:
    """最后一根**已收盘** K 线的开盘时间 = 当前那一格的开盘时间 - 一格。

    本仓"取数/判完整性"的上界只有这一个函数。上界有两处各写一遍就会**差一格**：
    下载路径写 `grid_floor(now) - interval`，`coverage_shortfall` 写 `grid_floor(now)`——
    后者把还没关盘的那一格算进"应该有"的范围，那一格永远补不上：`covered` 只能靠
    "库里恰好存着一根形成中的临时值"才成立，并且每一轮都白跑一趟取数 + 留一条
    short by N 的日志。少减这一格会永远差一根；多算这一格会永远补不齐——两头都是这里收的。
    """
    return grid_floor(now_ms, timeframe) - TIMEFRAME_MS[timeframe]


def closed_boundary(timeframe: str, window_end_ms: int, *, ends_now: bool) -> int:
    """**这个**窗口里最后一根已收盘 K 线的开盘时间。

    问的是同一件事的三处共用一个判据：台账判"该有哪些根"（`MarketDataStore.coverage_shortfall`）、
    自动补数"该取到哪一格"（`get_window` 的 `fill_end`）、以及分析层"这一屏里哪些根能进检测"
    （`services/market/chart_windows.read_chart_window` 的 `include_forming=False`）。它们各写一遍
    时差过一格，于是同一时刻有两个答案。

    `ends_now=True`（窗口右端就是此刻）时要退到当前格**之前**那一格——正在形成的那根没有收盘，
    谁也给不出它的终值；`ends_now=False` 时右端是过去某一时刻，它所在那一格早已收盘，贴到那格的
    开盘即可。算式一律走 `grid_floor` / `last_closed_epoch`，这里只做二选一。
    """
    if ends_now:
        return last_closed_epoch(window_end_ms, timeframe)
    return grid_floor(window_end_ms, timeframe)


def missing_ranges(
    record: CoverageRecord | None, start_epoch: int, end_epoch: int
) -> list[tuple[int, int]]:
    """请求区间 [start, end] 里还没被覆盖的部分（epoch ms，闭区间）。

    `record` 为 `None` 表示"从没记过"——此时整段都缺，而不是"覆盖为零"（那是两个不同的结论）。
    返回的缺口边界是毫秒：调用方知道周期，自己换算成"还缺几根"。
    """
    if end_epoch < start_epoch:
        return []
    if record is None or record.covered_from is None or record.covered_to is None:
        return [(start_epoch, end_epoch)]
    gaps: list[tuple[int, int]] = []
    if start_epoch < record.covered_from:
        gaps.append((start_epoch, min(end_epoch, record.covered_from - 1)))
    if end_epoch > record.covered_to:
        gaps.append((max(start_epoch, record.covered_to + 1), end_epoch))
    for hole_start, hole_end in record.holes:
        overlap_start = max(hole_start, start_epoch)
        overlap_end = min(hole_end, end_epoch)
        if overlap_start <= overlap_end:
            gaps.append((overlap_start, overlap_end))
    return sorted(gaps)


def count_bars(ranges: Sequence[tuple[int, int]], interval_ms: int) -> int:
    """把 `missing_ranges` 的毫秒区间换算成"还缺几根 K 线"。

    换算必须按间隔算而不是按毫秒差：闭区间 [a, b] 里有 `(b - a) // interval + 1` 根。
    写成 `(b - a) / interval` 会在恰好一根时得 0、在差一格时少算一根——而"差一根"正是
    台账最常见的形态（关盘那根的边界），错在这里会让 `covered` 的判断整体偏移。
    """
    total = 0
    for gap_start, gap_end in ranges:
        if gap_end < gap_start:
            continue
        total += (gap_end - gap_start) // interval_ms + 1
    return total


def merge_spans(spans: Sequence[tuple[int, int]], interval_ms: int) -> tuple[tuple[int, int], ...]:
    """合并重叠/相邻的闭区间；相邻按 K 线间隔判（差一格仍是同一段）。"""
    ordered = sorted(
        (int(span_start), int(span_end))
        for span_start, span_end in spans
        if int(span_end) >= int(span_start)
    )
    merged: list[tuple[int, int]] = []
    for span_start, span_end in ordered:
        if merged and span_start <= merged[-1][1] + interval_ms:
            merged[-1] = (merged[-1][0], max(merged[-1][1], span_end))
        else:
            merged.append((span_start, span_end))
    return tuple(merged)


def contiguous_epoch_spans(epochs: Sequence[int], interval_ms: int) -> list[tuple[int, int]]:
    """把 K 线开盘时间切成连续段（同一段内相邻两根差不超过一个间隔）。"""
    ordered = sorted({int(epoch) for epoch in epochs})
    if not ordered:
        return []
    spans: list[tuple[int, int]] = []
    seg_start = ordered[0]
    seg_end = ordered[0]
    for epoch in ordered[1:]:
        if epoch - seg_end <= interval_ms:
            seg_end = epoch
        else:
            spans.append((seg_start, seg_end))
            seg_start = epoch
            seg_end = epoch
    spans.append((seg_start, seg_end))
    return spans


def missing_bar_opens(raw_start: int, raw_end: int, timeframe: str) -> tuple[int, int] | None:
    """把 `missing_ranges` 的毫秒边缘贴到**格点**上（K 线开盘时间），返回首个/末个缺的根。

    `missing_ranges` 的边缘是毫秒：覆盖的右端 +1ms、左端 -1ms（"哪一刻开始没有数据"），而台账里
    记的空洞本来就是贴齐的。声明要交给前端去**数根数、显示时刻**，所以这里必须换算成格点：
    - 首个缺的根：`raw_start` 本身落在格点上是它自己；落在某一格里则是**下一格**（那一格是有的）；
    - 末个缺的根：`raw_end` 所在的那一格（`-1ms` 的形状正好落回最后一根缺的）。
    两者之间没有格点（同一格内的毫秒区间）时返回 `None`——一格都不缺。
    """
    interval_ms = TIMEFRAME_MS[timeframe]
    floored_start = grid_floor(raw_start, timeframe)
    first_open = floored_start if floored_start == raw_start else floored_start + interval_ms
    last_open = grid_floor(raw_end, timeframe)
    return (first_open, last_open) if last_open >= first_open else None


def window_gaps_from_ranges(
    raw_ranges: Sequence[tuple[int, int]],
    *,
    start_epoch: int,
    end_epoch: int,
    timeframe: str,
    earliest_known_epoch: int | None,
    empty_spans: Sequence[tuple[int, int]] = (),
    auto_fill_horizon: int | None,
) -> list[WindowGap]:
    """把一段原始缺口切成**一段一个理由**的格点闭区间。

    优先级只有一条：`beyond_upstream` → `upstream_empty` → `outside_auto_fill` → `pending_fill`。
    `upstream_empty` 是**上游已核实为空**的独立事实，不销本地洞；它比"自动路够不着"更强，
    所以先于 `outside_auto_fill`。`beyond_upstream` 是物理边界，最先。
    """
    interval_ms = TIMEFRAME_MS[timeframe]
    normalized_empty = merge_spans(
        [
            (max(start_epoch, span_start), min(end_epoch, span_end))
            for span_start, span_end in empty_spans
            if span_end >= start_epoch and span_start <= end_epoch
        ],
        interval_ms,
    )
    gaps: list[WindowGap] = []
    for raw_start, raw_end in raw_ranges:
        opens = missing_bar_opens(raw_start, raw_end, timeframe)
        if opens is None:
            continue
        gap_start, gap_end = opens
        if earliest_known_epoch is not None and gap_start < earliest_known_epoch:
            gaps.append(
                WindowGap(
                    gap_start,
                    min(gap_end, earliest_known_epoch - interval_ms),
                    "beyond_upstream",
                )
            )
            gap_start = earliest_known_epoch
        if gap_start > gap_end:
            continue
        for part_start, part_end, is_empty in _partition_by_empty(
            gap_start, gap_end, normalized_empty, interval_ms
        ):
            if is_empty:
                gaps.append(WindowGap(part_start, part_end, "upstream_empty"))
                continue
            if auto_fill_horizon is not None and part_start < auto_fill_horizon:
                outside_end = min(part_end, auto_fill_horizon - interval_ms)
                if part_start <= outside_end:
                    gaps.append(WindowGap(part_start, outside_end, "outside_auto_fill"))
                part_start = auto_fill_horizon
            if part_start <= part_end:
                gaps.append(WindowGap(part_start, part_end, "pending_fill"))
    return gaps


def _partition_by_empty(
    start_epoch: int,
    end_epoch: int,
    empty_spans: Sequence[tuple[int, int]],
    interval_ms: int,
) -> list[tuple[int, int, bool]]:
    """把一段缺口按已核实空段切成有序的 `(start, end, is_empty)` 子段。"""
    parts: list[tuple[int, int, bool]] = []
    cursor = start_epoch
    for span_start, span_end in empty_spans:
        if span_end < cursor:
            continue
        if span_start > end_epoch:
            break
        clipped_start = max(span_start, cursor)
        clipped_end = min(span_end, end_epoch)
        if clipped_start > cursor:
            parts.append((cursor, clipped_start - interval_ms, False))
        parts.append((clipped_start, clipped_end, True))
        cursor = clipped_end + interval_ms
        if cursor > end_epoch:
            break
    if cursor <= end_epoch:
        parts.append((cursor, end_epoch, False))
    return parts


def window_gaps(
    record: CoverageRecord | None,
    *,
    start_epoch: int,
    end_epoch: int,
    timeframe: str,
    auto_fill_horizon: int | None,
) -> list[WindowGap]:
    """`[start, end]` 里缺哪些段、每段为什么缺（台账缓存口径）。

    判定窗口必须由调用方用"已收盘那一格"收口（`closed_boundary`）：右端贴到"现在"时，
    还没关盘的那一根落在窗口里，会被报到缺口里——一次假缺口。

    四档理由：`beyond_upstream` 上游最早一根之前；`upstream_empty` 上游已核实无数据；
    `outside_auto_fill` 比自动补数追溯上限更早；`pending_fill` 其余（再问一次能补）。
    跨边界的缺口按边切开，一段缺口只有一个理由。
    """
    return window_gaps_from_ranges(
        missing_ranges(record, start_epoch, end_epoch),
        start_epoch=start_epoch,
        end_epoch=end_epoch,
        timeframe=timeframe,
        earliest_known_epoch=record.earliest_known_epoch if record is not None else None,
        empty_spans=record.empty_spans if record is not None else (),
        auto_fill_horizon=auto_fill_horizon,
    )


def is_pending_fill(reason: WindowGapReason) -> bool:
    """这一档理由是不是"**再问一次能补回来**"（唯一会驱动重取的那一档）。

    `upstream_empty` 明确不是：已经核实上游没有，再问也不会变。`outside_auto_fill` 只对图表
    自动路不是；显式下载仍可去要，但它的重取由下载路径按自己的可下区间决定，不走这里。
    """
    return reason == "pending_fill"


def downloadable_ranges(
    record: CoverageRecord | None, start_epoch: int, end_epoch: int, timeframe: str
) -> list[tuple[int, int]]:
    """显式下载还能去要的区间：`beyond_upstream`/`upstream_empty` 之外的全部本地缺失。

    显式下载不受图表 auto-fill 上限约束，所以这里传 `auto_fill_horizon=None`——`outside_auto_fill`
    在这条路上会归入 `pending_fill`；它只排除"上游没有"与"已核实为空"两类事实。
    """
    return [
        (gap.start, gap.end)
        for gap in window_gaps(
            record,
            start_epoch=start_epoch,
            end_epoch=end_epoch,
            timeframe=timeframe,
            auto_fill_horizon=None,
        )
        if is_pending_fill(gap.reason)
    ]


def auto_fill_horizon(now_ms: int, timeframe: str, *, auto_fill_limit: int) -> int:
    """自动补数**够得着的最早一格**：比它更早的窗口，这条自动路不会去补（要靠显式下载）。

    算取数起点（`get_window` 的 `fill_start`）与判"这段缺口还补不补得回来"（`window_gaps` 的
    `outside_auto_fill`）用的是同一个表达式——两处各写一遍，声明就会承诺一段读路径不会去碰的历史。
    锚点是**现在**而不是窗口终点：否则给一个久远的 `end_time` 就能绕开自动补数上限。
    """
    aligned_now = grid_floor(now_ms, timeframe)
    return aligned_now - (auto_fill_limit - 1) * TIMEFRAME_MS[timeframe]


def auto_fill_span(
    *,
    start_epoch: int,
    fill_end: int,
    limit: int,
    interval_ms: int,
    timeframe: str,
    now_epoch_ms: int,
    auto_fill_limit: int,
) -> int:
    """一次图表请求允许自动补数的起点：跨度有三个竞争的上界，取最紧的那个。

    ① 窗口起点（读的区间是 `end - limit*interval`，含端点比 `limit` 多一格）；
    ② "只取 `limit` 根"——若按"填满整格窗口"取会比 `limit` 多一根，
       下游"恰好 `limit` 根"的断言会整体偏移一根；
    ③ 自动填充上限，锚点是**现在**而不是窗口终点（`auto_fill_horizon`）。
    """
    return max(
        start_epoch,
        fill_end - (limit - 1) * interval_ms,
        auto_fill_horizon(now_epoch_ms, timeframe, auto_fill_limit=auto_fill_limit),
    )


def build_shortfall(
    record: CoverageRecord | None,
    start_epoch: int,
    end_epoch: int,
    interval_ms: int,
    requested_bars: int,
    *,
    earliest_known_epoch: int | None = None,
) -> ShortfallReport:
    """算出这段窗口的完整性结论。

    `missing_bars` 的上界**刻意钳到 `requested_bars`**：一个从没下过数据的交易对，
    台账返回的缺口是"整段"，但用户真正需要知道的只是"这 1000 根一根都没有"。不钳的话
    窗口与缺口口径不同（窗口限 1000 根、缺口按毫秒整段算），会算出比请求还大的数字。

    `earliest_known_epoch` 给的是**上游边界**（这个周期在上游最早能取到哪一根）。给了它，
    缺口里落在那根之前的会被单独数进 `unreachable_bars`——那些根去要也是同一个结果；
    没给（`None` = 还没探测过）时它恒为 0。两个数都按**同一个窗口、同一份缺口算法**
    （`missing_ranges`）算，不另写一套。
    """
    missing = count_bars(missing_ranges(record, start_epoch, end_epoch), interval_ms)
    missing = min(missing, requested_bars)
    unreachable = 0
    if earliest_known_epoch is not None:
        unreachable = min(
            count_bars(
                missing_ranges(record, start_epoch, earliest_known_epoch - interval_ms),
                interval_ms,
            ),
            missing,
        )
    return ShortfallReport(
        requested_bars=requested_bars,
        available_bars=max(0, requested_bars - missing),
        missing_bars=missing,
        covered=missing == 0,
        # 把判定窗口原样带出去：调用方补数时直接用，别再自己读时钟重推（会差一格）。
        window_start=start_epoch,
        window_end=end_epoch,
        unreachable_bars=unreachable,
    )


def subtract_written_span(
    holes: tuple[tuple[int, int], ...], start_epoch: int, end_epoch: int, interval_ms: int
) -> tuple[tuple[int, int], ...]:
    """把新写入的区间从已知空洞里减掉：补上多少就销多少账。

    减出来的边界按**K 线间隔**贴齐（补到第 5 根就销到第 5 根），台账里留下的仍是"还缺哪几根"，
    而不是一个落在某根 K 线内部的毫秒值。不做这一步，台账会永远挂着一个其实已经补上的洞
    ——**下载流程会照着它反复重取同一段**。
    """
    remaining: list[tuple[int, int]] = []
    for hole_start, hole_end in holes:
        if hole_end < start_epoch or hole_start > end_epoch:
            remaining.append((hole_start, hole_end))
            continue
        if hole_start < start_epoch:
            left_end = start_epoch - interval_ms
            if hole_start <= left_end:
                remaining.append((hole_start, left_end))
        if hole_end > end_epoch:
            right_start = end_epoch + interval_ms
            if right_start <= hole_end:
                remaining.append((right_start, hole_end))
    return tuple(sorted(remaining))


def merge_covered_span(
    covered_from: int | None,
    covered_to: int | None,
    holes: tuple[tuple[int, int], ...],
    start_epoch: int,
    end_epoch: int,
    interval_ms: int,
) -> tuple[int, int, tuple[tuple[int, int], ...]]:
    """把新写入的区间并进已覆盖的跨度，返回新的 (from, to, holes)。

    相邻性必须按**K 线间隔**判：只差一根的两段是连续的（例：图表往前补一屏，正好接在已有的
    最旧那根前面），差两根以上就不连续——中间那段要如实记成空洞，否则台账就在替不存在的数据
    背书。只看毫秒相接会把"差一根"误判成空洞，于是账上会永远挂着一个其实不缺的洞。

    两份账必须同时更新：跨度取并集，**空洞要被这次写入销掉一部分或全部**（见
    `subtract_written_span`）。
    """
    remaining_holes = subtract_written_span(holes, start_epoch, end_epoch, interval_ms)
    if covered_from is None or covered_to is None:
        return start_epoch, end_epoch, remaining_holes
    contiguous = start_epoch <= covered_to + interval_ms and end_epoch >= covered_from - interval_ms
    if contiguous:
        return min(covered_from, start_epoch), max(covered_to, end_epoch), remaining_holes
    if end_epoch < covered_from:
        gap = (end_epoch + interval_ms, covered_from - interval_ms)
    else:
        gap = (covered_to + interval_ms, start_epoch - interval_ms)
    return min(covered_from, start_epoch), max(covered_to, end_epoch), (*remaining_holes, gap)
