"""固定时钟注入：关键服务的时间戳、退避、静默与节流行为不再依赖真实系统时间。"""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace
from typing import Any, cast

from _clock_helpers import FixedClock
from pydantic import SecretStr

from prophex_gateway.models.alerts import PriceAlertCreateRequest, PriceAlertResponse
from prophex_gateway.models.settings import DeepSeekModelSettings
from prophex_gateway.services.alerts.alert_service import AlertService
from prophex_gateway.services.chat.session_store import ChatSessionStore
from prophex_gateway.services.infra.event_bus import EventBus
from prophex_gateway.services.infra.log_service import LogService
from prophex_gateway.services.infra.storage import SQLiteStorage
from prophex_gateway.services.market.binance_client import BinanceClientError
from prophex_gateway.services.market.constants import CACHE_TTL
from prophex_gateway.services.market.market_service import MarketService
from prophex_gateway.services.market.market_snapshot_cache import MarketSnapshotCache
from prophex_gateway.services.market.market_stream_service import MarketStreamService
from prophex_gateway.services.market.refresh_backoff import MarketRefreshBackoff
from prophex_gateway.services.market.stream_health import STREAM_SILENCE_THRESHOLD_SECONDS
from prophex_gateway.services.system.readiness_service import ReadinessService


class _SettingsStub:
    def __init__(self, model: DeepSeekModelSettings) -> None:
        self.model = model
        self.recorded: list[dict[str, object]] = []

    def get_model(self) -> DeepSeekModelSettings:
        return self.model

    def available_models(self) -> list[str]:
        return list(self.model.available_models)

    def record_model_probe(
        self, signature: tuple[str, str, str, str, str], **kwargs: object
    ) -> DeepSeekModelSettings:
        del signature
        self.recorded.append(kwargs)
        self.model = self.model.model_copy(
            update={
                "runtime_status": kwargs["runtime_status"],
                "error_message": kwargs["error_message"],
                "available_models": kwargs["available_models"],
                "last_checked_at": kwargs["last_checked_at"],
            }
        )
        return self.model


def test_readiness_probe_timestamps_come_from_injected_clock() -> None:
    clock = FixedClock()
    model = DeepSeekModelSettings(
        api_key=SecretStr("sk-test"),
        api_key_present=True,
        available_models=["deepseek-v4-flash"],
    )
    settings = _SettingsStub(model)
    provider = SimpleNamespace(list_models=lambda _model: ["deepseek-v4-flash"])
    service = ReadinessService(
        cast(Any, object()),
        cast(Any, settings),
        cast(Any, provider),
        cast(Any, SimpleNamespace()),
        clock=clock,
    )

    result = service.probe_model_connectivity()

    assert result.runtime_status == "connected"
    assert settings.recorded[-1]["last_checked_at"] == clock.now()
    assert service.updated_at == clock.now()


def test_event_bus_uses_injected_clock_for_event_timestamp() -> None:
    clock = FixedClock()
    bus = EventBus(clock=clock)

    event = bus.append("task_clock", "session_clock", "task_started", {"ok": True})

    assert event.created_at == clock.now()


def test_log_service_uses_injected_clock_for_record_timestamp(tmp_path: Path) -> None:
    clock = FixedClock()
    service = LogService(tmp_path / "gateway.log", clock=clock)
    service.initialize()
    try:
        service.info("test.source", "clock timestamp")

        entries = service.list_recent()

        assert entries[-1].ts == clock.now()
    finally:
        service.close()


def test_market_snapshot_cache_uses_injected_clock_for_ttl_and_refresh_timestamp() -> None:
    clock = FixedClock(monotonic=100.0)
    cache = MarketSnapshotCache(
        binance_client=None,
        log_service=None,
        any_stream_ticker_is_fresh=lambda: False,
        clock=clock,
    )
    assert cache.cache_expired() is True

    cache.apply_refresh_success(
        [{"symbol": "BTCUSDT"}],
        {"BTCUSDT": {"price": "100", "change_pct": "1"}},
    )

    assert cache.last_live_refresh_at() == clock.now()
    assert cache.cache_expired() is False
    clock.set_monotonic(100.0 + CACHE_TTL + 1)
    assert cache.cache_expired() is True


