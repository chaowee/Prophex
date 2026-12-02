"""造 K 线的共用装置：`_kline` 与"窗口时间戳"生成**只有一份**。

用它的文件：`test_market_store.py`、`test_market_store_fetch.py`、`test_analysis_data_gap.py`、
`market_download_helpers.py`、`test_timeframe_grid.py`、`test_chart_request_path.py`——后三个原先
各抄了一份逐字相同的 `_kline`（`test_chart_request_path` 只差 `close`，而那是它的旋钮之一），
抄本的代价不是重复的行数，是"改一处 shape 要记得改四处"。

**为什么只收敛这些**：真正各处一致的只有"造一根 K 线"、"生成一个 1h 窗口的时间戳列"与
"把一段 K 线写进库"。各文件的**假提供者**（`_FakeKlinesProvider` / `_CountingProvider` /
`_ErroringKlinesProvider`）仍留在各自文件里——它们的调用记录形状、旋钮（`cap` / `earliest_ms` /
`fail` / `fetch_calls`）各不相同，强行合并会让"哪个文件能观察到哪个旋钮"变模糊。

它不是测试模块：文件名刻意不以 `test_` 开头，pytest 不收集它（这里只有装置，没有用例）。
"""

from __future__ import annotations

from prophex_gateway.services.market.market_service import MarketService
from prophex_gateway.services.market_store.store import TIMEFRAME_MS, MarketDataStore
from prophex_gateway.services.market_store.time_utils import epoch_ms_to_iso

HOUR_MS = TIMEFRAME_MS["1h"]


def _kline(ts_ms: int, *, close: str = "100", **extra: object) -> dict[str, object]:
    """一根确定的 1h K 线，`ts` 与生产侧同一套 ISO 转换。

    取 `test_market_store.py` 的形态（带 `close` / `extra`）为其超集：另外两个文件的 `_kline`
    只是不带额外参数地调用它（close 默认 "100" 与它们一致）。
    """
    row: dict[str, object] = {
        "ts": epoch_ms_to_iso(ts_ms),
        "open": "100",
        "high": "102",
        "low": "99",
        "close": close,
        "volume": "1000",
    }
    row.update(extra)
    return row


def _window_ts(end_epoch: int, count: int) -> list[int]:
    """`[end - (count - 1) * 1h, end]` 的连续 1h 时间戳（升序）。"""
    return [end_epoch - (count - 1 - index) * HOUR_MS for index in range(count)]


def _write(store: MarketDataStore, symbol: str, ts_ms_list: list[int]) -> None:
    """把一串 1h 时间戳对应的 K 线整段写进库（区间取首尾）。"""
    store.write_range(
        symbol,
        "1h",
        ts_ms_list[0],
        ts_ms_list[-1],
        [_kline(ts) for ts in ts_ms_list],
    )


def stub_fresh_tickers(service: MarketService) -> None:
    """把「流新鲜」摆成健康态。**两个名字都要摆**。"""
    service._symbol_service.__dict__["stream_ticker_is_fresh"] = lambda *_: True
    service._symbol_service.__dict__["any_stream_ticker_is_fresh"] = lambda *_: True
