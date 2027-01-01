"""分析窗口：分析前把库缺的那段**自己补上**，而不是拒绝这一屏。

**为什么不拦**：这是单人本机工具，交互最优优先于"每一根都可追溯"。用户点了分析，
程序就该去把缺的数据取回来；拒绝他去看一个"还差 N 根"的数字，是把一次本可以自动完成的
取数变成一次要求他手动做的操作。规模也支持这个选择：默认窗口是 `ANALYSIS_WINDOW_BARS` 根（长周期自定义指标按需扩容至上限 3000 根），
上游一页最多 `fetch.MAX_PAGE_SIZE`（1000）根，所以"补窗口"只需极少次上游请求。

**上游历史本身不够时不解释、不标注**（新上市的交易对、1w 这种上游根数有限的周期）：
补到的就是这么多，分析照跑。报告里的 LLM 看得见自己拿到的 K 线有多少根，**由它说明**；
本模块不为它编一句注解——那会变成第二份结论，与报告里的话未必一致。

**代价如实记下**：库里那段"什么时候下的"因此说不清。多了一条会自己写库的路径，而它不落任何
"这一段是分析时下的"标记。

**它不抛错**：本模块的联网动作（取数，以及顺带的一次上游边界探测）包在一张宽网里，失败只记一条
warning。这一层没有"拒绝"这个结论可下：分析的成败由下游 `get_chart_window` / `build_snapshot`
原有的报错路径说话（行情源不可用、库这根键不被支持等），这里再抛一次只会把"这次取不到数"
说成"分析坏了"。

**顺带补一次上游边界**：`probe_earliest_known` 问一次"这个周期上游最早能取到哪一根"，学到就落
台账（每个键一辈子一次）。它是本模块唯一的"为了一个事实"的请求，且**不是**补数——但它换来的是
`window_gaps`/`shortfall_from_gaps` 认得边界：缺口全在边界之外时不再触发取数，"上游没有的东西
不会一遍遍去要"这条在市场层因此成立。它是**兜底**：往回取到短页时边界已经作为下载的副产品落库了
（`fetch.fill_gaps` → `store._fill_gaps`），所以这一次调用通常直接读台账返回、不联网，只有
"库里有数据但从没下到过头"的那个库才真的问一趟。台账里没有这个键时**不探测**（一根都没下过时，
那个事实换不来任何不同的做法，而它会为一个从没下过的交易对落库）。

**时间线可见化**：补数的事件句只报根数账（缺多少 / 补回多少 / 仍缺多少），不下
"数据好不好"的结论，也**不进分析载荷**——与上面"由报告说明"不冲突：一句账目是给人看的
过程事实，不是第二份结论。

**不可及的缺口不报账**：缺口里落在上游边界之外的那部分（上游根本没有）既不补、也不发
事件——上面那句"上游历史本身不够时不解释、不标注"因此在时间线上真正成立。这份事实的读数在
「数据 → 行情数据 → 覆盖检查」里（覆盖条目的 `window_depth`），不在这里，也不再每轮刷一句"仍缺 N 根"。

**一处它没做的事，别当成它做了**：`get_chart_window` 内部的自动补数仍在（图表那条既有路径，
受 `max_pages_per_request` 预算约束，"顺手看看"的量级）。本模块补的是**分析窗口**那一段，
不限页——因为窗口本身就限定了规模（默认 600 根，长周期指标动态扩容上限 3000 根）。
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

import httpx

from prophex_gateway.contracts.generated import TIMEFRAME_MS
from prophex_gateway.localization import resolve_error_message
from prophex_gateway.models.technical import REQUIRED_ANALYSIS_BARS
from prophex_gateway.services.infra.coverage import is_pending_fill
from prophex_gateway.services.infra.log_service import LogService
from prophex_gateway.services.infra.protocols import MarketDataStoreBackend
from prophex_gateway.services.market.binance_client import BinanceClientError
from prophex_gateway.services.market.request_budget import background_budget_pacing
from prophex_gateway.services.market_store.observed_coverage import shortfall_from_gaps

#: 分析窗口的根数：`build_snapshot` 要的就是这么多根（也决定"缺了多少"的分母）。
#:
#: **值不在这里定**——它由技术面实际需要多少根推出（`REQUIRED_ANALYSIS_BARS`，
#: 与那些窗口参数同处 `technical_analysis_service`）。这里保留这个名字是给市场层用的转出口；
#: 写死一个与任何指标需求都无关的折中数（如 1000）会让 1w 这类周期永远凑不齐
#: （1000 根周线 = 19 年，物理不可得）。
ANALYSIS_WINDOW_BARS = REQUIRED_ANALYSIS_BARS


@dataclass(frozen=True)
class AnalysisWindowBackfill:
    """一次真实发生的补数账目：`None` = 窗口完整 / 只剩不可及缺口 / 没补过，静默。

    `detail` 是给任务过程事件的一句话——只报根数账，不下"数据够不够好"的结论；
    `missing_after > 0` 时那句话说"仍缺多少"，不解释原因（原因在日志里）。

    **三个数各有各的口径**：`missing_before` / `missing_after` 数**可行动**的缺口
    （落在上游边界之外的那些根既不进这笔账、也不触发这笔账——那种情形整条记录就是 `None`）；
    `fetched_bars` 是台账上**实际到手**的根数。所以"缺 X 根，补回 Y 根"在 Y < X 时也不代表
    还有 X−Y 根可补：差额可能落在边界之外，"窗口凑不满"这件事的读数在覆盖检查屏，不在这句话里。
    """

    timeframe: str
    requested_bars: int
    missing_before: int
    fetched_bars: int
    missing_after: int
    failed: bool = False

    def detail(self, language: str = "zh-CN") -> str:
        """根数账的那句话；语言面由调用方传入（`system.language` 同一把尺）。"""
        sentence = resolve_error_message(
            "backfill_base", language, requested=self.requested_bars, missing=self.missing_before
        )
        if self.failed:
            return sentence + resolve_error_message("backfill_failed", language)
        sentence += resolve_error_message("backfill_fetched", language, fetched=self.fetched_bars)
        if self.missing_after > 0:
            sentence += resolve_error_message(
                "backfill_still_missing", language, missing=self.missing_after
            )
        return sentence


def ensure_analysis_window(
    *,
    store: MarketDataStoreBackend | None,
    symbol: str,
    timeframe: str,
    required_bars: int = ANALYSIS_WINDOW_BARS,
    log_service: LogService | None = None,
    should_stop: Callable[[], bool] | None = None,
) -> AnalysisWindowBackfill | None:
    """把分析窗口补齐；库里够就什么都不做，补不到也不拦。

    有缺口且真的补过（含补取失败）时返回 `AnalysisWindowBackfill`——根数账供任务
    过程事件可见化；窗口完整 / 没配行情库 / 周期不被支持 / **缺口全在上游边界之外**
    （上游根本没有那几根，去要也是同一个结果）→ `None`，调用方静默。

    判定与取数用**同一个窗口**：短缺口连着 `ShortfallReport.window_start/window_end` 一起返回
    （那两个值就是判定所依据的区间），补数直接用它们，不自己再读一次时钟重推——两次读时钟之间
    跨过一个周期边界，"补的范围"就会比"判的范围"多出一格，而那一格还没关盘、补不回来，
    于是每次分析都白跑一趟上游。补后的"仍缺"也按**同一个窗口**重算（`window_gaps_for_span`
    + `shortfall_from_gaps`），不重读时钟。

    **边界要先拿到，"可行动"与"不可及"才分得开**：库里有数据却没探测过时问一次（沿用
    规矩），问到之后按**同一个窗口**重判——重判走实测缺口，不再走会重读时钟的
    `coverage_shortfall`。

    **没配行情库、或这个周期/交易对不被支持**（`coverage_shortfall` 抛 `ValueError`）时直接返回：
    判断权交回下游 `get_chart_window` 原有的报错路径，这里不抢先下结论。
    """
    if store is None:
        return None
    shortfall = None
    try:
        record = store.coverage(symbol, timeframe)
        shortfall = store.coverage_shortfall(
            symbol, timeframe, max(ANALYSIS_WINDOW_BARS, required_bars)
        )
        if shortfall.covered:
            return None
        # 边界是"这一笔缺口可不可行动"的分界线：库里有数据却没探测过时问一次，
        # 问到之后按**同一个窗口**重判——补的范围与判的范围必须是同一段。
        if record is not None and record.earliest_known_epoch is None:
            store.probe_earliest_known(symbol, timeframe)
        gaps = store.window_gaps_for_span(
            symbol, timeframe, shortfall.window_start, shortfall.window_end
        )
        shortfall = shortfall_from_gaps(
            gaps,
            interval_ms=TIMEFRAME_MS[timeframe],
            requested_bars=shortfall.requested_bars,
            window_start=shortfall.window_start,
            window_end=shortfall.window_end,
        )
        if shortfall.actionable_missing_bars == 0:
            # 缺的那些根全在上游边界之外/已核实为空：再取一万次也是同一个结果。
            # 不补、不报——读数在覆盖检查屏那里。
            return None
        pending_ranges = [(gap.start, gap.end) for gap in gaps if is_pending_fill(gap.reason)]
        if should_stop is not None and should_stop():
            return None
        if log_service:
            log_service.info(
                "gateway.market",
                f"Analysis window short by {shortfall.actionable_missing_bars}/"
                f"{shortfall.requested_bars} bars, backfilling timeframe={timeframe}",
                symbol=symbol,
            )
        # 一次调用、不限页：窗口本身就是规模上界（≤ 3000 根，最多 3 页），而 `fill_gaps` 自己会在
        # "上游历史耗尽"与"无进展"两处停下——这里不需要、也不许再套一层重试。
        with background_budget_pacing(should_stop=should_stop):
            store.ensure_range(
                symbol,
                timeframe,
                shortfall.window_start,
                shortfall.window_end,
                max_pages=None,
                should_stop=should_stop,
                gaps=pending_ranges,
            )
        gaps_after = store.window_gaps_for_span(
            symbol, timeframe, shortfall.window_start, shortfall.window_end
        )
        after = shortfall_from_gaps(
            gaps_after,
            interval_ms=TIMEFRAME_MS[timeframe],
            requested_bars=shortfall.requested_bars,
            window_start=shortfall.window_start,
            window_end=shortfall.window_end,
        )
        # 三个数各有各的口径，别混：缺/仍缺数**可行动**的那部分（不可及的不进这笔账），
        # 而"补回"是实测缺口总根数的减少量。
        return AnalysisWindowBackfill(
            timeframe=timeframe,
            requested_bars=shortfall.requested_bars,
            missing_before=shortfall.actionable_missing_bars,
            fetched_bars=max(shortfall.missing_bars - after.missing_bars, 0),
            missing_after=after.actionable_missing_bars,
        )
    except (BinanceClientError, httpx.HTTPError, OSError, ValueError) as exc:
        # 取不到数不是分析路径的结论：库里有多少用多少，下游的闸门（`build_snapshot` 那条
        # "data_source == unavailable"）会决定这次分析能不能出报告。
        if log_service:
            log_service.warning(
                "gateway.market",
                f"Analysis window backfill failed timeframe={timeframe}: {exc}",
                symbol=symbol,
            )
        if shortfall is None:
            return None
        missing_before = shortfall.actionable_missing_bars
        return AnalysisWindowBackfill(
            timeframe=timeframe,
            requested_bars=shortfall.requested_bars,
            missing_before=missing_before,
            fetched_bars=0,
            missing_after=missing_before,
            failed=True,
        )
