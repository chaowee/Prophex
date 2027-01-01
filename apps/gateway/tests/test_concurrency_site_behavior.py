"""单飞站点与后台任务槽替换后的行为回归：失败传播、超时回落、取消与回收。"""

from __future__ import annotations

import threading
import time
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from pathlib import Path
from types import SimpleNamespace
from typing import Any, cast

import pytest
from _clock_helpers import FixedClock

from prophex_gateway.contracts.generated import TIMEFRAME_MS
from prophex_gateway.models.market import MarketChartResponse
from prophex_gateway.models.research import ResearchDocument, ResearchRunRequest
from prophex_gateway.services.market.binance_client import BinanceClient
from prophex_gateway.services.market.chart_request_cache import ChartRequestCache
from prophex_gateway.services.market.market_sentiment_collector import (
    MarketSentimentCollector,
    SentimentCollectionResult,
)
from prophex_gateway.services.market_store.store import MarketDataStore
from prophex_gateway.services.research.research_service import ResearchService
from prophex_gateway.services.research_facts.market_breadth import MarketBreadthScanner


def test_chart_request_cache_propagates_leader_failure_to_waiters() -> None:
    cache = ChartRequestCache()
    started = threading.Event()
    release = threading.Event()
    error = RuntimeError("upstream failed")

    def failing_fetch() -> MarketChartResponse:
        started.set()
        assert release.wait(timeout=2.0)
        raise error

    def unexpected_fetch() -> MarketChartResponse:
        raise AssertionError("follower must not run its own fetch")

    with ThreadPoolExecutor(max_workers=2) as pool:
        leader = pool.submit(cache.get_or_fetch, "key", failing_fetch)
        assert started.wait(timeout=2.0)
        follower = pool.submit(cache.get_or_fetch, "key", unexpected_fetch)
        time.sleep(0.05)
        release.set()
        with pytest.raises(RuntimeError, match="upstream failed"):
            leader.result(timeout=2.0)
        with pytest.raises(RuntimeError, match="upstream failed"):
            follower.result(timeout=2.0)

    live = cast(MarketChartResponse, SimpleNamespace(data_source="live", value="live"))
    result = cache.get_or_fetch("key", lambda: live)
    assert result is live
    assert cache.get_or_fetch("key", unexpected_fetch) is live


def test_chart_request_cache_ttl_uses_injected_clock() -> None:
    clock = FixedClock(monotonic=0.0)
    cache = ChartRequestCache(ttl_seconds=10, clock=clock)
    calls = 0

    def live_fetch() -> MarketChartResponse:
        nonlocal calls
        calls += 1
        return cast(MarketChartResponse, SimpleNamespace(data_source="live", value=calls))

    first = cache.get_or_fetch("key", live_fetch)
    clock.advance(9)
    assert cache.get_or_fetch("key", live_fetch) is first
    clock.advance(2)
    second = cache.get_or_fetch("key", live_fetch)
    assert second is not first
    assert calls == 2


def test_chart_request_cache_does_not_cache_non_live_or_shared_none_key_results() -> None:
    cache = ChartRequestCache()
    cached_calls = 0

    def cached_fetch() -> MarketChartResponse:
        nonlocal cached_calls
        cached_calls += 1
        return cast(MarketChartResponse, SimpleNamespace(data_source="cached"))

    cache.get_or_fetch("key", cached_fetch)
    cache.get_or_fetch("key", cached_fetch)
    assert cached_calls == 2

    unmerged_calls = 0

    def unmerged_fetch() -> MarketChartResponse:
        nonlocal unmerged_calls
        unmerged_calls += 1
        return cast(MarketChartResponse, SimpleNamespace(data_source="live"))

    cache.get_or_fetch(None, unmerged_fetch)
    cache.get_or_fetch(None, unmerged_fetch)
    assert unmerged_calls == 2


