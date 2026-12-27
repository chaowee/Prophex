"""衍生品时间序列与快照存储：与 `MarketDataStore` 共享同一个 `MarketStoreDatabase`。

共用一个 `MarketStoreDatabase` 实例解决三件结构性问题：
1. K 线与衍生品写同一个 `<symbol>.db`，共用有界 LRU 写连接池与按标的细粒度 `symbol_lock`；
2. 读路径走 `read_session`（底层 `connect_if_exists` + SQLite URI `mode=ro`），缺失交易对返回空/None，
   绝不在磁盘上误建空库；
3. 设置页执行 `MarketDataStore.delete_store(symbol)` 或停机 `close()` 时，连接池统一驱逐释放，
   Windows NTFS 上不会残留第二个连接池持有的 `.db-wal` 句柄。
"""

from __future__ import annotations

from collections.abc import Sequence

from prophex_gateway.json_types import JSONObject
from prophex_gateway.services.infra.clock import SYSTEM_CLOCK, Clock
from prophex_gateway.services.infra.store_errors import InvalidSymbolError
from prophex_gateway.services.market_store.derivative_tables import (
    read_derivative_snapshot,
    read_derivative_tail,
    upsert_derivative_points,
    upsert_derivative_snapshot,
)
from prophex_gateway.services.market_store.storage_tables import MarketStoreDatabase
from prophex_gateway.services.market_store.store_support import SAFE_SYMBOL_PATTERN


class DerivativeDataStore:
    """`<database_dir>/<symbol>.db` 内衍生品序列与最新采集快照的本地存储门面。"""

    def __init__(self, database: MarketStoreDatabase, *, clock: Clock = SYSTEM_CLOCK) -> None:
        self._database = database
        self._clock = clock

    def upsert_series_points(
        self,
        symbol: str,
        series: str,
        period: str,
        points: Sequence[tuple[int, JSONObject]],
    ) -> None:
        self._validate_symbol(symbol)
        if not points:
            return
        updated_at = self._clock.now_iso()
        with self._database.write_session(symbol) as connection:
            upsert_derivative_points(connection, symbol, series, period, points, updated_at)

    def read_series_tail(
        self,
        symbol: str,
        series: str,
        period: str,
        limit: int,
    ) -> list[tuple[int, JSONObject]]:
        self._validate_symbol(symbol)
        if limit <= 0:
            return []
        with self._database.read_session(symbol) as opened:
            if opened is None:
                return []
            return read_derivative_tail(opened, series, period, limit)

    def save_snapshot(
        self,
        symbol: str,
        payload: JSONObject,
        collected_at: str,
    ) -> None:
        self._validate_symbol(symbol)
        updated_at = self._clock.now_iso()
        with self._database.write_session(symbol) as connection:
            upsert_derivative_snapshot(connection, symbol, payload, collected_at, updated_at)

    def read_snapshot(self, symbol: str) -> tuple[JSONObject, str] | None:
        self._validate_symbol(symbol)
        with self._database.read_session(symbol) as opened:
            if opened is None:
                return None
            stored = read_derivative_snapshot(opened, symbol)
        if stored is None:
            return None
        return stored.payload, stored.collected_at

    @staticmethod
    def _validate_symbol(symbol: str) -> None:
        if not SAFE_SYMBOL_PATTERN.match(symbol):
            raise InvalidSymbolError(f"invalid symbol for derivative store: {symbol!r}")
