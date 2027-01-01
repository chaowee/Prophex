"""触价提醒所需的行情读取适配器。

提醒服务只通过这个适配器读取锚定均价与已收盘 K 线，读取逻辑留在 alerts 包内，
装配根只负责接线。
"""

from __future__ import annotations

from collections.abc import Sequence
from datetime import datetime
from threading import current_thread
from typing import Protocol

from prophex_gateway.contracts.generated import TIMEFRAME_MS
from prophex_gateway.services.alerts.crossing import (
    ClosedCandleSample,
    parse_closed_candle_samples,
)
from prophex_gateway.services.chart.chart_object_service import ChartAssetService
from prophex_gateway.services.geometry_readout import geometry_readouts_for
from prophex_gateway.services.infra.coverage import last_closed_epoch
from prophex_gateway.services.infra.log_service import LogService
from prophex_gateway.services.market.market_service import MarketService


class _ClosedCandleStore(Protocol):
    def now(self) -> int: ...

    def ensure_range(
        self,
        symbol: str,
        timeframe: str,
        start_epoch: int,
        end_epoch: int,
        *,
        max_pages: int | None = None,
    ) -> bool: ...

    def read_range_local(
        self,
        symbol: str,
        timeframe: str,
        start_epoch: int,
        end_epoch: int,
        limit: int,
    ) -> list[dict[str, object]]: ...


class AlertMarketReaders:
    def __init__(
        self,
        *,
        chart_asset_service: ChartAssetService,
        market_service: MarketService,
        market_data_store: _ClosedCandleStore,
        log_service: LogService | None = None,
    ) -> None:
        self._chart_asset_service = chart_asset_service
        self._market_service = market_service
        self._market_data_store = market_data_store
        self._log_service = log_service

    def anchored_vwap_price(self, asset_id: str, timeframe: str) -> str | None:
        asset = self._chart_asset_service.get_asset(asset_id)
        if asset is None or asset.kind != "anchored_vwap":
            return None
        snapshot = None
        if asset.anchors and asset.anchors[0].time is not None:
            anchor_dt = asset.anchors[0].time
            anchored_fn = getattr(self._market_service, "build_anchored_snapshot", None)
            if callable(anchored_fn):
                snapshot = anchored_fn(asset.symbol, timeframe, anchor_dt)
        if snapshot is None:
            try:
                fact = self._market_service.build_fact_snapshot(asset.symbol, timeframe)
                snapshot = fact.snapshot
            except (ValueError, OSError):
                return None
        if snapshot is None:
            return None
        readouts = geometry_readouts_for(
            [asset.model_dump(mode="json")],
            snapshot=snapshot,
            current_price=self._market_service.live_symbol_ticker(asset.symbol).get("price"),
        )
        if not readouts:
            return None
        values = readouts[0].get("values")
        vwap_val = values.get("vwap_price") if isinstance(values, dict) else None
        return str(vwap_val) if isinstance(vwap_val, str) and vwap_val else None

    def closed_candles_since(
        self, symbol: str, timeframe: str, since: datetime
    ) -> Sequence[ClosedCandleSample]:
        interval_ms = TIMEFRAME_MS.get(timeframe)
        if interval_ms is None:
            return []
        last_closed = last_closed_epoch(self._market_data_store.now(), timeframe)
        since_ms = int(since.timestamp() * 1000)
        start_ms = max(0, since_ms - interval_ms + 1)
        if last_closed < 0 or start_ms > last_closed:
            return []
        if (
            self._market_service.current_live_source() == "live"
            and current_thread().name != "prophex-market-stream"
        ):
            try:
                self._market_data_store.ensure_range(
                    symbol, timeframe, start_ms, last_closed, max_pages=1
                )
            except (OSError, RuntimeError, ValueError):
                if self._log_service is not None:
                    self._log_service.debug(
                        "gateway.alerts",
                        f"Offline candle gap fill skipped for {symbol} {timeframe}",
                    )
        try:
            rows = self._market_data_store.read_range_local(
                symbol, timeframe, start_ms, last_closed, limit=500
            )
        except (OSError, ValueError):
            return []
        return parse_closed_candle_samples(
            rows, interval_ms=interval_ms, since_ms=since_ms, last_closed=last_closed
        )