def test_sentiment_collector_waiter_falls_back_after_timeout_and_leader_error(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    collector = MarketSentimentCollector(
        binance_client=cast(BinanceClient, object()),
        log_service=None,
    )
    collector._collection_timeout_seconds = 0.05
    started = threading.Event()
    release = threading.Event()

    def failing_collect(symbol: str) -> SentimentCollectionResult:
        _ = symbol
        started.set()
        assert release.wait(timeout=2.0)
        raise RuntimeError("sentiment failed")

    monkeypatch.setattr(collector, "_collect_and_cache", failing_collect)

    with ThreadPoolExecutor(max_workers=2) as pool:
        leader = pool.submit(collector.live_sentiment_window, "BTCUSDT")
        assert started.wait(timeout=2.0)
        follower = pool.submit(collector.live_sentiment_window, "BTCUSDT")
        result = follower.result(timeout=2.0)
        assert result.status == "unavailable"
        assert result.missing_sources
        release.set()
        with pytest.raises(RuntimeError, match="sentiment failed"):
            leader.result(timeout=2.0)


class _FailingKlinesProvider:
    def __init__(self) -> None:
        self.calls = 0
        self.started = threading.Event()
        self.release = threading.Event()

    def get_klines(
        self,
        symbol: str,
        interval: str = "1h",
        limit: int = 240,
        *,
        start_time: datetime | None = None,
        end_time: datetime | None = None,
    ) -> list[dict[str, object]]:
        _ = (symbol, interval, limit, start_time, end_time)
        self.calls += 1
        self.started.set()
        assert self.release.wait(timeout=2.0)
        raise RuntimeError("store boom")


def test_store_ensure_range_shares_one_fetch_and_propagates_errors(tmp_path: Path) -> None:
    provider = _FailingKlinesProvider()
    store = MarketDataStore(tmp_path, provider, max_pages_per_request=2, auto_fill_limit=10_000)
    hour_ms = TIMEFRAME_MS["1h"]
    end_epoch = 1_700_000_000_000 - (1_700_000_000_000 % hour_ms)
    start_epoch = end_epoch - 2 * hour_ms
    try:
        with ThreadPoolExecutor(max_workers=2) as pool:
            leader = pool.submit(
                store.ensure_range, "BTCUSDT", "1h", start_epoch, end_epoch, max_pages=None
            )
            assert provider.started.wait(timeout=2.0)
            follower = pool.submit(
                store.ensure_range, "BTCUSDT", "1h", start_epoch, end_epoch, max_pages=None
            )
            time.sleep(0.05)
            provider.release.set()
            with pytest.raises(RuntimeError, match="store boom"):
                leader.result(timeout=2.0)
            with pytest.raises(RuntimeError, match="store boom"):
                follower.result(timeout=2.0)
    finally:
        store.close()
    assert provider.calls == 1


class _FailingBreadthClient:
    def __init__(self) -> None:
        self.started = threading.Event()
        self.release = threading.Event()

    def get_ticker_24h(self) -> dict[str, dict[str, object]]:
        self.started.set()
        assert self.release.wait(timeout=2.0)
        raise RuntimeError("breadth boom")

    def get_all_premium_index(self) -> dict[str, dict[str, str]]:
        return {}

    def get_klines(
        self, symbol: str, interval: str = "1d", limit: int = 90
    ) -> list[dict[str, object]]:
        _ = (symbol, interval, limit)
        return []

    def get_spot_klines(
        self, symbol: str, interval: str = "1h", limit: int = 14
    ) -> list[dict[str, object]]:
        _ = (symbol, interval, limit)
        return []


def test_breadth_scan_shares_one_live_scan_and_propagates_errors() -> None:
    client = _FailingBreadthClient()
    scanner = MarketBreadthScanner(
        client,
        now_fn=lambda: datetime(2026, 6, 1, 12, 0, tzinfo=UTC),
    )
    with ThreadPoolExecutor(max_workers=2) as pool:
        leader = pool.submit(scanner.scan)
        assert client.started.wait(timeout=2.0)
        follower = pool.submit(scanner.scan)
        time.sleep(0.05)
        client.release.set()
        with pytest.raises(RuntimeError, match="breadth boom"):
            leader.result(timeout=2.0)
        with pytest.raises(RuntimeError, match="breadth boom"):
            follower.result(timeout=2.0)


class _GatedResearchService(ResearchService):
    def __init__(self) -> None:
        super().__init__(
            repository=cast(Any, object()),
            cockpit=cast(Any, object()),
            llm_invoker=cast(Any, object()),
            model_resolver=lambda: None,
            now_fn=lambda: datetime(2026, 6, 1, 12, 0, tzinfo=UTC),
        )
        self.started = threading.Event()
        self.release = threading.Event()
        self.failure: Exception | None = None

    def execute_sync(
        self,
        request: ResearchRunRequest,
        *,
        cancel_check: Callable[[], bool] | None = None,
        on_stage: Callable[[str, str], None] | None = None,
    ) -> ResearchDocument:
        _ = (request, cancel_check, on_stage)
        self.started.set()
        assert self.release.wait(timeout=2.0)
        if self.failure is not None:
            raise self.failure
        return cast(ResearchDocument, SimpleNamespace(research_id="res_test"))


def test_research_service_run_worker_cancels_and_joins() -> None:
    service = _GatedResearchService()
    run = service.start_run(
        ResearchRunRequest(lens="macro_regime", symbol="BTCUSDT", output_language="zh-CN")
    )
    assert run.status == "running"
    assert service.started.wait(timeout=2.0)
    cancelled = service.cancel_run(run.run_id)
    assert cancelled.status == "running"
    assert cancelled.stage == "cancelling"
    service.release.set()
    service.join_workers(timeout=2.0)
    final = service.get_run(run.run_id)
    assert (final.status, final.stage) == ("cancelled", "cancelled")


def test_research_service_run_worker_records_failure_and_error_text() -> None:
    service = _GatedResearchService()
    service.failure = RuntimeError("research boom")
    service.release.set()
    run = service.start_run(
        ResearchRunRequest(lens="macro_regime", symbol="BTCUSDT", output_language="zh-CN")
    )
    service.join_workers(timeout=2.0)
    final = service.get_run(run.run_id)
    assert final.status == "failed"
    assert final.stage == "failed"
    assert final.error == "research boom"
