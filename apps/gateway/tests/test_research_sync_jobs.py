"""战略研究异步同步任务（宏观源/广度扫描/日线全历史）、取消、原子落盘与外部导入零网络测试。"""

from __future__ import annotations

import threading
import time
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import cast

from fastapi import FastAPI
from fastapi.testclient import TestClient

from prophex_gateway.models.research import (
    DeribitOptionWallSnapshot,
    MacroMetricReading,
    OptionStrikeWall,
)
from prophex_gateway.models.research_sync import ResearchSyncJob, ResearchSyncJobRequest
from prophex_gateway.services.infra.storage import SQLiteStorage
from prophex_gateway.services.infra.storage_research import ResearchRepository
from prophex_gateway.services.macro.macro_analytics import classify_pressure
from prophex_gateway.services.macro.macro_clients import MacroUpstreamError
from prophex_gateway.services.macro.macro_service import MacroService
from prophex_gateway.services.macro.macro_store import MacroDataStore
from prophex_gateway.services.market.binance_client import BinanceClientError
from prophex_gateway.services.research.cockpit_service import ResearchCockpitService
from prophex_gateway.services.research.context_bridge import ResearchContextBridgeService
from prophex_gateway.services.research.strategic_anchor_service import StrategicAnchorService
from prophex_gateway.services.research.sync_job_service import (
    ResearchSyncConflictError,
    SyncJobService,
)
from prophex_gateway.services.research_facts.market_breadth import MarketBreadthScanner
from prophex_gateway.services.research_facts.research_facts_service import (
    FactsDecisionReader,
    FactsKlineStore,
    FactsMarketReader,
    FactsOutcomeReader,
    FactsReportReader,
    ResearchFactsService,
)


def _wait_terminal(svc: SyncJobService, job_id: str, timeout: float = 3.0) -> ResearchSyncJob:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        job = svc.get(job_id)
        if job.status in {"completed", "failed", "cancelled"}:
            return job
        time.sleep(0.01)
    return svc.get(job_id)


class _BlockingFred:
    def __init__(
        self,
        *,
        gate: threading.Event | None = None,
        started: threading.Event | None = None,
        fail_after: int | None = None,
    ) -> None:
        self._gate = gate
        self._started = started
        self._fail_after = fail_after
        self.calls: list[str] = []

    def fetch_series(
        self, series_id: str, *, start_date: str | None = None
    ) -> list[tuple[str, float]]:
        self.calls.append(series_id)
        if self._started is not None:
            self._started.set()
        if self._gate is not None:
            self._gate.wait(timeout=3.0)
        if self._fail_after is not None and len(self.calls) > self._fail_after:
            raise MacroUpstreamError("error", "http_502", "FRED partial outage")
        return [("2026-05-30", 4.2), ("2026-06-01", 4.25)]

    def close(self) -> None:
        if self._gate is not None:
            self._gate.set()


class _SimpleYahoo:
    def __init__(self, *, fail_all: bool = False) -> None:
        self._fail_all = fail_all
        self.calls = 0

    def fetch_daily_close(
        self, ticker: str, *, range_window: str = "2y"
    ) -> list[tuple[str, float]]:
        self.calls += 1
        if self._fail_all:
            raise MacroUpstreamError("error", "http_503", "Yahoo unavailable")
        return [("2026-05-30", 5000.0), ("2026-06-01", 5050.0)]

    def close(self) -> None:
        return None


class _SimpleStooq:
    def fetch_daily_close(self, symbol: str) -> list[tuple[str, float]]:
        return []

    def close(self) -> None:
        return None


