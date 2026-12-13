"""行情库的容量读数与显式清理：设置页「存储」区的唯一后端来源。

**为什么单独立一个服务**：它回答的两个问题（"占了多少盘""删掉某一个库"）与"怎么补历史数据"
不是一回事；下载服务已经接近行数预算，把清理塞进去会让那条 700 行的服务同时管取数、任务闸门
与文件删除三件事。这里只依赖存储层的三个窄口（`list_stores` / `free_bytes` / `delete_store`）
与自选的一份读数。

**低空间只是警告**：`low_space` 不构成任何下载闸门——用户已经选了"仅警告不拦截"，因此本服务
不接触 `start_download`，也不提供"空间够不够"以外的新判据。

**删除的闸门只有一条**：非终态下载任务正在写这个交易对时拒绝（409）。图表/分析正在读它时
不在这里判——那是操作系统的文件锁该管的事，删不掉会以 `StoreFileBusyError` 收场，路由译成
"稍后再试"，而不是假装删成功了。
"""

from __future__ import annotations

from collections.abc import Callable, Mapping

from prophex_gateway.models.market_data import (
    MarketStorageReport,
    MarketStoreDeleteResult,
    MarketStoreEntry,
)
from prophex_gateway.services.infra.log_service import LogService
from prophex_gateway.services.infra.protocols import (
    MarketDataStoreBackend,
    WatchlistSymbolsProvider,
)

#: 剩余空间的警告阈值（2 GiB）。它只决定界面上那一条提醒卡出不出来，不拦截下载。
LOW_DISK_FREE_BYTES = 2 * 1024**3

_LOG_CATEGORY = "gateway.market_storage"


class StoreInUseError(RuntimeError):
    """非终态下载任务正在写这个交易对：清理必须先等它结束（或先取消）。"""

    def __init__(self, symbol: str, job_id: str) -> None:
        self.symbol = symbol
        self.job_id = job_id
        super().__init__(f"market store is in use by {job_id}: {symbol}")


class MarketStorageService:
    """行情库容量读数与逐个删除；不缓存、不起线程、不联网。"""

    def __init__(
        self,
        store: MarketDataStoreBackend,
        watchlist: WatchlistSymbolsProvider,
        *,
        in_flight_symbols: Callable[[], Mapping[str, str]],
        log_service: LogService | None = None,
        on_deleted: Callable[[str], object] | None = None,
    ) -> None:
        self._store = store
        self._watchlist = watchlist
        # 回调而不是直接持有下载服务：本服务只问"哪些交易对此刻在被写"，
        # 不该看见下载任务的状态机、队列与取消旗标（接口隔离）。
        self._in_flight_symbols = in_flight_symbols
        self._log_service = log_service
        self._on_deleted = on_deleted

    def report(self) -> MarketStorageReport:
        """本机全部行情库的占用、所在卷剩余空间与低空间判断。

        排序：占用降序、同大小按 symbol 升序——清理面板第一眼该看到最占地方的那几个。
        剩余空间读不出来时 `free_bytes` / `low_space` 都是 `None`：不冒充 0，也不发警告。
        """
        watchlist = set(self._watchlist.list_symbols())
        stores = [
            MarketStoreEntry(
                symbol=item.symbol,
                bytes=item.bytes,
                in_watchlist=item.symbol in watchlist,
            )
            for item in self._store.list_stores()
        ]
        stores.sort(key=lambda item: (-item.bytes, item.symbol))
        free = self._store.free_bytes()
        return MarketStorageReport(
            total_bytes=sum(item.bytes for item in stores),
            free_bytes=free,
            threshold_bytes=LOW_DISK_FREE_BYTES,
            low_space=None if free is None else free < LOW_DISK_FREE_BYTES,
            stores=stores,
        )

    def delete(self, symbol: str) -> MarketStoreDeleteResult:
        """删除一个交易对的行情库；不要求它在自选里（孤儿库同样必须可回收）。

        非法格式由存储层的 `InvalidSymbolError` 抛给路由（422）；库里根本没有文件是
        `UnknownStoreError`（404）；文件被占用是 `StoreFileBusyError`（409）。
        """
        normalized = symbol.strip().upper()
        job_id = self._in_flight_symbols().get(normalized)
        if job_id is not None:
            raise StoreInUseError(normalized, job_id)
        reclaimed = self._store.delete_store(normalized)
        if self._on_deleted is not None:
            self._on_deleted(normalized)
        if self._log_service is not None:
            self._log_service.info(
                _LOG_CATEGORY,
                f"Market store deleted reclaimed_bytes={reclaimed}",
                symbol=normalized,
            )
        return MarketStoreDeleteResult(symbol=normalized, reclaimed_bytes=reclaimed)
