"""分析窗口的自动补数：库里缺的那段由 `ensure_analysis_window` 自己去取，够了就什么都不做。

设计要点（按重要度）：

- **不拒绝、不标注、不解释**：库这一屏不够就去补；上游历史本身不够时**照跑**——
  报告里的 LLM 看得见自己拿到多少根，由它说明，本模块不为它编第二份结论。
- **规模有界**：窗口 600 根、上游一页 1000 根，所以"补窗口"通常只值**一次**上游请求。
  这条钉在 `provider.fetch_calls` 的长度上，不是钉在文档里。
- **失败只记 warning**：这一层没有"拒绝"这个结论可下（取不到数不是分析坏了），
  所以宽网吞掉联网与台账错误，分析的成败交回下游原有的报错路径。
- **窗口跟着判定一起带出**：取数用的是 `ShortfallReport.window_start/window_end`，
  不是自己再读一次时钟重推——两次读时钟之间跨过周期边界就会多补一格补不回来的 K 线。
- **顺带补一次上游边界**（`probe_earliest_known`，每个键一辈子一次）：它不是补数，但它是
  `window_gaps`/`shortfall_from_gaps`"上游边界以内不再取数"那条判据的来源，"上游没有的东西
  不会一遍遍去要"靠它成立。台账里没有这个键时不探测（一根都没下过时那个事实换不来任何不同的做法）。
- **不可及的缺口不补也不报**：判据认边界之后，"缺 N 根"只数**可行动**的那部分；
  缺口全在边界之外时整条记录是 `None`（静默、零请求），那句账只在真去补的时候出现。
"""

from __future__ import annotations

import sqlite3
import time
from collections.abc import Iterator
from datetime import datetime
from pathlib import Path
from typing import cast
from unittest.mock import Mock

import pytest
from _market_store_helpers import _kline, _window_ts

from prophex_gateway.contracts.generated import TIMEFRAME_MS
from prophex_gateway.services.infra.coverage import grid_floor
from prophex_gateway.services.infra.log_service import LogService
from prophex_gateway.services.infra.protocols import SymbolStatusProvider
from prophex_gateway.services.infra.time_utils import datetime_to_epoch_ms
from prophex_gateway.services.market.analysis_window import (
    ANALYSIS_WINDOW_BARS,
    AnalysisWindowBackfill,
    ensure_analysis_window,
)
from prophex_gateway.services.market.binance_client import BinanceClient, BinanceClientError
from prophex_gateway.services.market.market_service import MarketService
from prophex_gateway.services.market_store.store import MarketDataStore

HOUR_MS = TIMEFRAME_MS["1h"]

#: 一个固定的"现在"。判定窗口的终点取当前时间（`MarketDataStore.now` 读真实时钟），
#: 所以为了让"窗口里有多少根"可预期，必须把时钟冻结在这里——两侧不同源会让窗口边界漂移。
NOW_MS = 1_786_000_000_000
#: 此刻最后一根**已收盘** K 线的开盘时间 = 当前格往前一格。`NOW_MS` 刻意落在两格之间，
#: 所以"当前格"正是那根还在形成的——它不进判定窗口。
#: 这里手写这一格而不是调 `coverage.last_closed_epoch`：测试拿生产函数算期望，函数算错时
#: 测试会跟着一起错。
NEWEST_CLOSED = grid_floor(NOW_MS, "1h") - HOUR_MS
#: 判定窗口的左端（`coverage_shortfall(limit=ANALYSIS_WINDOW_BARS)` 的起点）。
WINDOW_START = NEWEST_CLOSED - (ANALYSIS_WINDOW_BARS - 1) * HOUR_MS


