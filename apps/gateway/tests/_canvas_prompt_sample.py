"""画布上下文那两条测试用例共享的**输入样本**：一份最小可渲染的分析载荷 + 建图层的帮手。

拆出来的理由只有一条：`test_canvas_context.py` 装不进同一份 750 行预算（**预算不抬，超了就拆**），
而"编排层交出去了没有"与"交出去的东西长什么样"是两个问题、该有两个文件。样本写两遍就会漂移成
"两个文件各自核一份不同的市场事实"。

这里的每个函数都是**一次分析的全部输入**，不是某个用例的私有细节：改动它会同时影响两条用例，
那正是想要的耦合——它们验的是同一份载荷的不同侧面。
"""

from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path

from prophex_gateway.contracts.generated import (
    ChartAssetKind,
)
from prophex_gateway.models.chart_objects import (
    ChartAnchor,
    ChartAssetCreateRequest,
    ChartAssetResponse,
)
from prophex_gateway.models.prompting import (
    DeterministicAnalysisBundle,
    SentimentAssessmentBlock,
    TechnicalAssessmentBlock,
)
from prophex_gateway.models.technical import (
    DerivativeMarketContext,
    MarketAnalysisSnapshot,
    MarketSnapshotCandle,
    NumericIndicator,
    RangeZone,
    StructureContext,
    TechnicalFacts,
)
from prophex_gateway.services.chart.chart_object_service import ChartAssetService
from prophex_gateway.services.infra.storage import SQLiteStorage

_TS = datetime(2026, 8, 13, tzinfo=timezone.utc)


def _missing_indicator() -> NumericIndicator:
    return NumericIndicator(value=None, previous=None, direction="flat", available=False)


def _technical_facts() -> TechnicalFacts:
    zone = RangeZone(lower="95", upper="105")
    return TechnicalFacts(
        symbol="BTCUSDT",
        timeframe="1d",
        generated_at=_TS,
        price="100",
        atr=_missing_indicator(),
        atr_pct=_missing_indicator(),
        structure_context=StructureContext(
            state="unknown", support_zone=zone, resistance_zone=zone
        ),
        multi_window_structure=[],
        indicator_readings=[],
        divergence_readings=[],
        candle_signals=[],
    )


def _deterministic() -> DeterministicAnalysisBundle:
    return DeterministicAnalysisBundle(
        technical_assessment=TechnicalAssessmentBlock(
            trend_bias="neutral",
            structure_state="unknown",
            momentum_bias="neutral",
            volume_confirmation="unavailable",
            volatility_regime="unknown",
            breakout_validity="unclear",
            data_quality="low",
        ),
        sentiment_assessment=SentimentAssessmentBlock(
            sentiment_bias="neutral",
            price_oi_state="insufficient",
            crowding_longs_risk="unknown",
            crowding_shorts_risk="unknown",
            flow_confirmation="unavailable",
            data_quality="low",
        ),
    )


def _derivatives() -> DerivativeMarketContext:
    return DerivativeMarketContext(
        symbol="BTCUSDT",
        collected_at=_TS,
        funding_rate="0.0001",
        global_long_short_ratio="1.0",
        taker_buy_sell_ratio="1.0",
        sentiment_direction="neutral",
        sentiment_data_completeness=0.5,
    )


def _service(tmp_path: Path) -> ChartAssetService:
    storage = SQLiteStorage(tmp_path / "prophex.db")
    storage.initialize()
    return ChartAssetService(storage)


def _create(
    service: ChartAssetService,
    *,
    kind: ChartAssetKind = "horizontal_line",
    price: str = "100",
    note: str | None = None,
) -> ChartAssetResponse:
    return service.create_asset(
        ChartAssetCreateRequest(
            symbol="btcusdt",
            kind=kind,
            anchors=[ChartAnchor(time=_TS, price=price)],
            note=note,
        )
    )


def _fib_layer(
    service: ChartAssetService,
    *,
    kind: ChartAssetKind = "fibonacci_retracement",
    prices: tuple[str, ...] = ("12000", "10000"),
) -> ChartAssetResponse:
    return service.create_asset(
        ChartAssetCreateRequest(
            symbol="BTCUSDT",
            kind=kind,
            anchors=[ChartAnchor(time=_TS, price=price) for price in prices],
        )
    )


def _snapshot() -> MarketAnalysisSnapshot:
    return MarketAnalysisSnapshot(
        symbol="BTCUSDT",
        timeframe="1d",
        candles=[
            MarketSnapshotCandle(
                ts=_TS,
                # `open` 刻意不等于 `close`：两者同值时"基准价取末根已收盘 close"与"取 open"
                # 长得一模一样，那条判据就没人守着。
                open="99.5",
                high="101",
                low="99",
                close="100",
                volume="1000",
            )
        ],
        # `live_price` 也刻意不等于 `close`：距现价类读数必须按现价基准算，
        # 与末根收盘价混用同值时那道口径同样没人守着。
        live_price="101",
        live_price_at=_TS,
    )
