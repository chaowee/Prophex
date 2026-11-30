"""MarketDataStore 的取数、实时流与服务路由测试（自 `test_candle_cache_service.py` 移植）。

原目标类 `CandleCacheService`（写业务库表 `market_candles`）已被 `MarketDataStore`（每交易对一个
文件 + 覆盖台账）取代，本文件是那批用例的新家。移植只改装置与断言的目标：

- 造数从裸 SQL `INSERT INTO market_candles` 改成 `write_range`——新库的取数决策由**覆盖台账**
  驱动，绕过台账的裸插入会让整段窗口看起来"从没取过"，测试会在不知不觉中改测别的东西；
- 读断言从 `SELECT ... FROM market_candles` 改成 `read_window` / `coverage`。

断言逐条保持原样；**三处**按新语义重写的地方在各自用例内注明原因：

- 页数预算（`test_fetch_pages_capped`）：旧实现按"两端"补数，两个小空洞各占一页就撞上预算、
  窗口被截断；按台账缺口补数后两个小洞各值一页且都会被补齐，旧断言因此为假——改成"一个比
  预算更宽的缺口"，原始意图（预算被强制执行）不变；
- 裁剪（`test_prune_is_gone_the_store_never_deletes`）：旧用例断言"满 10,000 行只剩最新 10 行"，
  新库一行都不删，预期因此反转；
- 强制刷新的取数量（`test_market_service_routes_through_candle_cache`）：`provider.calls[1]["limit"]`
  由 `1` 变为 `2`。`MarketDataStore._refresh_newest` 取的是最后一根**已关盘**的 K 线**加上正在
  形成的那一根**（两格尾窗：形成中的那格是临时值，必须连同它前一根一起重取），而被删掉的
  `CandleCacheService` 只刷形成中那一根。请求次数与量级不变，这是**已批准**的行为差异。

最末一节从**两个层面**钉同一件事（短页 = 上游边界）：先直接驱动取数循环 `fetch.fill_gaps`
（回调的形状与"哪一页才算上游到头"这条判据在那里最容易被单独钉住），再走一次 `MarketDataStore`
把回调接上之后的行为（边界真的落进覆盖台账，且只增不减）。
"""

from __future__ import annotations

import time
from collections.abc import Callable, Iterator, Sequence
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, cast

import pytest
from _market_store_helpers import _kline, _window_ts

from prophex_gateway.error_codes import MARKET_LIVE_UNAVAILABLE
from prophex_gateway.services.infra.protocols import SymbolStatusProvider
from prophex_gateway.services.market.binance_client import BinanceClient, BinanceClientError
from prophex_gateway.services.market.market_service import MarketService
from prophex_gateway.services.market_store.coverage import grid_floor
from prophex_gateway.services.market_store.fetch import MAX_PAGE_SIZE, fill_gaps
from prophex_gateway.services.market_store.store import (
    TIMEFRAME_MS,
    MarketDataStore,
)
from prophex_gateway.services.market_store.time_utils import (
    datetime_to_epoch_ms,
    epoch_ms_to_iso,
    iso_to_epoch_ms,
)

HOUR_MS = TIMEFRAME_MS["1h"]
START = iso_to_epoch_ms("2026-01-01T00:00:00+00:00")


class _FakeKlinesProvider:
    """按 `end_time` 往回给出确定性的 K 线；记录每次调用，供"取了几次"类断言使用。

    两个可选的"上游事实"旋钮（与 `test_market_store` 的同名假提供者同义）：

    - `earliest_ms`：**历史最早到哪一根**（上游只从这里开始有 K 线）。不设它等于一个"无限深"
      的上游——那正是多数用例想要的（缺数据只可能来自库里没取）。
    - 记录的 `start_time`：带它的调用只有一种——"上游最早一根"的探测（`probe_earliest_known`
      唯一一次用 `start_time`）。"这个事实是下载顺手学到的，还是探测问来的"要靠它分辨。
    """

    egress_fingerprint = "direct"

    def __init__(self, *, earliest_ms: int | None = None) -> None:
        self.calls: list[dict[str, object]] = []
        self.earliest_ms = earliest_ms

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
        interval_ms = TIMEFRAME_MS[interval]
        if start_time is not None and end_time is None:
            # "上游最早一根"：真实上游正是"从 startTime 起返回"，无限深的假上游按那一格回答。
            oldest = self.earliest_ms
            if oldest is None:
                oldest = grid_floor(datetime_to_epoch_ms(start_time), interval)
            return [_kline(oldest)]
        end_epoch = (
            datetime_to_epoch_ms(end_time) if end_time is not None else int(time.time() * 1000)
        )
        # 与 store 用同一个周期网格（见 test_market_store 的同名假提供者注释）。
        base = grid_floor(end_epoch, interval)
        floor_ms = self.earliest_ms
        if start_time is not None:
            start_floor = grid_floor(datetime_to_epoch_ms(start_time), interval)
            floor_ms = max(floor_ms, start_floor) if floor_ms is not None else start_floor
        count = limit
        if floor_ms is not None:
            depth = (base - floor_ms) // interval_ms + 1
            count = max(0, min(count, depth))
        return [_kline(base - index * interval_ms) for index in range(count - 1, -1, -1)]