class _CountingProvider:
    """按 `end_time` 往回给出确定性的 K 线；把每次调用的形状记下来。

    **两种调用要能分辨**：带 `start_time` 的是"上游最早一根"的探测（返回一根，或空数组），
    不带的是取 K 线（返回 `limit` 根，但**最多给到上游最早那一根为止**——这正是"上游就这么多"
    的形态）。本文件的断言大多落在这个区分上。
    """

    egress_fingerprint = "direct"

    def __init__(
        self,
        *,
        earliest_ts: int | None = None,
        fail: bool = False,
        empty_fetch: bool = False,
        fail_fetch: bool = False,
    ) -> None:
        self.calls: list[dict[str, object]] = []
        self.earliest_ts = earliest_ts
        self.fail = fail
        #: 取数请求回空页、而探测答得出来：模拟"这一趟没取到"（且不留下任何边界结论）。
        self.empty_fetch = empty_fetch
        #: 取数请求报错、探测仍答得出来：模拟"这一趟失败"（缺口仍然是可行动欠账）。
        self.fail_fetch = fail_fetch

    def get_usdtm_symbols(self) -> list[dict[str, str]]:
        return [{"symbol": "BTCUSDT"}]

    def get_ticker_24h(self) -> dict[str, dict[str, str]]:
        return {"BTCUSDT": {"price": "101", "change_pct": "1.25", "volume": "1000"}}

    def get_klines(
        self,
        symbol: str,
        interval: str = "1h",
        limit: int = 240,
        *,
        start_time: datetime | None = None,
        end_time: datetime | None = None,
    ) -> list[dict[str, object]]:
        self.calls.append(
            {
                "symbol": symbol,
                "interval": interval,
                "limit": limit,
                "start_time": start_time,
                "end_time": end_time,
            }
        )
        if self.fail:
            raise BinanceClientError("http_429")
        if start_time is not None and end_time is None:
            # 探测："上游最早一根"。`earliest_ts=None` = 上游一根都没有（空数组，不是 0）。
            return [] if self.earliest_ts is None else [_kline(self.earliest_ts)]
        if self.fail_fetch:
            raise BinanceClientError("http_429")
        if self.empty_fetch:
            return []
        interval_ms = TIMEFRAME_MS[interval]
        end_epoch = (
            datetime_to_epoch_ms(end_time) if end_time is not None else int(time.time() * 1000)
        )
        base = grid_floor(end_epoch, interval)
        floor_ms = self.earliest_ts
        if start_time is not None:
            start_floor = grid_floor(datetime_to_epoch_ms(start_time), interval)
            floor_ms = max(floor_ms, start_floor) if floor_ms is not None else start_floor
        count = limit
        if floor_ms is not None:
            depth = (base - floor_ms) // interval_ms + 1
            count = max(0, min(count, depth))
        return [_kline(base - index * interval_ms) for index in range(count - 1, -1, -1)]

    @property
    def fetch_calls(self) -> list[dict[str, object]]:
        """只挑"取 K 线"的调用（探测不算）。"""
        return [
            call
            for call in self.calls
            if not (call["start_time"] is not None and call["end_time"] is None)
        ]

    @property
    def probe_calls(self) -> list[dict[str, object]]:
        """只挑"上游最早一根"的探测调用。"""
        return [
            call
            for call in self.calls
            if call["start_time"] is not None and call["end_time"] is None
        ]


@pytest.fixture
def provider() -> _CountingProvider:
    # 默认：上游历史足够长（600 根所需都能给），所以"不够"只可能来自库里没取。
    return _CountingProvider(earliest_ts=WINDOW_START - 10_000 * HOUR_MS)


@pytest.fixture
def store(tmp_path: Path, provider: _CountingProvider) -> Iterator[MarketDataStore]:
    yield MarketDataStore(tmp_path, provider, max_pages_per_request=2, auto_fill_limit=200)


def _write(store: MarketDataStore, ts_ms_list: list[int]) -> None:
    store.write_range(
        "BTCUSDT", "1h", ts_ms_list[0], ts_ms_list[-1], [_kline(ts) for ts in ts_ms_list]
    )


def _freeze_now(store: MarketDataStore, monkeypatch: pytest.MonkeyPatch, ms: int = NOW_MS) -> None:
    monkeypatch.setattr(store, "now", lambda: ms)


