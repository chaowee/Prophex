"""行情库的构造入口：把 `market_store` 的实现细节留在市场服务包内。

运行时只通过这个工厂拿到已装配好的行情库与衍生品库，不直接依赖具体存储模块。
"""

from __future__ import annotations

from pathlib import Path

from prophex_gateway.services.infra.log_service import LogService
from prophex_gateway.services.market.binance_client import BinanceClient
from prophex_gateway.services.market_store.derivative_store import DerivativeDataStore
from prophex_gateway.services.market_store.store import MarketDataStore


def create_market_stores(
    *,
    database_dir: Path,
    binance_client: BinanceClient,
    max_pages_per_request: int,
    auto_fill_limit: int,
    log_service: LogService | None,
) -> tuple[MarketDataStore, DerivativeDataStore]:
    market_data_store = MarketDataStore(
        database_dir,
        binance_client,
        max_pages_per_request=max_pages_per_request,
        auto_fill_limit=auto_fill_limit,
        log_service=log_service,
    )
    return market_data_store, DerivativeDataStore(market_data_store.database)
