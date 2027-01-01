"""K 线窗口 → MarketChartResponse 组装助手。

与 BinanceClient.get_klines 返回的 kline-dict（ISO ts）解耦出转换逻辑，
供 MarketService 的直连路径与行情库（services/market_store/，即本地 K 线来源）复用。

`read_chart_window` 是**取一屏**的唯一入口（本地库优先，没配库时直连上游，取数失败时改读库的
`read_window_local` 纯本地那一段），它从 `MarketService._fetch_chart_response` 搬来：那段逻辑的
依赖全是显式形参，不碰服务的私有状态，独立成模块之后能对着假库直接测 `read_chart_window`
那张出路表里的每一条分支，不必先构造整个 `MarketService`。
"""

from __future__ import annotations

from collections.abc import Callable
from datetime import datetime, timezone
from typing import Any

from prophex_gateway._utils import dt_from_iso
from prophex_gateway.contracts.generated import (
    TIMEFRAME_MS,
    MarketDataSource,
)
from prophex_gateway.error_codes import MARKET_LIVE_UNAVAILABLE
from prophex_gateway.models.market import (
    MarketChartCoverage,
    MarketChartGap,
    MarketChartPoint,
    MarketChartResponse,
)
from prophex_gateway.services.infra.clock import SYSTEM_CLOCK, Clock
from prophex_gateway.services.infra.coverage import last_closed_epoch
from prophex_gateway.services.infra.protocols import MarketDataStoreBackend
from prophex_gateway.services.infra.time_utils import datetime_to_epoch_ms
from prophex_gateway.services.market.binance_client import BinanceClient, BinanceClientError
from prophex_gateway.services.market.constants import CHART_POINT_LIMIT
from prophex_gateway.services.market.market_formatting import (
    status_code_for_source,
    status_message_for_source,
)


def _required_price_str(value: object, field: str) -> str:
    if value is None:
        raise ValueError(f"kline missing required field: {field}")
    return str(value)


def _optional_trade_count(value: object) -> int | None:
    if value is None:
        return None
    if isinstance(value, bool):
        raise ValueError("kline trade_count cannot be bool")
    if isinstance(value, int):
        return value
    if isinstance(value, (str, float)):
        return int(value)
    raise ValueError(f"kline trade_count has invalid type: {type(value).__name__}")


def klines_to_chart_points(klines: list[dict[str, Any]]) -> list[MarketChartPoint]:
    construct = MarketChartPoint.model_construct
    points: list[MarketChartPoint] = []
    for kline in klines:
        raw_ts = kline["ts"]
        ts_dt = raw_ts if isinstance(raw_ts, datetime) else dt_from_iso(raw_ts)
        points.append(
            construct(
                ts=ts_dt,
                open=_required_price_str(kline["open"], "open"),
                high=_required_price_str(kline["high"], "high"),
                low=_required_price_str(kline["low"], "low"),
                close=_required_price_str(kline["close"], "close"),
                volume=_required_price_str(kline["volume"], "volume"),
                quote_volume=(None if (qv := kline.get("quote_volume")) is None else str(qv)),
                trade_count=_optional_trade_count(kline.get("trade_count")),
                taker_buy_base_volume=(
                    None if (tbv := kline.get("taker_buy_base_volume")) is None else str(tbv)
                ),
                taker_buy_quote_volume=(
                    None if (tqv := kline.get("taker_buy_quote_volume")) is None else str(tqv)
                ),
            )
        )
    return points


def build_chart_response(
    symbol: str,
    timeframe: str,
    klines: list[dict[str, Any]],
    coverage: MarketChartCoverage | None = None,
    *,
    precomputed_points: list[MarketChartPoint] | None = None,
    clock: Clock = SYSTEM_CLOCK,
) -> MarketChartResponse | None:
    if not klines:
        return None
    now = clock.now()
    return MarketChartResponse.model_construct(
        symbol=symbol,
        timeframe=timeframe,
        points=(
            precomputed_points if precomputed_points is not None else klines_to_chart_points(klines)
        ),
        data_source="unavailable",
        market_available=False,
        status_message=None,
        status_code=None,
        snapshot_at=now,
        refreshed_at=now,
        # 声明随数据一起给；直连上游没有台账，`None` = 没有声明可判（前端标"未核实"）。
        coverage=coverage,
    )


