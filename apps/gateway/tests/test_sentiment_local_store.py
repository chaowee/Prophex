"""衍生品采集本地落库、增量补尾、离线只读回退与预热全链路测试。

验证五条业务与状态诚实性契约：
1. `1h×500` 多空比/主动买卖比与 `1h×24` 溢价 K 线：冷启动拉满底仓 -> 同小时复查 0 次上游请求 ->
   推进 2 小时仅拉小窗口增量补尾并拼齐 500 格近 20 天分位；
2. 3 路价格 K 线直接复用 `MarketDataStore` 本地已收盘窗口（0 次重复 `get_klines` 请求），严格排除未收盘热尾；
3. 溢价 K 线未收盘尾格绝不落入 `derivative_points`；
4. 网格推进后若上游抛 `BinanceClientError`，正式分析如实将该源记入 `missing_sources`，绝不拿过期本地序列冒充实时；
5. 会话只读路径在内存 60s TTL 过期、网关重启且代理离线后仍可从 `<symbol>.db` 读出快照并保留原始 `collected_at`，
   显式下载任务与自选后台预热在 `live` 态下把衍生品底仓与快照同步准备到位。
"""

from __future__ import annotations

from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path
from typing import cast

from _market_store_helpers import _kline
from market_download_helpers import (
    HOUR_MS,
    NOW_MS,
    _FakeKlinesProvider,
    _StubWatchlist,
    _wait_for_terminal,
)

from prophex_gateway.contracts.generated import (
    TIMEFRAME_MS,
    MarketDataSource,
)
from prophex_gateway.models.market_data import MarketDataDepth
from prophex_gateway.services.infra.coverage import grid_floor
from prophex_gateway.services.infra.protocols import SymbolStatusProvider
from prophex_gateway.services.infra.time_utils import epoch_ms_to_iso
from prophex_gateway.services.market.binance_client import BinanceClient, BinanceClientError
from prophex_gateway.services.market.derivatives_warmup import DerivativesWarmupService
from prophex_gateway.services.market.market_download_service import MarketDownloadService
from prophex_gateway.services.market.market_sentiment_collector import MarketSentimentCollector
from prophex_gateway.services.market.market_service import MarketService
from prophex_gateway.services.market_store.derivative_store import DerivativeDataStore
from prophex_gateway.services.market_store.store import MarketDataStore

FIVE_MIN_MS = 5 * 60 * 1000
FOUR_HOUR_MS = TIMEFRAME_MS["4h"]


def _test_grid_floor(epoch_ms: int, period: str) -> int:
    if period in TIMEFRAME_MS:
        return grid_floor(epoch_ms, period)
    return epoch_ms - (epoch_ms % FIVE_MIN_MS)


def _step_ms(period: str) -> int:
    return FIVE_MIN_MS if period == "5m" else TIMEFRAME_MS[period]


