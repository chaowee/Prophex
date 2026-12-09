from __future__ import annotations

from datetime import datetime, timedelta, timezone

from prophex_gateway.models.tasks import TaskCreateRequest, WorkflowConfig
from prophex_gateway.models.technical import (
    DerivativeMarketContext,
    MarketAnalysisSnapshot,
    MarketSnapshotCandle,
)
from prophex_gateway.services.analysis.deterministic_analysis_service import (
    DeterministicAnalysisService,
)
from prophex_gateway.services.analysis.recognition_context import build_recognized_structures
from prophex_gateway.services.deterministic.wide_targets import (
    build_target_ladder,
    recognized_levels,
)
from prophex_gateway.services.market.market_levels import MAX_BUCKETS, volume_buckets
from prophex_gateway.services.recognition.context import build_recognition_context
from prophex_gateway.services.recognition.detectors_harmonics_signals import (
    DEFAULT_DIVERGENCE_SPECS,
)
from prophex_gateway.services.recognition.detectors_market_regime import _trend_regime_flags
from prophex_gateway.services.recognition.recognition_service import RecognitionService
from prophex_gateway.services.technical.technical_analysis_service import TechnicalAnalysisService


def _series_candles(
    count: int = 80, *, start_price: float = 100.0, step_hours: int = 1
) -> list[MarketSnapshotCandle]:
    start = datetime(2026, 5, 1, 0, 0, tzinfo=timezone.utc)
    rows: list[MarketSnapshotCandle] = []
    for idx in range(count):
        ts = start + timedelta(hours=idx * step_hours)
        wave = (idx % 10) - 5
        close = start_price + wave * 1.2
        rows.append(
            MarketSnapshotCandle(
                ts=ts,
                open=f"{close - 0.5:.2f}",
                high=f"{close + 1.5:.2f}",
                low=f"{close - 1.5:.2f}",
                close=f"{close:.2f}",
                volume=f"{1000 + idx * 5:.1f}",
            )
        )
    return rows


def test_volume_buckets_caps_extreme_flash_wick_at_max_buckets() -> None:
    candles = _series_candles(40, start_price=100.0)
    # Inject an extreme flash wick 10000x larger than typical candle amplitude
    candles[-1] = candles[-1].model_copy(update={"high": "50000.00", "low": "1.00"})
    result = volume_buckets(candles, reference_range=1.0)
    assert result is not None
    _base, _width, volumes = result
    assert len(volumes) <= MAX_BUCKETS + 2


def test_recognition_context_caches_divergence_and_vpvr_snapshots() -> None:
    candles = _series_candles(60)
    ctx = build_recognition_context(
        symbol="BTCUSDT",
        timeframe="1h",
        scale="standard",
        language="zh-CN",
        closed_candles=candles,
    )
    first_div = ctx.divergence_series(DEFAULT_DIVERGENCE_SPECS)
    second_div = ctx.divergence_series(DEFAULT_DIVERGENCE_SPECS)
    assert first_div is second_div

    first_vp = ctx.volume_profile_snapshot()
    second_vp = ctx.volume_profile_snapshot()
    assert first_vp is second_vp


def test_hidden_divergence_trend_regime_flags_are_mutually_exclusive() -> None:
    # Build a series where EMA20 > EMA60 (uptrend) while last two swings make LH/LL (downtrend)
    start = datetime(2026, 5, 1, 0, 0, tzinfo=timezone.utc)
    prices = (
        [100.0 + i * 0.8 for i in range(60)]
        + [148.0, 152.0, 145.0, 140.0, 146.0, 149.0, 143.0, 138.0, 137.0, 136.0]
        + [135.0, 134.0, 136.0, 133.0, 132.0, 131.0, 130.0, 129.0]
    )
    candles = [
        MarketSnapshotCandle(
            ts=start + timedelta(hours=i),
            open=f"{p:.2f}",
            high=f"{p + 1.0:.2f}",
            low=f"{p - 1.0:.2f}",
            close=f"{p:.2f}",
            volume="1000.0",
        )
        for i, p in enumerate(prices)
    ]
    ctx = build_recognition_context(
        symbol="BTCUSDT",
        timeframe="1h",
        scale="standard",
        language="zh-CN",
        closed_candles=candles,
    )
    up, down = _trend_regime_flags(ctx)
    assert not (up and down)


def test_recognized_levels_feed_wide_target_ladder_without_creating_canvas_plans() -> None:
    candles = _series_candles(80, start_price=100.0)
    snapshot = MarketAnalysisSnapshot(
        symbol="BTCUSDT",
        timeframe="1h",
        candles=candles,
        live_price="100.50",
        live_price_at=candles[-1].ts + timedelta(minutes=10),
    )
    recognized: list[dict[str, object]] = [
        {
            "item_id": "rec_res_1",
            "timeframe": "4h",
            "family": "resistance_zone",
            "direction": "bearish",
            "title": "4H 关键阻力带",
            "reference_price": "124.50",
        }
    ]
    extracted = recognized_levels(recognized, default_timeframe="1h")
    assert len(extracted) == 1
    assert extracted[0].source == "recognized_structure"
    assert extracted[0].price == 124.5

    tech_facts = TechnicalAnalysisService().compute(snapshot)
    ladder = build_target_ladder(
        snapshot=snapshot,
        windows=tech_facts.multi_window_structure,
        recognized_structures=recognized,
        atr=2.0,
    )
    assert any(item.source == "recognized_structure" and item.price == 124.5 for item in ladder)

    # Confirm user canvas sovereignty: zero canvas_level plans created from auto-recognition
    bundle = DeterministicAnalysisService().compute(
        snapshot=snapshot,
        technical_facts=tech_facts,
        derivatives_context=DerivativeMarketContext(symbol="BTCUSDT", collected_at=candles[-1].ts),
        recognized_structures=recognized,
    )
    assert all(plan.setup != "canvas_level" for plan in bundle.execution_plans.candidates)


def test_build_recognized_structures_includes_highest_reference_timeframe() -> None:
    candles_1h = _series_candles(80, start_price=100.0, step_hours=1)
    candles_4h = _series_candles(80, start_price=100.0, step_hours=4)
    snap_1h = MarketAnalysisSnapshot(symbol="BTCUSDT", timeframe="1h", candles=candles_1h)
    snap_4h = MarketAnalysisSnapshot(symbol="BTCUSDT", timeframe="4h", candles=candles_4h)
    req = TaskCreateRequest(
        symbol="BTCUSDT",
        timeframe="1h",
        reference_timeframes=["4h"],
        workflow=WorkflowConfig(),
    )
    now_ms = int((candles_4h[-1].ts + timedelta(hours=8)).timestamp() * 1000)
    service = RecognitionService(now_ms=lambda: now_ms)
    items = build_recognized_structures(
        service,
        snapshot=snap_1h,
        request=req,
        reference_snapshots=[snap_4h],
    )
    assert all(entry.get("scope") in {"primary", "highest_reference_timeframe"} for entry in items)
    assert all(entry.get("timeframe") in {"1h", "4h"} for entry in items)