def _ensure(
    store: MarketDataStore,
    monkeypatch: pytest.MonkeyPatch,
    *,
    log_service: LogService | None = None,
    symbol: str = "BTCUSDT",
    timeframe: str = "1h",
) -> AnalysisWindowBackfill | None:
    _freeze_now(store, monkeypatch)
    return ensure_analysis_window(
        store=store, symbol=symbol, timeframe=timeframe, log_service=log_service
    )


def _covered_from(store: MarketDataStore) -> int | None:
    record = store.coverage("BTCUSDT", "1h")
    return None if record is None else record.covered_from


# --- 库里不缺：一根都不问上游 ---------------------------------------------------


def test_a_complete_window_asks_upstream_nothing(
    store: MarketDataStore, provider: _CountingProvider, monkeypatch: pytest.MonkeyPatch
) -> None:
    _write(store, _window_ts(NEWEST_CLOSED, ANALYSIS_WINDOW_BARS))

    result = _ensure(store, monkeypatch)

    assert provider.calls == [], "够用就没有取数、也没有探测——少一次联网就是少一次失败机会"
    assert result is None, "窗口完整时静默：没有补数就没有过程事件"


# --- 库里缺：自动补上（本阶段的核心行为）----------------------------------------


def test_a_short_window_is_filled_by_a_single_page(
    store: MarketDataStore, provider: _CountingProvider, monkeypatch: pytest.MonkeyPatch
) -> None:
    """缺 300 根 → 自动补齐，**一次**上游请求（窗口 600 根 < 一页 1000 根）。

    补数的根数账随返回值出去（缺/补回/仍缺），`detail` 是给过程事件的句子。
    """
    _write(store, _window_ts(NEWEST_CLOSED, 300))

    result = _ensure(store, monkeypatch)

    assert _covered_from(store) == WINDOW_START
    assert store.coverage_shortfall("BTCUSDT", "1h", ANALYSIS_WINDOW_BARS).covered is True
    assert len(provider.fetch_calls) == 1
    assert provider.fetch_calls[0]["limit"] == ANALYSIS_WINDOW_BARS - 300
    assert result is not None
    assert isinstance(result, AnalysisWindowBackfill)
    missing = ANALYSIS_WINDOW_BARS - 300
    assert (result.missing_before, result.fetched_bars, result.missing_after) == (
        missing,
        missing,
        0,
    )
    assert (
        result.detail() == f"分析窗口 {ANALYSIS_WINDOW_BARS} 根，缺 {missing} 根，补回 {missing} 根"
    )


def test_the_backfill_covers_exactly_the_judged_window(
    store: MarketDataStore, provider: _CountingProvider, monkeypatch: pytest.MonkeyPatch
) -> None:
    """补的范围 = 判定所依据的那个窗口（两端都贴齐），不是自己再读一次时钟重推。

    左端错一格会让台账永远挂着一个补不上的缺口（于是每次分析都白跑一趟）；右端错一格会去取
    一根还没关盘、谁也取不回来的 K 线。两端都钉在这里。
    """
    _write(store, _window_ts(NEWEST_CLOSED, 300))
    _freeze_now(store, monkeypatch)
    judged = store.coverage_shortfall("BTCUSDT", "1h", ANALYSIS_WINDOW_BARS)

    _ensure(store, monkeypatch)

    assert (judged.window_start, judged.window_end) == (WINDOW_START, NEWEST_CLOSED)
    record = store.coverage("BTCUSDT", "1h")
    assert record is not None
    assert (record.covered_from, record.covered_to) == (judged.window_start, judged.window_end)


def test_a_second_analysis_finds_the_window_already_covered(
    store: MarketDataStore, provider: _CountingProvider, monkeypatch: pytest.MonkeyPatch
) -> None:
    """补齐是**幂等**的：第二次分析一根都不再取（台账说了算，不是靠"刚补过"的记忆）。"""
    _write(store, _window_ts(NEWEST_CLOSED, 300))
    _ensure(store, monkeypatch)
    provider.calls.clear()

    _ensure(store, monkeypatch)

    assert provider.calls == []


# --- 上游就这么多：不补、不报，分析照跑 -----------------------------------------