def _coverage_declaration(
    store: MarketDataStoreBackend,
    symbol: str,
    timeframe: str,
    limit: int,
    end_time: datetime | None,
    *,
    bar_opens: list[int] | None = None,
    assume_upstream_empty: bool = False,
) -> MarketChartCoverage:
    """把"这一屏实际缺什么、为什么缺"翻成响应里的游程声明。

    `store.window_gaps` 从本屏实际 K 线派生缺口；这里只把 epoch 换成时刻，并把根数显式写出来。
    `assume_upstream_empty=True` 用于"取数成功、这一整段历史为空"那条出路：非 `beyond_upstream`
    的缺口一律记 `upstream_empty`（这一趟确实看到上游没有），不再谎称"早于上游最早一根"。
    """
    interval_ms = TIMEFRAME_MS[timeframe]
    gaps = store.window_gaps(
        symbol,
        timeframe,
        limit,
        end_time,
        bar_opens=bar_opens,
    )
    missing: list[MarketChartGap] = []
    for gap in gaps:
        reason = gap.reason
        if assume_upstream_empty and reason != "beyond_upstream":
            reason = "upstream_empty"
        missing.append(
            MarketChartGap(
                start=datetime.fromtimestamp(gap.start / 1000, tz=timezone.utc),
                missing=(gap.end - gap.start) // interval_ms + 1,
                reason=reason,
            )
        )
    return MarketChartCoverage(missing=missing)


def fetch_binance_chart_window(
    client: BinanceClient | None,
    symbol: str,
    *,
    timeframe: str = "1h",
    limit: int = CHART_POINT_LIMIT,
    end_time: datetime | None = None,
    clock: Clock = SYSTEM_CLOCK,
) -> MarketChartResponse | None:
    """直连拉取；BinanceClientError 向上抛给调用方处理。"""
    if client is None:
        return None
    klines = client.get_klines(
        symbol, interval=timeframe, limit=min(limit, 1500), end_time=end_time
    )
    return build_chart_response(symbol, timeframe, klines, clock=clock)


def _chart_from_store(
    store: MarketDataStoreBackend,
    symbol: str,
    timeframe: str,
    limit: int,
    end_time: datetime | None,
    *,
    include_forming: bool,
    klines: list[dict[str, Any]] | None = None,
    clock: Clock = SYSTEM_CLOCK,
) -> MarketChartResponse | None:
    """库作答的一屏：数据行（给定的或纯本地读回来的）+ 同一份覆盖声明。

    取数成功时传 `klines`（那一趟刚取回来的），失败兜底与离线路径不传（改读 `read_window_local`）。
    三条路的覆盖声明必须同一个算式——差一格，"库里有"就会被读成"库里没有"。
    """
    rows = (
        store.read_window_local(symbol, timeframe, limit, end_time, include_forming=include_forming)
        if klines is None
        else klines
    )
    points = klines_to_chart_points(rows)
    return build_chart_response(
        symbol,
        timeframe,
        rows,
        precomputed_points=points,
        coverage=_coverage_declaration(
            store,
            symbol,
            timeframe,
            limit,
            end_time,
            bar_opens=[datetime_to_epoch_ms(point.ts) for point in points],
        ),
        clock=clock,
    )


def _latest_window_is_stale(
    chart: MarketChartResponse,
    timeframe: str,
    store: MarketDataStoreBackend | None,
) -> bool:
    """最新窗口的最末一根若落后于 `last_closed_epoch - interval`，说明该合约已停盘或长期冻结。"""
    if store is None or not chart.points or timeframe not in TIMEFRAME_MS:
        return False
    clock = getattr(store, "now", None)
    if not callable(clock):
        return False
    now_ms = int(clock())
    interval_ms = TIMEFRAME_MS[timeframe]
    latest_bar_ms = datetime_to_epoch_ms(chart.points[-1].ts)
    return latest_bar_ms < last_closed_epoch(now_ms, timeframe) - interval_ms


def _read_local_only_window(
    *,
    symbol: str,
    timeframe: str,
    limit: int,
    end_time: datetime | None,
    store: MarketDataStoreBackend | None,
    include_forming: bool,
    clock: Clock = SYSTEM_CLOCK,
) -> MarketChartResponse:
    if store is None:
        raise ValueError(MARKET_LIVE_UNAVAILABLE)
    chart = _chart_from_store(
        store,
        symbol,
        timeframe,
        limit,
        end_time,
        include_forming=include_forming,
        clock=clock,
    )
    if chart is None or not chart.points:
        raise ValueError(MARKET_LIVE_UNAVAILABLE)
    return chart