class _GridAwareBinanceFake:
    """按当前注入时钟 `now_ms()` 生成对齐真实网格的衍生品序列，并记录每次端点调用的 `(period, limit)`。"""

    def __init__(self, now_fn: Callable[[], int]) -> None:
        self._now_fn = now_fn
        self.calls: dict[str, list[tuple[str, int]]] = {}
        self.fail_sources: set[str] = set()

    def _now(self) -> int:
        return self._now_fn()

    def _record(self, endpoint: str, period: str, limit: int) -> None:
        self.calls.setdefault(endpoint, []).append((period, limit))
        if endpoint in self.fail_sources:
            raise BinanceClientError("http_503")

    def get_funding_rate_history(self, symbol: str, limit: int = 3) -> list[dict[str, str]]:
        self._record("funding", "settlement", limit)
        base = grid_floor(self._now(), "1h")
        return [
            {
                "fundingRate": f"{0.0001 + idx * 0.0001:.4f}",
                "fundingTime": str(base - (limit - 1 - idx) * 8 * HOUR_MS),
            }
            for idx in range(limit)
        ]

    def get_open_interest_stats(
        self, symbol: str, period: str = "5m", limit: int = 2
    ) -> list[dict[str, str]]:
        self._record("oi_stats", period, limit)
        step = _step_ms(period)
        base = _test_grid_floor(self._now(), period)
        return [
            {
                "sumOpenInterest": str(100 + idx * 10),
                "sumOpenInterestValue": str(1000 + idx * 200),
                "timestamp": str(base - (limit - 1 - idx) * step),
            }
            for idx in range(limit)
        ]

    def get_global_long_short_ratio(
        self, symbol: str, period: str = "5m", limit: int = 2
    ) -> list[dict[str, str]]:
        self._record("global_ratio", period, limit)
        step = _step_ms(period)
        base = _test_grid_floor(self._now(), period)
        anchor = NOW_MS - 600 * step
        return [
            {
                "longShortRatio": f"{1.0 + ((ts - anchor) // step) * 0.002:.4f}",
                "longAccount": "0.55",
                "shortAccount": "0.45",
                "timestamp": str(ts),
            }
            for idx in range(limit)
            for ts in (base - (limit - 1 - idx) * step,)
        ]

    def get_top_trader_long_short_account_ratio(
        self, symbol: str, period: str = "5m", limit: int = 2
    ) -> list[dict[str, str]]:
        self._record("top_account_ratio", period, limit)
        step = _step_ms(period)
        base = _test_grid_floor(self._now(), period)
        return [
            {
                "longShortRatio": "1.15",
                "longAccount": "0.53",
                "shortAccount": "0.47",
                "timestamp": str(base - (limit - 1 - idx) * step),
            }
            for idx in range(limit)
        ]

    def get_top_trader_long_short_position_ratio(
        self, symbol: str, period: str = "5m", limit: int = 2
    ) -> list[dict[str, str]]:
        self._record("top_position_ratio", period, limit)
        step = _step_ms(period)
        base = _test_grid_floor(self._now(), period)
        anchor = NOW_MS - 600 * step
        return [
            {
                "longShortRatio": f"{1.05 + ((ts - anchor) // step) * 0.002:.4f}",
                "longAccount": "0.56",
                "shortAccount": "0.44",
                "timestamp": str(ts),
            }
            for idx in range(limit)
            for ts in (base - (limit - 1 - idx) * step,)
        ]

    def get_taker_buy_sell_ratio(
        self, symbol: str, period: str = "5m", limit: int = 2
    ) -> list[dict[str, str]]:
        self._record("taker_ratio", period, limit)
        step = _step_ms(period)
        base = _test_grid_floor(self._now(), period) - step
        anchor = NOW_MS - 600 * step
        return [
            {
                "buySellRatio": f"{0.95 + ((ts - anchor) // step) * 0.001:.4f}",
                "buyVol": "100",
                "sellVol": "95",
                "timestamp": str(ts),
            }
            for idx in range(limit)
            for ts in (base - (limit - 1 - idx) * step,)
        ]

    def get_premium_index(self, symbol: str) -> dict[str, str]:
        self._record("premium", "live", 1)
        return {
            "markPrice": "101000",
            "indexPrice": "100950",
            "lastFundingRate": "0.0002",
            "nextFundingTime": str(grid_floor(self._now(), "1h") + 4 * HOUR_MS),
            "interestRate": "0.0001",
        }

    def get_premium_index_klines(
        self, symbol: str, interval: str = "1h", limit: int = 24
    ) -> list[dict[str, str]]:
        self._record("premium_klines", interval, limit)
        step = TIMEFRAME_MS[interval]
        current_open = grid_floor(self._now(), interval)
        return [
            {
                "open": "0.0004",
                "high": "0.0006",
                "low": "0.0002",
                "close": "0.0099" if idx == limit - 1 else f"{0.0004 + idx * 0.00001:.6f}",
                "timestamp": str(current_open - (limit - 1 - idx) * step),
            }
            for idx in range(limit)
        ]

    def get_klines(
        self,
        symbol: str,
        interval: str = "1h",
        limit: int = 240,
        *,
        start_time: datetime | None = None,
        end_time: datetime | None = None,
    ) -> list[dict[str, object]]:
        self._record("klines", interval, limit)
        step = _step_ms(interval)
        current_open = _test_grid_floor(self._now(), interval)
        return [
            {
                **_kline(current_open - (limit - 1 - idx) * step),
                "close": "99999" if idx == limit - 1 else str(100 + idx),
            }
            for idx in range(limit)
        ]