class _SimpleDeribit:
    def __init__(self, *, fail: bool = False, now: datetime | None = None) -> None:
        self._fail = fail
        self._now = now or datetime(2026, 6, 1, 12, 0, tzinfo=UTC)
        self.calls: list[str] = []

    def fetch_option_wall(self, currency: str = "BTC") -> DeribitOptionWallSnapshot:
        self.calls.append(currency)
        if self._fail:
            raise MacroUpstreamError("region_restricted", "http_451", "Region blocked")
        return DeribitOptionWallSnapshot(
            currency=currency.upper(),
            status="ok",
            captured_at=self._now,
            total_call_oi=1000.0,
            total_put_oi=800.0,
            put_call_ratio=0.8,
            top_call_strikes=[
                OptionStrikeWall(strike=80000.0, call_oi=1000.0, put_oi=0.0, total_oi=1000.0)
            ],
        )

    def close(self) -> None:
        return None


class _StubKlineStore:
    def __init__(self, *, bar_count: int = 0, block_page: threading.Event | None = None) -> None:
        self._bar_count = bar_count
        self._block_page = block_page
        self.page_started = threading.Event()
        self.pages_fetched = 0

    def read_window(
        self, symbol: str, timeframe: str, start_epoch: int, end_epoch: int
    ) -> list[dict[str, object]]:
        if self._bar_count <= 0:
            return []
        day_ms = 86_400_000
        first_ts = end_epoch - (self._bar_count - 1) * day_ms
        return [
            {
                "ts": first_ts + i * day_ms,
                "open": "100",
                "high": "101",
                "low": "99",
                "close": "100",
                "volume": "10",
            }
            for i in range(self._bar_count)
        ]

    def ensure_range(
        self,
        symbol: str,
        timeframe: str,
        start_epoch: int,
        end_epoch: int,
        *,
        max_pages: int | None = None,
        should_stop: Callable[[], bool] | None = None,
        on_page: Callable[[int], None] | None = None,
    ) -> bool:
        total = max_pages or 3
        for page in range(1, total + 1):
            if should_stop is not None and should_stop():
                return self.pages_fetched > 0
            self.pages_fetched += 1
            self._bar_count += 650
            self.page_started.set()
            if on_page is not None:
                on_page(page)
            if self._block_page is not None and page == 1:
                self._block_page.wait(timeout=3.0)
        return True


class _StubMarketReader:
    def live_symbol_ticker(self, symbol: str) -> dict[str, str]:
        return {"price": "65000"}

    def cached_derivatives_context(self, symbol: str) -> None:
        return None


class _StubReportReader:
    def get(self, report_id: str) -> object:
        raise KeyError(report_id)

    def list(self, *, symbol: str | None = None, limit: int = 50, offset: int = 0) -> list[object]:
        return []


class _StubOutcomeReader:
    def evaluate(self, report: object) -> object:
        raise NotImplementedError


class _StubBreadthClient:
    def __init__(self, *, fail_daily: bool = False) -> None:
        self._fail_daily = fail_daily
        self.ticker_calls = 0

    def get_ticker_24h(self) -> dict[str, dict[str, object]]:
        self.ticker_calls += 1
        out: dict[str, dict[str, object]] = {}
        for idx, sym in enumerate(
            [
                "BTCUSDT",
                "ETHUSDT",
                "SOLUSDT",
                "BNBUSDT",
                "XRPUSDT",
                "DOGEUSDT",
                "ADAUSDT",
                "AVAXUSDT",
                "LINKUSDT",
                "SUIUSDT",
            ]
        ):
            out[sym] = {
                "price": str(100 + idx * 10),
                "change_pct": str(2.5 if idx < 7 else -1.5),
                "quote_volume": str(500_000_000 - idx * 20_000_000),
            }
        return out

    def get_all_premium_index(self) -> dict[str, dict[str, str]]:
        return {"BTCUSDT": {"lastFundingRate": "0.0001"}}

    def get_klines(
        self, symbol: str, interval: str = "1d", limit: int = 90
    ) -> list[dict[str, object]]:
        if self._fail_daily:
            raise BinanceClientError("http_502", "Upstream failed")
        t0 = datetime(2026, 3, 1, tzinfo=UTC)
        return [
            {
                "ts": (t0 + timedelta(days=i)).isoformat(),
                "open": "100",
                "high": "102",
                "low": "98",
                "close": str(100 + i * 0.5),
                "volume": "500",
                "quote_volume": "50000",
                "taker_buy_base_volume": "260",
                "taker_buy_quote_volume": "26000",
            }
            for i in range(60)
        ]

    def get_spot_klines(
        self, symbol: str, interval: str = "1h", limit: int = 14
    ) -> list[dict[str, object]]:
        return self.get_klines(symbol, interval=interval, limit=limit)[:14]


