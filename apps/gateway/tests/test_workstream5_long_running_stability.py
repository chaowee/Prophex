from __future__ import annotations

import json
import threading
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any
from unittest.mock import Mock

import pytest
from fastapi.testclient import TestClient

from prophex_gateway.app import create_app
from prophex_gateway.config import AppSettings
from prophex_gateway.contracts.generated import TIMEFRAME_MS, TaskStatus
from prophex_gateway.models.tasks import (
    Session,
    Task,
    TaskCreateRequest,
    WorkflowConfig,
)
from prophex_gateway.services.analysis.analysis_orchestrator_service import (
    AnalysisOrchestratorService,
)
from prophex_gateway.services.infra.event_bus import EventBus
from prophex_gateway.services.infra.storage import SQLiteStorage
from prophex_gateway.services.infra.time_utils import epoch_ms_to_iso
from prophex_gateway.services.market_store.coverage_facts import CoverageFacts
from prophex_gateway.services.market_store.derivative_tables import (
    read_derivative_tail,
    upsert_derivative_points,
)
from prophex_gateway.services.market_store.fetch import fill_gaps
from prophex_gateway.services.market_store.reconcile import reconcile_market_coverage
from prophex_gateway.services.market_store.storage_tables import MarketStoreDatabase
from prophex_gateway.services.task.task_service import TaskService


def test_derivative_points_prunes_rows_older_than_90_days(tmp_path: Path) -> None:
    db = MarketStoreDatabase(tmp_path / "market-data")
    day_ms = 86_400_000
    base_ts = 1_700_000_000_000
    try:
        with db.write_session("BTCUSDT") as conn:
            upsert_derivative_points(
                conn,
                "BTCUSDT",
                "global_ratio",
                "1h",
                [
                    (base_ts, {"v": "old_120d"}),
                    (base_ts + 40 * day_ms, {"v": "keep_80d"}),
                    (base_ts + 120 * day_ms, {"v": "latest"}),
                ],
                "2026-06-01T00:00:00+00:00",
            )
            rows = read_derivative_tail(conn, "global_ratio", "1h", limit=10)
        assert [item[1]["v"] for item in rows] == ["keep_80d", "latest"]
    finally:
        db.close_all()


def test_lru_eviction_skips_busy_symbol_and_supports_periodic_checkpoint(tmp_path: Path) -> None:
    db = MarketStoreDatabase(
        tmp_path / "market-data",
        max_pooled_symbols=2,
        checkpoint_write_interval=2,
        checkpoint_interval_seconds=9999.0,
    )
    try:
        for sym in ("AAAUSDT", "BBBUSDT"):
            with db.write_session(sym) as conn:
                conn.execute("SELECT 1")

        # Hold AAAUSDT's raw symbol lock from another thread so AAAUSDT is busy during eviction.
        held = threading.Event()
        release = threading.Event()

        def _hold_aaa() -> None:
            with db.symbol_lock("AAAUSDT"):
                held.set()
                release.wait(timeout=5.0)

        holder = threading.Thread(target=_hold_aaa, daemon=True)
        holder.start()
        assert held.wait(timeout=2.0)

        try:
            # Writing CCCUSDT inside nested symbol_lock defers eviction until outer lock exits,
            # then skips busy AAAUSDT and evicts idle BBBUSDT instead of leaving 3 pooled conns.
            with db.symbol_lock("CCCUSDT"):
                with db.write_session("CCCUSDT") as conn:
                    conn.execute("SELECT 1")
                assert len(db._pool) == 3
            assert len(db._pool) == 2
            assert "AAAUSDT" in db._pool
            assert "CCCUSDT" in db._pool
            assert "BBBUSDT" not in db._pool
        finally:
            release.set()
            holder.join(timeout=2.0)

        # Second write on CCCUSDT triggers periodic PASSIVE checkpoint and resets write counter.
        with db.write_session("CCCUSDT") as conn:
            conn.execute("SELECT 1")
        assert db._pool["CCCUSDT"].writes_since_checkpoint == 0
    finally:
        db.close_all()


def test_reconcile_skips_orphan_wal_and_closes_pool(tmp_path: Path) -> None:
    market_dir = tmp_path / "market-data"
    market_dir.mkdir(parents=True, exist_ok=True)
    # Orphan WAL without matching .db must not crash reconcile.
    (market_dir / "ORPHANUSDT.db-wal").write_bytes(b"stale-wal")

    db = MarketStoreDatabase(market_dir)
    try:
        ts = 1_700_000_000_000 - (1_700_000_000_000 % TIMEFRAME_MS["1h"])
        db.insert_candles(
            "BTCUSDT",
            "1h",
            [
                {
                    "ts": epoch_ms_to_iso(ts),
                    "open": "100",
                    "high": "101",
                    "low": "99",
                    "close": "100",
                    "volume": "10",
                }
            ],
            "2026-06-01T00:00:00+00:00",
        )
    finally:
        db.close_all()

    dry = reconcile_market_coverage(tmp_path, apply=False)
    assert any(r.symbol == "BTCUSDT" and r.timeframe == "1h" and r.changed for r in dry)
    assert all(r.symbol != "ORPHANUSDT" for r in dry)

    applied = reconcile_market_coverage(tmp_path, apply=True)
    assert any(r.symbol == "BTCUSDT" and r.timeframe == "1h" and r.applied for r in applied)


