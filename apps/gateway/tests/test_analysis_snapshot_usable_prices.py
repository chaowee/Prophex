"""分析快照的取数闸门：库里"读得出来但不是价格"的那一行不得进分析。

缺 OHLC 的行在行情库里存的是字符串 `"0"`（`insert_candles` 只保证这一行能解析），
而 `TechnicalAnalysisService.compute` 直接 `float(candle.close)`：占位根进序列，
EMA/ATR 被 0 拉平、首末根算出的涨跌幅成了"有出处的假数"——比崩更难发现，
因为它会以事实的身份进提示词。判据本身在 `market.market_formatting.ohlc_is_usable`（与
`deterministic/price_volume` 同一份，NaN 照旧放行是既有决定）。
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any, cast

import pytest

from prophex_gateway.models.market import MarketChartPoint
from prophex_gateway.services.market.binance_client import BinanceClient
from prophex_gateway.services.market.market_service import MarketService

START = datetime(2026, 8, 4, tzinfo=timezone.utc)


class _Tasks:
    def get_symbol_status(self, symbol: str) -> str:
        return "idle"


class _FakeBinanceClient:
    egress_fingerprint = "direct"

    def __init__(self, points: list[MarketChartPoint], *, ticker_price: str = "100") -> None:
        self._points = points
        self._ticker_price = ticker_price

    def get_usdtm_symbols(self) -> list[dict[str, Any]]:
        return [{"symbol": "BTCUSDT"}]

    def get_ticker_24h(self) -> dict[str, Any]:
        return {
            "BTCUSDT": {
                "price": self._ticker_price,
                "change_pct": "1",
                "quote_volume": "123",
                "trade_count": "456",
            }
        }

    def get_klines(
        self,
        symbol: str,
        interval: str = "1h",
        limit: int = 120,
        end_time: datetime | None = None,
    ) -> list[dict[str, Any]]:
        return [
            {
                "ts": point.ts.isoformat(),
                "open": point.open,
                "high": point.high,
                "low": point.low,
                "close": point.close,
                "volume": point.volume,
            }
            for point in self._points[:limit]
        ]


def _point(
    index: int,
    *,
    close: str = "100",
    open_: str = "99",
    high: str = "101",
    low: str = "98",
    volume: str = "10",
) -> MarketChartPoint:
    return MarketChartPoint(
        ts=START + timedelta(hours=index),
        open=open_,
        high=high,
        low=low,
        close=close,
        volume=volume,
    )


def _service_with(points: list[MarketChartPoint], *, ticker_price: str = "100") -> MarketService:
    service = MarketService(
        task_service=_Tasks(),
        binance_client=cast(BinanceClient, _FakeBinanceClient(points, ticker_price=ticker_price)),
    )
    service.ensure_snapshot_fresh()
    return service


def test_placeholder_rows_are_kept_out_of_the_analysis_frame() -> None:
    service = _service_with(
        [
            _point(0),
            _point(1, close="0", open_="0", high="0", low="0"),
            _point(2, close="103"),
        ]
    )

    snapshot = service.build_snapshot("BTCUSDT", "1h")

    assert [candle.ts for candle in snapshot.candles] == [
        START + timedelta(hours=0),
        START + timedelta(hours=2),
    ]
    assert [(candle.low, candle.close) for candle in snapshot.candles] == [
        ("98", "100"),
        ("98", "103"),
    ]


def test_a_window_of_only_placeholders_is_market_unavailable_not_zeros() -> None:
    service = _service_with(
        [_point(index, close="0", open_="0", high="0", low="0") for index in range(3)]
    )

    with pytest.raises(ValueError, match="market_unavailable"):
        service.build_snapshot("BTCUSDT", "1h")


def test_volume_is_not_judged_because_zero_volume_is_a_real_value() -> None:
    service = _service_with([_point(0, volume="0")])

    snapshot = service.build_snapshot("BTCUSDT", "1h")

    assert [candle.volume for candle in snapshot.candles] == ["0"]


def test_build_snapshot_freezes_the_ticker_live_price_with_its_moment() -> None:
    """快照把按下分析那一刻的实时价连价格时刻一起冻结。"""
    service = _service_with([_point(0)], ticker_price="100")
    service.apply_stream_ticker("BTCUSDT", price="110.5", change_pct="1.5")

    snapshot = service.build_snapshot("BTCUSDT", "1h")

    assert snapshot.live_price == "110.5"
    assert snapshot.live_price_at is not None


def test_a_placeholder_ticker_price_freezes_nothing() -> None:
    """价 `"0"` 是占位：现价保持空（连时刻一起），不拿末根收盘价（100）补位。"""
    service = _service_with([_point(0)], ticker_price="0")

    snapshot = service.build_snapshot("BTCUSDT", "1h")

    assert snapshot.live_price is None
    assert snapshot.live_price_at is None
    assert snapshot.candles[-1].close == "100"