def _seed_closed_klines(store: MarketDataStore, symbol: str, now_ms: int) -> None:
    """在本地 K 线库预先铺满 1h×505、4h×4 已收盘 K 线，使 1h/4h 价格 K 线窗口完全本地命中。"""
    for timeframe, count in (("1h", 505), ("4h", 4)):
        step = TIMEFRAME_MS[timeframe]
        last_closed = grid_floor(now_ms, timeframe) - step
        first = last_closed - (count - 1) * step
        bars = [
            {
                **_kline(first + i * step),
                "close": str(100 + i),
            }
            for i in range(count)
        ]
        store.write_range(symbol, timeframe, first, last_closed, bars)


def test_hourly_series_uses_zero_http_within_same_hour_and_tail_delta_after_two_hours(
    tmp_path: Path,
) -> None:
    clock = [NOW_MS + 10 * 60_000]  # 12:10 UTC
    fake_binance = _GridAwareBinanceFake(lambda: clock[0])
    kline_provider = _FakeKlinesProvider()
    market_store = MarketDataStore(
        tmp_path / "market-data",
        kline_provider,
        max_pages_per_request=2,
        auto_fill_limit=1000,
    )
    market_store.now = lambda: clock[0]
    _seed_closed_klines(market_store, "BTCUSDT", clock[0])
    derivative_store = DerivativeDataStore(market_store.database)

    collector = MarketSentimentCollector(
        binance_client=cast(BinanceClient, fake_binance),
        log_service=None,
        market_data_store=market_store,
        derivative_store=derivative_store,
        now_ms=lambda: clock[0],
    )
    try:
        # 1) 冷启动：三条 1h×500 序列首次各拉 500 格建立底仓；1h/4h 价格 K 线完全命中 MarketDataStore，仅 5m 拉一次
        first = collector.live_sentiment_window("BTCUSDT")
        assert first.status == "complete"
        assert fake_binance.calls["klines"] == [("5m", 3)]
        assert fake_binance.calls["global_ratio"] == [("1h", 500)]
        assert fake_binance.calls["top_position_ratio"] == [("1h", 500)]
        assert ("1h", 500) in fake_binance.calls["taker_ratio"]
        assert fake_binance.calls["premium_klines"] == [("1h", 24)]
        assert first.values.global_long_short_ratio_window_percentile == "100"

        # 溢价 K 线严格不把当前未收盘格（12:00 开盘）写进 derivative_points
        stored_premium = derivative_store.read_series_tail("BTCUSDT", "premium_klines", "1h", 30)
        assert len(stored_premium) == 23
        assert stored_premium[-1][0] == grid_floor(clock[0], "1h") - HOUR_MS

        # 2) 同一小时内（12:25 UTC）内存 TTL 过期复查：1h×500 序列与 1h/4h OI 完全零请求直接读库
        fake_binance.calls.clear()
        collector._cache.clear()
        clock[0] = NOW_MS + 25 * 60_000
        _seed_closed_klines(market_store, "BTCUSDT", clock[0])

        second = collector.live_sentiment_window("BTCUSDT")
        assert second.status == "complete"
        assert "global_ratio" not in fake_binance.calls
        assert "top_position_ratio" not in fake_binance.calls
        assert ("1h", 500) not in fake_binance.calls.get("taker_ratio", [])
        assert ("1h", 2) not in fake_binance.calls.get("oi_stats", [])
        assert ("4h", 2) not in fake_binance.calls.get("oi_stats", [])
        # premium_klines 仅拉 2 格（最新收盘核验 + 当前未收盘尾格），不重拉 24 格
        assert fake_binance.calls["premium_klines"] == [("1h", 2)]

        # 3) 时钟推进 2 小时（14:15 UTC）：1h×500 序列仅拉 limit=4 增量补尾，照常算出 500 格分位
        fake_binance.calls.clear()
        collector._cache.clear()
        clock[0] = NOW_MS + 2 * HOUR_MS + 15 * 60_000
        _seed_closed_klines(market_store, "BTCUSDT", clock[0])

        third = collector.live_sentiment_window("BTCUSDT")
        assert third.status == "complete"
        assert fake_binance.calls["global_ratio"] == [("1h", 4)]
        assert fake_binance.calls["top_position_ratio"] == [("1h", 4)]
        assert ("1h", 4) in fake_binance.calls["taker_ratio"]
        assert fake_binance.calls["premium_klines"] == [("1h", 4)]
        assert len(derivative_store.read_series_tail("BTCUSDT", "global_ratio", "1h", 500)) == 500
        assert third.values.global_long_short_ratio_window_percentile == "100"
    finally:
        market_store.close()