def test_fetch_fill_gaps_respects_max_pages_and_should_stop_before_prior_probe() -> None:
    hour_ms = TIMEFRAME_MS["1h"]
    start = 1_700_000_000_000 - (1_700_000_000_000 % hour_ms)
    end = start + 5 * hour_ms
    calls: list[tuple[int, int, int | None]] = []
    upstream_ends: list[int] = []

    def _fetch(cursor: int, limit: int, page_start: int | None) -> list[dict[str, object]]:
        calls.append((cursor, limit, page_start))
        # Return fewer bars than requested with oldest > expected_start to trigger prior probe check.
        return [{"ts": epoch_ms_to_iso(end)}]

    fetched = fill_gaps(
        symbol="BTCUSDT",
        timeframe="1h",
        start_epoch=start,
        end_epoch=end,
        max_pages=1,
        read_gaps=lambda: [(start, end)],
        fetch_and_store=_fetch,
        report_upstream_end=upstream_ends.append,
    )
    assert fetched is True
    assert len(calls) == 1, "max_pages=1 must stop before issuing prior verification probe"
    assert upstream_ends == [], "unverified budget stop must not fabricate upstream boundary"

    calls.clear()
    stop_flag = False

    def _fetch_then_stop(
        cursor: int, limit: int, page_start: int | None
    ) -> list[dict[str, object]]:
        nonlocal stop_flag
        calls.append((cursor, limit, page_start))
        stop_flag = True
        return [{"ts": epoch_ms_to_iso(end)}]

    fill_gaps(
        symbol="BTCUSDT",
        timeframe="1h",
        start_epoch=start,
        end_epoch=end,
        max_pages=5,
        read_gaps=lambda: [(start, end)],
        fetch_and_store=_fetch_then_stop,
        report_upstream_end=upstream_ends.append,
        should_stop=lambda: stop_flag,
    )
    assert len(calls) == 1, "should_stop must prevent prior verification probe after page 1"


def test_read_all_coverage_skips_unknown_timeframe(tmp_path: Path) -> None:
    db = MarketStoreDatabase(tmp_path / "market-data")
    facts = CoverageFacts(db)
    try:
        ts = 1_700_000_000_000 - (1_700_000_000_000 % TIMEFRAME_MS["1h"])
        db.upsert_coverage("BTCUSDT", "1h", ts, ts, "2026-06-01T00:00:00+00:00")
        with db.write_session("BTCUSDT") as conn:
            conn.execute(
                "INSERT INTO coverage (timeframe, covered_from, covered_to, holes, updated_at)"
                " VALUES (?, ?, ?, '[]', ?)",
                ("3m", ts, ts, "2026-06-01T00:00:00+00:00"),
            )
            conn.commit()
        records = facts.read_all_coverage("BTCUSDT")
        assert set(records.keys()) == {"1h"}
    finally:
        db.close_all()


def test_task_service_finally_releases_stuck_slot_and_normalizes_symbol_status() -> None:
    bus = EventBus()
    service = TaskService(bus, monitor_interval_seconds=60)
    second_started = threading.Event()

    class _LeakyThenCompletingOrchestrator:
        def execute(self, task_service: Any, task_id: str) -> None:
            req = task_service.get_task_request(task_id)
            if req.symbol == "BTCUSDT":
                # Simulate buggy return without transitioning task to terminal state.
                return
            second_started.set()
            task_service.complete_execution(task_id, "rpt_eth")

    service.set_orchestrator(_LeakyThenCompletingOrchestrator())
    try:
        first = service.create_task(
            TaskCreateRequest(symbol="BTCUSDT", workflow=WorkflowConfig(core_steps=[]))
        )
        second = service.create_task(
            TaskCreateRequest(symbol="ETHUSDT", workflow=WorkflowConfig(core_steps=[]))
        )
        assert second_started.wait(timeout=3.0), (
            "second queued task must be promoted after first exits"
        )
        deadline = time.monotonic() + 3.0
        while time.monotonic() < deadline:
            if service.get_task(second.task_id).status is TaskStatus.completed:
                break
            time.sleep(0.01)
        assert service.get_task(first.task_id).status is TaskStatus.failed
        assert service.get_task(second.task_id).status is TaskStatus.completed
        assert service.get_symbol_status("ethusdt") == "ready"
        assert service.try_enqueue() == ("accepted", None)
    finally:
        service.shutdown()


