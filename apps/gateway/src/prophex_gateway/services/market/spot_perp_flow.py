"""Binance 公开现货 K 线与永续合约同窗口主动流及成交额轻量对照。

只服务单标的分析采集阶段（不在自选后台预热中批量探测）：
- 免 API Key 读取公开现货 K 线（优先 `https://data-api.binance.vision/api/v3/klines`，失败单次回退主站）；
- 按已收盘 K 线开盘时间戳精确对齐现货与永续窗口，计算主动买占比剪刀差与现期成交额比；
- 若该永续合约无对应现货交易对（HTTP 400）或请求超时/失败，诚实返回 `spot_available=False`，
  不阻塞分析主流程，也不计入衍生品情绪源缺失率。
"""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from typing import Final

from prophex_gateway._utils import safe_float
from prophex_gateway.contracts.generated import (
    TIMEFRAME_MS,
    SpotPerpFlowState,
)
from prophex_gateway.models.technical import SpotPerpFlowContext
from prophex_gateway.services.infra.cache_utils import TTLLRUCache
from prophex_gateway.services.infra.clock import SYSTEM_CLOCK, Clock
from prophex_gateway.services.infra.coverage import grid_floor
from prophex_gateway.services.infra.protocols import MarketDataStoreBackend
from prophex_gateway.services.infra.time_utils import iso_to_epoch_ms
from prophex_gateway.services.market.binance_client import BinanceClient, BinanceClientError
from prophex_gateway.services.market.constants import SENTIMENT_CACHE_TTL_SECONDS

SPOT_PERP_TIMEFRAME: Final[str] = "1h"
SPOT_PERP_WINDOW_BARS: Final[int] = 12
SPOT_PERP_MIN_ALIGNED_BARS: Final[int] = 4
_BUY_DOMINANT_RATIO: Final[float] = 0.52
_SELL_DOMINANT_RATIO: Final[float] = 0.48
_OPPOSING_NEUTRAL_CEIL: Final[float] = 0.49
_OPPOSING_NEUTRAL_FLOOR: Final[float] = 0.51
_SIGNIFICANT_SPREAD: Final[float] = 0.03


def _bar_epoch_ms(row: Mapping[str, object]) -> int | None:
    raw_ts = row.get("ts")
    if isinstance(raw_ts, str) and raw_ts:
        try:
            return iso_to_epoch_ms(raw_ts)
        except ValueError:
            return None
    raw_epoch = row.get("timestamp")
    if isinstance(raw_epoch, int) and raw_epoch > 0:
        return raw_epoch
    if isinstance(raw_epoch, str) and raw_epoch.isdigit():
        parsed = int(raw_epoch)
        return parsed if parsed > 0 else None
    return None


def _bar_volumes(row: Mapping[str, object]) -> tuple[float, float, float, float] | None:
    """提取 `(quote_vol, taker_buy_quote, base_vol, taker_buy_base)`；主成交量不可用时返回 `None`。"""
    base_vol = safe_float(row.get("volume"))
    if base_vol is None or base_vol <= 0:
        return None
    quote_vol = safe_float(row.get("quote_volume"))
    taker_quote = safe_float(row.get("taker_buy_quote_volume"))
    taker_base = safe_float(row.get("taker_buy_base_volume"))
    return (
        quote_vol if quote_vol is not None and quote_vol > 0 else 0.0,
        taker_quote if taker_quote is not None and taker_quote >= 0 else -1.0,
        base_vol,
        taker_base if taker_base is not None and taker_base >= 0 else -1.0,
    )