def test_market_refresh_backoff_uses_injected_clock() -> None:
    clock = FixedClock()
    backoff = MarketRefreshBackoff(clock=clock)
    error = BinanceClientError("http_429", retry_after_seconds=30, egress_fingerprint="direct")

    phrase = backoff.record(error)

    assert phrase == "binance_rate_limited_retry_after_30s"
    assert backoff.is_active("direct") is True
    assert backoff.retry_after_seconds("direct") == 30.0
    clock.advance(10)
    assert backoff.retry_after_seconds("direct") == 20.0
    clock.advance(20)
    assert backoff.is_active("direct") is False
    assert backoff.retry_after_seconds("direct") is None


def test_market_stream_service_uses_injected_clock_for_frame_and_silence_detection() -> None:
    class _MarketStub:
        def apply_stream_ticker(self, symbol: str, *, price: str, change_pct: str) -> None:
            del symbol, price, change_pct

        def apply_stream_kline(
            self, symbol: str, timeframe: str, point: object, closed: bool
        ) -> None:
            del symbol, timeframe, point, closed

    clock = FixedClock()
    service = MarketStreamService(
        cast(MarketService, _MarketStub()),
        stream_url="wss://example.invalid",
        clock=clock,
    )
    service._applied_streams = frozenset({"btcusdt@ticker"})

    service.handle_raw_event('{"data":{"e":"24hrTicker","s":"BTCUSDT","c":"100","P":"1"}}')

    assert service._last_family_frame_at["ticker"] == clock.now()
    assert service._last_family_monotonic["ticker"] == clock.monotonic()
    assert service._stream_is_silent() is False
    clock.advance(STREAM_SILENCE_THRESHOLD_SECONDS + 1)
    assert service._stream_is_silent() is True


def test_chat_session_store_uses_injected_clock_for_session_timestamps(tmp_path: Path) -> None:
    clock = FixedClock()
    storage = SQLiteStorage(tmp_path / "prophex.db", clock=clock)
    storage.initialize()
    try:
        store = ChatSessionStore(storage, clock=clock)
        session = store.create_session(title="fixed clock")
        assert session.created_at == clock.now_iso()
        assert session.updated_at == clock.now_iso()

        clock.advance(5)
        saved = store.save_session(session)

        assert saved.updated_at == clock.now_iso()
    finally:
        storage.close()


def test_alert_service_uses_injected_clock_for_timestamps_and_seen_price_throttle(
    tmp_path: Path,
) -> None:
    storage = SQLiteStorage(tmp_path / "prophex.db")
    storage.initialize()
    try:
        clock = FixedClock()
        fired: list[PriceAlertResponse] = []
        service = AlertService(
            storage,
            live_price_reader=lambda _symbol: "100",
            on_alert_triggered=fired.append,
            seen_price_flush_interval_seconds=20.0,
            clock=clock,
        )
        alert = service.create_alert(
            PriceAlertCreateRequest(
                symbol="BTCUSDT",
                timeframe="1h",
                source_kind="manual",
                label="突破 105",
                trigger_mode="touch",
                condition="cross_up",
                price_low="105",
            )
        )
        assert alert.created_at == clock.now()

        clock.advance(5)
        service.handle_stream_event({"type": "ticker", "symbol": "BTCUSDT", "price": "101"})
        with storage.read_connection() as conn:
            row = conn.execute(
                "SELECT last_seen_price FROM price_alerts WHERE alert_id = ?",
                (alert.alert_id,),
            ).fetchone()
        assert row is not None and row["last_seen_price"] == "100"

        clock.advance(25)
        service.handle_stream_event({"type": "ticker", "symbol": "BTCUSDT", "price": "102"})
        with storage.read_connection() as conn:
            row = conn.execute(
                "SELECT last_seen_price FROM price_alerts WHERE alert_id = ?",
                (alert.alert_id,),
            ).fetchone()
        assert row is not None and row["last_seen_price"] == "102"

        clock.advance(5)
        triggered_at = clock.now()
        service.handle_stream_event({"type": "ticker", "symbol": "BTCUSDT", "price": "106"})

        assert len(fired) == 1
        assert fired[0].triggered_at == triggered_at
        assert fired[0].updated_at == triggered_at
    finally:
        storage.close()