def _probe_calls(provider: _FakeKlinesProvider) -> list[dict[str, object]]:
    """只挑"上游最早一根"的探测调用（`start_time` 非空且无 `end_time`）。"""
    return [
        call
        for call in provider.calls
        if call.get("start_time") is not None and call.get("end_time") is None
    ]


class _ErroringKlinesProvider(_FakeKlinesProvider):
    """`get_klines` 恒抛 `BinanceClientError`；快照路径（符号 / 24h 行情）保持正常。

    服务层要能分开"取数这一步失败"与"行情源本身不可用"：只有取数抛错时才该落到
    `MARKET_LIVE_UNAVAILABLE` 映射上。
    """

    def get_klines(
        self,
        symbol: str,
        interval: str = "1h",
        limit: int = 240,
        *,
        start_time: datetime | None = None,
        end_time: datetime | None = None,
    ) -> list[dict[str, object]]:
        self.calls.append({"symbol": symbol, "interval": interval, "limit": limit})
        raise BinanceClientError("http_429")


@pytest.fixture
def provider() -> _FakeKlinesProvider:
    return _FakeKlinesProvider()


@pytest.fixture
def store(tmp_path: Path, provider: _FakeKlinesProvider) -> Iterator[MarketDataStore]:
    yield MarketDataStore(tmp_path, provider, max_pages_per_request=2, auto_fill_limit=10_000)


def _hours(count: int, *, offset: int = 0) -> list[int]:
    return [START + (offset + index) * HOUR_MS for index in range(count)]


def _write(store: MarketDataStore, symbol: str, ts_ms_list: list[int]) -> None:
    """按升序时间戳写入一段——必须走 `write_range`：只有它会记账，台账空白等于"整段都缺"。"""
    store.write_range(
        symbol, "1h", ts_ms_list[0], ts_ms_list[-1], [_kline(ts) for ts in ts_ms_list]
    )


def _freeze_now(store: MarketDataStore, monkeypatch: pytest.MonkeyPatch, ms: int) -> None:
    monkeypatch.setattr(store, "now", lambda: ms)


def _freeze_now_at_next_cell(
    store: MarketDataStore, monkeypatch: pytest.MonkeyPatch, cell_opening_ms: int
) -> None:
    """把"此刻"钉在 `cell_opening_ms` **之后**那一格里（入参必须落在格点上）。

    库里最新一根正好是 `cell_opening_ms` 的那些用例需要它：取数上界是"这个窗口里最后一根
    **已收盘**的开盘时间"（`coverage.closed_boundary`），此刻若还压在 `cell_opening_ms` 那一格上，
    那一格就算还在形成——库里那根不被承认，每次读屏都多跑一趟上游去要一根手里已经有的 K 线。
    """
    _freeze_now(store, monkeypatch, cell_opening_ms + HOUR_MS)


