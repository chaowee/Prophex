from __future__ import annotations

from datetime import datetime, timedelta, timezone

from prophex_gateway.models.chart_objects import ChartAnchor, ChartAssetPayload
from prophex_gateway.models.recognition import RecognitionItem
from prophex_gateway.models.technical import (
    MarketAnalysisSnapshot,
    MarketSnapshotCandle,
    NumericIndicator,
    RangeZone,
    StructureContext,
    TechnicalFacts,
)
from prophex_gateway.services.analysis.deterministic_analysis_service import (
    DeterministicAnalysisService,
)
from prophex_gateway.services.market.forming_bar import (
    build_forming_bar_context,
    extract_forming_candle_from_store_rows,
)
from prophex_gateway.services.recognition.intrabar_overlay import annotate_intrabar_status
from prophex_gateway.services.technical.signal_event_service import build_signal_events


def _closed_candles(count: int = 35, *, base: float = 100.0) -> list[MarketSnapshotCandle]:
    start = datetime(2026, 6, 1, 0, 0, tzinfo=timezone.utc)
    rows: list[MarketSnapshotCandle] = []
    for idx in range(count):
        ts = start + timedelta(hours=idx)
        c = base + (idx % 3 - 1) * 0.4
        rows.append(
            MarketSnapshotCandle(
                ts=ts,
                open=f"{c:.2f}",
                high=f"{c + 1.0:.2f}",
                low=f"{c - 1.0:.2f}",
                close=f"{c:.2f}",
                volume="1000.0",
            )
        )
    return rows


def _technical_facts(price: str = "100.00", atr: str = "2.00") -> TechnicalFacts:
    return TechnicalFacts(
        symbol="BTCUSDT",
        timeframe="1h",
        price=price,
        generated_at=datetime(2026, 6, 2, 11, 0, tzinfo=timezone.utc),
        atr=NumericIndicator(value=atr, previous=atr, direction="flat"),
        atr_pct=NumericIndicator(value="2.00", previous="2.00", direction="flat"),
        structure_context=StructureContext(
            state="区间震荡",
            state_code="range",
            support_zone=RangeZone(lower="97.00", upper="98.50"),
            resistance_zone=RangeZone(lower="101.50", upper="103.00"),
        ),
    )


def test_extract_forming_candle_rejects_already_closed_tail() -> None:
    closed_open = datetime(2026, 6, 2, 10, 0, tzinfo=timezone.utc)
    now_ms = int(datetime(2026, 6, 2, 11, 20, tzinfo=timezone.utc).timestamp() * 1000)
    rows = [
        {
            "ts": closed_open.isoformat(),
            "open": "100",
            "high": "101",
            "low": "99",
            "close": "100.5",
            "volume": "500",
        }
    ]
    assert extract_forming_candle_from_store_rows(rows, timeframe="1h", now_ms=now_ms) is None

    forming_open = datetime(2026, 6, 2, 11, 0, tzinfo=timezone.utc)
    rows.append(
        {
            "ts": forming_open.isoformat(),
            "open": "100.5",
            "high": "101.0",
            "low": "94.0",
            "close": "95.0",
            "volume": "2400",
        }
    )
    extracted = extract_forming_candle_from_store_rows(rows, timeframe="1h", now_ms=now_ms)
    assert extracted is not None
    assert extracted.ts == forming_open
    assert extracted.low == "94.0"


def test_build_forming_bar_context_flags_sharp_selloff_without_touching_closed_bars() -> None:
    candles = _closed_candles()
    forming_open = candles[-1].ts + timedelta(hours=1)
    forming = MarketSnapshotCandle(
        ts=forming_open,
        open="100.00",
        high="100.20",
        low="94.80",
        close="95.00",
        volume="5200.0",
    )
    snapshot = MarketAnalysisSnapshot(
        symbol="BTCUSDT",
        timeframe="1h",
        candles=candles,
        forming_bar_candle=forming,
        live_price="94.90",
        live_price_at=forming_open + timedelta(minutes=30),
    )
    facts = _technical_facts(price=candles[-1].close, atr="2.00")

    ctx = build_forming_bar_context(snapshot, technical_facts=facts, language="zh-CN")
    assert ctx is not None
    assert ctx.elapsed_pct == 0.5
    assert ctx.breached_structure_edge == "below_support"
    assert ctx.shock_alert is True
    assert ctx.shock_direction == "bearish"
    assert ctx.shock_summary is not None and "盘中" in ctx.shock_summary

    from prophex_gateway.models.technical import DerivativeMarketContext

    deterministic = DeterministicAnalysisService().compute(
        snapshot=snapshot,
        technical_facts=facts,
        derivatives_context=DerivativeMarketContext(symbol="BTCUSDT", collected_at=forming_open),
    )
    events = build_signal_events(
        snapshot=snapshot,
        technical_facts=facts,
        derivatives_context=None,
        deterministic_analysis=deterministic,
        language="zh-CN",
    )
    shock_events = [item for item in events if item.indicator == "intrabar_regime_shock"]
    assert len(shock_events) == 1
    assert shock_events[0].direction == "bearish"
    assert shock_events[0].strength == "strong"


def test_build_forming_bar_context_stays_quiet_on_routine_intrabar_drift() -> None:
    candles = _closed_candles()
    forming_open = candles[-1].ts + timedelta(hours=1)
    snapshot = MarketAnalysisSnapshot(
        symbol="BTCUSDT",
        timeframe="1h",
        candles=candles,
        forming_bar_candle=MarketSnapshotCandle(
            ts=forming_open,
            open="100.00",
            high="100.50",
            low="99.60",
            close="100.20",
            volume="800.0",
        ),
        live_price="100.20",
        live_price_at=forming_open + timedelta(minutes=15),
    )
    ctx = build_forming_bar_context(snapshot, technical_facts=_technical_facts(), language="en-US")
    assert ctx is not None
    assert ctx.shock_alert is False
    assert ctx.breached_structure_edge == "none"
    assert ctx.shock_summary is None


def test_recognition_intrabar_overlay_marks_breached_without_mutating_geometry() -> None:
    now = datetime(2026, 6, 2, 12, 0, tzinfo=timezone.utc)
    support_draft = ChartAssetPayload(
        kind="horizontal_line",
        anchors=[ChartAnchor(time=now, price="100.00")],
    )
    support_item = RecognitionItem(
        item_id="rec_support_1",
        category="sr_fib",
        family="support_zone",
        direction="bullish",
        state="active",
        title="关键支撑位 100.00",
        freshness_label="当前生效",
        evidence="3 触支撑",
        bars_ago=0,
        score=70.0,
        focus_start_time=now,
        focus_end_time=now,
        reference_price="100.00",
        preview_draft=support_draft,
        adopt_draft=support_draft,
    )
    div_item = support_item.model_copy(
        update={
            "item_id": "rec_div_1",
            "category": "signal_divergence",
            "family": "regular_divergence",
        }
    )

    breached = annotate_intrabar_status(
        [support_item, div_item],
        live_price=98.5,
        latest_atr=2.0,
        price_digits=2,
        language="zh-CN",
    )
    assert breached[0].intrabar_status == "breached"
    assert breached[0].intrabar_note is not None and "98.50" in breached[0].intrabar_note
    assert breached[0].preview_draft == support_draft
    assert breached[0].score == 70.0
    assert breached[1].intrabar_status == "unknown"

    intact = annotate_intrabar_status(
        [support_item],
        live_price=100.5,
        latest_atr=2.0,
        price_digits=2,
        language="en-US",
    )
    assert intact[0].intrabar_status == "intact"
    assert intact[0].intrabar_note is None