def test_a_gap_beyond_the_upstream_boundary_is_not_asked_for_again(
    store: MarketDataStore, provider: _CountingProvider, monkeypatch: pytest.MonkeyPatch
) -> None:
    """上游历史本身不够（1w 那种"总共就这么多"）：那几根**不去要、也不报账**。

    判据认边界之后，"库里缺 499 根"不再等于"要补 499 根"：缺口全在上游边界之外时整条记录就是
    `None`——静默、零请求，库里有多少根就是多少根（报告里的 LLM 自己会说清它拿到多少）。
    """
    # 上游只有 101 根，而库里已经有"上游能给的全部"——剩下 499 根谁也补不上。
    provider.earliest_ts = NEWEST_CLOSED - 100 * HOUR_MS
    _write(store, _window_ts(NEWEST_CLOSED, 101))

    assert _ensure(store, monkeypatch) is None

    assert _covered_from(store) == NEWEST_CLOSED - 100 * HOUR_MS, "补不动的缺口不该让台账动"
    judged = store.coverage_shortfall("BTCUSDT", "1h", ANALYSIS_WINDOW_BARS)
    assert judged.covered is False, "库里确实缺——`covered` 说的是库里的账，不是能不能补"
    assert judged.unreachable_bars == judged.missing_bars == ANALYSIS_WINDOW_BARS - 101
    assert judged.actionable_missing_bars == 0
    assert len(provider.fetch_calls) == 0, "一根都不是可行动的：一个取数请求都不该发"
    # 边界已知、缺口全在它之外 ⇒ 连探测也不再问（"一辈子一次"照旧）。
    calls_before = len(provider.calls)
    assert _ensure(store, monkeypatch) is None
    assert len(provider.calls) == calls_before


def test_the_account_counts_only_the_actionable_gap(
    store: MarketDataStore, provider: _CountingProvider, monkeypatch: pytest.MonkeyPatch
) -> None:
    """两种缺口同屏时，那句账只数**可行动**的那部分。

    库里 101 根、上游边界落在缺口中段（再往前的 480 根上游没有）：要补的是边界以内的 20 根，
    账就说这 20 根——"仍缺 480"那种读数从此不再出现。
    """
    provider.earliest_ts = NEWEST_CLOSED - 120 * HOUR_MS
    _write(store, _window_ts(NEWEST_CLOSED, 101))

    result = _ensure(store, monkeypatch)

    assert result is not None
    assert result.missing_before == 20
    assert result.fetched_bars == 20
    assert result.missing_after == 0
    assert result.detail() == f"分析窗口 {ANALYSIS_WINDOW_BARS} 根，缺 20 根，补回 20 根"
    assert _covered_from(store) == NEWEST_CLOSED - 120 * HOUR_MS, "补到上游最早为止"


def test_an_unfilled_actionable_gap_still_reports_what_is_still_missing(
    store: MarketDataStore, provider: _CountingProvider, monkeypatch: pytest.MonkeyPatch
) -> None:
    """「仍缺 N 根」在可行动口径下继续成立：上游这一趟报错，账如实说。

    这里上游对取数请求报错（探测答得出来）：边界已知、缺口可行动，只是这趟没取到——
    那正是"仍缺"该出现的场合（补不回不许被说成已补齐）。空页不算这一档：两次空页确认会被
    记成 `upstream_empty`，那不是欠账。
    """
    provider.fail_fetch = True
    _write(store, _window_ts(NEWEST_CLOSED, 300))

    result = _ensure(store, monkeypatch)

    assert result is not None
    assert result.missing_before == ANALYSIS_WINDOW_BARS - 300
    assert result.fetched_bars == 0
    assert result.missing_after == result.missing_before
    assert "补取失败" in result.detail()


def test_a_never_downloaded_symbol_is_not_probed(
    store: MarketDataStore, provider: _CountingProvider, monkeypatch: pytest.MonkeyPatch
) -> None:
    """台账里没有这个键时**不问上游边界**：一根都没下过，那个事实换不来任何不同的做法。

    （边界探测是"学到就落库"的一次写入，；这一段由补数路径自己下。）
    """
    _ensure(store, monkeypatch, symbol="ADAUSDT")

    assert provider.probe_calls == []
    record = store.coverage("ADAUSDT", "1h")
    assert record is not None, "补数是补数——它该把这段下下来"
    assert record.earliest_known_epoch is None