def classify_spot_perp_divergence(
    spot_buy_ratio: float,
    perp_buy_ratio: float,
) -> SpotPerpFlowState:
    """根据同窗口现货与永续主动买占比（0.50 为均衡中轴）划分订单流主导状态。"""
    spread = spot_buy_ratio - perp_buy_ratio
    spot_dev = spot_buy_ratio - 0.50
    perp_dev = perp_buy_ratio - 0.50

    if spot_buy_ratio >= _BUY_DOMINANT_RATIO and perp_buy_ratio >= _BUY_DOMINANT_RATIO:
        if spread >= _SIGNIFICANT_SPREAD:
            return "spot_leading_buy"
        if spread <= -0.05:
            return "perp_leverage_buy"
        return "aligned_buy"

    if spot_buy_ratio <= _SELL_DOMINANT_RATIO and perp_buy_ratio <= _SELL_DOMINANT_RATIO:
        if spread <= -_SIGNIFICANT_SPREAD:
            return "spot_leading_sell"
        if spread >= 0.05:
            return "perp_leverage_sell"
        return "aligned_sell"

    if spot_buy_ratio >= _BUY_DOMINANT_RATIO:
        if perp_buy_ratio <= _SELL_DOMINANT_RATIO and abs(perp_dev) > abs(spot_dev):
            return "perp_leverage_sell"
        if perp_buy_ratio <= _OPPOSING_NEUTRAL_CEIL or spread >= _SIGNIFICANT_SPREAD:
            return "spot_leading_buy"
        return "balanced"

    if spot_buy_ratio <= _SELL_DOMINANT_RATIO:
        if perp_buy_ratio >= _BUY_DOMINANT_RATIO and abs(perp_dev) >= abs(spot_dev):
            return "perp_leverage_buy"
        if perp_buy_ratio >= _OPPOSING_NEUTRAL_FLOOR or spread <= -_SIGNIFICANT_SPREAD:
            return "spot_leading_sell"
        return "balanced"

    if perp_buy_ratio >= _BUY_DOMINANT_RATIO and spread <= -_SIGNIFICANT_SPREAD:
        return "perp_leverage_buy"
    if perp_buy_ratio <= _SELL_DOMINANT_RATIO and spread >= _SIGNIFICANT_SPREAD:
        return "perp_leverage_sell"
    return "balanced"


def compute_spot_perp_flow(
    spot_rows: Sequence[Mapping[str, object]],
    perp_rows: Sequence[Mapping[str, object]],
    *,
    timeframe: str = SPOT_PERP_TIMEFRAME,
    now_ms: int | None = None,
    window_bars: int = SPOT_PERP_WINDOW_BARS,
) -> SpotPerpFlowContext:
    """按精确时间戳对齐已收盘现货与永续 K 线，输出订单流对照上下文。"""
    current_open_ms = (
        grid_floor(now_ms, timeframe) if now_ms is not None and timeframe in TIMEFRAME_MS else None
    )

    spot_by_ts: dict[int, tuple[float, float, float, float]] = {}
    for row in spot_rows:
        ts = _bar_epoch_ms(row)
        if ts is None or (current_open_ms is not None and ts >= current_open_ms):
            continue
        vols = _bar_volumes(row)
        if vols is not None:
            spot_by_ts[ts] = vols

    perp_by_ts: dict[int, tuple[float, float, float, float]] = {}
    for row in perp_rows:
        ts = _bar_epoch_ms(row)
        if ts is None or (current_open_ms is not None and ts >= current_open_ms):
            continue
        vols = _bar_volumes(row)
        if vols is not None:
            perp_by_ts[ts] = vols

    aligned_ts = sorted(set(spot_by_ts) & set(perp_by_ts))[-window_bars:]
    if len(aligned_ts) < SPOT_PERP_MIN_ALIGNED_BARS:
        return SpotPerpFlowContext(
            spot_available=False,
            timeframe=timeframe,
            flow_divergence_state="unavailable",
        )

    spot_quote_sum = sum(spot_by_ts[ts][0] for ts in aligned_ts)
    perp_quote_sum = sum(perp_by_ts[ts][0] for ts in aligned_ts)
    spot_base_sum = sum(spot_by_ts[ts][2] for ts in aligned_ts)
    perp_base_sum = sum(perp_by_ts[ts][2] for ts in aligned_ts)

    use_quote_taker = all(
        spot_by_ts[ts][0] > 0
        and spot_by_ts[ts][1] >= 0
        and perp_by_ts[ts][0] > 0
        and perp_by_ts[ts][1] >= 0
        for ts in aligned_ts
    )
    use_base_taker = all(spot_by_ts[ts][3] >= 0 and perp_by_ts[ts][3] >= 0 for ts in aligned_ts)
    if use_quote_taker and spot_quote_sum > 0 and perp_quote_sum > 0:
        spot_buy_ratio = sum(spot_by_ts[ts][1] for ts in aligned_ts) / spot_quote_sum
        perp_buy_ratio = sum(perp_by_ts[ts][1] for ts in aligned_ts) / perp_quote_sum
    elif use_base_taker and spot_base_sum > 0 and perp_base_sum > 0:
        spot_buy_ratio = sum(spot_by_ts[ts][3] for ts in aligned_ts) / spot_base_sum
        perp_buy_ratio = sum(perp_by_ts[ts][3] for ts in aligned_ts) / perp_base_sum
    else:
        return SpotPerpFlowContext(
            spot_available=False,
            timeframe=timeframe,
            flow_divergence_state="unavailable",
        )

    vol_ratio = (
        spot_quote_sum / perp_quote_sum
        if spot_quote_sum > 0 and perp_quote_sum > 0
        else (spot_base_sum / perp_base_sum if perp_base_sum > 0 else None)
    )
    spread = spot_buy_ratio - perp_buy_ratio
    return SpotPerpFlowContext(
        spot_available=True,
        timeframe=timeframe,
        window_bars=len(aligned_ts),
        spot_taker_buy_ratio=f"{spot_buy_ratio:.4f}",
        perp_taker_buy_ratio=f"{perp_buy_ratio:.4f}",
        taker_buy_spread=f"{spread:+.4f}",
        spot_to_perp_volume_ratio=f"{vol_ratio:.4f}" if vol_ratio is not None else None,
        flow_divergence_state=classify_spot_perp_divergence(spot_buy_ratio, perp_buy_ratio),
    )