def test_page_back_covered_locally_skips_fetch(
    store: MarketDataStore, provider: _FakeKlinesProvider, monkeypatch: pytest.MonkeyPatch
) -> None:
    end = datetime(2026, 8, 1, 12, 0, tzinfo=UTC)
    # 自动补数的第三个上界锚在**现在**（`aligned_now - (auto_fill_limit - 1) * interval`），所以
    # 时钟必须冻结在本用例自己的时间轴上：真实时钟走到约 2027-09-09 之后，这个上界会越过窗口
    # 起点，"第二屏已被本地覆盖"就不再成立，用例会在代码没动的情况下失败。
    _freeze_now(store, monkeypatch, iso_to_epoch_ms("2026-08-01T12:00:00+00:00"))

    ensure_calls: list[tuple[int, int]] = []
    real_ensure_range = store.ensure_range

    def counting_ensure_range(
        symbol: str,
        timeframe: str,
        start_epoch: int,
        end_epoch: int,
        *,
        max_pages: int | None = None,
        should_stop: Callable[[], bool] | None = None,
        gaps: Sequence[tuple[int, int]] | None = None,
    ) -> bool:
        ensure_calls.append((start_epoch, end_epoch))
        return real_ensure_range(
            symbol,
            timeframe,
            start_epoch,
            end_epoch,
            max_pages=max_pages,
            should_stop=should_stop,
            gaps=gaps,
        )

    monkeypatch.setattr(store, "ensure_range", counting_ensure_range)

    store.get_window("BTCUSDT", "1h", 400, end)
    # 首屏必须真的走了补数（否则下面的"没有第二次"是一句空话：探针本身没接上）
    calls_after_first_screen = len(ensure_calls)
    assert calls_after_first_screen == 1
    # 窗口 [end-310h, end-10h] 已被首屏数据（[end-399h, end]）完全覆盖
    rows = store.get_window("BTCUSDT", "1h", 300, datetime(2026, 8, 1, 2, 0, tzinfo=UTC))

    assert len(rows) == 301
    assert len(provider.calls) == 1
    # "跳过补数决策"只从 provider 调用数上看不出来（真去补数时台账也没有缺口、一次都不发），
    # 所以钉住入口本身：被完整覆盖的第二屏根本不该走到取数这一步。
    assert len(ensure_calls) == calls_after_first_screen


def test_page_back_missing_history_fetches_once(
    store: MarketDataStore, provider: _FakeKlinesProvider, monkeypatch: pytest.MonkeyPatch
) -> None:
    end = datetime(2026, 8, 1, 12, 0, tzinfo=UTC)
    # 同前一条：自动补数上界锚在"现在"，不冻结就会随真实日期漂移（约 2027-09-09 后跨越窗口起点）。
    _freeze_now(store, monkeypatch, iso_to_epoch_ms("2026-08-01T12:00:00+00:00"))

    store.get_window("BTCUSDT", "1h", 400, end)
    rows = store.get_window("BTCUSDT", "1h", 400, datetime(2026, 7, 31, 12, 0, tzinfo=UTC))

    assert len(rows) == 400
    assert len(provider.calls) == 2
    assert provider.calls[-1]["limit"] == 24  # 只补缺的 24 根（400 - 已覆盖 376）


def test_fetch_pages_capped(
    store: MarketDataStore, provider: _FakeKlinesProvider, monkeypatch: pytest.MonkeyPatch
) -> None:
    """页数预算必须真的挡得住取数（本用例的期望已按新机制重写）。

    旧实现按"两端"补数：两个小空洞各占一页就撞上预算，窗口于是被截断——旧断言
    （`len(rows) < 400` 且恰好 2 次调用）在**按台账缺口**补数的新机制下为假：两个小空洞
    各只值一页、都会被补齐，那时窗口反而完整，预算就测不出来了。

    所以改成把**一个**缺口做到比 `max_pages_per_request * MAX_PAGE_SIZE` 还宽：预算必然在
    缺口填完之前用光，于是"取了几次""洞里还剩下什么""窗口是不是完整的"三件事同时被钉住
    ——原始意图（页数预算被强制执行）不变。
    """
    now_ms = 1_786_000_000_000
    base_now = now_ms - (now_ms % HOUR_MS)
    _freeze_now_at_next_cell(store, monkeypatch, base_now)
    max_pages = 2  # = 装置里的 max_pages_per_request
    newest_bars = 1_000
    gap_bars = max_pages * MAX_PAGE_SIZE + 1_000  # 3,000 根：两页（每页 ≤1,000）补不完
    oldest_bars = 1_000
    # 库里两段：最新段 [base-999h, base]，最旧段 [base-4999h, base-4000h]，
    # 中间 [base-3999h, base-1000h] 是一个 3,000 根的大洞。
    _write(store, "BTCUSDT", _window_ts(base_now - (newest_bars + gap_bars) * HOUR_MS, oldest_bars))
    _write(store, "BTCUSDT", _window_ts(base_now, newest_bars))

    # 窗口宽度取 5,000 根：补数区间恰好始于库里最旧那根（end - (limit - 1) * 1h），
    # 于是"缺的"只有那个大洞，左侧不会再多出一个缺口来分走预算。
    rows = store.get_window("BTCUSDT", "1h", 5_000)

    # ① 预算卡住了取数：只发得起 max_pages 次。
    assert len(provider.calls) == max_pages
    # ② 没补上的那一段仍如实记在台账里（不是默默当成"齐了"）：两页各补 1,000 根，
    # 大洞里最旧的那 1,000 根必须还留在账上。
    record = store.coverage("BTCUSDT", "1h")
    assert record is not None
    assert record.holes == (
        (
            base_now - (newest_bars + gap_bars - 1) * HOUR_MS,
            base_now - (newest_bars + max_pages * MAX_PAGE_SIZE) * HOUR_MS,
        ),
    )
    # ③ 预算用光 ⇒ 窗口没满，这才是"被截断"的真实形态。
    assert len(rows) < 5_000
    # ④ 但两页取回来的 2,000 根必须真的**落进库里、并在窗口内**（每页 MAX_PAGE_SIZE 根，两页
    # 互不重叠地填进大洞）。只写"窗口不满"时这条是单向的：把 `write_range` 里的落行删掉，
    # 窗口空着更"不满"，用例照样绿——取数白跑一趟却没人发现。
    assert len(rows) >= max_pages * MAX_PAGE_SIZE


