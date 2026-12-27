"""Wave 5 基础设施回归验证：v33 报告投影迁移、任务跨重启清理、流队列合并与会话缓存有界化。"""

from __future__ import annotations

import json
import sqlite3
import threading
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace
from typing import Any, cast

from prophex_gateway.contracts.generated import TaskStatus
from prophex_gateway.models.chat import (
    ChatAttachmentModel,
    ChatToolCallPlan,
)
from prophex_gateway.models.reports import AnalysisReport, ReportReference, ReportSummary
from prophex_gateway.models.tasks import (
    Session,
    Task,
    TaskCreateRequest,
    WorkflowConfig,
)
from prophex_gateway.services.chat.compaction import ChatModelSummarizer
from prophex_gateway.services.chat.contracts import ToolRunBudget
from prophex_gateway.services.chat.event_view import retry_source_from_events
from prophex_gateway.services.chat.provider import ChatProviderError, ChatStreamResult
from prophex_gateway.services.chat.session_store import ChatSessionStore
from prophex_gateway.services.chat.tools import ChatToolRegistry
from prophex_gateway.services.infra.event_bus import EventBus
from prophex_gateway.services.infra.storage import SQLiteStorage
from prophex_gateway.services.infra.storage_schema import GATEWAY_MIGRATIONS, run_migrations
from prophex_gateway.services.market.stream_client_queue import StreamClientQueue
from prophex_gateway.services.market.stream_health import (
    STREAM_SILENCE_THRESHOLD_SECONDS,
    build_stream_delivery,
)
from prophex_gateway.services.report.report_service import ReportService
from prophex_gateway.services.task.task_service import TaskService
from prophex_gateway.services.task.task_state import QUEUE_ORDER_UNKNOWN


def test_migration_v33_backfills_summaries_preserves_checkpoint_created_at_and_guards_corrupt_json(
    tmp_path: Path, monkeypatch: Any
) -> None:
    db_path = tmp_path / "prophex.db"
    v32_migrations = tuple(m for m in GATEWAY_MIGRATIONS if m.version <= 32)
    with sqlite3.connect(db_path) as conn:
        conn.row_factory = sqlite3.Row
        conn.execute(
            "CREATE TABLE migration_state ("
            "schema_name TEXT PRIMARY KEY, version INTEGER NOT NULL, "
            "applied_at TEXT NOT NULL, status TEXT NOT NULL)"
        )
        run_migrations(conn, v32_migrations, "gateway", db_path)
        valid_base = AnalysisReport(
            report_id="rpt_base",
            task_id="task_base",
            symbol="BTCUSDT",
            status="completed",
            created_at=datetime(2026, 5, 1, 10, 0, tzinfo=timezone.utc),
            updated_at=datetime(2026, 5, 1, 10, 5, tzinfo=timezone.utc),
            summary=ReportSummary(direction="long", confidence="75%", thesis="看多测试"),
        )
        valid_ref = AnalysisReport(
            report_id="rpt_next",
            task_id="task_next",
            symbol="BTCUSDT",
            status="completed",
            created_at=datetime(2026, 5, 2, 10, 0, tzinfo=timezone.utc),
            updated_at=datetime(2026, 5, 2, 10, 5, tzinfo=timezone.utc),
            reference=ReportReference(report_id="rpt_base", comparison_summary="延续多头"),
        )
        for item in (valid_base, valid_ref):
            conn.execute(
                "INSERT INTO reports(report_id, task_id, symbol, status, payload_json, created_at, updated_at) "
                "VALUES (?, ?, ?, ?, ?, ?, ?)",
                (
                    item.report_id,
                    item.task_id,
                    item.symbol,
                    item.status,
                    json.dumps(item.model_dump(mode="json")),
                    item.created_at.isoformat(),
                    item.updated_at.isoformat(),
                ),
            )
        conn.execute(
            "INSERT INTO reports(report_id, task_id, symbol, status, payload_json, created_at, updated_at) "
            "VALUES ('rpt_bad', 'task_bad', 'BTCUSDT', 'completed', '{', "
            "'2026-05-03T10:00:00+00:00', '2026-05-03T10:05:00+00:00')"
        )
        conn.commit()

    v36_migrations = tuple(m for m in GATEWAY_MIGRATIONS if m.version <= 36)
    monkeypatch.setattr(SQLiteStorage, "_MIGRATIONS", v36_migrations)
    storage = SQLiteStorage(db_path)
    storage.initialize()
    try:
        assert storage.get_migration_state().version >= 33
        service = ReportService(storage)

        assert not hasattr(storage, "list_report_payloads")
        items, total = service.list(symbol="BTCUSDT", limit=10, offset=0)
        assert total == 2
        assert [item.report_id for item in items] == ["rpt_next", "rpt_base"]
        assert items[0].reference_report_id == "rpt_base"
        assert storage.is_report_referenced("rpt_base") is True

        # 最新一行是坏 JSON 时，latest_for_symbol 依然安全返回最新可读完成报告而不报 500
        latest = service.latest_for_symbol("BTCUSDT", statuses={"completed"})
        assert latest is not None and latest.report_id == "rpt_next"

        # 终稿覆盖同 report_id 的检查点时保留首建 created_at
        t0 = datetime(2026, 5, 4, 8, 0, tzinfo=timezone.utc)
        t1 = datetime(2026, 5, 4, 8, 12, tzinfo=timezone.utc)
        service.save(
            AnalysisReport(
                report_id="rpt_checkpoint",
                task_id="task_cp",
                symbol="ETHUSDT",
                status="partial",
                created_at=t0,
                updated_at=t0,
            )
        )
        saved_final = service.save(
            AnalysisReport(
                report_id="rpt_checkpoint",
                task_id="task_cp",
                symbol="ETHUSDT",
                status="completed",
                created_at=t1,
                updated_at=t1,
            )
        )
        assert saved_final.created_at == t0
        assert service.get("rpt_checkpoint").created_at == t0
    finally:
        storage.close()


