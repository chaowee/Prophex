"""跨模块架构整合回归测试：单飞注册表、动态窗口、AVWAP 服务端定锚、累计不变性与对数识别。"""

from __future__ import annotations

import threading
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from prophex_gateway.models.alerts import PriceAlertCreateRequest
from prophex_gateway.models.technical import (
    MAX_DYNAMIC_ANALYSIS_BARS,
    REQUIRED_ANALYSIS_BARS,
    IndicatorSpec,
    MarketAnalysisSnapshot,
    MarketSnapshotCandle,
    required_analysis_bars_for_specs,
)
from prophex_gateway.services.alerts.alert_service import AlertService
from prophex_gateway.services.geometry_readout import geometry_readouts_for
from prophex_gateway.services.infra.background_slot import BackgroundTaskSlot
from prophex_gateway.services.infra.single_flight_job_registry import (
    SingleFlightConflictError,
    SingleFlightJobRegistry,
    SingleFlightShuttingDownError,
)
from prophex_gateway.services.infra.storage import SQLiteStorage
from prophex_gateway.services.recognition.recognition_service import RecognitionService
from prophex_gateway.services.technical.indicator_semantics import evaluate_indicators
from prophex_gateway.services.technical.indicator_spec_series import compute_spec_series


@dataclass
class _DummySlot:
    slot_id: str
    status: str
    started_at: datetime
    worker: BackgroundTaskSlot = field(default_factory=BackgroundTaskSlot)


def _make_candle(
    base: datetime, idx: int, *, o: float, h: float, low: float, c: float, v: float = 100.0
) -> MarketSnapshotCandle:
    return MarketSnapshotCandle(
        ts=base + timedelta(hours=idx),
        open=f"{o:.4f}",
        high=f"{h:.4f}",
        low=f"{low:.4f}",
        close=f"{c:.4f}",
        volume=f"{v:.2f}",
        taker_buy_base_volume=f"{v * 0.58:.2f}",
    )


def test_single_flight_registry_enforces_single_flight_active_lookup_and_shutdown() -> None:
    now = datetime(2026, 6, 1, tzinfo=UTC)
    registry = SingleFlightJobRegistry[_DummySlot, tuple[str, str]](
        snapshot=lambda s: (s.slot_id, s.status),
        is_terminal=lambda s: s.status in {"completed", "failed", "cancelled"},
    )
    gate = threading.Event()
    slot1 = _DummySlot(slot_id="job_1", status="running", started_at=now)
    assert registry.reserve("job_1", slot1) == ("job_1", "running")
    assert registry.active() == ("job_1", "running")

    slot2 = _DummySlot(slot_id="job_2", status="running", started_at=now + timedelta(seconds=1))
    with pytest.raises(SingleFlightConflictError) as exc_info:
        registry.reserve("job_2", slot2)
    assert exc_info.value.active_snapshot == ("job_1", "running")

    def worker() -> None:
        gate.wait(timeout=2.0)
        with registry.lock:
            slot1.status = "completed"
            registry.release_active_locked("job_1")

    registry.start_worker("job_1", slot1, worker, name="test-sf-1")
    gate.set()
    registry.join(timeout=2.0)
    assert registry.active() is None
    assert registry.get("job_1") == ("job_1", "completed")

    registry.request_shutdown()
    with pytest.raises(SingleFlightShuttingDownError):
        registry.reserve("job_3", _DummySlot(slot_id="job_3", status="running", started_at=now))


def test_required_analysis_bars_expands_for_long_indicators_and_caps_at_max() -> None:
    assert required_analysis_bars_for_specs(None) == REQUIRED_ANALYSIS_BARS
    assert required_analysis_bars_for_specs([IndicatorSpec(type="ema", params=[20, 50])]) == 600
    assert required_analysis_bars_for_specs([IndicatorSpec(type="ema", params=[300])]) == 900
    assert (
        required_analysis_bars_for_specs([IndicatorSpec(type="ma", params=[2000])])
        == MAX_DYNAMIC_ANALYSIS_BARS
    )


def test_anchored_vwap_readout_uses_extended_store_snapshot_when_anchor_predates_window() -> None:
    base = datetime(2026, 1, 1, tzinfo=UTC)
    full_candles = [
        _make_candle(base, i, o=100.0 + i, h=102.0 + i, low=99.0 + i, c=101.0 + i, v=50.0)
        for i in range(120)
    ]
    short_snapshot = MarketAnalysisSnapshot(
        symbol="BTCUSDT",
        timeframe="1h",
        candles=full_candles[-40:],
    )
    anchor_time = full_candles[10].ts
    asset = {
        "asset_id": "avwap_old",
        "kind": "anchored_vwap",
        "anchors": [{"time": anchor_time.isoformat(), "price": "110.0"}],
    }

    without_ext = geometry_readouts_for([asset], snapshot=short_snapshot, current_price="220.0")
    assert without_ext[0]["readout_status"] == "unavailable"
    assert without_ext[0]["unavailable_reason"] == "anchor_outside_window"

    with_ext = geometry_readouts_for(
        [asset],
        snapshot=short_snapshot,
        current_price="220.0",
        anchored_snapshot_reader=lambda dt: MarketAnalysisSnapshot(
            symbol="BTCUSDT",
            timeframe="1h",
            candles=[c for c in full_candles if c.ts >= dt],
        ),
    )
    assert with_ext[0]["readout_status"] == "ok"
    assert with_ext[0]["values"]["bars_accumulated"] == 110