def test_realtime_tail_unclosed_not_persisted(
    store: MarketDataStore, provider: _FakeKlinesProvider
) -> None:
    rows = store.get_window("BTCUSDT", "1h", 400)
    last_epoch = iso_to_epoch_ms(str(rows[-1]["ts"]))
    tail_ts = epoch_ms_to_iso(last_epoch + TIMEFRAME_MS["1h"])

    store.apply_realtime_kline(
        "BTCUSDT",
        "1h",
        {"ts": tail_ts, "open": "1", "high": "2", "low": "0", "close": "1.5", "volume": "1"},
        closed=False,
    )
    merged = store.get_window("BTCUSDT", "1h", 400)

    assert merged[-1]["ts"] == tail_ts
    assert len(merged) == 401
    assert len(provider.calls) == 1  # 合并 tail 不触发新的 Binance 请求
    tail_epoch = iso_to_epoch_ms(tail_ts)
    assert store.read_window("BTCUSDT", "1h", tail_epoch, tail_epoch) == []


def test_realtime_closed_kline_persisted(
    store: MarketDataStore, provider: _FakeKlinesProvider
) -> None:
    rows = store.get_window("BTCUSDT", "1h", 400)
    last_epoch = iso_to_epoch_ms(str(rows[-1]["ts"]))
    closed_ts = epoch_ms_to_iso(last_epoch + TIMEFRAME_MS["1h"])

    store.apply_realtime_kline(
        "BTCUSDT",
        "1h",
        {"ts": closed_ts, "open": "1", "high": "2", "low": "0", "close": "1.5", "volume": "1"},
        closed=True,
    )

    closed_epoch = iso_to_epoch_ms(closed_ts)
    persisted = store.read_window("BTCUSDT", "1h", closed_epoch, closed_epoch)
    assert len(persisted) == 1
    assert persisted[0]["close"] == "1.5"


def test_prune_is_gone_the_store_never_deletes(store: MarketDataStore) -> None:
    """替代旧 `test_prune_keeps_newest_rows`：按行数裁剪已被**刻意移除**，预期因此反转。

    旧的 `max_rows_per_key` 会在每键满 10,000 行时删掉最旧的行——那既替用户决定了历史能留
    多久，也让"已经下过的数据"无声消失。那个上限换成了 `auto_fill_limit`（只约束自动补数能
    往回取多深，一行都不删）。所以写超过 10,000 行之后，断言的是"一行都没少"，
    而不是旧用例的"只剩最新 10 行"。
    """
    rows_written = 10_500  # > 旧 max_rows_per_key(10_000)：旧实现在这里会删到只剩 10,000 行
    ts_ms_list = _hours(rows_written)

    _write(store, "BTCUSDT", ts_ms_list)

    stored = store.read_window("BTCUSDT", "1h", ts_ms_list[0], ts_ms_list[-1])
    assert len(stored) == rows_written
    assert stored[0]["ts"] == epoch_ms_to_iso(ts_ms_list[0])  # 最旧那根也没被删


