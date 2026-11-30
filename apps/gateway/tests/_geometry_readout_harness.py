"""几何读数测试的共享夹具：一份快照/锚点/读数入口，四个 family 测试共用。"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any

from prophex_gateway.models.technical import MarketAnalysisSnapshot, MarketSnapshotCandle
from prophex_gateway.services.geometry_readout import geometry_readouts_for

START = datetime(2026, 8, 1, tzinfo=timezone.utc)


def snapshot(closes: list[str], timeframe: str = "1d") -> MarketAnalysisSnapshot:
    # 现价基准默认取末根收盘的值：这批用例钉的是读数算术本身；"close 与现价必须分得清"
    # 由 `_canvas_prompt_sample`（两者刻意不同值）与"距离按显式现价"的用例守着。
    return MarketAnalysisSnapshot(
        symbol="BTCUSDT",
        timeframe=timeframe,
        candles=[
            MarketSnapshotCandle(
                ts=START + timedelta(days=index),
                open=close,
                high=close,
                low=close,
                close=close,
                volume="1",
            )
            for index, close in enumerate(closes)
        ],
        live_price=closes[-1],
    )


def bar_time(day: int, hour: int = 0) -> str:
    return (START + timedelta(days=day, hours=hour)).isoformat().replace("+00:00", "Z")


def asset(
    kind: str,
    anchors: list[tuple[str | None, str]],
    asset_id: str = "asset-1",
) -> dict[str, Any]:
    return {
        "asset_id": asset_id,
        "kind": kind,
        "anchors": [{"time": time, "price": price} for time, price in anchors],
        "note": None,
    }


def one(chart_asset: dict[str, Any], market_snapshot: MarketAnalysisSnapshot) -> dict[str, Any]:
    readouts = geometry_readouts_for(
        [chart_asset], snapshot=market_snapshot, current_price=market_snapshot.live_price
    )
    assert len(readouts) == 1
    return readouts[0]
