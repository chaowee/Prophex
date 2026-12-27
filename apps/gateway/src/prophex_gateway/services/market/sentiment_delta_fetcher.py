"""衍生品与情绪输入源的本地复用与增量补尾取数器。

把原本每次冷拉 14 路完整窗口的上游请求拆为三类精准动作：
1. 3 路价格 K 线（`5m×2`、`1h×500`、`4h×2`）：优先走 `MarketDataStore.get_window(..., include_forming=False)`，
   直接复用 `<symbol>.db` 中已覆盖的收盘 K 线并自动剥离未收盘热尾；
2. 9 路周期网格序列（`1h×500` 多空比/主动买卖比、多周期 OI 统计、`5m` 比值）与资金费率历史：
   比对当前最新应收盘网格 `grid_floor(now_ms, period)` 与库内尾窗：
   - 已齐且连续 ⇒ 0 次上游请求，直接交回本地序列；
   - 仅尾部落后若干格 ⇒ 只拉 `missing_steps + 2` 格补尾写入 `derivative_points`，再读回完整窗口
     （若合并后发现历史内部断档则自动回退一次全窗口修复）；
   - 冷启动或跨度过大 ⇒ 一次拉齐 `target_limit` 建立本地底仓；
3. 溢价指数 K 线（`1h×24`）：以开盘时间对齐，严格只把已收盘格写入 `derivative_points`，
   当刻未收盘尾格仅合并在返回数组末尾，绝不把半截收盘价冻进 SQLite。

**状态诚实性**：只要本地库落后于最新应收盘网格而触发了上游补尾，`BinanceClientError` 一律原样抛出，
交由采集层记入 `missing_sources`，绝不拿断连前的过期本地数据冒充当刻实时行情。
"""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from typing import Literal

from prophex_gateway.contracts.generated import TIMEFRAME_MS
from prophex_gateway.json_types import JSONObject, JSONValue, is_json_value
from prophex_gateway.services.infra.clock import SYSTEM_CLOCK, Clock
from prophex_gateway.services.infra.coverage import (
    grid_floor,
    last_closed_epoch,
)
from prophex_gateway.services.infra.protocols import (
    DerivativeStoreBackend,
    MarketDataStoreBackend,
)
from prophex_gateway.services.infra.time_utils import iso_to_epoch_ms
from prophex_gateway.services.market.binance_client import BinanceClient

_FIVE_MINUTES_MS = 5 * 60 * 1000
_DERIVATIVE_PERIOD_MS: dict[str, int] = {
    "5m": _FIVE_MINUTES_MS,
    **TIMEFRAME_MS,
}


def _period_grid_floor(epoch_ms: int, period: str) -> int:
    if period in TIMEFRAME_MS:
        return grid_floor(epoch_ms, period)
    step_ms = _DERIVATIVE_PERIOD_MS[period]
    return epoch_ms - (epoch_ms % step_ms)


def _row_to_json_object(row: Mapping[str, object]) -> JSONObject:
    shaped: JSONObject = {}
    for key, value in row.items():
        if isinstance(key, str) and is_json_value(value):
            shaped[key] = value
    return shaped


def _extract_positive_ts(payload: JSONObject, ts_key: str) -> int | None:
    raw: JSONValue = payload.get(ts_key)
    if isinstance(raw, int):
        return raw if raw > 0 else None
    if isinstance(raw, str) and raw.strip():
        try:
            parsed = int(raw.strip())
        except ValueError:
            return None
        return parsed if parsed > 0 else None
    return None


def _is_contiguous(points: Sequence[tuple[int, JSONObject]], step_ms: int) -> bool:
    if len(points) <= 1:
        return True
    return all(points[idx][0] - points[idx - 1][0] == step_ms for idx in range(1, len(points)))