def _build_sync_fixture(
    tmp_path: Path,
    *,
    fred: _BlockingFred | None = None,
    yahoo: _SimpleYahoo | None = None,
    deribit: _SimpleDeribit | None = None,
    kline_store: _StubKlineStore | None = None,
    breadth_client: _StubBreadthClient | None = None,
    now: datetime | None = None,
) -> tuple[
    SyncJobService,
    MacroDataStore,
    MacroService,
    ResearchFactsService,
    ResearchContextBridgeService,
    SQLiteStorage,
]:
    fixed_now = now or datetime(2026, 6, 1, 12, 0, tzinfo=UTC)
    storage = SQLiteStorage(tmp_path / "gw.db")
    storage.initialize()
    repo = ResearchRepository(storage)
    macro_store = MacroDataStore(tmp_path / "macro.db")
    macro_store.initialize()
    macro_service = MacroService(
        macro_store,
        fred_client=fred or _BlockingFred(),
        yahoo_client=yahoo or _SimpleYahoo(),
        stooq_client=_SimpleStooq(),
        deribit_client=deribit or _SimpleDeribit(now=fixed_now),
        now_fn=lambda: fixed_now,
        yahoo_pace_seconds=0.0,
    )
    facts_service = ResearchFactsService(
        kline_store=cast(FactsKlineStore, kline_store or _StubKlineStore()),
        market_service=cast(FactsMarketReader, _StubMarketReader()),
        report_service=cast(FactsReportReader, _StubReportReader()),
        outcome_service=cast(FactsOutcomeReader, _StubOutcomeReader()),
        decision_reader=cast(FactsDecisionReader, repo),
        macro_service=macro_service,
        breadth_client=breadth_client or _StubBreadthClient(),
        now_fn=lambda: fixed_now,
    )
    anchors = StrategicAnchorService(
        repo, market_reader=_StubMarketReader(), now_fn=lambda: fixed_now
    )
    cockpit = ResearchCockpitService(facts_service, anchors, now_fn=lambda: fixed_now)
    bridge = ResearchContextBridgeService(
        context_dir=tmp_path / "research-context",
        repository=repo,
        cockpit=cockpit,
        anchors=anchors,
        now_fn=lambda: fixed_now,
    )
    sync_svc = SyncJobService(
        macro_service=macro_service,
        facts_service=facts_service,
        cockpit_service=cockpit,
        context_bridge=bridge,
        now_fn=lambda: fixed_now,
    )
    return sync_svc, macro_store, macro_service, facts_service, bridge, storage


