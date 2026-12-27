"""行情库文件占用与单标文件清理。"""

from __future__ import annotations

from collections.abc import Callable

from prophex_gateway.models.market_store import StoreFileUsage
from prophex_gateway.services.infra.log_service import LogService
from prophex_gateway.services.market_store.storage_tables import MarketStoreDatabase
from prophex_gateway.services.market_store.store_support import HotTailBuffer

__all__ = ["MarketStoreFiles"]


class MarketStoreFiles:
    """清点与删除 `<symbol>.db` 文件，并在删除时清理对应内存热尾。"""

    def __init__(
        self,
        *,
        database: MarketStoreDatabase,
        tail: HotTailBuffer,
        validate_symbol: Callable[[str], None],
        log_service: LogService | None = None,
    ) -> None:
        self._database = database
        self._tail = tail
        self._validate_symbol = validate_symbol
        self._log_service = log_service

    def store_file_bytes(self, symbol: str) -> int | None:
        """这个交易对库文件的字节数；文件不存在时返回 `None`（"还没下过"不是"0 字节"）。

        只报主库文件（不含 WAL 旁文件）：它是这个单元是否存在的判据，而 WAL 的大小随写入
        在变、不构成"这个交易对占了多少"的答案。
        """
        self._validate_symbol(symbol)
        return self._database.file_bytes(symbol)

    def list_stores(self) -> list[StoreFileUsage]:
        """本机全部行情库的实际占用（含已不在自选的孤儿库与 WAL/SHM 旁文件）。

        只做目录枚举与 `stat`，不打开数据库、不创建文件；调用点是设置页的存储面板，
        不在请求线程里联网。
        """
        return [
            StoreFileUsage(symbol=symbol, bytes=self._database.store_disk_bytes(symbol))
            for symbol in self._database.store_symbols()
        ]

    def delete_store(self, symbol: str) -> int:
        """删除一个交易对的行情库文件，返回释放的字节数。

        **热尾必须清，哪怕删除失败**：主库可能在删除过程中已消失（部分删除），而内存里的热尾
        仍会在下一次读窗口时被并回去——那会让"已删除"看起来还有数据。清理失败时也清：
        账面上这个单元已经不可信了，留下旧热尾只会把失败伪装成成功。

        写入锁在这里是必要的：删除与 `write_range` 同时发生会让一页写入落进一个已被删掉的
        文件（Windows 上多半是 `OSError`，POSIX 上则是无声地写进一个没人看得见的 inode）。
        """
        self._validate_symbol(symbol)
        with self._database.symbol_lock(symbol):
            try:
                reclaimed = self._database.delete_store_files(symbol)
            finally:
                self._tail.pop_symbol(symbol)
        if self._log_service is not None:
            self._log_service.info(
                "gateway.market_store",
                f"Market store deleted reclaimed_bytes={reclaimed}",
                symbol=symbol,
            )
        return reclaimed
