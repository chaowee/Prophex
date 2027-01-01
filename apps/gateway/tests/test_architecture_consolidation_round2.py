"""第二轮全仓架构治理回归测试（Wave 1–3：并发/关机、传输/协议、桌面与底层存储底座）。"""

from __future__ import annotations

import asyncio
import threading
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path
from typing import Any
from unittest.mock import Mock

import pytest

from prophex_gateway.models.reports import AnalysisReport, ExecutionPlan, ExecutionPlans
from prophex_gateway.models.tasks import TaskCreateRequest, WorkflowConfig
from prophex_gateway.services.alerts.alert_event_channel import AlertEventChannel
from prophex_gateway.services.chat.turn_bus import (
    ChatEventBroker,
    ChatShuttingDownError,
    ChatTurnRegistry,
    RunningTurn,
)
from prophex_gateway.services.deterministic.plan_resolution import (
    resolve_resting_plan,
    resolve_selected_plan,
)
from prophex_gateway.services.deterministic.values import rr_meets_min
from prophex_gateway.services.infra.event_bus import EventBus
from prophex_gateway.services.infra.price_range_parser import parse_price_bounds_decimal
from prophex_gateway.services.market.stream_client_queue import StreamClientQueue
from prophex_gateway.services.report.reference_card import selected_plan_for_report
from prophex_gateway.services.report.report_outcome_parsing import parse_entry_bounds
from prophex_gateway.services.research_facts.report_review import _setup_source
from prophex_gateway.services.research_facts.volume_profile import compute_volume_profile
from prophex_gateway.services.task.task_service import (
    TaskAlreadyActiveError,
    TaskService,
    TaskShuttingDownError,
)
from prophex_gateway.services.trading.position_service import PositionService


def test_stream_client_queue_and_alert_channel_close_wakes_async_waiter() -> None:
    async def _run() -> None:
        channel = AlertEventChannel()
        _cid, q = channel.open_client()
        # 消耗初始连接事件
        initial = await q.wait_event(timeout=0.5)
        assert initial is not None and initial["type"] == "connection"

        async def _close_soon() -> None:
            await asyncio.sleep(0.02)
            channel.close_all()

        closer = asyncio.create_task(_close_soon())
        ev = await q.wait_event(timeout=5.0)
        await closer
        assert ev is None
        assert q.closed is True
        with pytest.raises(ConnectionError):
            channel.open_client()

    asyncio.run(_run())


def test_stream_client_queue_closed_ignores_late_puts() -> None:
    q = StreamClientQueue()
    q.close()
    q.put_nowait({"type": "ticker", "symbol": "BTCUSDT"})
    assert q.closed is True


def test_event_bus_does_not_respawn_writer_after_shutdown() -> None:
    storage = Mock()
    bus = EventBus(storage=storage)
    bus.append("task_1", "sess_1", "started", {})
    bus.shutdown(timeout=2.0)
    assert bus._writer is None
    # 停机后的晚到事件不得复活写线程或再写已关闭存储。
    bus.append("task_1", "sess_1", "late_event", {})
    assert bus._writer is None
    assert storage.append_runtime_task_event.call_count == 1


def test_task_service_rejects_after_shutdown_and_carries_conflict_snapshot() -> None:
    service = TaskService(EventBus(), monitor_interval_seconds=60)
    try:
        req = TaskCreateRequest(symbol="BTCUSDT", workflow=WorkflowConfig(core_steps=["technical"]))
        created = service.create_task(req)
        with pytest.raises(TaskAlreadyActiveError) as exc_info:
            service.create_task(req)
        assert exc_info.value.active_task is not None
        assert exc_info.value.active_task.task_id == created.task_id

        service.request_shutdown()
        with pytest.raises(TaskShuttingDownError):
            service.create_task(
                TaskCreateRequest(
                    symbol="ETHUSDT", workflow=WorkflowConfig(core_steps=["technical"])
                )
            )
    finally:
        service.shutdown()


