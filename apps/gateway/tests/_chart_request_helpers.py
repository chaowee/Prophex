"""图表请求路径两张测试文件共用的替身与夹具（`test_chart_request_path.py` / `test_chart_window_declaration.py`）。

两张文件讲的是同一件事的两半——"这一屏怎么来的"（请求线程零联网、慢在哪、后台刷新）与"这一屏
完不完整"（声明）——所以替身必须**同源**：两份各自写一个假上游，一个补了 `start_time`
另一份忘了，测出来的就不是同一件事。私有命名（`_` 前缀）与本仓其它测试辅助模块同例。
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any, cast

from _market_store_helpers import _kline

from prophex_gateway.services.infra.clock import SYSTEM_CLOCK, Clock
from prophex_gateway.services.infra.coverage import grid_floor
from prophex_gateway.services.infra.log_service import LogService
from prophex_gateway.services.infra.protocols import SymbolStatusProvider
from prophex_gateway.services.market.binance_client import BinanceClient, BinanceClientError
from prophex_gateway.services.market.market_service import MarketService
from prophex_gateway.services.market_store.store import TIMEFRAME_MS, MarketDataStore

HOUR_MS = TIMEFRAME_MS["1h"]
KLINE_CLOSE = "101"
#: 本批测试的 K 线**close 与 open 不同值**（open 是 "100"）：末根收盘价才是图表那条线的读数，
#: 两者同值时"读了 close"与"读了 open"的缺陷分不出来。
#: 窗口右端：与 `store` 内部同一套对齐（`grid_floor`），否则写进去的那一根不在窗口的格上。
END_MS = grid_floor(1_786_000_000_000, "1h")
#: 此刻 = 库里最右那一格**往后一格**的开头，那样"写满 400 根"正好是判定窗口要的 400 根已收盘的。
NOW_MS = END_MS + HOUR_MS


class _Tasks:
    def get_symbol_status(self, symbol: str) -> str:
        return "idle"


class _Upstream:
    """上游替身：每一次调用（符号表、24h 行情、K 线页）都记下来。

    断言的目标是**调用列表本身**，不是耗时——"这次请求去上游了吗"只有一个可观测点，
    而它必须在假上游上。符号表/24h 行情与 K 线分开记，便于分辨"快照被补刷"与"库里补了几页"。
    """

    def __init__(self) -> None:
        self.calls: list[str] = []
        #: 每次 24h 行情调用时的回调：后台刷新用例用它记下"这次刷新替换掉的快照年龄"。
        self.on_ticker: Any = None
        #: 退避判据会读它（与真实 `BinanceClient` 签名一致）。
        self.egress_fingerprint = "direct"

    def get_usdtm_symbols(self) -> list[dict[str, str]]:
        self.calls.append("symbols")
        return [{"symbol": "BTCUSDT"}]

    def get_ticker_24h(self) -> dict[str, dict[str, str]]:
        if self.on_ticker is not None:
            self.on_ticker()
        self.calls.append("ticker")
        return {"BTCUSDT": {"price": "101", "change_pct": "1.25", "quote_volume": "1000"}}

    def get_klines(
        self,
        symbol: str,
        interval: str = "1h",
        limit: int = 240,
        *,
        start_time: datetime | None = None,
        end_time: datetime | None = None,
    ) -> list[dict[str, Any]]:
        self.calls.append("klines")
        interval_ms = TIMEFRAME_MS[interval]
        end_epoch = (
            grid_floor(END_MS, interval)
            if end_time is None
            else grid_floor(int(end_time.timestamp() * 1000), interval)
        )
        return [
            _kline(end_epoch - index * interval_ms, close=KLINE_CLOSE)
            for index in range(limit - 1, -1, -1)
        ]


class _FailingUpstream(_Upstream):
    """K 线一律取数失败，符号表与 24h 行情照常——"上游连不上"那条路的替身（它仍记 `klines`）。"""

    def get_klines(
        self,
        symbol: str,
        interval: str = "1h",
        limit: int = 240,
        *,
        start_time: datetime | None = None,
        end_time: datetime | None = None,
    ) -> list[dict[str, Any]]:
        self.calls.append("klines")
        raise BinanceClientError("network_error")


class _RecordingLog:
    """只记不写的 `LogService` 替身（`cast` 上去，形状够用即可）。"""

    def __init__(self) -> None:
        self.infos: list[tuple[str, str, dict[str, object]]] = []
        self.warnings: list[tuple[str, str, dict[str, object]]] = []

    def info(self, source: str, message: str, **context: object) -> None:
        self.infos.append((source, message, context))

    def warning(self, source: str, message: str, **context: object) -> None:
        self.warnings.append((source, message, context))


def service_for(
    upstream: _Upstream,
    *,
    log_service: _RecordingLog | None = None,
    store: MarketDataStore | None = None,
    clock: Clock = SYSTEM_CLOCK,
) -> MarketService:
    return MarketService(
        task_service=cast(SymbolStatusProvider, _Tasks()),
        log_service=None if log_service is None else cast(LogService, log_service),
        binance_client=cast(BinanceClient, upstream),
        market_data_store=store,
        clock=clock,
    )


def seed_snapshot(service: MarketService, upstream: _Upstream) -> None:
    """先把快照点亮（它自己会打上游），再把调用记录清空——之后的一次调用才是被测对象。"""
    assert service.refresh_readiness(force=True).data_source == "live"
    upstream.calls.clear()


def write_window(store: MarketDataStore, *, limit: int) -> None:
    """写满 [END - (limit-1) 格, END] 这一段，让窗口**不缺一根**。"""
    stamps = [END_MS - index * HOUR_MS for index in range(limit - 1, -1, -1)]
    store.write_range(
        "BTCUSDT", "1h", stamps[0], stamps[-1], [_kline(ts, close=KLINE_CLOSE) for ts in stamps]
    )


def at(ts_ms: int) -> datetime:
    return datetime.fromtimestamp(ts_ms / 1000, tz=UTC)