def test_migration_v37_backs_up_db_drops_suggestion_tables_and_preserves_user_assets(
    tmp_path: Path, monkeypatch: Any
) -> None:
    db_path = tmp_path / "prophex.db"
    v36_migrations = tuple(m for m in GATEWAY_MIGRATIONS if m.version <= 36)
    monkeypatch.setattr(SQLiteStorage, "_MIGRATIONS", v36_migrations)
    seed_storage = SQLiteStorage(db_path)
    seed_storage.initialize()
    manual_alert_id = "alt_legacy_manual"
    with seed_storage.write_connection() as conn:
        conn.execute(
            """
            INSERT INTO price_alerts(
                alert_id, symbol, timeframe, source_kind, asset_id, report_id, plan_id,
                target_role, label, trigger_mode, condition, price_low, price_high,
                status, acknowledged, last_seen_price, triggered_price, triggered_at,
                created_at, updated_at
            ) VALUES (
                'alt_legacy_report', 'BTCUSDT', '1h', 'report_plan', NULL, 'rpt_legacy', NULL,
                NULL, '入场', 'touch', 'cross_any', '105', '105',
                'armed', 0, '100', NULL, NULL,
                '2026-05-01T10:00:00+00:00', '2026-05-01T10:00:00+00:00'
            )
            """
        )
        conn.execute(
            """
            INSERT INTO price_alerts(
                alert_id, symbol, timeframe, source_kind, asset_id, report_id, plan_id,
                target_role, label, trigger_mode, condition, price_low, price_high,
                status, acknowledged, last_seen_price, triggered_price, triggered_at,
                created_at, updated_at
            ) VALUES (
                ?, 'BTCUSDT', '1h', 'manual', NULL, NULL, NULL,
                NULL, '手动', 'touch', 'cross_any', '110', '110',
                'armed', 0, '100', NULL, NULL,
                '2026-05-01T10:00:00+00:00', '2026-05-01T10:00:00+00:00'
            )
            """,
            (manual_alert_id,),
        )
        conn.execute(
            "INSERT INTO reports(report_id, task_id, symbol, status, payload_json, created_at, updated_at) "
            "VALUES ('rpt_legacy', 'task_legacy', 'BTCUSDT', 'completed', '{}', "
            "'2026-05-01T10:00:00+00:00', '2026-05-01T10:05:00+00:00')"
        )
        conn.execute(
            "INSERT INTO report_inputs(report_id, symbol, payload_json, created_at, updated_at) "
            "VALUES ('rpt_legacy', 'BTCUSDT', '{}', '2026-05-01T10:00:00+00:00', '2026-05-01T10:05:00+00:00')"
        )
        conn.execute(
            "INSERT INTO settings(settings_key, payload_json, updated_at) "
            "VALUES ('global', '{\"system\":{\"language\":\"zh-CN\"}}', '2026-05-01T10:00:00+00:00')"
        )
        conn.commit()
    seed_storage.close()

    monkeypatch.setattr(SQLiteStorage, "_MIGRATIONS", GATEWAY_MIGRATIONS)
    storage = SQLiteStorage(db_path)
    storage.initialize()
    try:
        assert storage.get_migration_state().version == GATEWAY_MIGRATIONS[-1].version
        assert (tmp_path / "prophex.db.bak-v1").exists()
        with storage.read_connection() as conn:
            tables = {
                row[0]
                for row in conn.execute(
                    "SELECT name FROM sqlite_master WHERE type = 'table'"
                ).fetchall()
            }
            assert "report_suggestions" not in tables
            assert "report_suggestion_reviews" not in tables
            assert conn.execute("SELECT COUNT(*) FROM reports").fetchone()[0] == 0
            assert conn.execute("SELECT COUNT(*) FROM report_inputs").fetchone()[0] == 0
            alerts = [
                row[0] for row in conn.execute("SELECT alert_id FROM price_alerts").fetchall()
            ]
            assert alerts == [manual_alert_id]
            assert conn.execute("SELECT COUNT(*) FROM settings").fetchone()[0] == 1
    finally:
        storage.close()