def test_task_service_wait_estimate_uses_in_memory_cache_and_cancel_preserves_report_id(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    storage = SQLiteStorage(tmp_path / "prophex.db")
    storage.initialize()
    t0 = datetime(2026, 6, 1, 10, 0, tzinfo=timezone.utc)
    clock = [t0]
    bus = EventBus(storage)
    service = TaskService(bus, storage=storage, monitor_interval_seconds=60, now=lambda: clock[0])
    try:
        first = service.create_task(
            TaskCreateRequest(symbol="BTCUSDT", workflow=WorkflowConfig(core_steps=[]))
        )
        service.record_report_updated(first.task_id, "rpt_checkpoint_1", "partial")
        clock[0] = t0 + timedelta(seconds=42)
        service.complete_execution(first.task_id, "rpt_checkpoint_1")

        # After startup seed, estimate_wait_seconds must not hit SQLite under lock.
        monkeypatch.setattr(
            storage,
            "list_recent_runtime_tasks",
            Mock(side_effect=AssertionError("must not query sqlite under lock")),
        )
        assert service.estimate_wait_seconds() == 42

        second = service.create_task(
            TaskCreateRequest(symbol="ETHUSDT", workflow=WorkflowConfig(core_steps=[]))
        )
        service.record_report_updated(second.task_id, "rpt_eth_partial", "partial")
        service.cancel_task(second.task_id)
        service.finish_cancelled_without_report(second.task_id)
        events = bus.get_events_after_seq(second.task_id, 0)
        cancelled_ev = [e for e in events if e["event_type"] == "workflow_cancelled"][-1]
        assert cancelled_ev["payload"]["report_id"] == "rpt_eth_partial"
        assert (
            AnalysisOrchestratorService._resolve_report_id(service, second.task_id)
            == "rpt_eth_partial"
        )
    finally:
        service.shutdown()
        storage.close()


def test_restore_does_not_increment_restart_count_for_queued_and_shutdown_preserves_running(
    tmp_path: Path,
) -> None:
    storage = SQLiteStorage(tmp_path / "prophex.db")
    storage.initialize()
    now = datetime(2026, 6, 1, 10, 0, tzinfo=timezone.utc)

    def _seed_task(task_id: str, symbol: str, status: TaskStatus, order: int) -> None:
        req = TaskCreateRequest(symbol=symbol, workflow=WorkflowConfig(core_steps=[]))
        task = Task(
            task_id=task_id,
            symbol=symbol,
            status=status,
            workflow_snapshot=WorkflowConfig(core_steps=[]),
            created_at=now,
            updated_at=now,
            queued_at=now,
            started_at=now if status is TaskStatus.running else None,
            restart_count=0,
        )
        session = Session(
            session_id=f"session_{task_id}",
            task_id=task_id,
            created_at=now,
            status=status,
            queued_at=now,
            started_at=task.started_at,
        )
        storage.upsert_runtime_task(
            task_id=task_id,
            request_json=json.dumps(req.model_dump(mode="json"), ensure_ascii=True),
            task_json=json.dumps(task.model_dump(mode="json"), ensure_ascii=True),
            session_json=json.dumps(session.model_dump(mode="json"), ensure_ascii=True),
            queue_order=order,
        )

    _seed_task("task_run", "BTCUSDT", TaskStatus.running, 0)
    _seed_task("task_queue", "ETHUSDT", TaskStatus.queued, 1)

    service = TaskService(EventBus(storage), storage=storage, monitor_interval_seconds=60)
    try:
        service.restore_unfinished_tasks()
        assert service.get_task("task_run").restart_count == 1
        assert service.get_task("task_queue").restart_count == 0
        # Graceful shutdown sets is_shutting_down without marking user cancel.
        assert service.is_shutting_down() is False
        assert service.should_cancel("task_run") is False
        service.shutdown()
        assert service.is_shutting_down() is True
        assert service.should_cancel("task_run") is False
    finally:
        storage.close()


def test_market_stream_rejects_malformed_json_without_dropping_socket(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from prophex_gateway.runtime import GatewayRuntime

    monkeypatch.setenv("PROPHEX_STATE_DIR", str(tmp_path / "state"))
    monkeypatch.setenv("PROPHEX_LOCAL_TOKEN", "ws-malformed-json-token")
    monkeypatch.setenv("PROPHEX_ENCRYPTION_KEY", "MDEyMzQ1Njc4OWFiY2RlZjAxMjM0NTY3ODlhYmNkZWY=")
    monkeypatch.setenv("PROPHEX_SERVE_WEB", "0")
    monkeypatch.setenv("PROPHEX_WEB_ALLOWED_ORIGINS", "http://testserver")
    monkeypatch.setattr(GatewayRuntime, "_run_background_full_probe", lambda _self: None)
    settings = AppSettings.load()
    app = create_app(settings)
    with TestClient(app, base_url="http://127.0.0.1:18432") as client:
        with client.websocket_connect(
            "/api/v1/market/stream",
            headers={
                "Host": "127.0.0.1:18432",
                "Origin": "http://127.0.0.1:18432",
            },
            subprotocols=["prophex-v1", settings.token],
        ) as ws:
            ws.send_text("{not-valid-json")
            received = [ws.receive_json() for _ in range(2)]
            assert {
                "type": "connection",
                "status": "disconnected",
                "reason": "invalid_subscription",
            } in received
            # Socket stays alive and still accepts a valid subscribe afterwards.
            ws.send_json(
                {
                    "type": "subscribe",
                    "symbol": "BTCUSDT",
                    "timeframe": "1h",
                    "watchlist_symbols": ["BTCUSDT"],
                }
            )
