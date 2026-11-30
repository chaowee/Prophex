"""Binance 全局冷却、可等待节流、时钟快漂保护与本地行情库删库安全回归测试（Wave 2）。"""

from __future__ import annotations

import json
import sqlite3
from datetime import UTC, datetime
from pathlib import Path
from unittest.mock import Mock

import httpx
import pytest
from market_download_helpers import NOW_MS, _FakeKlinesProvider, _StubWatchlist, live_market_source

from prophex_gateway.services.infra.proxy import ProxyResolver, ProxyRuntime
from prophex_gateway.services.market.binance_client import BinanceClient, BinanceClientError
from prophex_gateway.services.market.market_download_service import MarketDownloadService
from prophex_gateway.services.market.market_service import MarketService
from prophex_gateway.services.market.request_budget import (
    BinanceRequestBudget,
    FuturesDataWindowBudget,
    background_budget_pacing,
)
from prophex_gateway.services.market_store.store import MarketDataStore
from prophex_gateway.services.market_store.store_support import StoreFileBusyError


class _FakeClock:
    def __init__(self, initial: float = 100.0) -> None:
        self.now = initial
        self.slept: list[float] = []

    def __call__(self) -> float:
        return self.now

    def sleep(self, seconds: float) -> None:
        self.slept.append(seconds)
        self.now += seconds


def test_background_pacing_completes_50_pages_and_preserves_foreground_ticker_reserve() -> None:
    clock = _FakeClock()
    budget = BinanceRequestBudget(
        per_minute=600,
        burst=120,
        clock=clock,
        sleeper=clock.sleep,
    )
    kline_row = [[1748736000000, "100", "101", "99", "100.5", "10", 1748739599999]]

    def handler(request: httpx.Request) -> httpx.Response:
        if "/ticker/24hr" in str(request.url):
            return httpx.Response(
                200,
                content=json.dumps(
                    [
                        {
                            "symbol": "BTCUSDT",
                            "lastPrice": "100.5",
                            "priceChangePercent": "1.0",
                            "volume": "100",
                            "quoteVolume": "10050",
                            "count": "50",
                        }
                    ]
                ).encode(),
            )
        return httpx.Response(200, content=json.dumps(kline_row).encode())

    client = BinanceClient(
        request_budget=budget,
        client_factory=lambda: httpx.Client(transport=httpx.MockTransport(handler)),
    )
    try:
        with background_budget_pacing():
            for _page in range(50):
                rows = client.get_klines("BTCUSDT", interval="1h", limit=1000)
                assert len(rows) == 1
        # 50 页之后（无额外时间流逝），桶内仍留有 45 预留权重供前台突发快照使用
        tickers = client.get_ticker_24h()
        assert tickers["BTCUSDT"]["price"] == "100.5"
        assert len(clock.slept) > 0
    finally:
        client.shutdown()


def test_rate_limit_on_any_channel_activates_global_egress_cooldown_until_proxy_changes() -> None:
    proxies: dict[str, str] = {}
    proxy_runtime = ProxyRuntime(ProxyResolver(getproxies=lambda: proxies))
    upstream_calls = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal upstream_calls
        upstream_calls += 1
        if upstream_calls == 1:
            return httpx.Response(429, headers={"Retry-After": "60"}, text="{}", request=request)
        return httpx.Response(
            200,
            content=json.dumps(
                {
                    "symbols": [
                        {
                            "symbol": "BTCUSDT",
                            "status": "TRADING",
                            "quoteAsset": "USDT",
                            "contractType": "PERPETUAL",
                            "baseAsset": "BTC",
                            "pricePrecision": 2,
                            "quantityPrecision": 3,
                        }
                    ]
                }
            ).encode(),
            request=request,
        )

    client = BinanceClient(
        proxy_runtime=proxy_runtime,
        client_factory=lambda: httpx.Client(transport=httpx.MockTransport(handler)),
    )
    market_service = MarketService(Mock(get_symbol_status=lambda _s: None), binance_client=client)
    try:
        # K 线通道收到 429 后，MarketService 与后续客户端调用立即感知同出口冷却，不再轰炸上游
        with pytest.raises(BinanceClientError) as exc_info:
            client.get_klines("BTCUSDT", interval="1h", limit=100)
        assert exc_info.value.code == "http_429"
        assert upstream_calls == 1
        assert market_service.refresh_backoff_retry_after() is not None

        with pytest.raises(BinanceClientError) as blocked:
            client.get_usdtm_symbols()
        assert blocked.value.code == "http_429"
        assert upstream_calls == 1

        # 用户切换系统代理出口后，新出口立即放行
        proxies["https"] = "http://127.0.0.1:7890"
        proxy_runtime.refresh()
        assert market_service.refresh_backoff_retry_after() is None
        symbols = client.get_usdtm_symbols()
        assert len(symbols) == 1
        assert upstream_calls == 2
    finally:
        client.shutdown()