# --- 边界探测：每个键一辈子一次，落库，且不被区间写入冒充 ------------------------


def test_the_upstream_boundary_is_probed_once_then_read_from_the_ledger(
    store: MarketDataStore, provider: _CountingProvider, monkeypatch: pytest.MonkeyPatch
) -> None:
    _write(store, _window_ts(NEWEST_CLOSED, 300))

    _ensure(store, monkeypatch)
    probes_after_first = len(provider.probe_calls)
    _ensure(store, monkeypatch)

    assert probes_after_first == 1
    assert len(provider.probe_calls) == 1, "第二次判定必须直接读台账，不再问上游（一辈子一次）"


def test_the_probed_boundary_is_persisted_on_the_coverage_row(
    store: MarketDataStore, provider: _CountingProvider, monkeypatch: pytest.MonkeyPatch
) -> None:
    _write(store, _window_ts(NEWEST_CLOSED, 300))

    _ensure(store, monkeypatch)

    record = store.coverage("BTCUSDT", "1h")
    assert record is not None
    assert record.earliest_known_epoch == provider.earliest_ts


def test_a_range_write_does_not_clobber_the_upstream_boundary(
    store: MarketDataStore, provider: _CountingProvider, monkeypatch: pytest.MonkeyPatch
) -> None:
    """`upsert_coverage` 不写那一列：一个下载区间不许冒充上游边界。"""
    _write(store, _window_ts(NEWEST_CLOSED, 300))
    _ensure(store, monkeypatch)
    _write(store, _window_ts(NEWEST_CLOSED, 320))

    record = store.coverage("BTCUSDT", "1h")
    assert record is not None
    assert record.earliest_known_epoch == provider.earliest_ts


def test_an_empty_upstream_answer_is_not_recorded_as_an_epoch(
    store: MarketDataStore, provider: _CountingProvider, monkeypatch: pytest.MonkeyPatch
) -> None:
    """上游返回空 = "问不出结论"，绝不能落成 0（那会读成"上游从 epoch 起就有"）。"""
    provider.earliest_ts = None
    _write(store, _window_ts(NEWEST_CLOSED, 300))

    _ensure(store, monkeypatch)

    record = store.coverage("BTCUSDT", "1h")
    assert record is not None
    assert record.earliest_known_epoch is None


# --- 不抛错：这一层没有"拒绝"这个结论可下 --------------------------------------


def test_a_failing_upstream_only_logs_a_warning(
    store: MarketDataStore, provider: _CountingProvider, monkeypatch: pytest.MonkeyPatch
) -> None:
    """取不到数**不是**分析路径的结论：记一条 warning，拿库里现有的往下走。

    成败由下游 `build_snapshot` 的闸门（行情源不可用 / 一根都没有）决定，这里再抛一次
    只会把"这次取不到数"说成"分析坏了"。
    """
    _write(store, _window_ts(NEWEST_CLOSED, 300))
    provider.fail = True
    log_service = Mock()

    result = _ensure(store, monkeypatch, log_service=cast(LogService, log_service))

    assert log_service.warning.called
    assert _covered_from(store) == NEWEST_CLOSED - 299 * HOUR_MS, "失败不留半截账"
    # 失败也带着账回来——那句事件句如实说"补取失败"，不冒充补齐。
    assert result is not None
    assert result.failed is True
    assert result.fetched_bars == 0
    assert "补取失败" in result.detail()


def test_a_failed_probe_leaves_no_boundary_behind(
    store: MarketDataStore, provider: _CountingProvider, monkeypatch: pytest.MonkeyPatch
) -> None:
    """探测失败 = **不知道**上游有没有更多。不知道不许被落成任何数字。"""
    _write(store, _window_ts(NEWEST_CLOSED, 300))
    provider.fail = True

    _ensure(store, monkeypatch)

    record = store.coverage("BTCUSDT", "1h")
    assert record is not None
    assert record.earliest_known_epoch is None, "问不出来就必须保持「没探测过」"


