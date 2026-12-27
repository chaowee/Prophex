from __future__ import annotations

from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from pydantic import ValidationError

from prophex_gateway.contracts.generated import (
    MarketDataSource,
)
from prophex_gateway.models.market import (
    MarketChartCoverage,
    MarketChartPoint,
    MarketChartResponse,
)
from prophex_gateway.models.percent import readable_percent
from prophex_gateway.models.tasks import PositionInputs, TaskCreateRequest, WorkflowConfig
from prophex_gateway.services.infra.event_bus import EventBus
from prophex_gateway.services.infra.protocols import MarketDataStoreBackend
from prophex_gateway.services.market.binance_client import BinanceClient
from prophex_gateway.services.market.fact_window import read_fact_snapshot
from prophex_gateway.services.market.market_readiness import MarketReadinessSnapshot
from prophex_gateway.services.market.market_service import MarketService
from prophex_gateway.services.market_store.store import MarketDataStore
from prophex_gateway.services.task.task_service import TaskService


def test_strict_decimal_percent_rejects_scientific_notation_and_non_finite() -> None:
    assert readable_percent("2.5") == "2.5"
    assert readable_percent("1e2") is None
    assert readable_percent("NaN") is None
    assert readable_percent("1.2.3") is None
    with pytest.raises(ValidationError):
        PositionInputs(account_capital="1e4", risk_per_trade="2")
    with pytest.raises(ValidationError):
        PositionInputs(account_capital="10000", risk_per_trade="1.2.3")


def test_refresh_success_clears_stale_degraded_readiness_snapshot() -> None:
    task_service = TaskService(EventBus(), monitor_interval_seconds=60)
    try:
        service = MarketService(task_service)
        service._readiness.readiness_snapshot = MarketReadinessSnapshot(
            status="attention",
            data_source="cached",
            detail="cached snapshot (last_success_at=old; http_451)",
            checked_at=datetime(2026, 11, 22, 9, 0, tzinfo=UTC),
        )
        service._snapshots.apply_refresh_success([], {})
        assert service._readiness.readiness_snapshot is None
    finally:
        task_service.shutdown()


def test_fact_window_marks_lagging_local_bars_as_cached_when_not_filling(tmp_path: Path) -> None:
    fixed_now_ms = int(datetime(2026, 11, 22, 12, 0, tzinfo=UTC).timestamp() * 1000)
    stale_bar_dt = datetime(2026, 11, 20, 0, 0, tzinfo=UTC)

    class EmptyKlinesProvider:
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
            return []

    store = MarketDataStore(
        tmp_path / "market",
        EmptyKlinesProvider(),
        max_pages_per_request=4,
        auto_fill_limit=600,
    )
    store.now = lambda: fixed_now_ms

    class StubFactMarket:
        _last_refresh_error: str | None = None
        _market_data_store: MarketDataStoreBackend | None = store
        _binance_client: BinanceClient | None = None

        def current_live_source(self) -> MarketDataSource:
            return "live"

        def get_chart_window(
            self,
            symbol: str,
            *,
            timeframe: str,
            limit: int,
            include_forming: bool,
            fill: bool = True,
        ) -> MarketChartResponse:
            _ = (limit, include_forming, fill)
            return MarketChartResponse(
                symbol=symbol,
                timeframe=timeframe,
                points=[
                    MarketChartPoint(
                        ts=stale_bar_dt,
                        open="90000",
                        high="90100",
                        low="89900",
                        close="90050",
                        volume="10",
                    )
                ],
                market_available=True,
                data_source="live",
                status_code=None,
                status_message="ok",
                refreshed_at=stale_bar_dt,
                coverage=MarketChartCoverage(),
            )

        def _record_fetch_error(self, error: str) -> None:
            self._last_refresh_error = error

    try:
        window = read_fact_snapshot(StubFactMarket(), "BTCUSDT", "1h")
        assert window.data_source == "cached"
    finally:
        store.close()


def test_expired_queued_task_records_queue_timeout_error_code() -> None:
    service = TaskService(EventBus(), queue_timeout_seconds=10, monitor_interval_seconds=60)
    try:
        first = service.create_task(
            TaskCreateRequest(symbol="BTCUSDT", workflow=WorkflowConfig(core_steps=[]))
        )
        service.record_workflow_started(first.task_id, total_stages=2)
        second = service.create_task(
            TaskCreateRequest(symbol="ETHUSDT", workflow=WorkflowConfig(core_steps=[]))
        )
        with service._lock:
            queued = service._tasks[second.task_id]
            queued.queued_at = datetime.now(UTC) - timedelta(seconds=120)
        service.queue.check_queue_timeout()
        expired = service.get_task(second.task_id)
        assert expired.status.value == "cancelled"
        assert expired.error == "queue_timeout"
    finally:
        service.shutdown()
