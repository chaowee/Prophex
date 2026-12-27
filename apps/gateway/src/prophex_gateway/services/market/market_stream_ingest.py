"""实时行情流帧写入本地行情缓存与行情库的入口。"""

from __future__ import annotations

from collections.abc import Mapping

from prophex_gateway.services.infra.protocols import MarketDataStoreBackend
from prophex_gateway.services.market.market_symbol_service import MarketSymbolService


class MarketStreamIngest:
    """把流式 ticker / kline 落到内存行情与本地 K 线库。"""

    def __init__(
        self,
        *,
        symbol_service: MarketSymbolService,
        market_data_store: MarketDataStoreBackend | None,
    ) -> None:
        self._symbol_service = symbol_service
        self._market_data_store = market_data_store

    def apply_stream_ticker(self, symbol: str, *, price: str, change_pct: str) -> None:
        self._symbol_service.apply_stream_ticker(symbol, price=price, change_pct=change_pct)

    def apply_stream_kline(
        self, symbol: str, timeframe: str, point: Mapping[str, object], closed: bool
    ) -> None:
        self._symbol_service.apply_stream_kline_price(symbol, price=point.get("close"))
        if self._market_data_store is not None:
            self._market_data_store.apply_realtime_kline(symbol, timeframe, point, closed)

    def persist_closed_stream_kline(
        self, symbol: str, timeframe: str, point: Mapping[str, object]
    ) -> None:
        if self._market_data_store is not None:
            self._market_data_store.apply_realtime_kline(symbol, timeframe, point, True)
