from __future__ import annotations

import contextvars
import logging
import threading
import time
from concurrent.futures import ThreadPoolExecutor, TimeoutError, as_completed
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Callable, Literal, cast, get_args

from pydantic import ValidationError

from prophex_gateway._utils import safe_float
from prophex_gateway.json_types import JSONObject, JSONValue, is_json_object, is_json_value
from prophex_gateway.models.technical import (
    CrowdingState,
    CrowdingVolatilityRegime,
    DerivativeMarketContext,
    IndicatorDirection,
    PremiumIndexTrend,
    SentimentCollectionStatus,
    SentimentDirection,
    SpotPerpFlowContext,
)
from prophex_gateway.services.infra.cache_utils import TTLLRUCache
from prophex_gateway.services.infra.log_service import LogService
from prophex_gateway.services.infra.protocols import (
    DerivativeStoreBackend,
    MarketDataStoreBackend,
)
from prophex_gateway.services.market.binance_client import BinanceClient, BinanceClientError
from prophex_gateway.services.market.constants import (
    SENTIMENT_CACHE_TTL_SECONDS,
    SENTIMENT_MAX_CONCURRENCY,
)
from prophex_gateway.services.market.helpers import (
    _json_rows,
    compute_sentiment_window,
    format_bps_change,
    format_pct_change,
    format_sentiment_window,
    validate_symbol,
)
from prophex_gateway.services.market.market_sentiment import _extract_debug_map, _split_pipe_list
from prophex_gateway.services.market.request_budget import current_pacing_policy
from prophex_gateway.services.market.sentiment_delta_fetcher import (
    SentimentDeltaFetcher,
    _extract_positive_ts,
)
from prophex_gateway.services.market.spot_perp_flow import SpotPerpFlowCollector

DerivativesSnapshotSource = Literal["sentiment_cache", "market_store"]


@dataclass(frozen=True)
class DerivativesSnapshot:
    """只读消费面（如会话工具）读取到的衍生品上下文及其真实来源标注。"""

    context: DerivativeMarketContext
    data_source: DerivativesSnapshotSource