def test_chat_turn_registry_and_broker_reject_after_shutdown() -> None:
    registry = ChatTurnRegistry()
    broker = ChatEventBroker()
    registry.request_shutdown()
    broker.close_all()
    with pytest.raises(ChatShuttingDownError):
        registry.register("sess_1", RunningTurn(turn_id="turn_1"))
    with pytest.raises(ChatShuttingDownError):
        broker.subscribe("sess_1")


def test_rr_min_threshold_matches_between_deterministic_and_position_service() -> None:
    # 1.196 在两位显示下为 1.20：确定性计划层与仓位估算层必须一致放行。
    assert rr_meets_min(1.196) is True
    svc = PositionService()
    result = svc.estimate(
        symbol="BTCUSDT",
        price="100",
        direction="long",
        account_capital="10000",
        risk_per_trade="1",
        entry_price_hint="100",
        stop_loss_hint="90",
        target_price_hint="111.96",
        min_rr="1.2",
    )
    assert result is not None
    assert result.watch_only_reason is None
    assert result.rr == "1.2"


def test_price_range_parser_protects_scientific_notation() -> None:
    bounds = parse_price_bounds_decimal("1.2e-5 ~ 1.5e-5")
    assert bounds == (Decimal("0.000012"), Decimal("0.000015"))
    single = parse_entry_bounds("1.2e-5", fallback=Decimal("1"))
    assert single == (Decimal("0.000012"), Decimal("0.000012"))


def test_plan_resolution_unified_across_resting_watch_and_slot_canvas_level() -> None:
    slot_plan = ExecutionPlan(
        plan_id="long_canvas",
        direction="long",
        setup="canvas_level",
        entry_zone="100 - 102",
        entry_price_hint="101",
        stop_loss="95",
        targets=["115"],
        rr="2.33",
        grade="B",
        status="actionable",
    )
    resting_only = ExecutionPlans(
        selected_direction="neutral",
        selected_plan=None,
        ruling_state="resting_watch",
        resting_plan_id="long_canvas",
        long_plan=slot_plan,
        short_plan=None,
        candidates=[],
    )
    selected, _ = resolve_selected_plan(resting_only)
    assert selected is None
    resting, _ = resolve_resting_plan(resting_only)
    assert resting is not None and resting.plan_id == "long_canvas"

    active_plans = ExecutionPlans(
        selected_direction="long",
        selected_plan="long_canvas",
        ruling_state="actionable_selected",
        long_plan=slot_plan,
        candidates=[],
    )
    report = AnalysisReport(
        report_id="rpt_1",
        task_id="task_1",
        symbol="BTCUSDT",
        status="completed",
        execution_plans=active_plans,
        created_at=datetime(2026, 1, 1, tzinfo=UTC),
        updated_at=datetime(2026, 1, 1, tzinfo=UTC),
    )
    ref_plan, _ = selected_plan_for_report(report)
    assert ref_plan is not None and ref_plan.plan_id == "long_canvas"
    assert _setup_source(report) == "canvas_level"


def test_volume_profile_preserves_micro_price_token_buckets() -> None:
    # PEPE 量级 0.000010 ~ 0.000015：自适应精度不得把所有价档塌缩到 6 位小数。
    rows: list[dict[str, Any]] = []
    for i in range(20):
        base = 0.0000100 + i * 0.00000025
        rows.append(
            {
                "ts": f"2026-01-{i + 1:02d}T00:00:00Z",
                "open": base,
                "high": base + 0.0000004,
                "low": base - 0.0000001,
                "close": base + 0.0000002,
                "volume": 1_000_000.0 if i not in (8, 9, 10) else 50_000.0,
            }
        )
    summary = compute_volume_profile(rows, symbol="PEPEUSDT", timeframe="1d", lookback_days=90)
    assert summary.status == "ok"
    distinct_mids = {bucket.price_mid for bucket in summary.buckets}
    assert len(distinct_mids) > 10