def test_market_service_routes_through_candle_cache(
    store: MarketDataStore, provider: _FakeKlinesProvider, monkeypatch: pytest.MonkeyPatch
) -> None:
    service = MarketService(
        task_service=cast(SymbolStatusProvider, object()),
        binance_client=cast(BinanceClient, provider),
        market_data_store=store,
    )
    service.refresh_readiness(force=True)
    _freeze_now(store, monkeypatch, 1_786_000_000_000)

    first = service.get_chart_window("BTCUSDT", timeframe="1h", limit=400)
    second = service.get_chart_window("BTCUSDT", timeframe="1h", limit=400)

    assert len(first.points) == 400
    assert len(second.points) == 400
    # WS 断连（无 stream）→ latest 不被 30s TTL 拦截：第二次只补最新那一小段
    assert len(provider.calls) == 2
    assert provider.calls[0]["limit"] == 400
    # 旧实现第二次只补"最新 1 根"，本库的强制刷新取的是 [最新 - 1 格, 最新] 这个两格尾窗
    # （那格可能正在形成，故连同它的前一根一起重取）：请求次数与量级不变，只有这个 1 变成 2。
    assert provider.calls[1]["limit"] == 2


def _frozen_chart_service(
    store: MarketDataStore, provider: _FakeKlinesProvider, monkeypatch: pytest.MonkeyPatch
) -> tuple[MarketService, list[int]]:
    """一张"流新鲜 + 时钟冻结"的服务，外加一个记下每次 `get_window` 的 `limit` 的清单。

    清单是下面两条用例的判据：**这一屏有没有被 30 秒缓存挡住**只能从"服务有没有再问行情库"
    上看出来——只数 provider 调用看不出来（台账没有缺口时，第二次一次上游请求都不发）。
    """
    service = MarketService(
        task_service=cast(SymbolStatusProvider, object()),
        binance_client=cast(BinanceClient, provider),
        market_data_store=store,
    )
    service.refresh_readiness(force=True)
    # 健康态：stream ticker 新鲜。
    service._symbol_service.stream_ticker_is_fresh = lambda *_: True  # type: ignore[method-assign]
    service._symbol_service.any_stream_ticker_is_fresh = lambda *_: True  # type: ignore[method-assign]
    # 时钟冻结：latest 窗口的终点与"现在"是两次独立取值，真实时钟跨过整点会让同一段请求算出
    # 不同的窗口（于是偶发失败）。取本文件其余用例用的同一个瞬间。
    _freeze_now(store, monkeypatch, 1_786_000_000_000)
    window_limits: list[int] = []
    real_get_window = store.get_window

    def counting_get_window(
        symbol: str,
        timeframe: str,
        limit: int,
        end_time: datetime | None = None,
        **kwargs: Any,
    ) -> list[dict[str, object]]:
        """只记 `limit`，其余原样转发（不重列库的签名，免得它一加参数这里就落后）。"""
        window_limits.append(limit)
        return real_get_window(symbol, timeframe, limit, end_time, **kwargs)

    monkeypatch.setattr(store, "get_window", counting_get_window)
    return service, window_limits


def test_market_service_never_caches_the_forming_latest_window(
    store: MarketDataStore, provider: _FakeKlinesProvider, monkeypatch: pytest.MonkeyPatch
) -> None:
    """含形成中那根的请求**每次都真读**，哪怕流新鲜。

    那张 30 秒的表会存下取数那一刻的成形中 K 线，而前端的合并语义是"同 ts 由新载荷覆盖"：
    流还活着时点一次「刷新」，那一屏会被一份最多 30 秒旧的副本盖掉，`snapshot_at` 也跟着往回跳
    （市场安静时没有后续推送来纠正，那个旧值就一直挂着）。
    """
    service, window_limits = _frozen_chart_service(store, provider, monkeypatch)

    first = service.get_chart_window("BTCUSDT", timeframe="1h", limit=400)
    second = service.get_chart_window("BTCUSDT", timeframe="1h", limit=400)

    assert len(first.points) == 400
    assert len(second.points) == 400
    assert window_limits == [400, 400]  # 两次都问到了行情库 = 一次都没被缓存挡住


def test_market_service_caches_the_closed_only_latest_window(
    store: MarketDataStore, provider: _FakeKlinesProvider, monkeypatch: pytest.MonkeyPatch
) -> None:
    """只含已收盘那一屏（分析走的那条）仍旧走 30 秒缓存：那一屏在一格里不会再变。

    它与上面那条是同一次取数的两个问题，所以键要分开（`:closed-only`）——而这条腿此前零覆盖。
    """
    service, window_limits = _frozen_chart_service(store, provider, monkeypatch)

    first = service.get_chart_window("BTCUSDT", timeframe="1h", limit=400, include_forming=False)
    calls_after_first = len(window_limits)
    second = service.get_chart_window("BTCUSDT", timeframe="1h", limit=400, include_forming=False)

    assert len(first.points) > 0
    assert len(second.points) == len(first.points)
    assert calls_after_first == 1  # 第一次确实问过行情库（否则下面的"没再问"是空话）
    assert len(window_limits) == 1  # 第二次由缓存直接作答，一次都没问到行情库
    assert len(provider.calls) == 1  # 第二次命中 TTL 缓存，零额外请求