@dataclass
class SentimentValues:
    """Typed view of the sentiment window values, replacing raw dict string-key access.

    Field names mirror the dict keys produced by ``format_sentiment_window`` and
    ``_append_derivative_windows``. The ``from_dict`` classmethod performs runtime
    validation for Literal-typed fields, eliminating blind ``cast`` calls downstream.
    """

    funding_rate: str | None = None
    funding_rate_previous: str | None = None
    funding_rate_24h_mean: str | None = None
    funding_rate_24h_change_bps: str | None = None
    funding_rate_change_bps: str | None = None
    open_interest: str | None = None
    open_interest_previous: str | None = None
    open_interest_change_pct: str | None = None
    open_interest_horizons: dict[str, str] = field(default_factory=dict)
    coin_open_interest: str | None = None
    coin_open_interest_previous: str | None = None
    coin_open_interest_change_pct: str | None = None
    coin_open_interest_horizons: dict[str, str] = field(default_factory=dict)
    spot_perp_context: SpotPerpFlowContext | None = None
    #: 与 `open_interest_horizons` 同窗口配对的价格变化（`price_change_5m` 那族）。
    price_change_horizons: dict[str, str] = field(default_factory=dict)
    global_long_short_ratio: str | None = None
    global_long_short_ratio_previous: str | None = None
    #: 自身秩分位（0–100 整数字符串）：拥挤/持仓判定的原料。
    global_long_short_ratio_window_percentile: str | None = None
    top_trader_long_short_account_ratio: str | None = None
    top_trader_long_short_position_ratio: str | None = None
    top_trader_long_short_position_ratio_window_percentile: str | None = None
    taker_buy_sell_ratio: str | None = None
    #: 资金流判定的证据：1h 周期读数与自身秩分位（5m 那格只作当前读数）。
    taker_buy_sell_ratio_1h: str | None = None
    taker_buy_sell_ratio_1h_window_percentile: str | None = None
    mark_price: str | None = None
    index_price: str | None = None
    premium_index: str | None = None
    premium_index_24h_mean: str | None = None
    premium_index_24h_change_bps: str | None = None
    premium_index_trend: PremiumIndexTrend = "unavailable"
    global_long_short_ratio_change_pct: str | None = None
    taker_buy_sell_ratio_change_pct: str | None = None
    funding_window_mean: str | None = None
    open_interest_window_mean: str | None = None
    global_long_short_ratio_window_mean: str | None = None
    taker_buy_sell_ratio_window_mean: str | None = None
    sentiment_direction: SentimentDirection = "neutral"
    sentiment_direction_capped: bool = False
    realized_vol_percentile: str | None = None
    crowding_volatility_regime: CrowdingVolatilityRegime | None = None
    crowding_high_pct: str | None = None
    crowding_low_pct: str | None = None
    crowding_state: CrowdingState | None = None
    sentiment_data_completeness: str | None = None
    sentiment_evidence: list[str] = field(default_factory=list)
    debug: dict[str, str] = field(default_factory=dict)

    @classmethod
    def from_dict(cls, d: dict[str, str]) -> SentimentValues:
        """Construct from the raw string-keyed dict produced by the sentiment pipeline.

        Literal-typed fields are validated against their allowed values before being
        cast, so the cast is sound rather than a blind type-system bypass.
        """

        def _opt_str(key: str) -> str | None:
            raw = d.get(key)
            if raw is None:
                return None
            stripped = raw.strip()
            return stripped if stripped else None

        def _enum(key: str, allowed: tuple[str, ...], default: str) -> str:
            value = _opt_str(key)
            return value if value in allowed else default

        def _opt_enum(key: str, allowed: tuple[str, ...]) -> str | None:
            value = _opt_str(key)
            return value if value in allowed else None

        return cls(
            funding_rate=_opt_str("funding_rate"),
            funding_rate_previous=_opt_str("funding_rate_previous"),
            funding_rate_24h_mean=_opt_str("funding_rate_24h_mean"),
            funding_rate_24h_change_bps=_opt_str("funding_rate_24h_change_bps"),
            funding_rate_change_bps=_opt_str("funding_rate_change_bps"),
            open_interest=_opt_str("open_interest"),
            open_interest_previous=_opt_str("open_interest_previous"),
            open_interest_change_pct=_opt_str("open_interest_change_pct"),
            open_interest_horizons={
                key.removeprefix("oi_change_"): value.strip()
                for key, value in d.items()
                if key.startswith("oi_change_") and value.strip()
            },
            coin_open_interest=_opt_str("coin_open_interest"),
            coin_open_interest_previous=_opt_str("coin_open_interest_previous"),
            coin_open_interest_change_pct=_opt_str("coin_open_interest_change_pct"),
            coin_open_interest_horizons={
                key.removeprefix("coin_oi_change_"): value.strip()
                for key, value in d.items()
                if key.startswith("coin_oi_change_") and value.strip()
            },
            price_change_horizons={
                key.removeprefix("price_change_"): value.strip()
                for key, value in d.items()
                if key.startswith("price_change_") and value.strip()
            },
            global_long_short_ratio=_opt_str("global_long_short_ratio"),
            global_long_short_ratio_previous=_opt_str("global_long_short_ratio_previous"),
            global_long_short_ratio_window_percentile=_opt_str(
                "global_long_short_ratio_window_percentile"
            ),
            top_trader_long_short_account_ratio=_opt_str("top_trader_long_short_account_ratio"),
            top_trader_long_short_position_ratio=_opt_str("top_trader_long_short_position_ratio"),
            top_trader_long_short_position_ratio_window_percentile=_opt_str(
                "top_trader_long_short_position_ratio_window_percentile"
            ),
            taker_buy_sell_ratio=_opt_str("taker_buy_sell_ratio"),
            taker_buy_sell_ratio_1h=_opt_str("taker_buy_sell_ratio_1h"),
            taker_buy_sell_ratio_1h_window_percentile=_opt_str(
                "taker_buy_sell_ratio_1h_window_percentile"
            ),
            mark_price=_opt_str("mark_price"),
            index_price=_opt_str("index_price"),
            premium_index=_opt_str("premium_index"),
            premium_index_24h_mean=_opt_str("premium_index_24h_mean"),
            premium_index_24h_change_bps=_opt_str("premium_index_24h_change_bps"),
            premium_index_trend=cast(
                PremiumIndexTrend,
                _enum("premium_index_trend", get_args(IndicatorDirection), "unavailable"),
            ),
            global_long_short_ratio_change_pct=_opt_str("global_long_short_ratio_change_pct"),
            taker_buy_sell_ratio_change_pct=_opt_str("taker_buy_sell_ratio_change_pct"),
            funding_window_mean=_opt_str("funding_window_mean"),
            open_interest_window_mean=_opt_str("open_interest_window_mean"),
            global_long_short_ratio_window_mean=_opt_str("global_long_short_ratio_window_mean"),
            taker_buy_sell_ratio_window_mean=_opt_str("taker_buy_sell_ratio_window_mean"),
            sentiment_direction=cast(
                SentimentDirection,
                _enum("sentiment_direction", get_args(SentimentDirection), "neutral"),
            ),
            sentiment_direction_capped=_opt_str("sentiment_direction_capped") == "true",
            # 格式化层为了 `dict[str, str]` 的类型，把缺失写成空串；这里统一还原成 `None`
            # （`models/technical.py` 的字段注释说的就是"None = 没有价格窗口，未计算"）。
            realized_vol_percentile=_opt_str("realized_vol_percentile"),
            crowding_volatility_regime=cast(
                CrowdingVolatilityRegime | None,
                _opt_enum("crowding_volatility_regime", get_args(CrowdingVolatilityRegime)),
            ),
            crowding_high_pct=_opt_str("crowding_high_pct"),
            crowding_low_pct=_opt_str("crowding_low_pct"),
            crowding_state=cast(
                CrowdingState | None,
                _opt_enum("crowding_state", get_args(CrowdingState)),
            ),
            sentiment_data_completeness=_opt_str("sentiment_data_completeness"),
            sentiment_evidence=_split_pipe_list(_opt_str("sentiment_evidence")),
            debug=_extract_debug_map(d),
        )