def test_parse_llm_json_handles_trailing_braces_and_rejects_replacement_char() -> None:
    """共享 LLM JSON 解析器能安全截断尾注中的花括号并拒绝 U+FFFD 乱码。"""
    from prophex_gateway.services.infra.llm_json import parse_llm_json_object

    raw = 'Here is the result:\n```json\n{"title": "Macro", "ok": true}\n```\nNote: {not json}'
    parsed = parse_llm_json_object(raw, allow_leading_prose=True)
    assert parsed.payload == {"title": "Macro", "ok": True}
    assert parsed.trailing_chars > 0

    with pytest.raises(ValueError, match="provider_text_corrupted_replacement_char"):
        parse_llm_json_object('{"title": "bad\\ufffdchar"}')


def test_proxy_runtime_websocket_proxy_respects_no_proxy_target_url() -> None:
    """ProxyRuntime.websocket_proxy(url) 按目标 URL 解析 NO_PROXY，不盲目对直连域名挂代理。"""
    from prophex_gateway.services.infra.proxy import ProxyResolver, ProxyRuntime

    resolver = ProxyResolver(
        getproxies=lambda: {
            "https": "http://127.0.0.1:7890",
            "http": "http://127.0.0.1:7890",
            "no": "fstream.binance.com",
        }
    )
    runtime = ProxyRuntime(resolver)
    assert (
        runtime.websocket_proxy("wss://fstream.binance.com/stream?streams=btcusdt@miniTicker")
        is None
    )
    assert runtime.websocket_proxy("wss://other.example.com/stream") == "http://127.0.0.1:7890"


def test_binance_spot_404_propagates_standard_code_and_caches_in_spot_perp_collector() -> None:
    """现货端点 404 通过 BinanceHttpTransport 抛出标准 http_404，使 SpotPerpFlowCollector 正确缓存缺失。"""
    import httpx

    from prophex_gateway.services.market.binance_client import BinanceClient
    from prophex_gateway.services.market.spot_perp_flow import SpotPerpFlowCollector

    hits: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        hits.append(str(request.url))
        return httpx.Response(404, text="not found")

    client = BinanceClient(
        client_factory=lambda: httpx.Client(transport=httpx.MockTransport(handler))
    )
    try:
        collector = SpotPerpFlowCollector(binance_client=client, now_ms=lambda: 1_700_000_000_000)
        perp_rows = [
            {
                "ts": "2023-11-14T20:00:00+00:00",
                "volume": "10",
                "quote_volume": "1000",
                "taker_buy_quote_volume": "550",
                "taker_buy_base_volume": "5.5",
            }
        ]
        first = collector.collect("NOSUCHUSDT", perp_1h_rows=perp_rows)
        second = collector.collect("NOSUCHUSDT", perp_1h_rows=perp_rows)
        assert first is not None and first.spot_available is False
        assert second is not None and second.spot_available is False
        assert len(hits) == 1
    finally:
        client.shutdown()


def test_chart_asset_rejects_empty_timeframes_when_timeframe_restricted() -> None:
    """timeframe_restricted 模式下 visibility_timeframes 为空必须被后端模型拒绝。"""
    from pydantic import ValidationError

    from prophex_gateway.models.chart_objects import ChartAnchor, ChartAssetCreateRequest

    with pytest.raises(ValidationError, match="chart_asset_visibility_timeframes_required"):
        ChartAssetCreateRequest(
            symbol="BTCUSDT",
            kind="horizontal_line",
            anchors=[ChartAnchor(time=datetime(2026, 1, 1, tzinfo=UTC), price="65000")],
            visibility_mode="timeframe_restricted",
            visibility_timeframes=[],
        )