def test_persisted_terminal_tasks_sweep_across_restarts_and_event_bus_hits_memory(
    tmp_path: Path, monkeypatch: Any
) -> None:
    storage = SQLiteStorage(tmp_path / "prophex.db")
    storage.initialize()
    t0 = datetime(2026, 6, 1, 12, 0, tzinfo=timezone.utc)
    try:
        old_task = Task(
            task_id="task_old_done",
            symbol="BTCUSDT",
            status=TaskStatus.completed,
            workflow_snapshot=WorkflowConfig(core_steps=[]),
            created_at=t0,
            updated_at=t0,
            started_at=t0,
            finished_at=t0,
        )
        old_session = Session(
            session_id="session_old_done",
            task_id="task_old_done",
            created_at=t0,
            status=TaskStatus.completed,
            started_at=t0,
            finished_at=t0,
        )
        req = TaskCreateRequest(symbol="BTCUSDT", workflow=WorkflowConfig(core_steps=[]))
        with storage.write_connection() as conn:
            conn.execute(
                "INSERT INTO runtime_tasks(task_id, request_json, task_json, session_json, queue_order, updated_at) "
                "VALUES (?, ?, ?, ?, ?, ?)",
                (
                    "task_old_done",
                    json.dumps(req.model_dump(mode="json")),
                    json.dumps(old_task.model_dump(mode="json")),
                    json.dumps(old_session.model_dump(mode="json")),
                    QUEUE_ORDER_UNKNOWN,
                    t0.isoformat(),
                ),
            )
            conn.execute(
                "INSERT INTO runtime_task_events(task_id, seq, payload_json, created_at) "
                "VALUES ('__market__', 1, '{}', ?)",
                (t0.isoformat(),),
            )
            conn.commit()

        later = t0 + timedelta(hours=2)
        bus = EventBus(storage, now=lambda: later)
        service = TaskService(
            bus,
            monitor_interval_seconds=60,
            max_task_retention_seconds=60.0,
            storage=storage,
            now=lambda: later,
        )
        try:
            service.restore_unfinished_tasks()
            assert storage.list_runtime_tasks() == []
            assert storage.list_runtime_task_events("__market__") == []

            bus.append("task_live", "session_live", "workflow_started", {"step": 1})
            bus.append("task_live", "session_live", "stage_started", {"step": 2})
            monkeypatch.setattr(
                storage,
                "list_runtime_task_events",
                lambda *_args, **_kwargs: (_ for _ in ()).throw(
                    AssertionError("active task events must hit EventBus memory cache")
                ),
            )
            events = bus.get_events_after_seq("task_live", 1)
            assert [item["event_type"] for item in events] == ["stage_started"]
        finally:
            service.shutdown()
    finally:
        storage.close()