def test_forming_kline_tail_excluded_when_reading_price_klines_from_market_store(
    tmp_path: Path,
) -> None:
    clock = [NOW_MS + 2 * 60_000]  # 12:02 UTC
    fake_binance = _GridAwareBinanceFake(lambda: clock[0])
    market_store = MarketDataStore(
        tmp_path / "market-data",
        _FakeKlinesProvider(),
        max_pages_per_request=2,
        auto_fill_limit=1000,
    )
    market_store.now = lambda: clock[0]
    _seed_closed_klines(market_store, "BTCUSDT", clock[0])
    forming_1h_ts = epoch_ms_to_iso(grid_floor(clock[0], "1h"))
    market_store.apply_realtime_kline(
        "BTCUSDT",
        "1h",
        {
            "ts": forming_1h_ts,
            "open": "604",
            "high": "99999",
            "low": "604",
            "close": "99999",
            "volume": "1",
        },
        closed=False,
    )
    collector = MarketSentimentCollector(
        binance_client=cast(BinanceClient, fake_binance),
        log_service=None,
        market_data_store=market_store,
        derivative_store=DerivativeDataStore(market_store.database),
        now_ms=lambda: clock[0],
    )
    try:
        result = collector.live_sentiment_window("BTCUSDT")
        assert result.values.price_change_horizons["5m"] == "+1.00%"
        assert result.values.price_change_horizons["1h"] == "+0.17%"

        fake_binance.calls.clear()
        collector._cache.clear()
        clock[0] = NOW_MS + 4 * 60_000
        collector.live_sentiment_window("BTCUSDT")
        assert "klines" not in fake_binance.calls
    finally:
        market_store.close()


def test_live_collection_marks_stale_series_missing_when_upstream_delta_fails(
    tmp_path: Path,
) -> None:
    clock = [NOW_MS + 5 * 60_000]
    fake_binance = _GridAwareBinanceFake(lambda: clock[0])
    market_store = MarketDataStore(
        tmp_path / "market-data",
        _FakeKlinesProvider(),
        max_pages_per_request=2,
        auto_fill_limit=1000,
    )
    market_store.now = lambda: clock[0]
    _seed_closed_klines(market_store, "BTCUSDT", clock[0])
    derivative_store = DerivativeDataStore(market_store.database)
    collector = MarketSentimentCollector(
        binance_client=cast(BinanceClient, fake_binance),
        log_service=None,
        market_data_store=market_store,
        derivative_store=derivative_store,
        now_ms=lambda: clock[0],
    )
    try:
        initial = collector.live_sentiment_window("BTCUSDT")
        assert initial.status == "complete"

        # 推进 1 小时进入新网格，但上游 global_ratio 503：必须记入 missing_sources，不拿旧分布冒充当刻
        collector._cache.clear()
        clock[0] = NOW_MS + HOUR_MS + 5 * 60_000
        _seed_closed_klines(market_store, "BTCUSDT", clock[0])
        fake_binance.fail_sources.add("global_ratio")

        degraded = collector.live_sentiment_window("BTCUSDT")
        assert degraded.status == "partial"
        assert "global_ratio" in degraded.missing_sources
    finally:
        market_store.close()