def test_macro_sync_job_async_conflict_cancel_and_atomic_commit(tmp_path: Path) -> None:
    gate = threading.Event()
    started = threading.Event()
    fred = _BlockingFred(gate=gate, started=started)
    svc, macro_store, macro_svc, _facts, _bridge, storage = _build_sync_fixture(tmp_path, fred=fred)
    try:
        job = svc.start(ResearchSyncJobRequest(kind="macro", force=False))
        assert job.kind == "macro"
        assert job.status in {"queued", "running"}
        assert started.wait(timeout=2.0)

        # 并发启动第二个任务抛出单飞冲突异常，携带活跃 job_id
        try:
            svc.start(ResearchSyncJobRequest(kind="breadth", force=False))
            raise AssertionError("Expected ResearchSyncConflictError")
        except ResearchSyncConflictError as exc:
            assert exc.active_job.job_id == job.job_id

        # 取消运行中的宏观同步，放行首个阻塞请求后在下一检查点终止且不落半写入源状态
        cancelling = svc.cancel(job.job_id)
        assert cancelling.job_id == job.job_id
        gate.set()
        final_cancelled = _wait_terminal(svc, job.job_id)
        assert final_cancelled.status == "cancelled"
        assert macro_store.get_source_status("fred").health == "never_synced"
        assert svc.active() is None

        # 重新发起一次完整同步，完成后 3 个源均为 ok；12 小时内增量再点全部 skipped(fresh)
        fred_fast = _BlockingFred()
        macro_svc._fred = fred_fast
        job2 = svc.start(ResearchSyncJobRequest(kind="macro", force=False))
        done2 = _wait_terminal(svc, job2.job_id)
        assert done2.status == "completed"
        assert done2.progress.done == 3 and done2.progress.total == 3
        assert {s.source: s.status for s in done2.sources} == {
            "fred": "ok",
            "yahoo": "ok",
            "deribit": "ok",
        }
        assert done2.result is not None and done2.result.macro_sources is not None

        job3 = svc.start(ResearchSyncJobRequest(kind="macro", force=False))
        done3 = _wait_terminal(svc, job3.job_id)
        assert done3.status == "completed"
        assert all(s.status == "skipped" and s.detail == "fresh" for s in done3.sources)

        # 对已终态任务调用 cancel 幂等返回原状态
        idempotent = svc.cancel(job3.job_id)
        assert idempotent.status == "completed"
    finally:
        svc.request_shutdown()
        svc.join_workers(timeout=2.0)
        macro_svc.close()
        storage.close()


def test_macro_partial_failure_does_not_skip_incremental_retry_and_option_wall_honesty(
    tmp_path: Path,
) -> None:
    fred = _BlockingFred(fail_after=2)
    deribit = _SimpleDeribit()
    svc, _macro_store, macro_svc, _facts, _bridge, storage = _build_sync_fixture(
        tmp_path, fred=fred, deribit=deribit
    )
    try:
        # 1. 空指标值不伪装成 tailwind
        assert (
            classify_pressure(
                {"DFII10": MacroMetricReading(series_id="DFII10", source="fred", label="TIPS")}
            )
            == "unknown"
        )

        # 2. FRED 部分系列失败时保留 last_error_code=partial_failure，使下次增量重试仍会重拉 FRED
        job = svc.start(ResearchSyncJobRequest(kind="macro", symbol="BTCUSDT", force=False))
        done = _wait_terminal(svc, job.job_id)
        assert done.status == "completed"
        fred_src = next(s for s in done.sources if s.source == "fred")
        assert fred_src.error_code == "partial_failure"
        # 只同步过 BTC，读 ETH 期权墙必须诚实返回 never_synced 而非伪装 ok/0 OI
        assert macro_svc.get_cached_option_wall("BTC").status == "ok"
        assert macro_svc.get_cached_option_wall("ETH").status == "never_synced"

        # 增量重试跳过已完好 Yahoo/Deribit，只补 FRED
        before_calls = len(fred.calls)
        job2 = svc.start(ResearchSyncJobRequest(kind="macro", symbol="BTCUSDT", force=False))
        done2 = _wait_terminal(svc, job2.job_id)
        assert len(fred.calls) > before_calls
        by_src2 = {s.source: s for s in done2.sources}
        assert by_src2["yahoo"].status == "skipped"
        assert by_src2["deribit"].status == "skipped"
    finally:
        svc.request_shutdown()
        svc.join_workers(timeout=2.0)
        macro_svc.close()
        storage.close()