def test_stream_client_queue_coalesces_tickers_and_preserves_closed_klines_and_grace_window() -> (
    None
):
    q = StreamClientQueue(maxsize=6)
    q.put_nowait({"type": "snapshot", "tickers": [], "klines": [], "connection": "connected"})
    q.put_nowait(
        {
            "type": "kline",
            "symbol": "BTCUSDT",
            "timeframe": "1m",
            "closed": True,
            "point": {"ts": "2026-06-01T00:00:00+00:00", "close": "100"},
        }
    )
    for step in range(40):
        q.put_nowait(
            {
                "type": "ticker",
                "symbol": "BTCUSDT",
                "price": str(100 + step),
                "change_24h": "+1.00%",
            }
        )
        q.put_nowait(
            {
                "type": "ticker",
                "symbol": "ETHUSDT",
                "price": str(200 + step),
                "change_24h": "+2.00%",
            }
        )
        q.put_nowait(
            {
                "type": "kline",
                "symbol": "BTCUSDT",
                "timeframe": "1m",
                "closed": False,
                "point": {"ts": "2026-06-01T00:01:00+00:00", "close": str(100 + step)},
            }
        )
    q.put_nowait(
        {
            "type": "kline",
            "symbol": "BTCUSDT",
            "timeframe": "1m",
            "closed": True,
            "point": {"ts": "2026-06-01T00:01:00+00:00", "close": "140"},
        }
    )

    drained: list[dict[str, object]] = []
    while True:
        try:
            drained.append(q.get_nowait())
        except Exception:
            break

    closed_ts = [
        cast(dict[str, object], item["point"])["ts"]
        for item in drained
        if item.get("type") == "kline" and item.get("closed") is True
    ]
    assert closed_ts == ["2026-06-01T00:00:00+00:00", "2026-06-01T00:01:00+00:00"]
    assert any(item.get("type") == "snapshot" for item in drained)
    btc_tickers = [
        item for item in drained if item.get("type") == "ticker" and item.get("symbol") == "BTCUSDT"
    ]
    assert len(btc_tickers) == 1 and btc_tickers[0]["price"] == "139"

    now = datetime(2026, 6, 1, 12, 0, 10, tzinfo=timezone.utc)
    sub_at = {"ticker": now - timedelta(seconds=5), "kline": now - timedelta(seconds=5)}
    within_grace = build_stream_delivery(
        streams=["btcusdt@ticker", "btcusdt@kline_1h"],
        last_frame_at=None,
        family_frame_at={},
        family_subscribed_at=sub_at,
        now=now,
    )
    assert within_grace.ok is True

    expired_grace = build_stream_delivery(
        streams=["btcusdt@ticker", "btcusdt@kline_1h"],
        last_frame_at=None,
        family_frame_at={},
        family_subscribed_at={
            "ticker": now - timedelta(seconds=STREAM_SILENCE_THRESHOLD_SECONDS + 5),
            "kline": now - timedelta(seconds=STREAM_SILENCE_THRESHOLD_SECONDS + 5),
        },
        now=now,
    )
    assert expired_grace.ok is False