@dataclass
class SentimentCollectionResult:
    values: SentimentValues
    status: str
    missing_sources: list[str]
    wait_ms: int
    collected_at: datetime = field(default_factory=lambda: datetime.now(timezone.utc))


@dataclass
class SentimentFetchInFlight:
    event: threading.Event


class MarketSentimentCollector:
    """衍生品情绪数据采集领域服务。

    负责并发拉取资金费率/持仓量/多空比/主动买卖比/溢价等 Binance 衍生品指标，
    计算窗口聚合（均值、变化、趋势），并以短 TTL 缓存 + 单飞（single-flight）锁
    避免并发重复采集。结果以 ``SentimentCollectionResult`` 返回供
    ``MarketService.build_derivatives_context`` 组装。
    """

    SENTIMENT_COLLECTION_TIMEOUT_SECONDS = 60.0
    SENTIMENT_SOURCE_DEFAULTS: dict[str, JSONValue] = {
        "funding": [],
        "oi_stats": [],
        "oi_stats_1h": [],
        "oi_stats_4h": [],
        # 与 oi_stats_* 同周期、同根数的价格 K 线：价格×持仓的四象限判定吃的是
        # 这一对（`price_change_horizons` 镜像 `open_interest_horizons`）。价格源缺席时
        # 对应窗口的杠杆判定没有证据，缺源可见（进 missing_sources，压 completeness）。
        "price_klines_5m": [],
        "price_klines_1h": [],
        "price_klines_4h": [],
        # 三个比值判定源抓 **1h × 500（≈20 天自身分布）**：四状态的判定语言是自相对分位
        # ——当前读数在标的自己近期分布里的秩位，绝对水位只作展示。分布缺席 =
        # 分位缺席 = 对应判定没有证据（缺源可见，压 completeness）。
        "global_ratio": [],
        "top_position_ratio": [],
        "taker_ratio_1h": [],
        "top_account_ratio": [],
        "taker_ratio": [],
        "premium": {},
        "premium_klines": [],
    }

    def __init__(
        self,
        *,
        binance_client: BinanceClient | None,
        log_service: LogService | None,
        market_data_store: MarketDataStoreBackend | None = None,
        derivative_store: DerivativeStoreBackend | None = None,
        now_ms: Callable[[], int] | None = None,
    ) -> None:
        self._binance_client = binance_client
        self._log_service = log_service
        self._market_data_store = market_data_store
        self._derivative_store = derivative_store
        self._now_ms: Callable[[], int] = now_ms or (lambda: int(time.time() * 1000))
        self._delta_fetcher = (
            SentimentDeltaFetcher(
                binance_client=binance_client,
                market_data_store=market_data_store,
                derivative_store=derivative_store,
                now_ms=self._now_ms,
            )
            if binance_client is not None
            else None
        )
        self._spot_perp_collector = SpotPerpFlowCollector(
            binance_client=binance_client,
            market_data_store=market_data_store,
            now_ms=self._now_ms,
        )
        self._source_defaults = self.SENTIMENT_SOURCE_DEFAULTS
        self._collection_timeout_seconds = self.SENTIMENT_COLLECTION_TIMEOUT_SECONDS
        self._cache = TTLLRUCache[dict[str, object]](
            max_size=100,
            ttl_seconds=SENTIMENT_CACHE_TTL_SECONDS,
        )
        self._fetch_lock = threading.Lock()
        self._fetches: dict[str, SentimentFetchInFlight] = {}

    def live_sentiment_window(
        self, symbol: str, *, include_spot_comparison: bool = False
    ) -> SentimentCollectionResult:
        validate_symbol(symbol)
        if self._binance_client is None:
            return SentimentCollectionResult(
                values=SentimentValues(),
                status="unavailable",
                missing_sources=list(self._source_defaults),
                wait_ms=0,
            )
        # 短 TTL 缓存，避免 build_snapshot 内 get_symbol_detail→_live_badges 和
        # build_snapshot 自身两次调用产生的 14 次冗余网络请求。
        cached = self._cached_result(symbol)
        if cached is not None:
            return self._maybe_attach_spot_perp(symbol, cached, include_spot_comparison)
        with self._fetch_lock:
            cached = self._cached_result(symbol)
            if cached is not None:
                owns_fetch = False
                inflight = None
            else:
                inflight = self._fetches.get(symbol)
                if inflight is None:
                    inflight = SentimentFetchInFlight(event=threading.Event())
                    self._fetches[symbol] = inflight
                    owns_fetch = True
                else:
                    owns_fetch = False
        if not owns_fetch:
            if inflight is not None:
                inflight.event.wait(self._collection_timeout_seconds)
            resolved = self._cached_result(symbol) or SentimentCollectionResult(
                values=SentimentValues(),
                status="unavailable",
                missing_sources=list(self._source_defaults),
                wait_ms=0,
            )
            return self._maybe_attach_spot_perp(symbol, resolved, include_spot_comparison)
        try:
            collected = self._collect_and_cache(symbol)
        finally:
            with self._fetch_lock:
                self._fetches.pop(symbol, None)
                if inflight is not None:
                    inflight.event.set()
        return self._maybe_attach_spot_perp(symbol, collected, include_spot_comparison)

    def _maybe_attach_spot_perp(
        self,
        symbol: str,
        collection: SentimentCollectionResult,
        include_spot_comparison: bool,
    ) -> SentimentCollectionResult:
        if not include_spot_comparison or collection.values.spot_perp_context is not None:
            return collection
        spot_context = self._spot_perp_collector.collect(symbol)
        if spot_context is None:
            return collection
        collection.values.spot_perp_context = spot_context
        self._persist_snapshot(symbol, collection)
        return collection

    def _cached_result(self, symbol: str) -> SentimentCollectionResult | None:
        cached = self._cache.get(symbol)
        if cached is None:
            return None
        raw_values = cached.get("values")
        raw_missing_sources = cached.get("missing_sources")
        raw_wait_ms = cached.get("wait_ms")
        raw_collected_at = cached.get("collected_at")
        values = (
            {key: value for key, value in raw_values.items() if isinstance(value, str)}
            if isinstance(raw_values, dict)
            else {}
        )
        missing_sources = (
            [value for value in raw_missing_sources if isinstance(value, str)]
            if isinstance(raw_missing_sources, list)
            else []
        )
        collected_at = datetime.fromtimestamp(self._now_ms() / 1000, tz=timezone.utc)
        if isinstance(raw_collected_at, str) and raw_collected_at:
            try:
                collected_at = datetime.fromisoformat(raw_collected_at.replace("Z", "+00:00"))
            except ValueError as exc:
                logging.getLogger(__name__).debug(
                    "invalid cached sentiment collected_at %r: %s", raw_collected_at, exc
                )
        return SentimentCollectionResult(
            values=SentimentValues.from_dict(values),
            status=str(cached.get("status", "complete")),
            missing_sources=missing_sources,
            wait_ms=int(raw_wait_ms) if isinstance(raw_wait_ms, (int, float, str)) else 0,
            collected_at=collected_at,
        )

    def cached_sentiment_window(self, symbol: str) -> SentimentCollectionResult | None:
        """只读内存短缓存：命中就给，未命中返回 `None`——**不发上游请求**。"""
        return self._cached_result(symbol)

    def cached_derivatives_snapshot(self, symbol: str) -> DerivativesSnapshot | None:
        """只读衍生品上下文：优先命中 60s 内存缓存，未命中时走只读连接回退本地 `<symbol>.db` 快照。

        会话工具走这条路径（绝不现场请求上游）：网关重启或代理断连后仍能带着真实的 `collected_at`
        与 `data_source="market_store"` 读出最近一次有效采集结果；从未采集过的交易对返回 `None`。
        """
        cached = self._cached_result(symbol)
        if cached is not None:
            return DerivativesSnapshot(
                context=build_derivatives_context(symbol, cached),
                data_source="sentiment_cache",
            )
        if self._derivative_store is None:
            return None
        stored = self._derivative_store.read_snapshot(symbol)
        if stored is None:
            return None
        payload, _collected_at_str = stored
        try:
            context = DerivativeMarketContext.model_validate(payload)
        except ValidationError:
            return None
        return DerivativesSnapshot(context=context, data_source="market_store")

    def _collect_and_cache(self, symbol: str) -> SentimentCollectionResult:
        results, missing_sources, wait_ms = self._collect_sources(symbol)
        computed = self._compute_window(results)
        result = self._format_window(computed)
        self._append_derivative_windows(result, results, now_ms=self._now_ms())
        if len(missing_sources) == 0:
            status = "complete"
        elif len(missing_sources) >= len(self._source_defaults):
            status = "unavailable"
        else:
            status = "partial"
        total_sources = len(self._source_defaults)
        result["sentiment_data_completeness"] = (
            f"{(total_sources - len(missing_sources)) / total_sources:.2f}"
        )
        collected_at = datetime.fromtimestamp(self._now_ms() / 1000, tz=timezone.utc)
        self._cache.set(
            symbol,
            {
                "values": result,
                "status": status,
                "missing_sources": missing_sources,
                "wait_ms": wait_ms,
                "collected_at": collected_at.isoformat(),
            },
        )
        collection = SentimentCollectionResult(
            values=SentimentValues.from_dict(result),
            status=status,
            missing_sources=missing_sources,
            wait_ms=wait_ms,
            collected_at=collected_at,
        )
        self._persist_snapshot(symbol, collection)
        return collection

    def _persist_snapshot(self, symbol: str, collection: SentimentCollectionResult) -> None:
        if self._derivative_store is None or collection.status == "unavailable":
            return
        try:
            context = build_derivatives_context(symbol, collection)
            payload = context.model_dump(mode="json")
            if is_json_object(payload):
                self._derivative_store.save_snapshot(
                    symbol, payload, collection.collected_at.isoformat()
                )
        except Exception as exc:
            if self._log_service is not None:
                self._log_service.warning(
                    "gateway.market",
                    f"Failed to persist derivative snapshot: {exc}",
                    symbol=symbol,
                )

    def _source_tasks(self, symbol: str) -> list[tuple[str, Callable[[], object], JSONValue]]:
        fetcher = self._delta_fetcher
        if fetcher is None:
            return []
        return fetcher.source_tasks(symbol, self._source_defaults)

    def _collect_sources(self, symbol: str) -> tuple[JSONObject, list[str], int]:
        started_at = time.monotonic()
        if self._binance_client is None:
            return {}, list(self._source_defaults), 0

        def _call(
            label: str,
            callable_fn: Callable[[], object],
            default: JSONValue,
        ) -> tuple[str, JSONValue]:
            pacing = current_pacing_policy()
            if pacing.should_stop is not None and pacing.should_stop():
                return (label, default)
            try:
                value = callable_fn()
                return (label, value if is_json_value(value) else default)
            except BinanceClientError:
                return (label, default)

        tasks = self._source_tasks(symbol)

        results: JSONObject = {label: default for label, _, default in tasks}
        missing_sources: set[str] = set()
        sentiment_executor = ThreadPoolExecutor(max_workers=SENTIMENT_MAX_CONCURRENCY)
        try:
            futures = {
                sentiment_executor.submit(
                    contextvars.copy_context().run, _call, label, fn, default
                ): label
                for label, fn, default in tasks
            }
            try:
                for future in as_completed(futures, timeout=self._collection_timeout_seconds):
                    fallback_label = futures[future]
                    try:
                        label, value = future.result()
                    except (
                        Exception
                    ) as exc:  # pragma: no cover - defensive guard for unexpected client errors
                        label = fallback_label
                        value = results[fallback_label]
                        missing_sources.add(label)
                        if self._log_service:
                            self._log_service.warning(
                                "gateway.market",
                                f"Sentiment source {label} failed: {exc}",
                                symbol=symbol,
                            )
                    if value == self._source_defaults[label]:
                        missing_sources.add(label)
                    results[label] = value
            except TimeoutError:
                pending_labels = [label for future, label in futures.items() if not future.done()]
                missing_sources.update(pending_labels)
                for future in futures:
                    if not future.done():
                        future.cancel()
                if self._log_service:
                    self._log_service.warning(
                        "gateway.market",
                        (
                            "Sentiment collection timed out after "
                            f"{self._collection_timeout_seconds:.1f}s; "
                            f"using defaults for {', '.join(pending_labels)}"
                        ),
                        symbol=symbol,
                    )
        finally:
            sentiment_executor.shutdown(wait=False, cancel_futures=True)
        wait_ms = max(int((time.monotonic() - started_at) * 1000), 0)
        return results, sorted(missing_sources), wait_ms

    def _compute_window(self, results: JSONObject) -> JSONObject:
        return compute_sentiment_window(results)

    def _format_window(self, computed: JSONObject) -> dict[str, str]:
        return format_sentiment_window(computed)

    @classmethod
    def _append_derivative_windows(
        cls,
        result: dict[str, str],
        results: JSONObject,
        *,
        now_ms: int | None = None,
    ) -> None:
        funding = _json_rows(results.get("funding"))
        timed_funding: list[tuple[int | None, float]] = []
        for item in funding:
            rate = safe_float(item.get("fundingRate"))
            if rate is not None:
                timed_funding.append((_extract_positive_ts(item, "fundingTime"), rate))
        known_ts = [ts for ts, _ in timed_funding if ts is not None]
        if known_ts:
            cutoff_ts = max(known_ts) - 86_400_000
            funding_values = [rate for ts, rate in timed_funding if ts is None or ts >= cutoff_ts]
        else:
            funding_values = [rate for _, rate in timed_funding]
        if funding_values:
            result["funding_rate_24h_mean"] = f"{sum(funding_values) / len(funding_values):.6f}"
        if len(funding_values) >= 2:
            result["funding_rate_24h_change_bps"] = (
                format_bps_change(funding_values[-1], funding_values[0]) or ""
            )

        for period, key in (("5m", "oi_stats"), ("1h", "oi_stats_1h"), ("4h", "oi_stats_4h")):
            values = _json_rows(results.get(key))
            if len(values) >= 2:
                current = safe_float(values[-1].get("sumOpenInterestValue"))
                previous = safe_float(values[-2].get("sumOpenInterestValue"))
                result[f"oi_change_{period}"] = format_pct_change(current, previous) or ""
                coin_cur = safe_float(values[-1].get("sumOpenInterest"))
                coin_prev = safe_float(values[-2].get("sumOpenInterest"))
                if (
                    coin_cur is not None
                    and coin_cur > 0
                    and coin_prev is not None
                    and coin_prev > 0
                ):
                    result[f"coin_oi_change_{period}"] = (
                        format_pct_change(coin_cur, coin_prev) or ""
                    )

        effective_now_ms = int(time.time() * 1000) if now_ms is None else now_ms
        period_ms_map = {"5m": 5 * 60 * 1000, "1h": 60 * 60 * 1000, "4h": 4 * 60 * 60 * 1000}
        for period, key in (
            ("5m", "price_klines_5m"),
            ("1h", "price_klines_1h"),
            ("4h", "price_klines_4h"),
        ):
            price_rows = _json_rows(results.get(key))
            if len(price_rows) >= 3:
                raw_ts = price_rows[-1].get("ts")
                if isinstance(raw_ts, str) and raw_ts:
                    try:
                        tail_ms = int(
                            datetime.fromisoformat(raw_ts.replace("Z", "+00:00")).timestamp() * 1000
                        )
                        current_open_ms = effective_now_ms - (
                            effective_now_ms % period_ms_map[period]
                        )
                        if tail_ms >= current_open_ms:
                            price_rows = price_rows[:-1]
                    except ValueError as exc:
                        logging.getLogger(__name__).debug(
                            "invalid sentiment kline timestamp %r: %s", raw_ts, exc
                        )
            price_closes = [safe_float(row.get("close")) for row in price_rows]
            paired_closes = [value for value in price_closes if value is not None]
            if len(paired_closes) >= 2:
                result[f"price_change_{period}"] = (
                    format_pct_change(paired_closes[-1], paired_closes[-2]) or ""
                )

        premium = _json_rows(results.get("premium_klines"))
        raw_closes = [safe_float(item.get("close")) for item in premium]
        closes: list[float] = [value for value in raw_closes if value is not None]
        if closes:
            result["premium_index_24h_mean"] = f"{sum(closes) / len(closes):.8f}"
        if len(closes) >= 2:
            result["premium_index_24h_change_bps"] = format_bps_change(closes[-1], closes[0]) or ""
            result["premium_index_trend"] = (
                "rising"
                if closes[-1] > closes[0]
                else "falling"
                if closes[-1] < closes[0]
                else "flat"
            )