def test_breadth_language_cache_honest_failure_and_import_zero_network(tmp_path: Path) -> None:
    breadth_client = _StubBreadthClient(fail_daily=False)
    svc, _macro_store, macro_svc, facts_svc, bridge, storage = _build_sync_fixture(
        tmp_path, breadth_client=breadth_client
    )
    try:
        # 1. 外部研报导入在广度冷缓存时绝不发起任何网络请求
        from prophex_gateway.models.research_bridge import (
            ResearchImportRequest,
            ResearchImportSectionInput,
        )

        doc = bridge.import_external_document(
            ResearchImportRequest(
                title="离线导入测试",
                source_model="External",
                lens="panoramic_macro",
                executive_summary="纯本地导入不应触发广度扫描。",
                sections=[ResearchImportSectionInput(heading="结论", body="零网络导入。")],
            )
        )
        assert doc.research_id.startswith("res_")
        assert breadth_client.ticker_calls == 0

        # 2. 广度扫描走异步任务并支持语言缓存本地化（切语言不重复请求上游）
        job_zh = svc.start(ResearchSyncJobRequest(kind="breadth", force=False), language="zh-CN")
        done_zh = _wait_terminal(svc, job_zh.job_id)
        assert done_zh.status == "completed"
        assert done_zh.result is not None and done_zh.result.breadth is not None
        assert breadth_client.ticker_calls == 1
        cached_en = facts_svc.cached_market_breadth(language="en-US")
        assert cached_en.regime_note is not None and "Broad risk-on" in cached_en.regime_note

        # 3. 全部日线失败时不缓存伪 ok
        bad_scanner = MarketBreadthScanner(_StubBreadthClient(fail_daily=True))
        bad_summary = bad_scanner.scan(force=True)
        assert bad_summary.status == "upstream_unavailable"
        assert bad_scanner.cached_latest() is None
    finally:
        svc.request_shutdown()
        svc.join_workers(timeout=2.0)
        macro_svc.close()
        storage.close()


def test_daily_history_sync_job_progress_cancel_and_inflight_symbol_tracking(
    tmp_path: Path,
) -> None:
    block_page = threading.Event()
    kline_store = _StubKlineStore(bar_count=0, block_page=block_page)
    svc, _macro_store, macro_svc, _facts, _bridge, storage = _build_sync_fixture(
        tmp_path, kline_store=kline_store
    )
    try:
        job = svc.start(ResearchSyncJobRequest(kind="daily_history", symbol="ETHUSDT"))
        assert kline_store.page_started.wait(timeout=2.0)
        assert svc.active_daily_history_symbols() == {"ETHUSDT": job.job_id}

        svc.cancel(job.job_id)
        block_page.set()
        done = _wait_terminal(svc, job.job_id)
        assert done.status == "cancelled"
        assert kline_store.pages_fetched == 1
        assert svc.active_daily_history_symbols() == {}

        # 再次执行不取消：补满 >= 1800 根后二次执行返回 already_sufficient
        kline_store._block_page = None
        job2 = svc.start(ResearchSyncJobRequest(kind="daily_history", symbol="ETHUSDT"))
        done2 = _wait_terminal(svc, job2.job_id)
        assert done2.status == "completed"
        assert done2.result is not None and done2.result.daily_history is not None
        assert done2.result.daily_history.status == "ok"

        job3 = svc.start(ResearchSyncJobRequest(kind="daily_history", symbol="ETHUSDT"))
        done3 = _wait_terminal(svc, job3.job_id)
        assert done3.status == "completed"
        assert done3.result is not None and done3.result.daily_history is not None
        assert done3.result.daily_history.status == "already_sufficient"
    finally:
        svc.request_shutdown()
        svc.join_workers(timeout=2.0)
        macro_svc.close()
        storage.close()


def test_macro_store_closed_guard_prevents_silent_reopen(tmp_path: Path) -> None:
    store = MacroDataStore(tmp_path / "macro-closed.db")
    store.initialize()
    store.close()
    try:
        store.get_source_status("fred")
        raise AssertionError("Expected RuntimeError after MacroDataStore.close()")
    except RuntimeError as exc:
        assert "macro_store_closed" in str(exc)