def test_chat_lru_bounds_retry_workspace_compaction_retry_and_parallel_search_slots(
    tmp_path: Path,
) -> None:
    storage = SQLiteStorage(tmp_path / "prophex.db")
    storage.initialize()
    try:
        store = ChatSessionStore(
            storage,
            attachment_data_urls=lambda _sid, ids: {
                item: "data:image/png;base64,AAA" for item in ids
            },
            max_cached_sessions=2,
        )
        for idx in range(4):
            session = store.create_session(session_id=f"chat_s{idx}", model="deepseek-chat")
            store.append_user_message(
                session.session_id,
                content=f"hello {idx}",
                referenced_report_ids=[],
                language="zh-CN",
                attachments=[
                    ChatAttachmentModel(
                        attachment_id=f"att_{idx}",
                        name=f"chart_{idx}.png",
                        mime="image/png",
                        width=10,
                        height=10,
                        bytes=32,
                    )
                ],
            )
            store.project_ui_messages(session.session_id, language="zh-CN")
            store.project_model_history(session.session_id, supports_vision=True)

        assert len(store._events_cache) <= 2
        assert len(store._ui_cache) <= 2
        assert len(store._model_cache) <= 2
        assert len(store._attachment_url_cache) <= 2

        # 重试链保留 workspace_symbol 与 workspace_timeframe
        ws_session = store.create_session(session_id="chat_ws", model="deepseek-chat")
        store.append_event(
            ws_session.session_id,
            "turn/start",
            {
                "turn_id": "turn_1",
                "model": "deepseek-chat",
                "web_enabled": False,
                "started_at": "2026-06-01T00:00:00+00:00",
                "workspace_symbol": "DOGEUSDT",
                "workspace_timeframe": "4h",
            },
        )
        store.append_user_message(
            ws_session.session_id,
            content="看看画布",
            referenced_report_ids=[],
            language="zh-CN",
        )
        store.append_event(
            ws_session.session_id,
            "turn/end",
            {"turn_id": "turn_1", "status": "failed"},
        )
        store.append_event(
            ws_session.session_id,
            "turn/start",
            {
                "turn_id": "turn_2",
                "retry_of_turn_id": "turn_1",
                "model": "deepseek-chat",
                "web_enabled": False,
                "started_at": "2026-06-01T00:01:00+00:00",
            },
        )
        retry_source = retry_source_from_events(store.list_events("chat_ws"), "turn_2")
        assert retry_source is not None
        assert retry_source.workspace_symbol == "DOGEUSDT"
        assert retry_source.workspace_timeframe == "4h"
    finally:
        storage.close()

    # 压缩摘要器对瞬态 429 自动重试
    attempts = {"count": 0}

    class _FlakyStreamClient:
        def stream_chat(self, **_kwargs: object) -> ChatStreamResult:
            attempts["count"] += 1
            if attempts["count"] == 1:
                raise ChatProviderError("http_429_rate_limited", "429")
            return ChatStreamResult(
                text="累积摘要文本",
                thinking="",
                tool_calls=[],
                finish_reason="stop",
                usage=None,
            )

    summarizer = ChatModelSummarizer(
        cast(Any, _FlakyStreamClient()),
        lambda: ("https://api.deepseek.com/v1", "sk-test"),
    )
    assert summarizer.summarize("prompt", model="deepseek-chat") == "累积摘要文本"
    assert attempts["count"] == 2

    # web_search 仅在锁内预约 200ms 槽位，慢请求不阻塞并发请求；get_chart_assets 透传 timeframe
    active_searches = {"current": 0, "peak": 0}
    search_guard = threading.Lock()
    requested_tf: list[str] = []

    class _ConcurrentWebClient:
        def search(self, **kwargs: object) -> dict[str, object]:
            with search_guard:
                active_searches["current"] += 1
                active_searches["peak"] = max(active_searches["peak"], active_searches["current"])
            time.sleep(0.35)
            with search_guard:
                active_searches["current"] -= 1
            return {"results": [{"url": "https://example.com", "title": kwargs["query"]}]}

        def fetch(self, **_kwargs: object) -> dict[str, object]:
            return {"content": "ok"}

    class _MarketStub:
        def build_fact_snapshot(self, symbol: str, timeframe: str = "1h") -> Any:
            requested_tf.append(f"{symbol}:{timeframe}")
            raise ValueError("no local candles")

        def live_symbol_ticker(self, _symbol: str) -> dict[str, str]:
            return {}

        def live_symbol_ticker_times(self, _symbol: str) -> tuple[None, None]:
            return None, None

        def cached_derivatives_context(self, _symbol: str) -> None:
            return None

    registry = ChatToolRegistry(
        market_service=cast(Any, _MarketStub()),
        market_data_store=cast(Any, SimpleNamespace()),
        chart_asset_service=cast(
            Any,
            SimpleNamespace(list_assets=lambda _s: [], is_layers_globally_hidden=lambda: False),
        ),
        report_service=cast(Any, SimpleNamespace()),
        objective_facts_service=cast(Any, SimpleNamespace()),
        technical_analysis_service=cast(Any, SimpleNamespace()),
        web_client=cast(Any, _ConcurrentWebClient()),
        web_credential_resolver=lambda: ("https://api.deepseek.com/v1", "sk-test"),
    )
    outcomes = registry.execute_batch(
        [
            ChatToolCallPlan(call_id="c1", name="web_search", arguments='{"query":"btc"}'),
            ChatToolCallPlan(call_id="c2", name="web_search", arguments='{"query":"eth"}'),
            ChatToolCallPlan(
                call_id="c3",
                name="get_chart_assets",
                arguments='{"symbol":"DOGEUSDT","timeframe":"4h"}',
            ),
        ],
        web_enabled=True,
        budget=ToolRunBudget(turn_question="market"),
        should_stop=lambda: False,
    )
    assert all(not item.is_error for item in outcomes)
    assert active_searches["peak"] >= 2, "并发 web_search 不应被慢 I/O 串行锁死"
    assert requested_tf == ["DOGEUSDT:4h"]