def test_cached_derivatives_survives_restart_and_offline_proxy_with_true_collected_at(
    tmp_path: Path,
) -> None:
    collected_ms = NOW_MS + 12 * 60_000
    expected_collected_at = datetime.fromtimestamp(collected_ms / 1000, tz=UTC)
    fake_binance = _GridAwareBinanceFake(lambda: collected_ms)
    db_dir = tmp_path / "market-data"

    market_store_1 = MarketDataStore(
        db_dir,
        _FakeKlinesProvider(),
        max_pages_per_request=2,
        auto_fill_limit=1000,
    )
    market_store_1.now = lambda: collected_ms
    _seed_closed_klines(market_store_1, "BTCUSDT", collected_ms)
    collector_1 = MarketSentimentCollector(
        binance_client=cast(BinanceClient, fake_binance),
        log_service=None,
        market_data_store=market_store_1,
        derivative_store=DerivativeDataStore(market_store_1.database),
        now_ms=lambda: collected_ms,
    )
    live_res = collector_1.live_sentiment_window("BTCUSDT")
    assert live_res.collected_at == expected_collected_at
    in_mem = collector_1.cached_derivatives_snapshot("BTCUSDT")
    assert in_mem is not None
    assert in_mem.data_source == "sentiment_cache"
    assert in_mem.context.collected_at == expected_collected_at
    market_store_1.close()

    # 模拟网关重启 + Clash 关闭（binance_client=None，内存缓存全空）
    market_store_2 = MarketDataStore(
        db_dir,
        _FakeKlinesProvider(),
        max_pages_per_request=2,
        auto_fill_limit=1000,
    )
    restarted_service = MarketService(
        task_service=cast(SymbolStatusProvider, object()),
        binance_client=None,
        market_data_store=market_store_2,
        derivative_store=DerivativeDataStore(market_store_2.database),
    )
    try:
        persisted = restarted_service.cached_derivatives_context("BTCUSDT")
        assert persisted is not None
        assert persisted.data_source == "market_store"
        assert persisted.context.collected_at == expected_collected_at
        assert persisted.context.funding_rate == live_res.values.funding_rate

        # 从未采集过的交易对仍返回 None，且不创建 ETHUSDT.db
        assert restarted_service.cached_derivatives_context("ETHUSDT") is None
        assert not (db_dir / "ETHUSDT.db").exists()
    finally:
        restarted_service.shutdown()


def test_download_job_and_watchlist_warmup_populate_derivatives_store(tmp_path: Path) -> None:
    clock = [NOW_MS + 5 * 60_000]
    fake_binance = _GridAwareBinanceFake(lambda: clock[0])
    kline_provider = _FakeKlinesProvider()
    market_store = MarketDataStore(
        tmp_path / "market-data",
        kline_provider,
        max_pages_per_request=2,
        auto_fill_limit=1000,
    )
    market_store.now = lambda: clock[0]
    derivative_store = DerivativeDataStore(market_store.database)
    market_service = MarketService(
        task_service=cast(SymbolStatusProvider, object()),
        binance_client=cast(BinanceClient, fake_binance),
        market_data_store=market_store,
        derivative_store=derivative_store,
    )
    source_state: list[MarketDataSource] = ["live"]
    backed_off = [False]
    warmup = DerivativesWarmupService(
        watchlist_symbols=lambda: ["BTCUSDT", "ETHUSDT"],
        warm_symbol_fn=market_service.warm_derivatives,
        market_source_state=lambda: source_state[0],
        is_backed_off=lambda: backed_off[0],
        pace_seconds=0.0,
        initial_delay_seconds=0.0,
    )
    download = MarketDownloadService(
        market_store,
        _StubWatchlist(["BTCUSDT", "ETHUSDT"]),
        market_source_state=lambda: source_state[0],
        derivatives_warmer=warmup.warm_symbol,
        pace_seconds=0.0,
        now=lambda: clock[0],
    )
    try:
        # 1) 显式下载 BTCUSDT 1h K 线：任务进入 done 时，BTCUSDT.db 内衍生品快照与 500 格分布已同步就绪
        job = download.start_download(["BTCUSDT"], ["1h"], MarketDataDepth(bars=10))
        finished = _wait_for_terminal(download, job.job_id)
        assert finished.status == "done"
        btc_snapshot = derivative_store.read_snapshot("BTCUSDT")
        assert btc_snapshot is not None
        assert len(derivative_store.read_series_tail("BTCUSDT", "global_ratio", "1h", 500)) == 500

        # 2) 非 live 或退避态下后台自选预热严格跳过（ETHUSDT 仍未落库）
        source_state[0] = "cached"
        assert warmup.warm_watchlist_once() == 0
        assert derivative_store.read_snapshot("ETHUSDT") is None

        source_state[0] = "live"
        backed_off[0] = True
        assert warmup.warm_watchlist_once() == 0
        assert derivative_store.read_snapshot("ETHUSDT") is None

        # 3) 恢复 live 且无退避：自选列表预热将 ETHUSDT 也补齐落库
        backed_off[0] = False
        assert warmup.warm_watchlist_once() == 2
        assert derivative_store.read_snapshot("ETHUSDT") is not None
    finally:
        download.shutdown()
        warmup.shutdown()
        market_service.shutdown()