def test_market_service_maps_binance_error_to_unavailable(tmp_path: Path) -> None:
    client = _ErroringKlinesProvider()
    store = MarketDataStore(tmp_path, client, max_pages_per_request=2, auto_fill_limit=10_000)
    service = MarketService(
        task_service=cast(SymbolStatusProvider, object()),
        binance_client=cast(BinanceClient, client),
        market_data_store=store,
    )
    service.refresh_readiness(force=True)

    with pytest.raises(ValueError, match="unavailable") as excinfo:
        service.get_chart_window("BTCUSDT", timeframe="1h", limit=400)

    # 光有上面的 `match` 挡不住这条用例要钉的东西：**空结果集**在这里抛的是同一个
    # `ValueError`（`build_chart_response` 对空数组返回 None，同样落到 unavailable 上），
    # 所以"上游错误被映射了"要另找可观测点：
    # ① 上游取数确实被调用过——否则"压根没去取"（例如取数决策被掏空）也照样绿；
    assert client.calls
    # ② `_last_refresh_error` 只在 `market_service._fetch_chart_response` 的
    # `except BinanceClientError` 分支里被赋值，空结果分支不碰它：它等于上游错误的文案，
    # 就是"走的是这个分支"的直接证据。
    # 注：本实现的 ValueError 是在 except 块**之外**抛出的，没有隐式异常链可查
    # （`excinfo.value.__context__` 实测为 None），故只能从服务状态上取证。
    assert service._last_refresh_error == "http_429"
    assert str(excinfo.value) == MARKET_LIVE_UNAVAILABLE


def test_latest_window_catches_up_when_store_stale(
    store: MarketDataStore, provider: _FakeKlinesProvider, monkeypatch: pytest.MonkeyPatch
) -> None:
    now_ms = 1_786_000_000_000
    base_now = now_ms - (now_ms % HOUR_MS)
    _freeze_now_at_next_cell(store, monkeypatch, base_now)
    # 400 根截至 base_now-3h：最新 K 线落后
    _write(store, "BTCUSDT", _window_ts(base_now - 3 * HOUR_MS, 400))

    rows = store.get_window("BTCUSDT", "1h", 400)

    assert len(rows) >= 400
    assert len(provider.calls) == 1  # 一次追赶补拉
    assert iso_to_epoch_ms(str(rows[-1]["ts"])) == base_now  # 最新一根追上最后一根已收盘的格


def test_latest_window_no_extra_fetch_when_fresh(
    store: MarketDataStore, provider: _FakeKlinesProvider, monkeypatch: pytest.MonkeyPatch
) -> None:
    now_ms = 1_786_000_000_000
    base_now = now_ms - (now_ms % HOUR_MS)
    _freeze_now_at_next_cell(store, monkeypatch, base_now)
    _write(store, "BTCUSDT", _window_ts(base_now, 400))

    rows = store.get_window("BTCUSDT", "1h", 400)

    assert len(rows) == 400
    assert len(provider.calls) == 0  # 健康态零额外请求
    assert iso_to_epoch_ms(str(rows[-1]["ts"])) == base_now


# --- 上游边界来自取数：短页的最旧一根（循环层与库层）----------------------------