def test_an_unsupported_timeframe_is_a_silent_no_op(
    store: MarketDataStore, provider: _CountingProvider, monkeypatch: pytest.MonkeyPatch
) -> None:
    """不支持的周期不抢先下结论：交给下游 `get_chart_window` 按原路径报错。"""
    _ensure(store, monkeypatch, timeframe="7m")

    assert provider.calls == []


def test_no_store_configured_is_a_silent_no_op(monkeypatch: pytest.MonkeyPatch) -> None:
    """没配行情库时什么都不做（重试与否由下游决定，这里没有第二个答案）。"""
    ensure_analysis_window(store=None, symbol="BTCUSDT", timeframe="1h")


# --- 编排层：补齐真的发生在出报告之前 ------------------------------------------


def test_build_snapshot_fills_a_short_library_instead_of_refusing(
    store: MarketDataStore, provider: _CountingProvider, monkeypatch: pytest.MonkeyPatch
) -> None:
    """端到端：库里只有 300 根 → `build_snapshot` **出快照**，并顺手把缺的补上。

    补数的过程事件只在真补了时发（`market_backfill` + `backfill_detail` 句），
    补齐后的第二次快照不再发。
    """
    _write(store, _window_ts(NEWEST_CLOSED, 300))
    _freeze_now(store, monkeypatch)
    service = MarketService(
        task_service=cast(SymbolStatusProvider, object()),
        binance_client=cast(BinanceClient, provider),
        market_data_store=store,
    )
    service.refresh_readiness(force=True)
    emitted: list[tuple[str, dict[str, object]]] = []

    def capture(note: str, **extra: object) -> None:
        emitted.append((note, extra))

    snapshot = service.build_snapshot("BTCUSDT", timeframe="1h", progress_callback=capture)

    assert len(snapshot.candles) == ANALYSIS_WINDOW_BARS
    assert _covered_from(store) == WINDOW_START
    expected_detail = f"分析窗口 {ANALYSIS_WINDOW_BARS} 根，缺 300 根，补回 300 根"
    assert ("market_backfill", {"backfill_detail": expected_detail}) in emitted
    # 第二次（窗口已齐）：过程事件静默——没有补数就没有补数事件。
    emitted.clear()
    service.build_snapshot("BTCUSDT", timeframe="1h", progress_callback=capture)
    assert [note for note, _extra in emitted if note == "market_backfill"] == []


# --- 闸门：只放行 live 那一屏（cached 的图照画，但不进分析）----------------------


def test_a_cached_chart_is_drawn_but_must_not_enter_analysis(
    store: MarketDataStore, provider: _CountingProvider, monkeypatch: pytest.MonkeyPatch
) -> None:
    """源是 live、但行情库这一屏**取数失败** ⇒ 图照画（盖 `cached`），分析必须拒。

    `cached` 的含义是"这一屏由库作答、这次取数没成功"——那些根**可能结束在几天前**，
    `build_snapshot` 因此只放行 `live`。拒绝复用既有的 `market_unavailable`（不新增错误码与
    文案），与"源不可用 / 一根都没有"同一个结论。图那一半（照旧 200 + `cached`）由
    `test_chart_request_path` 钉着，这里钉的是分析这一半：**画得出不等于能分析**。
    """
    _write(store, _window_ts(NEWEST_CLOSED, 300))
    _freeze_now(store, monkeypatch)
    provider.fail = True
    service = MarketService(
        task_service=cast(SymbolStatusProvider, object()),
        binance_client=cast(BinanceClient, provider),
        market_data_store=store,
    )
    assert service.refresh_readiness(force=True).data_source == "live"
    assert service.current_live_source() == "live", "前提：失败的是取数，不是源"

    chart = service.get_chart_window("BTCUSDT", timeframe="1h", limit=ANALYSIS_WINDOW_BARS)

    assert chart.data_source == "cached", "库里有这一屏 ⇒ 图留着，并如实盖章"
    assert len(chart.points) == 300

    with pytest.raises(ValueError, match="market_unavailable"):
        service.build_snapshot("BTCUSDT", timeframe="1h")