def test_used_weight_header_reconciliation_and_futures_data_window_budget() -> None:
    clock = _FakeClock()
    budget = BinanceRequestBudget(per_minute=600, burst=120, clock=clock, sleeper=clock.sleep)
    futures_budget = FuturesDataWindowBudget(
        max_requests=2, window_seconds=300.0, clock=clock, sleeper=clock.sleep
    )

    def handler(request: httpx.Request) -> httpx.Response:
        if "/premiumIndexKlines" in str(request.url):
            # 模拟同 IP 其它客户端已消耗 2398/2400，仅剩 2 权重
            return httpx.Response(
                200,
                headers={"X-MBX-USED-WEIGHT-1M": "2398"},
                content=json.dumps(
                    [[1748736000000, "0.0001", "0.0002", "0.0000", "0.0001"]]
                ).encode(),
            )
        return httpx.Response(
            200,
            content=json.dumps(
                [{"sumOpenInterest": "100", "sumOpenInterestValue": "1000", "timestamp": "1"}]
            ).encode(),
        )

    client = BinanceClient(
        request_budget=budget,
        futures_data_budget=futures_budget,
        client_factory=lambda: httpx.Client(transport=httpx.MockTransport(handler)),
    )
    try:
        assert BinanceClient._request_weight("/fapi/v1/premiumIndexKlines", {"limit": "500"}) == 5
        rows = client.get_premium_index_klines("BTCUSDT", interval="1h", limit=500)
        assert len(rows) == 1
        # 余量已被校准至 2，此时前台请求全量 ticker (weight=40) 立即本地拦截而非撞上游 418
        with pytest.raises(BinanceClientError) as weight_err:
            client.get_ticker_24h()
        assert weight_err.value.code == "local_rate_budget_exhausted"

        # 推进时间恢复常规权重后，验证 /futures/data/* 5 分钟独立滑窗上限
        clock.now += 60.0
        assert len(client.get_open_interest_stats("BTCUSDT")) == 1
        assert len(client.get_open_interest_stats("BTCUSDT")) == 1
        with pytest.raises(BinanceClientError) as fd_err:
            client.get_open_interest_stats("BTCUSDT")
        assert fd_err.value.code == "local_rate_budget_exhausted"
        assert fd_err.value.detail == "futures_data_5m"
    finally:
        client.shutdown()


def test_get_klines_filters_unclosed_tail_bar_when_local_clock_leads_server_date() -> None:
    t_10_00 = int(datetime(2026, 6, 1, 10, 0, tzinfo=UTC).timestamp() * 1000)
    t_11_00 = int(datetime(2026, 6, 1, 11, 0, tzinfo=UTC).timestamp() * 1000)
    t_12_00 = int(datetime(2026, 6, 1, 12, 0, tzinfo=UTC).timestamp() * 1000)
    closed_bar = [
        t_10_00,
        "100",
        "102",
        "99",
        "101",
        "50",
        t_11_00 - 1,
    ]
    unclosed_bar = [
        t_11_00,
        "101",
        "105",
        "100",
        "104",
        "12",
        t_12_00 - 1,
    ]
    # 上游真实时间仅到 11:59:56 GMT（本机时钟快了数秒提前索要 11:00 已收盘 K 线）
    client = BinanceClient(
        client_factory=lambda: httpx.Client(
            transport=httpx.MockTransport(
                lambda _req: httpx.Response(
                    200,
                    headers={"Date": "Mon, 01 Jun 2026 11:59:56 GMT"},
                    content=json.dumps([closed_bar, unclosed_bar]).encode(),
                )
            )
        )
    )
    try:
        rows = client.get_klines(
            "BTCUSDT",
            interval="1h",
            limit=2,
            end_time=datetime(2026, 6, 1, 11, 0, tzinfo=UTC),
        )
        assert len(rows) == 1
        assert rows[0]["close"] == "101"
    finally:
        client.shutdown()


def test_delete_store_preserves_wal_and_shm_when_main_db_is_busy(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    store = MarketDataStore(
        tmp_path / "market-data",
        _FakeKlinesProvider(),
        max_pages_per_request=2,
        auto_fill_limit=10,
    )
    root = store._database_dir
    root.mkdir(parents=True, exist_ok=True)
    main = root / "BTCUSDT.db"
    wal = root / "BTCUSDT.db-wal"
    shm = root / "BTCUSDT.db-shm"
    main.write_bytes(b"main-db")
    wal.write_bytes(b"uncheckpointed-wal-frames")
    shm.write_bytes(b"shm-index")

    original_unlink = Path.unlink

    def busy_main_unlink(path: Path, missing_ok: bool = False) -> None:
        if path == main:
            raise PermissionError("WinError 32: BTCUSDT.db is locked")
        original_unlink(path, missing_ok=missing_ok)

    monkeypatch.setattr(Path, "unlink", busy_main_unlink)
    try:
        with pytest.raises(StoreFileBusyError):
            store.delete_store("BTCUSDT")
        assert main.exists()
        assert wal.read_bytes() == b"uncheckpointed-wal-frames"
        assert shm.read_bytes() == b"shm-index"
    finally:
        store.close()


def test_download_coverage_batches_all_timeframes_in_single_read_per_symbol(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    provider = _FakeKlinesProvider()
    store = MarketDataStore(
        tmp_path / "market-data", provider, max_pages_per_request=2, auto_fill_limit=10
    )
    store.now = lambda: NOW_MS
    store.write_range(
        "BTCUSDT",
        "1h",
        NOW_MS - 3_600_000,
        NOW_MS - 3_600_000,
        provider.get_klines(
            "BTCUSDT", "1h", 1, end_time=datetime.fromtimestamp((NOW_MS - 3_600_000) / 1000, tz=UTC)
        ),
    )
    store.close()  # 清空写连接池，迫使只读查询走 read_session -> connect_if_exists

    open_calls = 0
    original_connect = store.database.connect_if_exists

    def counting_connect(symbol: str) -> sqlite3.Connection | None:
        nonlocal open_calls
        open_calls += 1
        return original_connect(symbol)

    monkeypatch.setattr(store.database, "connect_if_exists", counting_connect)
    service = MarketDownloadService(
        store,
        _StubWatchlist(["BTCUSDT", "ETHUSDT"]),
        market_source_state=live_market_source,
        now=lambda: NOW_MS,
    )
    try:
        cov = service.coverage()
        assert len(cov) == 2
        # BTCUSDT 打开 1 次（非 22 次），ETHUSDT 文件不存在早退 1 次：总计仅 2 次！
        assert open_calls == 2
    finally:
        service.shutdown()
        store.close()
