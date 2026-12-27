from __future__ import annotations

import json
from collections.abc import Sequence

from prophex_gateway.contracts.generated import (
    WATCHLIST_MAX_SYMBOLS,
)
from prophex_gateway.models.market import MarketSymbolListItem
from prophex_gateway.services.infra.protocols import WatchlistStorage
from prophex_gateway.services.market.market_service import MarketService


class WatchlistOrderStaleError(Exception):
    """提交的顺序与本地列表不再是同一组交易对（客户端拿着过期列表）。"""


class WatchlistService:
    _DEFAULT_SYMBOLS = ("BTCUSDT", "ETHUSDT", "SOLUSDT")
    _DEFAULT_MARKER_KEY = "watchlist_defaults"

    def __init__(self, storage: WatchlistStorage, market_service: MarketService) -> None:
        self._storage = storage
        self._market_service = market_service

    def initialize(self, fresh_workspace: bool) -> None:
        """只在真正首次运行时播种默认自选。

        `fresh_workspace` 由启动器在 SQLite 文件尚不存在/为空时判定。已有库升级只补
        marker，不重新播种——空列表是用户明确选择后的合法状态。
        """
        if self._storage.get_settings_payload(self._DEFAULT_MARKER_KEY) is not None:
            return
        marker = json.dumps({"defaults_seeded": fresh_workspace}, ensure_ascii=False)
        if fresh_workspace:
            self._storage.seed_watchlist_defaults(
                self._DEFAULT_SYMBOLS,
                marker_key=self._DEFAULT_MARKER_KEY,
                marker_payload=marker,
            )
            return
        self._storage.upsert_settings_payload(self._DEFAULT_MARKER_KEY, marker)

    def list_symbols(self) -> list[str]:
        """只读本地自选交易对代码列表，不触发报价或历史报告查询。"""
        return [
            normalized
            for row in self._storage.list_watchlist_rows()
            if (normalized := str(row["symbol"]).strip().upper())
        ]

    def list_items(self) -> list[MarketSymbolListItem]:
        """自选列表是**本地事实**，报价是远端事实：行情源不可用只影响每一项的报价字段，
        不影响这张列表本身。这里若让 `resolve_symbols` 抛错、整张表 503，没开代理时
        前端就拿不到任何标的、连工作台与研究坞都挂载不起来。"""
        symbols = self.list_symbols()
        if not symbols:
            return []
        return self._market_service.list_symbol_items(symbols)

    def add_symbol(self, symbol: str) -> list[MarketSymbolListItem]:
        normalized = symbol.strip().upper()
        if not normalized:
            raise KeyError(symbol)
        # 新增仍走**严格**解析：这个代码必须先在网关的上游目录里存在，不能拿本地行做校验。
        self._market_service.resolve_symbol(normalized)
        if not self._storage.upsert_watchlist_symbol(normalized, max_entries=WATCHLIST_MAX_SYMBOLS):
            raise OverflowError("watchlist_limit")
        return self.list_items()

    def remove_symbol(self, symbol: str) -> list[MarketSymbolListItem]:
        self._storage.delete_watchlist_symbol(symbol.strip().upper())
        return self.list_items()

    def reorder_symbols(self, symbols: Sequence[str]) -> list[MarketSymbolListItem]:
        """整表替换顺序，不做上游解析：顺序是**本地事实**，行情源不可用时也能排。

        请求必须与当前列表是同一组交易对（元素不重复）。集合不等说明客户端拿着过期
        列表——这时候静默地"能排的排、其余的照旧"会把一次没被满足的意图说成成功。
        """
        normalized = [symbol.strip().upper() for symbol in symbols]
        if not self._storage.reorder_watchlist_symbols(normalized):
            raise WatchlistOrderStaleError("watchlist_order_stale")
        return self.list_items()