def test_an_empty_frontier_page_does_not_stop_the_later_hole_from_being_fetched() -> None:
    """空页只收尾**它自己那个缺口**：后面的真洞照旧取——这次事故的形状。

    前沿缺口落在上游历史之前（合约上市之前），那一页诚实地是空的。旧实现里空数组在客户端就被判成
    `empty_payload` ⇒ 整个 for 都到不了，同一段里真实的洞一根都没取到。这一层钉住循环自己的契约：
    空页 `break` 的是**这一个缺口**的 while，不是整个 for——它本来就这么写的，缺的是有人把空数组
    真的送到这里来（`klines` 端点放行空数组，见 `binance_client.get_klines`）。
    """
    library_from = START + 5 * HOUR_MS
    hole = (START + 8 * HOUR_MS, START + 9 * HOUR_MS)
    end_epoch = START + 10 * HOUR_MS
    calls: list[tuple[int, int, int | None]] = []
    empty_spans: list[tuple[int, int]] = []

    def fetch_and_store(
        cursor: int, limit: int, page_start: int | None = None
    ) -> list[dict[str, object]]:
        calls.append((cursor, limit, page_start))
        if cursor < library_from:
            return []  # 库起点之前：上游一根都没有（真实上游正是回 200 + []）
        return [_kline(cursor - index * HOUR_MS) for index in range(limit - 1, -1, -1)]

    gaps = [(0, library_from - 1), hole]
    reported: list[int] = []

    filled = fill_gaps(
        symbol="BTCUSDT",
        timeframe="1h",
        start_epoch=0,
        end_epoch=end_epoch,
        max_pages=None,
        read_gaps=lambda: gaps,
        fetch_and_store=fetch_and_store,
        report_upstream_end=reported.append,
        report_upstream_empty=lambda start, end: empty_spans.append((start, end)),
    )

    assert calls[0][0] == library_from - 1, "第一个缺口是前沿：请求打在库起点之前"
    assert calls[1][0] == library_from - 1, "空页必须复核一次才敢记上游空段"
    assert calls[2][0] == hole[1], "空页之后仍然去取了那个真洞"
    assert filled is True
    assert reported == [], "空页不报边界（'这一格之前没有东西'不等于'边界在哪根'）"
    assert calls[0][2] is not None
    assert empty_spans == [(calls[0][2], library_from - HOUR_MS)], (
        "两次空页才记一段上游空段（只记这一页确认覆盖到的区间）"
    )


def test_a_short_page_hands_the_oldest_bar_to_the_caller() -> None:
    """**短页 = 上游到头了**：这一页的最旧一根**就是**"上游最早能取到哪一根"，循环必须交出来。

    `fill_gaps` 只判"这一页短不短"（要 5 根、上游只给 2 根），落库与取值都在回调里——所以这一层
    不用库、不用 SQLite 就能测：台账读作"从没记过"（整段都缺），边界用一个列表接住。
    """
    end_epoch = START + 10 * HOUR_MS
    start_epoch = end_epoch - 4 * HOUR_MS  # 缺口 5 根
    reported: list[int] = []
    calls: list[tuple[int, int]] = []

    def fetch_and_store(
        cursor: int, limit: int, page_start: int | None = None
    ) -> list[dict[str, object]]:
        del page_start
        calls.append((cursor, limit))
        # 上游只有两根（[end_epoch-1h, end_epoch]）：向更早复核时返回空数组以确认真实上市起点。
        if cursor < end_epoch - HOUR_MS:
            return []
        return [_kline(end_epoch - HOUR_MS), _kline(end_epoch)]

    filled = fill_gaps(
        symbol="BTCUSDT",
        timeframe="1h",
        start_epoch=start_epoch,
        end_epoch=end_epoch,
        max_pages=None,
        read_gaps=lambda: [(start_epoch, end_epoch)],
        fetch_and_store=fetch_and_store,
        report_upstream_end=reported.append,
    )

    assert calls == [(end_epoch, 5), (end_epoch - 2 * HOUR_MS, 1)]
    assert filled is True
    assert reported == [end_epoch - HOUR_MS], "短页经复核确认后，最旧一根就是上游边界"


def test_a_full_page_reports_nothing_even_when_it_is_the_last_page() -> None:
    """**整页什么都不证明**：它只说明"这一页取满了、边界还没碰到"，所以不许报任何东西。

    前一条证明回调接得上，这一条证明它**有判据**——否则把"每一页都报"写进去也照样绿。
    """
    end_epoch = START + 4 * HOUR_MS
    start_epoch = end_epoch - 2 * HOUR_MS  # 缺口 3 根
    reported: list[int] = []
    calls: list[tuple[int, int]] = []

    def fetch_and_store(
        cursor: int, limit: int, page_start: int | None = None
    ) -> list[dict[str, object]]:
        del page_start
        calls.append((cursor, limit))
        return [_kline(cursor - index * HOUR_MS) for index in range(limit - 1, -1, -1)]

    filled = fill_gaps(
        symbol="BTCUSDT",
        timeframe="1h",
        start_epoch=start_epoch,
        end_epoch=end_epoch,
        max_pages=None,
        read_gaps=lambda: [(start_epoch, end_epoch)],
        fetch_and_store=fetch_and_store,
        report_upstream_end=reported.append,
    )

    assert calls == [(end_epoch, 3)], "取是真的取了——否则'没报'只是一句空话"
    assert filled is True
    assert reported == []