def _read_store_window(
    store: MarketDataStoreBackend,
    *,
    symbol: str,
    timeframe: str,
    limit: int,
    end_time: datetime | None,
    refresh_newest: bool,
    include_forming: bool,
    fill: bool,
    on_fetch_error: Callable[[str], None],
    clock: Clock = SYSTEM_CLOCK,
) -> tuple[MarketChartResponse | None, bool, bool]:
    try:
        klines = store.get_window(
            symbol,
            timeframe=timeframe,
            limit=limit,
            end_time=end_time,
            refresh_newest=refresh_newest,
            include_forming=include_forming,
            fill=fill,
        )
    except BinanceClientError as exc:
        on_fetch_error(str(exc))
        # 兜底这一读是**纯本地**的（`read_window_local` 的契约）：失败就是失败，不重试、不落库。
        # 窗口**与刚才那次取数是同一个算式**（库自己算一次，正常路径与兜底路径共用）：
        # 差一格，"库里有"就会被读成"库里没有"，而那正是这次要修的那个 503。
        chart = _chart_from_store(
            store,
            symbol,
            timeframe,
            limit,
            end_time,
            include_forming=include_forming,
            clock=clock,
        )
        return chart, False, True
    chart = _chart_from_store(
        store,
        symbol,
        timeframe,
        limit,
        end_time,
        include_forming=include_forming,
        klines=klines,
        clock=clock,
    )
    return chart, chart is None, False


def _read_upstream_window(
    binance_client: BinanceClient,
    *,
    symbol: str,
    timeframe: str,
    limit: int,
    end_time: datetime | None,
    on_fetch_error: Callable[[str], None],
    clock: Clock = SYSTEM_CLOCK,
) -> tuple[MarketChartResponse | None, bool]:
    try:
        chart = fetch_binance_chart_window(
            binance_client,
            symbol,
            timeframe=timeframe,
            limit=limit,
            end_time=end_time,
            clock=clock,
        )
    except BinanceClientError as exc:
        on_fetch_error(str(exc))
        return None, True
    return chart, False


def _empty_history_chart(
    *,
    symbol: str,
    timeframe: str,
    limit: int,
    end_time: datetime | None,
    store: MarketDataStoreBackend | None,
    clock: Clock = SYSTEM_CLOCK,
) -> MarketChartResponse:
    now = clock.now()
    return MarketChartResponse(
        symbol=symbol,
        timeframe=timeframe,
        points=[],
        snapshot_at=now,
        refreshed_at=now,
        # 空历史窗口：这一趟取数**成功**、而这一段是空的——非 beyond_upstream 的缺口
        # 如实记 `upstream_empty`（上游这段没有数据），不再谎称"早于上游最早一根"。
        coverage=(
            _coverage_declaration(
                store,
                symbol,
                timeframe,
                limit,
                end_time,
                bar_opens=[],
                assume_upstream_empty=True,
            )
            if store is not None
            else None
        ),
    )