class SentimentDeltaFetcher:
    """协调本地 K 线库、衍生品序列库与 Binance 端点的增量取数器。"""

    def __init__(
        self,
        *,
        binance_client: BinanceClient,
        market_data_store: MarketDataStoreBackend | None = None,
        derivative_store: DerivativeStoreBackend | None = None,
        now_ms: Callable[[], int] | None = None,
        clock: Clock = SYSTEM_CLOCK,
    ) -> None:
        self._client = binance_client
        self._market_data_store = market_data_store
        self._derivative_store = derivative_store
        self._now_ms: Callable[[], int] = now_ms or clock.now_ms

    def fetch_price_klines(self, symbol: str, *, timeframe: str, limit: int) -> list[JSONObject]:
        """读取已收盘价格 K 线：支持行情库的周期（1h/4h）直接复用 `MarketDataStore`，
        仅衍生品配对使用的子周期（5m）落入 `derivative_points` 增量复用并剥离未收盘尾格。
        """
        if self._market_data_store is not None and timeframe in TIMEFRAME_MS:
            rows = self._market_data_store.get_window(
                symbol,
                timeframe=timeframe,
                limit=limit,
                include_forming=False,
            )
            trimmed = rows[-limit:] if limit > 0 else []
            return [_row_to_json_object(row) for row in trimmed]
        if self._derivative_store is not None and timeframe in _DERIVATIVE_PERIOD_MS:
            return self._fetch_sub_timeframe_price_klines(
                symbol, timeframe=timeframe, target_limit=limit
            )
        upstream_rows = self._client.get_klines(symbol, interval=timeframe, limit=limit)
        return [_row_to_json_object(row) for row in upstream_rows]

    def _fetch_sub_timeframe_price_klines(
        self, symbol: str, *, timeframe: str, target_limit: int
    ) -> list[JSONObject]:
        store = self._derivative_store
        assert store is not None
        step_ms = _DERIVATIVE_PERIOD_MS[timeframe]
        current_open_ms = _period_grid_floor(self._now_ms(), timeframe)
        expected_closed_ms = current_open_ms - step_ms
        stored = store.read_series_tail(symbol, "price_klines", timeframe, target_limit)
        if (
            len(stored) >= target_limit
            and _is_contiguous(stored, step_ms)
            and stored[-1][0] >= expected_closed_ms
        ):
            return [payload for _, payload in stored[-target_limit:]]

        fetched = [
            _row_to_json_object(row)
            for row in self._client.get_klines(symbol, interval=timeframe, limit=target_limit + 1)
        ]
        closed_points: list[tuple[int, JSONObject]] = []
        for row in fetched:
            raw_ts = row.get("ts")
            ts_ms: int | None = None
            if isinstance(raw_ts, str) and raw_ts:
                try:
                    ts_ms = iso_to_epoch_ms(raw_ts)
                except ValueError:
                    ts_ms = None
            if ts_ms is None:
                ts_ms = _extract_positive_ts(row, "timestamp")
            if ts_ms is not None and ts_ms < current_open_ms:
                closed_points.append((ts_ms, row))
        if not closed_points:
            return fetched[-target_limit:]
        closed_points.sort(key=lambda item: item[0])
        store.upsert_series_points(symbol, "price_klines", timeframe, closed_points)
        merged = store.read_series_tail(symbol, "price_klines", timeframe, target_limit)
        return [payload for _, payload in merged[-target_limit:]]

    def fetch_grid_series(
        self,
        symbol: str,
        *,
        series: str,
        period: str,
        target_limit: int,
        fetch_fn: Callable[[int], Sequence[Mapping[str, str]]],
        ts_key: str = "timestamp",
        timestamp_anchor: Literal["floor", "previous_floor"] = "floor",
    ) -> list[JSONObject]:
        """按周期网格增量拉取并持久化 `/futures/data/*` 已收盘序列。

        `takerlongshortRatio` 以已完成区间的**开盘**时刻打标（`timestamp_anchor="previous_floor"`），
        其余统计表以当前整格边界打标（`timestamp_anchor="floor"`）。
        """
        store = self._derivative_store
        if store is None:
            return [_row_to_json_object(row) for row in fetch_fn(target_limit)]

        step_ms = _DERIVATIVE_PERIOD_MS[period]
        grid_ms = _period_grid_floor(self._now_ms(), period)
        expected_latest_ts = grid_ms - step_ms if timestamp_anchor == "previous_floor" else grid_ms
        stored = store.read_series_tail(symbol, series, period, target_limit)

        if (
            len(stored) >= target_limit
            and _is_contiguous(stored, step_ms)
            and stored[-1][0] >= expected_latest_ts
        ):
            return [payload for _, payload in stored[-target_limit:]]

        delta_limit = target_limit
        if stored and _is_contiguous(stored, step_ms) and stored[-1][0] < expected_latest_ts:
            missing_steps = (expected_latest_ts - stored[-1][0]) // step_ms
            if 1 <= missing_steps < max(target_limit - 2, 1) and (
                len(stored) + missing_steps >= target_limit
            ):
                delta_limit = min(target_limit, int(missing_steps) + 2)

        fetched = [_row_to_json_object(row) for row in fetch_fn(delta_limit)]
        points = self._to_timed_points(fetched, ts_key)
        if not points:
            return fetched
        store.upsert_series_points(symbol, series, period, points)
        merged = store.read_series_tail(symbol, series, period, target_limit)

        if delta_limit < target_limit and (
            len(merged) < target_limit or not _is_contiguous(merged, step_ms)
        ):
            healed = [_row_to_json_object(row) for row in fetch_fn(target_limit)]
            healed_points = self._to_timed_points(healed, ts_key)
            if healed_points:
                store.upsert_series_points(symbol, series, period, healed_points)
                merged = store.read_series_tail(symbol, series, period, target_limit)

        return [payload for _, payload in merged[-target_limit:]]

    def fetch_funding_history(self, symbol: str, *, target_limit: int = 25) -> list[JSONObject]:
        """拉取并落库最近结算的资金费率历史（默认 25 条覆盖 1h~8h 各类结算周期的完整 24h 窗口）。"""
        store = self._derivative_store
        if store is None:
            rows = self._client.get_funding_rate_history(symbol, limit=target_limit)
            return [_row_to_json_object(row) for row in rows]

        now_ms = self._now_ms()
        default_settlement_ms = 8 * TIMEFRAME_MS["1h"]
        stored = store.read_series_tail(symbol, "funding", "settlement", target_limit)
        if len(stored) >= target_limit:
            settlement_interval_ms = default_settlement_ms
            if len(stored) >= 2:
                inferred = stored[-1][0] - stored[-2][0]
                if TIMEFRAME_MS["1h"] <= inferred <= default_settlement_ms:
                    settlement_interval_ms = inferred
            if now_ms < stored[-1][0] + settlement_interval_ms:
                return [payload for _, payload in stored[-target_limit:]]

        fetched = [
            _row_to_json_object(row)
            for row in self._client.get_funding_rate_history(symbol, limit=target_limit)
        ]
        points = self._to_timed_points(fetched, "fundingTime")
        if not points:
            return fetched
        store.upsert_series_points(symbol, "funding", "settlement", points)
        merged = store.read_series_tail(symbol, "funding", "settlement", target_limit)
        return [payload for _, payload in merged[-target_limit:]]

    def fetch_premium_klines(
        self,
        symbol: str,
        *,
        interval: str = "1h",
        target_limit: int = 24,
    ) -> list[JSONObject]:
        """增量拉取溢价指数 K 线：仅持久化已收盘格，未收盘尾格仅作当刻返回不入库。"""
        store = self._derivative_store
        if store is None:
            rows = self._client.get_premium_index_klines(
                symbol, interval=interval, limit=target_limit
            )
            return [_row_to_json_object(row) for row in rows]

        now = self._now_ms()
        step_ms = TIMEFRAME_MS[interval]
        current_open_ms = grid_floor(now, interval)
        expected_closed_ms = last_closed_epoch(now, interval)
        closed_target = max(target_limit - 1, 1)
        stored_closed = store.read_series_tail(symbol, "premium_klines", interval, closed_target)

        delta_limit = target_limit
        if (
            len(stored_closed) >= closed_target
            and _is_contiguous(stored_closed, step_ms)
            and stored_closed[-1][0] <= expected_closed_ms
        ):
            missing_closed = (expected_closed_ms - stored_closed[-1][0]) // step_ms
            if missing_closed < max(target_limit - 2, 1):
                delta_limit = min(target_limit, int(missing_closed) + 2)

        fetched = [
            _row_to_json_object(row)
            for row in self._client.get_premium_index_klines(
                symbol, interval=interval, limit=delta_limit
            )
        ]
        timed = self._to_timed_points(fetched, "timestamp")
        if not timed:
            return fetched

        closed_points = [(ts, payload) for ts, payload in timed if ts < current_open_ms]
        forming_payloads = [payload for ts, payload in timed if ts >= current_open_ms]
        if closed_points:
            store.upsert_series_points(symbol, "premium_klines", interval, closed_points)

        merged_closed = store.read_series_tail(symbol, "premium_klines", interval, target_limit)
        if delta_limit < target_limit and (
            len(merged_closed) < closed_target or not _is_contiguous(merged_closed, step_ms)
        ):
            healed = [
                _row_to_json_object(row)
                for row in self._client.get_premium_index_klines(
                    symbol, interval=interval, limit=target_limit
                )
            ]
            healed_timed = self._to_timed_points(healed, "timestamp")
            healed_closed = [(ts, payload) for ts, payload in healed_timed if ts < current_open_ms]
            forming_payloads = [payload for ts, payload in healed_timed if ts >= current_open_ms]
            if healed_closed:
                store.upsert_series_points(symbol, "premium_klines", interval, healed_closed)
                merged_closed = store.read_series_tail(
                    symbol, "premium_klines", interval, target_limit
                )

        combined = [payload for _, payload in merged_closed] + forming_payloads
        return combined[-target_limit:]

    def source_tasks(
        self,
        symbol: str,
        defaults: Mapping[str, JSONValue],
    ) -> list[tuple[str, Callable[[], object], JSONValue]]:
        """组装 14 路情绪与衍生品输入源的拉取任务表：`(标签, 调用, 缺席默认值)`。"""
        client = self._client
        return [
            (
                "funding",
                lambda: self.fetch_funding_history(symbol, target_limit=25),
                defaults["funding"],
            ),
            (
                "oi_stats",
                lambda: self.fetch_grid_series(
                    symbol,
                    series="oi_stats",
                    period="5m",
                    target_limit=2,
                    fetch_fn=lambda limit: client.get_open_interest_stats(symbol, limit=limit),
                ),
                defaults["oi_stats"],
            ),
            (
                "oi_stats_1h",
                lambda: self.fetch_grid_series(
                    symbol,
                    series="oi_stats",
                    period="1h",
                    target_limit=2,
                    fetch_fn=lambda limit: client.get_open_interest_stats(
                        symbol, period="1h", limit=limit
                    ),
                ),
                defaults["oi_stats_1h"],
            ),
            (
                "oi_stats_4h",
                lambda: self.fetch_grid_series(
                    symbol,
                    series="oi_stats",
                    period="4h",
                    target_limit=2,
                    fetch_fn=lambda limit: client.get_open_interest_stats(
                        symbol, period="4h", limit=limit
                    ),
                ),
                defaults["oi_stats_4h"],
            ),
            (
                "price_klines_5m",
                lambda: self.fetch_price_klines(symbol, timeframe="5m", limit=2),
                defaults["price_klines_5m"],
            ),
            (
                "price_klines_1h",
                lambda: self.fetch_price_klines(symbol, timeframe="1h", limit=500),
                defaults["price_klines_1h"],
            ),
            (
                "price_klines_4h",
                lambda: self.fetch_price_klines(symbol, timeframe="4h", limit=2),
                defaults["price_klines_4h"],
            ),
            (
                "global_ratio",
                lambda: self.fetch_grid_series(
                    symbol,
                    series="global_ratio",
                    period="1h",
                    target_limit=500,
                    fetch_fn=lambda limit: client.get_global_long_short_ratio(
                        symbol, period="1h", limit=limit
                    ),
                ),
                defaults["global_ratio"],
            ),
            (
                "top_account_ratio",
                lambda: self.fetch_grid_series(
                    symbol,
                    series="top_account_ratio",
                    period="5m",
                    target_limit=1,
                    fetch_fn=lambda limit: client.get_top_trader_long_short_account_ratio(
                        symbol, limit=limit
                    ),
                ),
                defaults["top_account_ratio"],
            ),
            (
                "top_position_ratio",
                lambda: self.fetch_grid_series(
                    symbol,
                    series="top_position_ratio",
                    period="1h",
                    target_limit=500,
                    fetch_fn=lambda limit: client.get_top_trader_long_short_position_ratio(
                        symbol, period="1h", limit=limit
                    ),
                ),
                defaults["top_position_ratio"],
            ),
            (
                "taker_ratio",
                lambda: self.fetch_grid_series(
                    symbol,
                    series="taker_ratio",
                    period="5m",
                    target_limit=2,
                    timestamp_anchor="previous_floor",
                    fetch_fn=lambda limit: client.get_taker_buy_sell_ratio(symbol, limit=limit),
                ),
                defaults["taker_ratio"],
            ),
            (
                "taker_ratio_1h",
                lambda: self.fetch_grid_series(
                    symbol,
                    series="taker_ratio",
                    period="1h",
                    target_limit=500,
                    timestamp_anchor="previous_floor",
                    fetch_fn=lambda limit: client.get_taker_buy_sell_ratio(
                        symbol, period="1h", limit=limit
                    ),
                ),
                defaults["taker_ratio_1h"],
            ),
            ("premium", lambda: client.get_premium_index(symbol), defaults["premium"]),
            (
                "premium_klines",
                lambda: self.fetch_premium_klines(symbol, interval="1h", target_limit=24),
                defaults["premium_klines"],
            ),
        ]

    @staticmethod
    def _to_timed_points(
        rows: Sequence[JSONObject],
        ts_key: str,
    ) -> list[tuple[int, JSONObject]]:
        points: list[tuple[int, JSONObject]] = []
        for row in rows:
            ts = _extract_positive_ts(row, ts_key)
            if ts is not None:
                points.append((ts, row))
        points.sort(key=lambda item: item[0])
        return points
