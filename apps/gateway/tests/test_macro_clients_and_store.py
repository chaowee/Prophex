"""免费公开宏观/期权客户端与 MacroService 独立容错隔离测试（100% 离线）。"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from pathlib import Path

import httpx
import pytest

from prophex_gateway.models.research import DeribitOptionWallSnapshot, OptionStrikeWall
from prophex_gateway.services.infra.http_client_pool import HttpClientPool
from prophex_gateway.services.macro.macro_clients import (
    DeribitPublicClient,
    FredCsvClient,
    MacroUpstreamError,
    StooqCsvClient,
    YahooChartClient,
    parse_stooq_csv,
)
from prophex_gateway.services.macro.macro_service import MacroService
from prophex_gateway.services.macro.macro_store import MacroDataStore


def _make_mock_pool(handler: httpx.MockTransport) -> HttpClientPool:
    return HttpClientPool(lambda: httpx.Client(transport=handler))


def test_fred_and_yahoo_parsers_skip_missing_and_detect_451() -> None:
    fred_csv = "DATE,DGS10\n2026-01-01,.\n2026-01-02,4.25\n2026-01-03,4.31\n"
    yahoo_json = {
        "chart": {
            "result": [
                {
                    "timestamp": [
                        int(datetime(2026, 1, 2, 16, 0, tzinfo=UTC).timestamp()),
                        int(datetime(2026, 1, 3, 16, 0, tzinfo=UTC).timestamp()),
                        int(datetime(2026, 1, 4, 16, 0, tzinfo=UTC).timestamp()),
                    ],
                    "indicators": {
                        "quote": [
                            {
                                "close": [104.5, None, 103.0],
                            }
                        ]
                    },
                }
            ],
            "error": None,
        }
    }

    fred = FredCsvClient(
        pool=_make_mock_pool(httpx.MockTransport(lambda req: httpx.Response(200, text=fred_csv)))
    )
    yahoo = YahooChartClient(
        pool=_make_mock_pool(httpx.MockTransport(lambda req: httpx.Response(200, json=yahoo_json)))
    )
    deribit = DeribitPublicClient(
        pool=_make_mock_pool(
            httpx.MockTransport(lambda req: httpx.Response(451, text="Restricted in US"))
        )
    )
    try:
        assert fred.fetch_series("DGS10") == [("2026-01-02", 4.25), ("2026-01-03", 4.31)]
        assert yahoo.fetch_daily_close("^GSPC") == [("2026-01-02", 104.5), ("2026-01-04", 103.0)]

        with pytest.raises(MacroUpstreamError) as exc_info:
            deribit.fetch_option_wall("BTC")
        assert exc_info.value.health == "region_restricted"
        assert exc_info.value.code == "http_451"
    finally:
        fred.close()
        yahoo.close()
        deribit.close()


def test_deribit_option_wall_aggregates_call_put_strikes_and_expiries() -> None:
    payload = {
        "result": [
            {
                "instrument_name": "BTC-27JUN26-60000-P",
                "open_interest": 1200.0,
                "mark_iv": 55.0,
                "underlying_price": 68000.0,
            },
            {
                "instrument_name": "BTC-27JUN26-80000-C",
                "open_interest": 1800.0,
                "mark_iv": 60.0,
                "underlying_price": 68000.0,
            },
            {
                "instrument_name": "BTC-27JUN26-60000-C",
                "open_interest": 200.0,
                "mark_iv": 58.0,
                "underlying_price": 68000.0,
            },
        ]
    }
    client = DeribitPublicClient(
        pool=_make_mock_pool(httpx.MockTransport(lambda req: httpx.Response(200, json=payload)))
    )
    try:
        snap = client.fetch_option_wall("BTC")
        assert snap.status == "ok"
        assert snap.total_call_oi == 2000.0
        assert snap.total_put_oi == 1200.0
        assert snap.put_call_ratio == 0.6
        assert snap.top_put_strikes[0].strike == 60000.0
        assert snap.top_call_strikes[0].strike == 80000.0
        assert snap.major_expiries[0].expiry_date == "2026-06-27"
    finally:
        client.close()


class _FakeFred:
    def __init__(self, series: dict[str, list[tuple[str, float]]]) -> None:
        self._series = series

    def fetch_series(
        self, series_id: str, *, start_date: str | None = None
    ) -> list[tuple[str, float]]:
        return list(self._series.get(series_id, []))

    def close(self) -> None:
        return None


class _FakeYahoo:
    def __init__(
        self,
        series: dict[str, list[tuple[str, float]]],
        *,
        fail_all: bool = False,
        fail_health: str = "error",
    ) -> None:
        self._series = series
        self._fail_all = fail_all
        self._fail_health = fail_health

    def fetch_daily_close(
        self, ticker: str, *, range_window: str = "2y"
    ) -> list[tuple[str, float]]:
        if self._fail_all:
            if self._fail_health == "rate_limited":
                raise MacroUpstreamError("rate_limited", "http_429", "Yahoo rate limited")
            raise MacroUpstreamError("error", "http_502", "Yahoo upstream down")
        return list(self._series.get(ticker, []))

    def close(self) -> None:
        return None


class _FakeStooq:
    def __init__(
        self,
        series: dict[str, list[tuple[str, float]]] | None = None,
        *,
        fail_limit_after: int | None = None,
    ) -> None:
        self._series = series or {}
        self._fail_limit_after = fail_limit_after
        self.calls: list[str] = []

    def fetch_daily_close(self, symbol: str) -> list[tuple[str, float]]:
        self.calls.append(symbol)
        if self._fail_limit_after is not None and len(self.calls) > self._fail_limit_after:
            raise MacroUpstreamError("rate_limited", "stooq_daily_limit", "Daily hits limit")
        return list(self._series.get(symbol, []))

    def close(self) -> None:
        return None


class _RegionBlockedDeribit:
    def __init__(self, *, blocked: bool = True) -> None:
        self.blocked = blocked
        self.calls = 0

    def fetch_option_wall(self, currency: str = "BTC") -> DeribitOptionWallSnapshot:
        self.calls += 1
        if self.blocked:
            raise MacroUpstreamError("region_restricted", "http_451", "US node blocked")
        return DeribitOptionWallSnapshot(
            currency=currency,
            status="ok",
            captured_at=datetime(2026, 6, 1, tzinfo=UTC),
            total_call_oi=5000.0,
            total_put_oi=4000.0,
            put_call_ratio=0.8,
            top_put_strikes=[
                OptionStrikeWall(strike=60000.0, call_oi=0.0, put_oi=4000.0, total_oi=4000.0)
            ],
        )

    def close(self) -> None:
        return None


def test_macro_service_isolates_deribit_451_and_computes_correlations_and_credit_stress(
    tmp_path: Path,
) -> None:
    store = MacroDataStore(tmp_path / "macro-data.db")
    store.initialize()
    base_day = datetime(2025, 11, 1, tzinfo=UTC)
    dates = [(base_day + timedelta(days=i)).strftime("%Y-%m-%d") for i in range(160)]

    fred_series = {
        "DFII10": [(d, 1.8 + 0.002 * i) for i, d in enumerate(dates)],
        "DGS10": [(d, 4.1 + 0.002 * i) for i, d in enumerate(dates)],
        "BAMLH0A0HYM2": [
            (d, 3.0 if i < 140 else 5.2 + 0.05 * (i - 140)) for i, d in enumerate(dates)
        ],
        "VIXCLS": [(d, 16.0 if i < 140 else 28.0) for i, d in enumerate(dates)],
        "DTWEXBGS": [(d, 102.0 + 0.01 * i) for i, d in enumerate(dates)],
    }
    spx_pts: list[tuple[str, float]] = []
    qqq_pts: list[tuple[str, float]] = []
    xau_pts: list[tuple[str, float]] = []
    btc_candles: list[dict[str, object]] = []
    for i, d in enumerate(dates):
        wave = (1 if i % 2 == 0 else -1) * (0.015 if i >= 135 else 0.002)
        spx_val = 5000.0 * (1.0 + 0.001 * i + wave)
        qqq_val = 420.0 * (1.0 + 0.001 * i + wave)
        xau_val = 2600.0 * (1.0 + 0.0005 * i + wave)
        btc_val = 65000.0 * (1.0 + 0.001 * i + (wave * 2.0 if i >= 135 else -wave))
        spx_pts.append((d, round(spx_val, 2)))
        qqq_pts.append((d, round(qqq_val, 2)))
        xau_pts.append((d, round(xau_val, 2)))
        btc_candles.append({"ts": f"{d}T00:00:00+00:00", "close": f"{btc_val:.2f}"})

    deribit_fake = _RegionBlockedDeribit(blocked=True)
    egress = ["us-node-1"]
    now_box = [datetime(2026, 6, 1, 12, 0, tzinfo=UTC)]
    service = MacroService(
        store,
        egress_fingerprint_fn=lambda: egress[0],
        fred_client=_FakeFred(fred_series),
        yahoo_client=_FakeYahoo({"^GSPC": spx_pts, "^NDX": qqq_pts, "GC=F": xau_pts}),
        stooq_client=_FakeStooq(),
        deribit_client=deribit_fake,
        now_fn=lambda: now_box[0],
        yahoo_pace_seconds=0.0,
    )
    try:
        progress_events: list[tuple[str, str, str | None]] = []
        statuses = service.sync_sources(
            force=False,
            progress=lambda src, st, detail, _code: progress_events.append((src, st, detail)),
        )
        by_source = {s.source: s for s in statuses}
        assert by_source["fred"].health == "ok"
        assert by_source["yahoo"].health == "ok"
        assert by_source["deribit"].health == "region_restricted"
        assert deribit_fake.calls == 1
        assert ("fred", "ok", "FRED 5/11") in progress_events
        assert ("yahoo", "ok", "YAHOO 3/8") in progress_events
        assert any(src == "deribit" and st == "error" for src, st, _ in progress_events)

        # 同一出口冷却期内不重复撞 Deribit
        service.sync_sources(sources=["deribit"], force=False)
        assert deribit_fake.calls == 1

        # 切换出口节点后冷却自动失效，立刻重新探测并成功
        egress[0] = "sg-node-2"
        deribit_fake.blocked = False
        statuses_after = service.sync_sources(sources=["deribit"], force=False)
        assert {s.source: s for s in statuses_after}["deribit"].health == "ok"
        assert deribit_fake.calls == 2

        # 0-network 读取宏观体制快照（中英文双语标签严格隔离）
        snap = service.get_cached_regime_snapshot(btc_daily_candles=btc_candles, language="zh-CN")
        assert snap.pressure == "credit_stress"
        assert snap.regime == "cross_asset_drain"
        assert len(snap.metrics) == 5
        assert any(m.series_id == "DFII10" and m.label == "美债 10Y 实际利率" for m in snap.metrics)
        assert any(
            c.asset_id == "^GSPC" and c.label == "标普 500" and (c.corr_recent_20d or 0.0) > 0.7
            for c in snap.correlations
        )

        snap_en = service.get_cached_regime_snapshot(
            btc_daily_candles=btc_candles, language="en-US"
        )
        assert any(
            m.series_id == "DFII10" and m.label == "US 10Y TIPS Real Yield" for m in snap_en.metrics
        )
        assert any(c.asset_id == "^GSPC" and c.label == "S&P 500" for c in snap_en.correlations)
    finally:
        service.close()


def test_yahoo_sync_falls_back_to_fred_for_core_equity_benchmarks(tmp_path: Path) -> None:
    store = MacroDataStore(tmp_path / "macro-fallback.db")
    store.initialize()
    base = datetime(2025, 11, 1, tzinfo=UTC)
    dates = [(base + timedelta(days=i)).strftime("%Y-%m-%d") for i in range(40)]
    fred_series = {
        "NASDAQ100": [(d, 20000.0 + 10.0 * i) for i, d in enumerate(dates)],
        "SP500": [(d, 5800.0 + 2.0 * i) for i, d in enumerate(dates)],
    }
    service = MacroService(
        store,
        fred_client=_FakeFred(fred_series),
        yahoo_client=_FakeYahoo({}, fail_all=True),
        stooq_client=_FakeStooq(),
        deribit_client=_RegionBlockedDeribit(blocked=True),
        now_fn=lambda: datetime(2026, 6, 1, tzinfo=UTC),
        yahoo_pace_seconds=0.0,
    )
    try:
        statuses = service.sync_sources(sources=["yahoo"], force=True)
        assert {s.source: s for s in statuses}["yahoo"].health == "ok"
        assert len(store.read_series(source="yahoo", series_id="^NDX")) == 40
        assert len(store.read_series(source="yahoo", series_id="^GSPC")) == 40
    finally:
        service.close()


def test_fred_net_liquidity_unit_conversion_and_t10y2y_spread(tmp_path: Path) -> None:
    store = MacroDataStore(tmp_path / "macro-netliq.db")
    store.initialize()
    base = datetime(2025, 6, 4, tzinfo=UTC)
    weekly_dates = [(base + timedelta(days=7 * i)).strftime("%Y-%m-%d") for i in range(20)]
    daily_dates = [(base + timedelta(days=i)).strftime("%Y-%m-%d") for i in range(140)]

    # WALCL=6,800,000M (6.8T), WTREGEN=700,000M (0.7T), RRPONTSYD=100B (0.1T) => 6.000 T USD
    fred_series = {
        "T10Y2Y": [(d, 0.35 + 0.001 * i) for i, d in enumerate(daily_dates)],
        "WALCL": [(d, 6_700_000.0 + 5_000.0 * i) for i, d in enumerate(weekly_dates)],
        "WTREGEN": [(d, 700_000.0) for d in weekly_dates],
        "RRPONTSYD": [(d, 100.0) for d in daily_dates],
    }
    service = MacroService(
        store,
        fred_client=_FakeFred(fred_series),
        yahoo_client=_FakeYahoo({}),
        stooq_client=_FakeStooq(),
        deribit_client=_RegionBlockedDeribit(blocked=True),
        now_fn=lambda: datetime(2026, 6, 1, tzinfo=UTC),
        yahoo_pace_seconds=0.0,
    )
    try:
        service.sync_sources(sources=["fred"], force=True)
        snap = service.get_cached_regime_snapshot(language="zh-CN")
        by_id = {m.series_id: m for m in snap.metrics}
        assert "FED_NET_LIQ" in by_id
        assert "T10Y2Y" in by_id
        nl = by_id["FED_NET_LIQ"]
        assert nl.label == "美联储净流动性"
        assert nl.unit == "万亿美元"
        # 最新一周 i=19: (6,795,000 - 700,000 - 100,000) / 1,000,000 = 5.995 万亿美元
        assert nl.value == "5.995"
        assert nl.change_20d == "+0.020"
        assert nl.percentile_252d == 100.0
        # 原始三件套不重复刷屏到前端指标列表
        assert "WALCL" not in by_id and "WTREGEN" not in by_id and "RRPONTSYD" not in by_id

        snap_en = service.get_cached_regime_snapshot(language="en-US")
        nl_en = {m.series_id: m for m in snap_en.metrics}["FED_NET_LIQ"]
        assert nl_en.label == "Fed Net Liquidity"
        assert nl_en.unit == "T USD"
    finally:
        service.close()


def test_yahoo_chart_client_fails_over_from_query1_to_query2_on_429() -> None:
    hosts: list[str] = []
    yahoo_json = {
        "chart": {
            "result": [
                {
                    "timestamp": [int(datetime(2026, 1, 2, 16, 0, tzinfo=UTC).timestamp())],
                    "indicators": {"quote": [{"close": [21000.5]}]},
                }
            ],
            "error": None,
        }
    }

    def handler(request: httpx.Request) -> httpx.Response:
        hosts.append(request.url.host)
        if request.url.host == "query1.finance.yahoo.com":
            return httpx.Response(429, text="Edge: Too Many Requests")
        return httpx.Response(200, json=yahoo_json)

    client = YahooChartClient(pool=_make_mock_pool(httpx.MockTransport(handler)))
    try:
        assert client.fetch_daily_close("^NDX") == [("2026-01-02", 21000.5)]
        assert hosts == ["query1.finance.yahoo.com", "query2.finance.yahoo.com"]
    finally:
        client.close()


def test_stooq_csv_parser_and_client_detect_daily_hits_limit() -> None:
    csv_body = (
        "Date,Open,High,Low,Close,Volume\n"
        "2026-01-02,2600,2620,2590,2615.5,1000\n"
        "2026-01-03,2615,2630,2600,2625.25,1100\n"
    )
    assert parse_stooq_csv(csv_body) == [("2026-01-02", 2615.5), ("2026-01-03", 2625.25)]

    client = StooqCsvClient(
        pool=_make_mock_pool(
            httpx.MockTransport(
                lambda req: httpx.Response(200, text="Exceeded the daily hits limit")
            )
        )
    )
    try:
        with pytest.raises(MacroUpstreamError) as exc_info:
            client.fetch_daily_close("xauusd")
        assert exc_info.value.health == "rate_limited"
        assert exc_info.value.code == "stooq_daily_limit"
    finally:
        client.close()


def test_yahoo_rate_limit_falls_back_to_fred_and_stooq_with_limit_circuit_breaker(
    tmp_path: Path,
) -> None:
    store = MacroDataStore(tmp_path / "macro-stooq-fallback.db")
    store.initialize()
    base = datetime(2026, 4, 1, tzinfo=UTC)
    dates = [(base + timedelta(days=i)).strftime("%Y-%m-%d") for i in range(30)]
    fred_series = {
        "NASDAQ100": [(d, 20000.0 + i) for i, d in enumerate(dates)],
        "SP500": [(d, 5800.0 + i) for i, d in enumerate(dates)],
    }
    stooq_fake = _FakeStooq(
        {"xauusd": [(d, 2700.0 + i) for i, d in enumerate(dates)]},
        fail_limit_after=1,
    )
    service = MacroService(
        store,
        fred_client=_FakeFred(fred_series),
        yahoo_client=_FakeYahoo({}, fail_all=True, fail_health="rate_limited"),
        stooq_client=stooq_fake,
        deribit_client=_RegionBlockedDeribit(blocked=True),
        now_fn=lambda: datetime(2026, 6, 1, tzinfo=UTC),
        yahoo_pace_seconds=0.0,
    )
    try:
        statuses = service.sync_sources(sources=["yahoo"], force=True)
        assert {s.source: s for s in statuses}["yahoo"].health == "ok"
        assert len(store.read_series(source="yahoo", series_id="^NDX")) == 30
        assert len(store.read_series(source="yahoo", series_id="^GSPC")) == 30
        assert len(store.read_series(source="yahoo", series_id="GC=F")) == 30
        # Stooq 第 1 次成功拉回 xauusd，第 2 次命中 daily_limit 后立即短路，不再继续打剩余 4 个 ETF
        assert stooq_fake.calls == ["xauusd", "soxx.us"]
    finally:
        service.close()
