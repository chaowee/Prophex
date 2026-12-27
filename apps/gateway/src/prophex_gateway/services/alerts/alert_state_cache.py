"""触价提醒已设防快照的内存缓存、编译索引与节流落盘。"""

from __future__ import annotations

import threading
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from decimal import Decimal

from prophex_gateway._utils import dt_from_iso
from prophex_gateway.contracts.generated import PriceAlertCondition
from prophex_gateway.models.alerts import PriceAlertResponse
from prophex_gateway.services.alerts.alert_repository import AlertRepository
from prophex_gateway.services.infra.clock import SYSTEM_CLOCK, Clock
from prophex_gateway.services.infra.price_decimal import finite_decimal


@dataclass(slots=True)
class CompiledArmedAlert:
    """实时跳价热路径专用的预解析提醒槽，避免每跳价扫描全品种与重建 20 字段 Pydantic 模型。"""

    alert_id: str
    condition: PriceAlertCondition
    low: Decimal
    high: Decimal
    last_seen: Decimal | None
    last_seen_str: str | None


class AlertStateCache:
    """维护 `armed` 提醒快照与 `last_seen_price` 脏数据；数据库读写都在缓存锁外执行。"""

    def __init__(
        self,
        repo: AlertRepository,
        *,
        seen_price_flush_interval_seconds: float,
        on_streams_changed: Callable[[], None] | None = None,
        monotonic: Callable[[], float] | None = None,
        clock: Clock = SYSTEM_CLOCK,
    ) -> None:
        self._repo = repo
        self._on_streams_changed = on_streams_changed
        self._seen_flush_interval_seconds = max(0.0, seen_price_flush_interval_seconds)
        self._clock = clock
        self._monotonic = monotonic or clock.monotonic
        self._lock = threading.RLock()
        self._flush_seen_lock = threading.Lock()
        self._armed_cache: dict[str, PriceAlertResponse] | None = None
        self._armed_touch_by_symbol: dict[str, tuple[CompiledArmedAlert, ...]] = {}
        self._armed_close_by_key: dict[tuple[str, str], tuple[CompiledArmedAlert, ...]] = {}
        self._compiled_by_id: dict[str, CompiledArmedAlert] = {}
        self._cache_generation = 0
        self._dirty_seen_prices: dict[str, str] = {}
        self._flushing_seen_prices: dict[str, str] = {}
        self._last_seen_flush_mono = self._monotonic()

    def armed_snapshot(self) -> dict[str, PriceAlertResponse]:
        while True:
            with self._lock:
                if self._armed_cache is not None:
                    if not self._dirty_seen_prices and not self._flushing_seen_prices:
                        return dict(self._armed_cache)
                    pending = dict(self._flushing_seen_prices)
                    pending.update(self._dirty_seen_prices)
                    return {
                        alert_id: (
                            item.model_copy(update={"last_seen_price": pending[alert_id]})
                            if alert_id in pending and item.last_seen_price != pending[alert_id]
                            else item
                        )
                        for alert_id, item in self._armed_cache.items()
                    }
                generation = self._cache_generation
            loaded = {item.alert_id: item for item in self._repo.list_armed_rows()}
            with self._lock:
                if self._cache_generation != generation:
                    continue
                pending = dict(self._flushing_seen_prices)
                pending.update(self._dirty_seen_prices)
                for alert_id, seen_price in pending.items():
                    if alert_id in loaded:
                        loaded[alert_id] = loaded[alert_id].model_copy(
                            update={"last_seen_price": seen_price}
                        )
                    else:
                        self._dirty_seen_prices.pop(alert_id, None)
                        self._flushing_seen_prices.pop(alert_id, None)
                self._armed_cache = loaded
                self._rebuild_compiled_index_locked(loaded)
                return dict(self._armed_cache)

    def merge_pending_prices(self, models: list[PriceAlertResponse]) -> list[PriceAlertResponse]:
        with self._lock:
            if not self._dirty_seen_prices and not self._flushing_seen_prices:
                return models
            pending = dict(self._flushing_seen_prices)
            pending.update(self._dirty_seen_prices)
        return [
            item.model_copy(update={"last_seen_price": pending[item.alert_id]})
            if item.status == "armed" and item.alert_id in pending
            else item
            for item in models
        ]

    def touch_entries(self, symbol: str) -> tuple[tuple[CompiledArmedAlert, Decimal | None], ...]:
        while True:
            with self._lock:
                if self._armed_cache is not None:
                    return tuple(
                        (entry, entry.last_seen)
                        for entry in self._armed_touch_by_symbol.get(symbol, ())
                    )
            self.armed_snapshot()

    def close_entries(
        self, symbol: str, timeframe: str
    ) -> tuple[tuple[CompiledArmedAlert, Decimal | None], ...]:
        while True:
            with self._lock:
                if self._armed_cache is not None:
                    return tuple(
                        (entry, entry.last_seen)
                        for entry in self._armed_close_by_key.get((symbol, timeframe), ())
                    )
            self.armed_snapshot()

    def update_seen_price(
        self, alert_id: str, price_str: str, *, price_dec: Decimal | None = None
    ) -> None:
        should_flush = False
        with self._lock:
            compiled = self._compiled_by_id.get(alert_id)
            if compiled is not None:
                if compiled.last_seen_str == price_str:
                    return
                compiled.last_seen_str = price_str
                compiled.last_seen = (
                    price_dec if price_dec is not None else finite_decimal(price_str)
                )
            elif self._armed_cache is not None and alert_id in self._armed_cache:
                if self._armed_cache[alert_id].last_seen_price == price_str:
                    return
            self._dirty_seen_prices[alert_id] = price_str
            if (
                self._monotonic() - self._last_seen_flush_mono
            ) >= self._seen_flush_interval_seconds:
                should_flush = True
        if should_flush:
            self.flush_seen_prices()

    def flush_seen_prices(self) -> int:
        with self._flush_seen_lock:
            with self._lock:
                if not self._dirty_seen_prices:
                    self._last_seen_flush_mono = self._monotonic()
                    return 0
                pending = list(self._dirty_seen_prices.items())
                self._flushing_seen_prices.update(self._dirty_seen_prices)
                self._dirty_seen_prices.clear()
                self._last_seen_flush_mono = self._monotonic()
            flushed_now = self._clock.now_iso()
            try:
                self._repo.flush_seen_prices(pending, now=flushed_now)
            except Exception:
                with self._lock:
                    for alert_id, price_str in pending:
                        if self._flushing_seen_prices.get(alert_id) == price_str:
                            self._flushing_seen_prices.pop(alert_id, None)
                            self._dirty_seen_prices.setdefault(alert_id, price_str)
                raise
            flushed_dt = dt_from_iso(flushed_now)
            with self._lock:
                for alert_id, price_str in pending:
                    if self._flushing_seen_prices.get(alert_id) != price_str:
                        continue
                    self._flushing_seen_prices.pop(alert_id, None)
                    if alert_id in self._dirty_seen_prices:
                        continue
                    if self._armed_cache is not None and alert_id in self._armed_cache:
                        cached = self._armed_cache[alert_id]
                        if cached.last_seen_price == price_str:
                            continue
                        self._armed_cache[alert_id] = cached.model_copy(
                            update={
                                "last_seen_price": price_str,
                                "updated_at": flushed_dt,
                            }
                        )
                        compiled = self._compiled_by_id.get(alert_id)
                        if (
                            compiled is not None
                            and compiled.last_seen_str == cached.last_seen_price
                        ):
                            compiled.last_seen_str = price_str
                            compiled.last_seen = finite_decimal(price_str)
            return len(pending)

    def invalidate(
        self, *, discard_dirty: Sequence[str] = (), notify_streams: bool = False
    ) -> None:
        with self._lock:
            for alert_id in discard_dirty:
                self._dirty_seen_prices.pop(alert_id, None)
                self._flushing_seen_prices.pop(alert_id, None)
            self._cache_generation += 1
            self._armed_cache = None
            self._armed_touch_by_symbol = {}
            self._armed_close_by_key = {}
            self._compiled_by_id = {}
        if notify_streams and self._on_streams_changed is not None:
            self._on_streams_changed()

    def _rebuild_compiled_index_locked(self, loaded: dict[str, PriceAlertResponse]) -> None:
        touch_map: dict[str, list[CompiledArmedAlert]] = {}
        close_map: dict[tuple[str, str], list[CompiledArmedAlert]] = {}
        compiled_by_id: dict[str, CompiledArmedAlert] = {}
        for item in loaded.values():
            low_dec = finite_decimal(item.price_low)
            high_dec = finite_decimal(item.price_high)
            if low_dec is None or high_dec is None:
                continue
            entry = CompiledArmedAlert(
                alert_id=item.alert_id,
                condition=item.condition,
                low=low_dec,
                high=high_dec,
                last_seen=finite_decimal(item.last_seen_price),
                last_seen_str=item.last_seen_price,
            )
            compiled_by_id[item.alert_id] = entry
            if item.trigger_mode == "touch":
                touch_map.setdefault(item.symbol, []).append(entry)
            else:
                close_map.setdefault((item.symbol, item.timeframe), []).append(entry)
        self._armed_touch_by_symbol = {sym: tuple(items) for sym, items in touch_map.items()}
        self._armed_close_by_key = {key: tuple(items) for key, items in close_map.items()}
        self._compiled_by_id = compiled_by_id