def test_research_sync_jobs_http_routes_202_409_404_and_documents_total(
    client: TestClient, auth_headers: dict[str, str]
) -> None:
    runtime = cast(FastAPI, client.app).state.runtime

    gate = threading.Event()
    started = threading.Event()
    runtime.research.macro_service._fred = _BlockingFred(gate=gate, started=started)
    runtime.research.macro_service._yahoo = _SimpleYahoo()
    runtime.research.macro_service._stooq = _SimpleStooq()
    runtime.research.macro_service._deribit = _SimpleDeribit()

    # 1. 启动返回 202，活跃查询命中，重复启动返回 409 并附带 active job_id
    resp = client.post(
        "/api/v1/research/sync-jobs",
        headers=auth_headers,
        json={"kind": "macro", "symbol": "BTCUSDT", "force": True},
    )
    assert resp.status_code == 202
    job_id = resp.json()["data"]["job_id"]
    assert started.wait(timeout=2.0)

    active_resp = client.get("/api/v1/research/sync-jobs/active", headers=auth_headers)
    assert active_resp.status_code == 200
    assert active_resp.json()["data"]["job_id"] == job_id

    conflict_resp = client.post(
        "/api/v1/research/sync-jobs",
        headers=auth_headers,
        json={"kind": "macro", "force": False},
    )
    assert conflict_resp.status_code == 409
    assert conflict_resp.json()["error"] == "research_sync_job_active"
    assert conflict_resp.json()["detail"]["job_id"] == job_id

    # 放行完成并轮询到 completed
    gate.set()
    deadline = time.monotonic() + 3.0
    final_data = None
    while time.monotonic() < deadline:
        poll = client.get(f"/api/v1/research/sync-jobs/{job_id}", headers=auth_headers)
        assert poll.status_code == 200
        final_data = poll.json()["data"]
        if final_data["status"] in {"completed", "failed", "cancelled"}:
            break
        time.sleep(0.01)
    assert final_data is not None and final_data["status"] == "completed"

    # 2. 不存在的 job_id 返回 404
    missing = client.get("/api/v1/research/sync-jobs/rsj_missing", headers=auth_headers)
    assert missing.status_code == 404

    # 3. 文档列表分页时 total 返回真实总数而非当前页条数
    now = datetime(2026, 6, 1, 12, 0, tzinfo=UTC)
    from prophex_gateway.models.research import ResearchDocument

    for idx in range(3):
        runtime.research_repository.save_document(
            ResearchDocument(
                research_id=f"res_page_{idx}",
                lens="panoramic_macro",
                symbol="BTCUSDT",
                title=f"Doc {idx}",
                question="Q",
                created_at=now + timedelta(seconds=idx),
                updated_at=now + timedelta(seconds=idx),
            )
        )
    paged = client.get("/api/v1/research/documents?limit=2&offset=0", headers=auth_headers)
    assert paged.status_code == 200
    assert len(paged.json()["items"]) == 2
    assert paged.json()["total"] >= 3


def test_sync_job_rejects_after_shutdown_and_force_bypasses_daily_sufficient(
    tmp_path: Path,
) -> None:
    from prophex_gateway.services.research.sync_job_service import ResearchSyncShuttingDownError

    kline_store = _StubKlineStore(bar_count=1900)
    svc, _macro_store, macro_svc, _facts, _bridge, storage = _build_sync_fixture(
        tmp_path, kline_store=kline_store
    )
    try:
        # 1. force=True 时跳过 already_sufficient，强制补查日线
        job = svc.start(ResearchSyncJobRequest(kind="daily_history", symbol="BTCUSDT", force=True))
        done = _wait_terminal(svc, job.job_id)
        assert done.status == "completed"
        assert done.result is not None and done.result.daily_history is not None
        assert done.result.daily_history.status == "ok"
        assert kline_store.pages_fetched > 0

        # 2. request_shutdown() 后拒绝新任务，避免孤儿线程启动
        svc.request_shutdown()
        try:
            svc.start(ResearchSyncJobRequest(kind="macro", force=False))
            raise AssertionError("Expected ResearchSyncShuttingDownError")
        except ResearchSyncShuttingDownError as exc:
            assert "shutting down" in str(exc)
    finally:
        svc.request_shutdown()
        svc.join_workers(timeout=2.0)
        macro_svc.close()
        storage.close()