# --- 形成中的那一根：画布含它，分析那一帧不含 ----------------------------------


def test_the_forming_bar_stays_on_the_canvas_and_out_of_the_snapshot(
    store: MarketDataStore, provider: _CountingProvider, monkeypatch: pytest.MonkeyPatch
) -> None:
    """** 的回归**：同一时刻、同一个库，两屏的口径**刻意不同**。

    `DetectionContext` 的契约写着"`candles` 只含已收盘 K 线"，而这句话此前没有机制兜着：实时流
    活着的时候热尾那根会被并进 `get_window` 的结果，于是结构/形态候选是在一根每个 tick 都会改
    写值的柱子上确认的——用户看到的结构一遍遍被重写，那正是"只以已收盘 K 线确认候选"要挡的事。
    现在裁剪发生在 `read_chart_window` 的出口（判据在 `coverage.closed_boundary`），画布那一屏
    照旧含它：显示形成中的那一根是对的，拿它下结论不是。
    """
    _write(store, _window_ts(NEWEST_CLOSED, ANALYSIS_WINDOW_BARS))
    _freeze_now(store, monkeypatch)
    forming_cell = grid_floor(NOW_MS, "1h")
    store.apply_realtime_kline("BTCUSDT", "1h", _kline(forming_cell, close="999"), closed=False)
    service = MarketService(
        task_service=cast(SymbolStatusProvider, object()),
        binance_client=cast(BinanceClient, provider),
        market_data_store=store,
    )
    service.refresh_readiness(force=True)

    chart = service.get_chart_window("BTCUSDT", timeframe="1h", limit=ANALYSIS_WINDOW_BARS)
    snapshot = service.build_snapshot("BTCUSDT", timeframe="1h")

    assert len(chart.points) == ANALYSIS_WINDOW_BARS + 1, "画布：库里那些根 + 热尾那根"
    assert int(chart.points[-1].ts.timestamp() * 1000) == forming_cell
    assert len(snapshot.candles) == ANALYSIS_WINDOW_BARS
    assert int(snapshot.candles[-1].ts.timestamp() * 1000) == NEWEST_CLOSED, "分析那一帧止于收盘"


# --- schema v2：老库文件要能原地加上那一列 -------------------------------------


_V1_COVERAGE_SQL = """
CREATE TABLE IF NOT EXISTS coverage (
    timeframe TEXT NOT NULL PRIMARY KEY,
    covered_from INTEGER,
    covered_to INTEGER,
    holes TEXT NOT NULL DEFAULT '[]',
    updated_at TEXT NOT NULL
);
"""


def test_a_v1_file_gains_the_column_and_keeps_its_rows(tmp_path: Path) -> None:
    """v1 文件（**用户真实的行情库**）原地升级：老行一根不少，新列为"还没探测过"。

    没有这条迁移，v1 文件的 `user_version` 会变成 2 而表里没有那一列，此后每条读覆盖的语句
    都是 `no such column`——而那个文件不能靠重建解决。
    """
    path = tmp_path / "BTCUSDT.db"
    legacy = sqlite3.connect(path)
    legacy.executescript(_V1_COVERAGE_SQL)
    legacy.execute(
        "INSERT INTO coverage (timeframe, covered_from, covered_to, holes, updated_at)"
        " VALUES ('1h', 100, 200, '[]', '2024-01-01T00:00:00+00:00')"
    )
    legacy.execute("PRAGMA user_version = 1")
    legacy.commit()
    legacy.close()

    store = MarketDataStore(
        tmp_path, _CountingProvider(), max_pages_per_request=2, auto_fill_limit=200
    )
    record = store.coverage("BTCUSDT", "1h")

    assert record is not None
    assert (record.covered_from, record.covered_to) == (100, 200)
    assert record.earliest_known_epoch is None