def test_alert_service_create_alert_anchors_anchored_vwap_from_server_reader(
    tmp_path: Path,
) -> None:
    storage = SQLiteStorage(tmp_path / "prophex.db")
    storage.initialize()
    try:
        service = AlertService(
            storage,
            live_price_reader=lambda _sym: "105.00",
            anchored_vwap_reader=lambda asset_id, tf: (
                "102.3450" if asset_id == "ast_avwap" and tf == "1h" else None
            ),
        )
        created = service.create_alert(
            PriceAlertCreateRequest(
                symbol="BTCUSDT",
                timeframe="1h",
                source_kind="canvas_asset",
                asset_id="ast_avwap",
                target_role="anchored_vwap",
                label="AVWAP",
                trigger_mode="touch",
                condition="cross_any",
                price_low="101.99",
                price_high="101.99",
            )
        )
        assert created.price_low == "102.3450"
        assert created.price_high == "102.3450"
    finally:
        storage.close()


def test_cumulative_flow_readings_are_shift_invariant_and_roc_warmup_is_exact() -> None:
    closes = [100.0 + (i % 7) * 1.5 + i * 0.2 for i in range(120)]
    highs = [c + 1.0 for c in closes]
    lows = [c - 1.0 for c in closes]
    opens = [c - 0.3 for c in closes]
    volumes = [100.0 + (i % 5) * 10.0 for i in range(120)]
    taker_buys: list[float | None] = [
        v * (0.6 if i % 2 == 0 else 0.45) for i, v in enumerate(volumes)
    ]
    atr_series: list[float | None] = [2.0 for _ in closes]

    specs = [IndicatorSpec(type="cvd", params=[20]), IndicatorSpec(type="obv", params=[20])]
    full_readings, _ = evaluate_indicators(
        specs,
        opens=opens,
        highs=highs,
        lows=lows,
        closes=closes,
        volumes=volumes,
        taker_buy_volumes=taker_buys,
        atr_series=atr_series,
    )
    tail_readings, _ = evaluate_indicators(
        specs,
        opens=opens[40:],
        highs=highs[40:],
        lows=lows[40:],
        closes=closes[40:],
        volumes=volumes[40:],
        taker_buy_volumes=taker_buys[40:],
        atr_series=atr_series[40:],
    )

    for full_r, tail_r in zip(full_readings, tail_readings, strict=True):
        full_map = {line.name: line.value for line in full_r.lines}
        tail_map = {line.name: line.value for line in tail_r.lines}
        assert full_map == tail_map

    roc_spec = IndicatorSpec(type="roc", params=[12, 6])
    roc_series = compute_spec_series(
        roc_spec, opens=opens, highs=highs, lows=lows, closes=closes, volumes=volumes
    )
    assert roc_series["roc"][1] == 13
    assert roc_series["ma_roc"][1] == 18


def test_recognition_fibonacci_respects_log_price_scale() -> None:
    base = datetime(2026, 1, 1, tzinfo=UTC)
    # 构造 10 → 100 的大涨幅推动段再回调至 ~31.6（对数 50% 档 vs 线性 76% 档）。
    prices: list[float] = [10.0] * 15
    for step in range(1, 21):
        prices.append(10.0 * (10.0 ** (step / 20.0)))
    # 回调 10 根至对数 0.50 位置 (~31.62)
    for step in range(1, 11):
        prices.append(100.0 * ((31.62 / 100.0) ** (step / 10.0)))
    candles = [
        _make_candle(
            base,
            i,
            o=p * 0.99,
            h=p * 1.02,
            low=p * 0.98,
            c=p,
        )
        for i, p in enumerate(prices)
    ]
    now_ms = int((base + timedelta(hours=len(candles) + 2)).timestamp() * 1000)
    svc = RecognitionService(now_ms=lambda: now_ms)
    linear_res = svc.scan(
        symbol="BTCUSDT", timeframe="1h", candles=candles, scale="standard", price_scale="linear"
    )
    log_res = svc.scan(
        symbol="BTCUSDT", timeframe="1h", candles=candles, scale="standard", price_scale="log"
    )
    lin_fib = [item for item in linear_res.items if item.family == "fib_retracement"]
    log_fib = [item for item in log_res.items if item.family == "fib_retracement"]
    # 31.62 对应线性回撤 ~76%（超出 33%-70% 门槛），对应对数回撤 ~50%（精准命中 0.5 档）。
    assert len(lin_fib) == 0
    assert len(log_fib) == 1
    assert "0.5" in log_fib[0].title