def test_macro_store_user_version_migration_and_region_cooldown_reset(tmp_path: Path) -> None:
    """MacroDataStore 写入 PRAGMA user_version、拒绝未来版本并支持重连清除地区冷却。"""
    import sqlite3
    from datetime import timedelta

    from prophex_gateway.services.macro.macro_store import MacroDataStore

    db_path = tmp_path / "macro-data.db"
    store = MacroDataStore(db_path)
    store.initialize()
    try:
        now = datetime(2026, 6, 1, 12, 0, tzinfo=UTC)
        store.record_source_status(
            source="deribit",
            health="region_restricted",
            updated_at=now,
            last_error_code="http_451",
            cooldown_until=now + timedelta(minutes=30),
        )
        assert store.get_source_status("deribit").cooldown_until is not None
        cleared = store.clear_region_restricted_cooldowns(now + timedelta(seconds=5))
        assert cleared == 1
        assert store.get_source_status("deribit").cooldown_until is None
    finally:
        store.close()

    with sqlite3.connect(db_path) as conn:
        version = conn.execute("PRAGMA user_version").fetchone()[0]
        assert version == MacroDataStore.SCHEMA_VERSION
        conn.execute(f"PRAGMA user_version = {MacroDataStore.SCHEMA_VERSION + 1}")
        conn.commit()

    future_store = MacroDataStore(db_path)
    with pytest.raises(RuntimeError, match="Unsupported macro-data.db schema version"):
        future_store.initialize()


def test_chat_subscriber_queue_condition_deque_async_wakeup() -> None:
    """ChatSubscriberQueue 基于 Condition+deque 实现跨线程 async_get 立即唤醒。"""
    import asyncio
    import threading

    from prophex_gateway.services.chat.turn_bus import ChatSubscriberQueue

    q = ChatSubscriberQueue(maxsize=4)

    async def _run() -> object:
        def _producer() -> None:
            q.put_nowait(None)

        thread = threading.Thread(target=_producer, daemon=True)
        thread.start()
        item = await q.async_get(timeout=1.0)
        thread.join(timeout=1.0)
        return item

    assert asyncio.run(_run()) is None


def test_atomic_write_text_and_periodic_worker_self_join_safety(tmp_path: Path) -> None:
    """atomic_write_text 原子落盘；PeriodicWorker 允许在自身线程内调用 stop 不死锁。"""
    from prophex_gateway.services.infra.atomic_io import atomic_write_text
    from prophex_gateway.services.infra.periodic_worker import PeriodicWorker

    target = tmp_path / "nested" / "state.txt"
    atomic_write_text(target, "hello-world")
    assert target.read_text(encoding="utf-8") == "hello-world"

    ran = threading.Event()
    worker_holder: list[PeriodicWorker] = []

    def _body() -> None:
        worker_holder[0].stop(timeout=0.5)
        ran.set()

    worker = PeriodicWorker(name="test-self-stop", target=_body)
    worker_holder.append(worker)
    worker.start()
    assert ran.wait(timeout=2.0)
    worker.stop(timeout=1.0)


def test_audit_hardening_stream_shutdown_and_position_rr_rounding() -> None:
    """停机后拒绝新行情 WS 客户端、同步 StreamClientQueue 关闭立即退出、仓位 RR 半进位与门槛一致。"""
    import queue

    from prophex_gateway.services.market.market_service import MarketService
    from prophex_gateway.services.market.market_stream_service import MarketStreamService
    from prophex_gateway.services.market.stream_client_queue import StreamClientQueue
    from prophex_gateway.services.trading.position_service import PositionService

    q = StreamClientQueue(maxsize=4)
    q.close()
    with pytest.raises(queue.Empty):
        q.get(block=True, timeout=None)

    class _StubStatus:
        def get_symbol_status(self, symbol: str) -> str | None:
            return None

    stream = MarketStreamService(
        MarketService(_StubStatus()),
        stream_url="wss://fstream.binance.com",
    )
    stream.stop()
    with pytest.raises(ConnectionError, match="market_stream_stopped"):
        stream.open_client()

    # 1.185 按半进位是 1.19，满足 min_rr=1.19 时显示值也应是 "1.19" 而非银行家舍入的 "1.18"。
    pos = PositionService().estimate(
        symbol="BTCUSDT",
        price="100",
        direction="long",
        account_capital="10000",
        risk_per_trade="1",
        entry_price_hint="100",
        stop_loss_hint="90",
        target_price_hint="111.85",
        min_rr="1.19",
    )
    assert pos is not None
    assert pos.watch_only_reason is None
    assert pos.rr == "1.19"