def build_derivatives_context(
    symbol: str,
    sentiment_result: SentimentCollectionResult,
) -> DerivativeMarketContext:
    """把一次衍生品采集结果映射为分析上下文，保留真实采集时刻 `collected_at`。"""
    values = sentiment_result.values
    return DerivativeMarketContext(
        symbol=symbol,
        collected_at=sentiment_result.collected_at,
        funding_rate=values.funding_rate,
        funding_rate_previous=values.funding_rate_previous,
        funding_rate_24h_mean=values.funding_rate_24h_mean,
        funding_rate_24h_change_bps=values.funding_rate_24h_change_bps,
        funding_rate_change_bps=values.funding_rate_change_bps,
        open_interest=values.open_interest,
        open_interest_previous=values.open_interest_previous,
        open_interest_change_pct=values.open_interest_change_pct,
        open_interest_horizons=values.open_interest_horizons,
        coin_open_interest=values.coin_open_interest,
        coin_open_interest_previous=values.coin_open_interest_previous,
        coin_open_interest_change_pct=values.coin_open_interest_change_pct,
        coin_open_interest_horizons=dict(values.coin_open_interest_horizons),
        spot_perp_context=values.spot_perp_context,
        global_long_short_ratio=values.global_long_short_ratio,
        global_long_short_ratio_previous=values.global_long_short_ratio_previous,
        global_long_short_ratio_window_percentile=values.global_long_short_ratio_window_percentile,
        top_trader_long_short_account_ratio=values.top_trader_long_short_account_ratio,
        top_trader_long_short_position_ratio=values.top_trader_long_short_position_ratio,
        top_trader_long_short_position_ratio_window_percentile=(
            values.top_trader_long_short_position_ratio_window_percentile
        ),
        taker_buy_sell_ratio=values.taker_buy_sell_ratio,
        taker_buy_sell_ratio_1h=values.taker_buy_sell_ratio_1h,
        taker_buy_sell_ratio_1h_window_percentile=values.taker_buy_sell_ratio_1h_window_percentile,
        mark_price=values.mark_price,
        index_price=values.index_price,
        premium_index=values.premium_index,
        premium_index_24h_mean=values.premium_index_24h_mean,
        premium_index_24h_change_bps=values.premium_index_24h_change_bps,
        premium_index_trend=values.premium_index_trend,
        global_long_short_ratio_change_pct=values.global_long_short_ratio_change_pct,
        taker_buy_sell_ratio_change_pct=values.taker_buy_sell_ratio_change_pct,
        funding_window_mean=values.funding_window_mean,
        open_interest_window_mean=values.open_interest_window_mean,
        global_long_short_ratio_window_mean=values.global_long_short_ratio_window_mean,
        taker_buy_sell_ratio_window_mean=values.taker_buy_sell_ratio_window_mean,
        sentiment_direction=values.sentiment_direction,
        sentiment_direction_capped=values.sentiment_direction_capped,
        realized_vol_percentile=values.realized_vol_percentile,
        crowding_volatility_regime=values.crowding_volatility_regime,
        crowding_high_pct=values.crowding_high_pct,
        crowding_low_pct=values.crowding_low_pct,
        crowding_state=values.crowding_state,
        price_change_horizons=dict(values.price_change_horizons),
        sentiment_data_completeness=safe_float(values.sentiment_data_completeness),
        sentiment_collection_status=cast(SentimentCollectionStatus, sentiment_result.status),
        sentiment_missing_sources=sentiment_result.missing_sources,
        sentiment_wait_ms=sentiment_result.wait_ms,
        sentiment_evidence=values.sentiment_evidence,
        sentiment_debug=values.debug,
    )