def read_chart_window(
    *,
    symbol: str,
    timeframe: str,
    limit: int,
    end_time: datetime | None,
    response_source: MarketDataSource,
    store: MarketDataStoreBackend | None,
    binance_client: BinanceClient | None,
    refresh_newest: bool,
    status_message: str | None,
    on_fetch_error: Callable[[str], None],
    include_forming: bool = True,
    fill: bool = True,
    local_only: bool = False,
    output_language: str = "zh-CN",
    clock: Clock = SYSTEM_CLOCK,
) -> MarketChartResponse:
    """读一屏：本地行情库优先，没配库时直连上游；结果按**实际来源**盖章。

    `include_forming` 决定这一屏含不含**形成中的那一根**：画布要含（那根本来就该画出来），
    分析传 `False`（分析承诺的是已收盘的 K 线，而"窗口三率"也不该建在一根每个 tick 都会变的
    柱子上）。它交给库去执行，不在这里筛——"哪一格算已收盘"要读时钟，而本模块
    刻意不读时钟（依赖全部显式形参），库那一次读就是这一屏的"现在"，测试冻它一处即可。

    `fill=False` 只对本地库路径生效：图表首帧先读本地，不触发自动补数；补洞由前端随后的完整
    请求完成。没有本地库时没有"本地首帧"可读，仍走上游。
    **没有本地库时这一屏由上游直连作答，本层不裁**（`runtime` 总是配库；那条路只在不看库的形态下
    出现，而它同时也拿不到台账的补数判据）。

    **五条出路，别把它们塌成一条**（取数成功/失败 × 这一段空/不空）：

    | 取数 | 这一段 | 结论 |
    |---|---|---|
    | 成功 | 有根 | 原样返回（盖章由调用方给） |
    | 成功 | **最新**窗口空 | `ValueError(MARKET_LIVE_UNAVAILABLE)` ⇒ 503：上游答了话而这一屏是空的，那就是"源取不到"，不是抖动 |
    | 成功 | **历史**窗口空 | 200 + 空 points：本地库这一段确实没有（前端把它读作"更老的历史已到头"，正是那里想要的结论） |
    | 失败 | 库里有 | 200 + 库里那些根（`store.read_window_local`，**纯本地**），**盖 `cached`**（最新与历史窗口同一口径） |
    | 失败 | 库里也空 | 503：一次网络抖动不许被读成"历史到头" |

    第四行是这次的重点：取数**失败**说的是"我们问不到上游"，不是"那儿没有"——所以先把手头有的
    交出去（图留着，状态由盖章说）；只有"失败**且**这一段库里也空"才是真的没有结论，而它必须
    继续是 503 而不是空 200。

    **失败时为什么敢把章压成 `cached`**：这一屏的数据确实是本地库给的，而取数那趟真的什么都没
    拿到。沿用调用方传来的章（源还 live 时是 `live`，因为 REST 快照尚在有效期内）会把一屏**由
    库作答**的数据说成实时的，而且它还可能结束在几天前。代价如实记：`status_message` 仍由调用
    方按**源**给（它要读服务侧的本地化文案），所以源还 live 时那句话说的是"连接正常"，而这一屏
    的 `status_code=market_cached`——前端按码取文案（`formatMarketStatusMessage`），冲突时不看
    那句话。**分析准入不在这里放松**：它另需 live 源（`MarketService.analysis_ready`）。

    **`snapshot_at` 不许撒谎**：这个字段的意思是"最近一次行情事件（实时 kline 或快照推送）的
    时间戳"，**不代表图表数据本身的最后更新时刻**。非 live 的一屏里没有发生过行情事件，所以置
    `None`（前端据此不再显示"最近快照 · 更新 <现在>"）；拿最新一根 K 线的时间顶替会让这个字段
    同时有两个意思。live 的一屏逐字保持 `now`。

    **盖章不是装饰**：`response_source` 由调用方判完闸门后传来（源是 live 就是 live，否则
    cached），它同时决定 `market_available`（词汇表 pinned：cached → False）与 `status_code`
    ——把由本地库作答的那一屏说成 live 就是撒谎。`status_message` 同理由调用方给（它要读服务侧
    的本地化文案），本函数不解释它。

    形参全是显式的（库、上游客户端、文案、错误回调），本函数不碰任何服务私有状态；
    `on_fetch_error` 是调用方记 `_last_refresh_error` 的钩子（诊断与 cached 那条文案的来源之一）。
    `refresh_newest` 只管怎么问库，不影响兜底那一段（兜底读数**不许**再联网重试）。

    `local_only=True` 是事实读取面的离线路径：直接读本地库、**不等上游**，空库就 503。
    它不碰 `_cache_expired` / `readiness_detail`，也不改变分析侧 `build_snapshot` 的 only-live。
    """
    fetch_ok_empty = False
    fetch_failed = False
    chart: MarketChartResponse | None = None
    if local_only:
        chart = _read_local_only_window(
            symbol=symbol,
            timeframe=timeframe,
            limit=limit,
            end_time=end_time,
            store=store,
            include_forming=include_forming,
            clock=clock,
        )
    elif store is not None:
        chart, fetch_ok_empty, fetch_failed = _read_store_window(
            store,
            symbol=symbol,
            timeframe=timeframe,
            limit=limit,
            end_time=end_time,
            refresh_newest=refresh_newest,
            include_forming=include_forming,
            fill=fill,
            on_fetch_error=on_fetch_error,
            clock=clock,
        )
    elif binance_client is not None:
        chart, fetch_failed = _read_upstream_window(
            binance_client,
            symbol=symbol,
            timeframe=timeframe,
            limit=limit,
            end_time=end_time,
            on_fetch_error=on_fetch_error,
            clock=clock,
        )
    if chart is None:
        # `fetch_ok_empty` 只在"取数成功但这一段空"时为真：其余情况（取数失败、没配库、
        # 直连上游失败）都在这里收成同一个 503——最新那一屏空 = 源取不到，历史窗口空且失败 =
        # 抖动不许被读成"历史到头"。**这里刻意不给历史窗口发空 200**，那是两条不同的结论。
        if end_time is None or not fetch_ok_empty:
            raise ValueError(MARKET_LIVE_UNAVAILABLE)
        chart = _empty_history_chart(
            symbol=symbol,
            timeframe=timeframe,
            limit=limit,
            end_time=end_time,
            store=store,
            clock=clock,
        )
    stale_live_tail = (
        response_source == "live"
        and end_time is None
        and not fetch_failed
        and not local_only
        and _latest_window_is_stale(chart, timeframe, store)
    )
    source: MarketDataSource = (
        "cached" if (fetch_failed or local_only or stale_live_tail) else response_source
    )
    effective_message = (
        status_message_for_source("cached", language=output_language)
        if stale_live_tail
        else status_message
    )
    return chart.model_copy(
        update={
            "data_source": source,
            "market_available": source == "live",
            "status_message": effective_message,
            "status_code": status_code_for_source(source),
            # `snapshot_at` 只说"有没有发生过行情事件"（非 live ⇒ 没有）；`refreshed_at` 不遮——
            # 它说的是"这份数据是何时读到的"，无论哪一档都真的读到过。
            "snapshot_at": chart.snapshot_at if source == "live" else None,
        }
    )