def test_a_short_page_download_teaches_the_upstream_boundary_and_never_loses_an_earlier_one(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """库层：边界从**下载**里学到（不额外发一趟请求），并且只增不减。

    ① 短页 → 边界落库，且**一次探测调用都没有**。这是这条路径存在的理由：往回取到某一页变短，
       那一页的最旧一根**就是**上游边界，事实早就在手里（探测只在"库里有数据但从没下到过头"
       时兜底）。
    ② 库里已有一个**更早**的事实时，更晚的答案不许把它改掉——`record_earliest_known` 只增不减，
       两个生产者（下载的副产品与探测）共用同一条 SQL（见 `storage_tables`）。

    ② 的形状是**刻意摆出来的**：真实的短页报出来的总是那根真边界，所以那半条规矩平时无从触发，
    `_FakeKlinesProvider` 的 `earliest_ms` 旋钮就是把"上游这边后来报出一个更晚的值"摆成可失败的
    东西（它对应的现实是上游修订 / 回退历史）。
    """
    now = grid_floor(START + 600 * HOUR_MS, "1h")
    provider = _FakeKlinesProvider(earliest_ms=now - 299 * HOUR_MS)
    store = MarketDataStore(tmp_path, provider, max_pages_per_request=2, auto_fill_limit=10_000)
    _freeze_now_at_next_cell(store, monkeypatch, now)

    # ① 窗口要 600 根、上游只给得出 300 根 → 那一页是短的，它的最旧一根就是上游边界。
    assert len(store.get_window("BTCUSDT", "1h", 600)) == 300
    learned = store.coverage("BTCUSDT", "1h")
    assert learned is not None
    assert learned.earliest_known_epoch == now - 299 * HOUR_MS
    assert _probe_calls(provider) == [], "这个事实是下载顺手学到的，不该再为它单发一趟请求"

    # ② 更早的事实先落在另一个键上（那是探测学来的），随后短页报出一个**更晚**的值。
    assert store.probe_earliest_known("ETHUSDT", "1h") == now - 299 * HOUR_MS
    provider.earliest_ms = now - 100 * HOUR_MS
    assert len(store.get_window("ETHUSDT", "1h", 600)) == 101

    kept = store.coverage("ETHUSDT", "1h")
    assert kept is not None
    assert kept.earliest_known_epoch == now - 299 * HOUR_MS, "更早的事实不许被更晚的答案覆盖"


def test_stopping_between_pages_keeps_the_page_already_stored(
    store: MarketDataStore, provider: _FakeKlinesProvider
) -> None:
    """`should_stop` 在**页与页之间**生效：第一页照常落库，第二页连请求都不发。

    取消就接在这个钩子上（显式下载把取消旗标传进来），所以"停"必须是页边界上的停，而且停下来时
    台账必须是自洽的。这条同时钉住三件事：

    ① 判据问在每页**开头**——问在取完之后就等于"每一段都多跑一页"；
    ② 停手时**已经取回来的那一页**（数据与记账都）在库里，不是"取了没落库"；
    ③ 返回值仍是"这次确实取到过数据"（`True`），调用方不会把一次有收获的取数读成白跑。
    """
    end_epoch = START + 3_000 * HOUR_MS
    start_epoch = end_epoch - 2_999 * HOUR_MS  # 缺口 3,000 根 = 三整页（每页 ≤1,000）
    checks = 0

    def should_stop() -> bool:
        nonlocal checks
        checks += 1
        return checks > 1  # 第一页开头继续；第二页开头收工

    filled = store.ensure_range(
        "BTCUSDT", "1h", start_epoch, end_epoch, max_pages=None, should_stop=should_stop
    )

    assert filled is True, "取到过一页就该如实返回 True"
    assert len(provider.calls) == 1, "第二页连请求都没发——判据问在每页开头"
    assert checks == 2, "取一页正好被问两次（第一页开头放行、第二页开头收工）"
    record = store.coverage("BTCUSDT", "1h")
    assert record is not None
    assert (record.covered_from, record.covered_to) == (end_epoch - 999 * HOUR_MS, end_epoch)
    assert len(store.read_window("BTCUSDT", "1h", start_epoch, end_epoch)) == 1_000, "第一页在库里"