class SpotPerpFlowCollector:
    """带短 TTL 缓存的期现订单流对照采集器。"""

    def __init__(
        self,
        *,
        binance_client: BinanceClient | None,
        market_data_store: MarketDataStoreBackend | None = None,
        now_ms: Callable[[], int] | None = None,
        clock: Clock = SYSTEM_CLOCK,
    ) -> None:
        self._client = binance_client
        self._market_data_store = market_data_store
        self._now_ms: Callable[[], int] = now_ms or clock.now_ms
        self._cache = TTLLRUCache[SpotPerpFlowContext](
            max_size=100,
            ttl_seconds=SENTIMENT_CACHE_TTL_SECONDS,
            clock=clock,
        )

    def collect(
        self,
        symbol: str,
        *,
        perp_1h_rows: Sequence[Mapping[str, object]] | None = None,
    ) -> SpotPerpFlowContext | None:
        """拉取同窗口现货 1h K 线并与永续已收盘窗口对齐；测试桩未实现现货方法时返回 `None`。"""
        client = self._client
        spot_fn = getattr(client, "get_spot_klines", None) if client is not None else None
        if not callable(spot_fn):
            return None
        cached = self._cache.get(symbol)
        if cached is not None:
            return cached

        now = self._now_ms()
        perp_rows = list(perp_1h_rows) if perp_1h_rows else self._load_perp_rows(symbol)
        if not perp_rows:
            return SpotPerpFlowContext(
                spot_available=False,
                timeframe=SPOT_PERP_TIMEFRAME,
                flow_divergence_state="unavailable",
            )
        try:
            spot_rows = spot_fn(
                symbol,
                interval=SPOT_PERP_TIMEFRAME,
                limit=SPOT_PERP_WINDOW_BARS + 2,
            )
        except BinanceClientError as exc:
            unavailable = SpotPerpFlowContext(
                spot_available=False,
                timeframe=SPOT_PERP_TIMEFRAME,
                flow_divergence_state="unavailable",
            )
            detail = exc.detail or ""
            is_permanent_missing = exc.code in {"http_400", "http_404", "invalid_symbol"} or (
                "-1121" in detail
            )
            if is_permanent_missing:
                self._cache.set(symbol, unavailable)
            return unavailable

        if not isinstance(spot_rows, list) or not spot_rows:
            unavailable = SpotPerpFlowContext(
                spot_available=False,
                timeframe=SPOT_PERP_TIMEFRAME,
                flow_divergence_state="unavailable",
            )
            self._cache.set(symbol, unavailable)
            return unavailable

        context = compute_spot_perp_flow(
            spot_rows,
            perp_rows,
            timeframe=SPOT_PERP_TIMEFRAME,
            now_ms=now,
            window_bars=SPOT_PERP_WINDOW_BARS,
        )
        self._cache.set(symbol, context)
        return context

    def _load_perp_rows(self, symbol: str) -> list[Mapping[str, object]]:
        if self._market_data_store is not None:
            return list(
                self._market_data_store.get_window(
                    symbol,
                    timeframe=SPOT_PERP_TIMEFRAME,
                    limit=SPOT_PERP_WINDOW_BARS + 1,
                    include_forming=False,
                )
            )
        client = self._client
        if client is None:
            return []
        try:
            return list(
                client.get_klines(
                    symbol,
                    interval=SPOT_PERP_TIMEFRAME,
                    limit=SPOT_PERP_WINDOW_BARS + 2,
                )
            )
        except BinanceClientError:
            return []
