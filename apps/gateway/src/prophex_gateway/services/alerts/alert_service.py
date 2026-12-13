"""绿色便携版本机触价与关键位提醒服务。

所有提醒状态 100% 存储在 `.runtime/local-state/prophex.db` 的 `price_alerts` 表中：
- 后台订阅：通过 `internal_streams` 维持已设防（`armed`）标的的实时 `ticker`（`touch` 模式）
  与对应周期 `kline`（`close` 模式 / `anchored_vwap` 曲线刷新）订阅，即使浏览器切换到其他交易对也能后台监控。
- 离线诚实性（`AGENTS.md §2`）：网关停机期间价格已越界的已设防提醒，在重启或重连首次观测到最新价时
  标记为 `triggered_offline`（离线期间已越界），绝不伪装成刚刚实时穿过。
- 画布图层联动：绑定的 `horizontal_line`、`rectangle` 或 `anchored_vwap` 图层拖动修改锚点时自动同步提醒价位，
  图层删除时连带软删关联提醒；撤销删除恢复图层时，将关联提醒恢复为 `paused`（暂停态），防止陈旧画线误触发。
"""

from __future__ import annotations

import threading
import time
import uuid
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal

from prophex_gateway._utils import dt_from_iso, utc_now_iso
from prophex_gateway.models.alerts import (
    PriceAlertCondition,
    PriceAlertCreateRequest,
    PriceAlertResponse,
    PriceAlertStatus,
)
from prophex_gateway.models.chart_objects import ChartAssetResponse
from prophex_gateway.services.alerts.alert_repository import AlertRepository
from prophex_gateway.services.alerts.crossing import (
    ClosedCandleSample,
    evaluate_crossing,
    extract_asset_bounds,
)
from prophex_gateway.services.infra.log_service import LogService
from prophex_gateway.services.infra.price_decimal import finite_decimal, plain_decimal_str
from prophex_gateway.services.infra.protocols import StorageBackend

#: 实时行情跳动更新 `last_seen_price` 时的批量落盘最小间隔（秒）；停机时通过 `shutdown()` 强制刷盘。
SEEN_PRICE_FLUSH_INTERVAL_SECONDS = 20.0


@dataclass(slots=True)
class _CompiledArmedAlert:
    """实时跳价热路径专用的预解析提醒槽，避免每跳价扫描全品种与重建 20 字段 Pydantic 模型。"""

    alert_id: str
    condition: PriceAlertCondition
    low: Decimal
    high: Decimal
    last_seen: Decimal | None
    last_seen_str: str | None


class AlertService:
    """本机触价提醒持久化、图层同步与流式监控服务。"""

    def __init__(
        self,
        storage: StorageBackend,
        *,
        live_price_reader: Callable[[str], str | None] | None = None,
        anchored_vwap_reader: Callable[[str, str], str | None] | None = None,
        closed_candles_reader: Callable[[str, str, datetime], Sequence[ClosedCandleSample]]
        | None = None,
        on_streams_changed: Callable[[], None] | None = None,
        on_alert_triggered: Callable[[PriceAlertResponse], None] | None = None,
        log_service: LogService | None = None,
        seen_price_flush_interval_seconds: float = SEEN_PRICE_FLUSH_INTERVAL_SECONDS,
        monotonic: Callable[[], float] = time.monotonic,
    ) -> None:
        self._repo = AlertRepository(storage)
        self._live_price_reader = live_price_reader
        self._anchored_vwap_reader = anchored_vwap_reader
        self._closed_candles_reader = closed_candles_reader
        self._on_streams_changed = on_streams_changed
        self._on_alert_triggered = on_alert_triggered
        self._log_service = log_service
        self._seen_flush_interval_seconds = max(0.0, seen_price_flush_interval_seconds)
        self._monotonic = monotonic
        self._cache_lock = threading.RLock()
        self._armed_cache: dict[str, PriceAlertResponse] | None = None
        self._armed_touch_by_symbol: dict[str, tuple[_CompiledArmedAlert, ...]] = {}
        self._armed_close_by_key: dict[tuple[str, str], tuple[_CompiledArmedAlert, ...]] = {}
        self._compiled_by_id: dict[str, _CompiledArmedAlert] = {}
        self._cache_generation = 0
        self._dirty_seen_prices: dict[str, str] = {}
        self._flushing_seen_prices: dict[str, str] = {}
        self._last_seen_flush_mono = self._monotonic()

    def internal_streams(self) -> tuple[frozenset[str], frozenset[tuple[str, str]]]:
        """返回当前所有 `armed` 提醒所需的后台 `(ticker_symbols, kline_keys)` 订阅集合。"""
        armed = self._armed_snapshot()
        tickers: set[str] = set()
        klines: set[tuple[str, str]] = set()
        for alert in armed.values():
            if alert.trigger_mode == "touch":
                tickers.add(alert.symbol)
            else:
                klines.add((alert.symbol, alert.timeframe))
            if alert.source_kind == "canvas_asset" and alert.target_role == "anchored_vwap":
                klines.add((alert.symbol, alert.timeframe))
        return frozenset(tickers), frozenset(klines)

    def list_alerts(
        self, *, symbol: str | None = None, status: PriceAlertStatus | None = None
    ) -> list[PriceAlertResponse]:
        models = self._repo.list_rows(symbol=symbol, status=status)
        with self._cache_lock:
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

    def create_alert(self, payload: PriceAlertCreateRequest) -> PriceAlertResponse:
        now = utc_now_iso()
        initial_price = self._current_price_str(payload.symbol)
        alert_id = f"alt_{uuid.uuid4().hex[:12]}"
        model = self._repo.create_or_upsert(
            alert_id=alert_id,
            payload=payload,
            initial_price=initial_price,
            now=now,
        )
        self._invalidate_cache_and_notify(discard_dirty=(model.alert_id,))
        return model

    def rearm_alert(self, alert_id: str) -> PriceAlertResponse:
        symbol = self._repo.get_symbol(alert_id)
        if symbol is None:
            raise KeyError(alert_id)
        initial_price = self._current_price_str(symbol)
        model = self._repo.rearm(alert_id, initial_price=initial_price, now=utc_now_iso())
        self._invalidate_cache_and_notify(discard_dirty=(alert_id,))
        return model

    def acknowledge_alert(self, alert_id: str) -> PriceAlertResponse:
        return self._repo.acknowledge(alert_id, now=utc_now_iso())

    def acknowledge_all(self, *, symbol: str | None = None) -> int:
        return self._repo.acknowledge_all(symbol=symbol, now=utc_now_iso())

    def delete_alert(self, alert_id: str) -> bool:
        deleted = self._repo.delete(alert_id)
        if deleted:
            self._invalidate_cache_and_notify(discard_dirty=(alert_id,))
        return deleted

    def soft_delete_by_asset(self, asset_id: str) -> int:
        affected_ids = self._repo.soft_delete_by_asset(asset_id, now=utc_now_iso())
        if affected_ids:
            self._invalidate_cache_and_notify(discard_dirty=affected_ids)
        return len(affected_ids)

    def restore_by_asset_paused(self, asset_id: str) -> int:
        paused_count = self._repo.restore_by_asset_paused(asset_id, now=utc_now_iso())
        if paused_count > 0:
            self._invalidate_cache()
        return paused_count

    def on_report_deleted(self, _report_id: str) -> None:
        """报告删除事务已清理关联 `price_alerts` 行后，同步清空内存缓存并刷新后台流订阅。"""
        self._invalidate_cache_and_notify()

    def sync_asset_updated(self, asset: ChartAssetResponse) -> None:
        """画布图层编辑/拖动后自动同步其绑定的已设防或已暂停提醒阈值。"""
        now = utc_now_iso()
        initial_price = self._current_price_str(asset.symbol)
        if asset.kind == "anchored_vwap" and self._anchored_vwap_reader is not None:
            vwap_rows = self._repo.list_asset_vwap_alerts(asset.asset_id)
            if not vwap_rows:
                return
            updates: list[tuple[str, str, str, str | None, str, str]] = []
            timeframe_changed = False
            for alert_id, timeframe in vwap_rows:
                row_tf = (
                    asset.visibility_timeframes[0]
                    if len(asset.visibility_timeframes) == 1
                    else timeframe
                )
                vwap_dec = finite_decimal(self._anchored_vwap_reader(asset.asset_id, row_tf))
                if vwap_dec is None or vwap_dec <= 0:
                    continue
                if row_tf != timeframe:
                    timeframe_changed = True
                vwap_plain = plain_decimal_str(vwap_dec)
                updates.append((row_tf, vwap_plain, vwap_plain, initial_price, now, alert_id))
            if not updates:
                return
            self._repo.update_vwap_bounds(updates)
            affected = tuple(item[5] for item in updates)
            if timeframe_changed:
                self._invalidate_cache_and_notify(discard_dirty=affected)
            else:
                self._invalidate_cache(discard_dirty=affected)
            return

        bounds = extract_asset_bounds(asset)
        if bounds is None:
            return
        low_str, high_str = bounds
        affected_ids = self._repo.update_asset_bounds(
            asset_id=asset.asset_id,
            low_str=low_str,
            high_str=high_str,
            initial_price=initial_price,
            now=now,
        )
        if affected_ids:
            self._invalidate_cache(discard_dirty=affected_ids)

    def evaluate_startup_gaps(self, *, symbol: str | None = None) -> list[PriceAlertResponse]:
        """启动或重连时核查断流期间是否已越界，并诚实标记 `triggered_offline`。

        - `touch` 模式：基于最新实时价核查上次已知价至今是否越界；
        - `close` 模式：仅基于本地已收盘 K 线核查，绝不用盘中未收盘现价误判收盘提醒。
        """
        target_symbol = symbol.upper() if symbol else None
        armed = [
            item
            for item in self._armed_snapshot().values()
            if target_symbol is None or item.symbol == target_symbol
        ]
        triggered_list: list[PriceAlertResponse] = []
        for alert in armed:
            low_dec = finite_decimal(alert.price_low)
            high_dec = finite_decimal(alert.price_high)
            if low_dec is None or high_dec is None:
                continue
            prev_dec = finite_decimal(alert.last_seen_price)
            if alert.trigger_mode == "close":
                hit = self._evaluate_offline_close_gap(alert, low_dec, high_dec, prev_dec)
                if hit is not None:
                    triggered_list.append(hit)
                continue
            hit = self._evaluate_offline_touch_gap(alert, low_dec, high_dec, prev_dec)
            if hit is not None:
                triggered_list.append(hit)
        return triggered_list

    def _evaluate_offline_touch_gap(
        self,
        alert: PriceAlertResponse,
        low_dec: Decimal,
        high_dec: Decimal,
        prev_dec: Decimal | None,
    ) -> PriceAlertResponse | None:
        cursor = prev_dec
        if self._closed_candles_reader is not None and cursor is not None:
            bars = self._closed_candles_reader(alert.symbol, alert.timeframe, alert.updated_at)
            for bar in bars:
                # 若该 K 线在提醒设防/上次观测之前已开盘，其盘中影线可能早于设防时刻，仅校验收盘价。
                crossed, matched = evaluate_crossing(
                    condition=alert.condition,
                    low=low_dec,
                    high=high_dec,
                    prev=cursor,
                    bar_low=bar.low,
                    bar_high=bar.high,
                    close=bar.close,
                    close_only=bar.opened_before_since,
                )
                if crossed:
                    updated = self._mark_triggered(
                        alert.alert_id,
                        status="triggered_offline",
                        triggered_price=plain_decimal_str(matched),
                    )
                    if updated is not None and self._on_alert_triggered is not None:
                        self._on_alert_triggered(updated)
                    return updated
                cursor = bar.close
        curr_dec = finite_decimal(self._current_price_str(alert.symbol))
        if curr_dec is None:
            if cursor is not None and cursor != prev_dec:
                self._update_seen_price(alert.alert_id, plain_decimal_str(cursor))
            return None
        if cursor is None:
            if not (low_dec <= curr_dec <= high_dec):
                self._update_seen_price(alert.alert_id, plain_decimal_str(curr_dec))
                return None
        crossed, matched = evaluate_crossing(
            condition=alert.condition,
            low=low_dec,
            high=high_dec,
            prev=cursor,
            bar_low=curr_dec,
            bar_high=curr_dec,
            close=curr_dec,
            close_only=True,
        )
        if crossed:
            updated = self._mark_triggered(
                alert.alert_id,
                status="triggered_offline",
                triggered_price=plain_decimal_str(matched),
            )
            if updated is not None and self._on_alert_triggered is not None:
                self._on_alert_triggered(updated)
            return updated
        self._update_seen_price(alert.alert_id, plain_decimal_str(curr_dec))
        return None

    def _evaluate_offline_close_gap(
        self,
        alert: PriceAlertResponse,
        low_dec: Decimal,
        high_dec: Decimal,
        prev_dec: Decimal | None,
    ) -> PriceAlertResponse | None:
        if self._closed_candles_reader is None:
            return None
        bars = self._closed_candles_reader(alert.symbol, alert.timeframe, alert.updated_at)
        if not bars:
            return None
        cursor = prev_dec
        for bar in bars:
            if cursor is None and not (low_dec <= bar.close <= high_dec):
                cursor = bar.close
                continue
            crossed, matched = evaluate_crossing(
                condition=alert.condition,
                low=low_dec,
                high=high_dec,
                prev=cursor,
                bar_low=bar.low,
                bar_high=bar.high,
                close=bar.close,
                close_only=True,
            )
            if crossed:
                updated = self._mark_triggered(
                    alert.alert_id,
                    status="triggered_offline",
                    triggered_price=plain_decimal_str(matched),
                )
                if updated is not None and self._on_alert_triggered is not None:
                    self._on_alert_triggered(updated)
                return updated
            cursor = bar.close
        if cursor is not None:
            self._update_seen_price(alert.alert_id, plain_decimal_str(cursor))
        return None

    def handle_stream_event(self, event: Mapping[str, object]) -> None:
        """处理来自 `MarketStreamService` 的实时 `ticker` 或 `kline` 帧。"""
        event_type = event.get("type")
        if event_type == "ticker":
            symbol = str(event.get("symbol") or "").upper()
            price_dec = finite_decimal(event.get("price"))
            if not symbol or price_dec is None or price_dec <= 0:
                return
            self._evaluate_symbol_tick(symbol, price_dec)
            return

        if event_type == "kline":
            symbol = str(event.get("symbol") or "").upper()
            timeframe = str(event.get("timeframe") or "")
            closed = bool(event.get("closed"))
            point = event.get("point")
            if not symbol or not timeframe or not isinstance(point, Mapping):
                return
            close_dec = finite_decimal(point.get("close"))
            high_dec = finite_decimal(point.get("high"))
            low_dec = finite_decimal(point.get("low"))
            if close_dec is None or high_dec is None or low_dec is None:
                return
            eval_mode = event.get("_alert_eval_mode")
            if eval_mode == "touch_only":
                self._evaluate_symbol_tick(symbol, close_dec)
                return
            if eval_mode == "close_only":
                if closed:
                    self._refresh_anchored_vwap_alerts(symbol, timeframe)
                    self._evaluate_closed_kline(symbol, timeframe, low_dec, high_dec, close_dec)
                return
            if closed:
                self._refresh_anchored_vwap_alerts(symbol, timeframe)
                self._evaluate_closed_kline(symbol, timeframe, low_dec, high_dec, close_dec)
            # 未收盘 K 线的累计影线可能早于提醒设防时刻，绝不传入 `touch` 判定；只传递最新成交价。
            self._evaluate_symbol_tick(symbol, close_dec)

    def _evaluate_symbol_tick(
        self,
        symbol: str,
        price: Decimal,
        *,
        bar_low: Decimal | None = None,
        bar_high: Decimal | None = None,
    ) -> None:
        armed = self._compiled_touch_for(symbol)
        if not armed:
            return
        probe_low = bar_low if bar_low is not None else price
        probe_high = bar_high if bar_high is not None else price
        price_str: str | None = None
        for entry, prev_dec in armed:
            if prev_dec is None and not (probe_low <= entry.high and probe_high >= entry.low):
                if price_str is None:
                    price_str = plain_decimal_str(price)
                self._update_seen_price(entry.alert_id, price_str, price_dec=price)
                continue
            crossed, matched = evaluate_crossing(
                condition=entry.condition,
                low=entry.low,
                high=entry.high,
                prev=prev_dec,
                bar_low=probe_low,
                bar_high=probe_high,
                close=price,
                close_only=False,
            )
            if crossed:
                triggered = self._mark_triggered(
                    entry.alert_id,
                    status="triggered",
                    triggered_price=plain_decimal_str(matched),
                )
                if triggered is not None and self._on_alert_triggered is not None:
                    self._on_alert_triggered(triggered)
            else:
                if price_str is None:
                    price_str = plain_decimal_str(price)
                self._update_seen_price(entry.alert_id, price_str, price_dec=price)

    def _evaluate_closed_kline(
        self,
        symbol: str,
        timeframe: str,
        bar_low: Decimal,
        bar_high: Decimal,
        close: Decimal,
    ) -> None:
        armed = self._compiled_close_for(symbol, timeframe)
        if not armed:
            return
        close_str: str | None = None
        for entry, prev_dec in armed:
            if prev_dec is None and not (entry.low <= close <= entry.high):
                if close_str is None:
                    close_str = plain_decimal_str(close)
                self._update_seen_price(entry.alert_id, close_str, price_dec=close)
                continue
            crossed, matched = evaluate_crossing(
                condition=entry.condition,
                low=entry.low,
                high=entry.high,
                prev=prev_dec,
                bar_low=bar_low,
                bar_high=bar_high,
                close=close,
                close_only=True,
            )
            if crossed:
                triggered = self._mark_triggered(
                    entry.alert_id,
                    status="triggered",
                    triggered_price=plain_decimal_str(matched),
                )
                if triggered is not None and self._on_alert_triggered is not None:
                    self._on_alert_triggered(triggered)
            else:
                if close_str is None:
                    close_str = plain_decimal_str(close)
                self._update_seen_price(entry.alert_id, close_str, price_dec=close)

    def _refresh_anchored_vwap_alerts(self, symbol: str, timeframe: str) -> None:
        if self._anchored_vwap_reader is None:
            return
        candidates = [
            item
            for item in self._armed_snapshot().values()
            if item.symbol == symbol
            and item.timeframe == timeframe
            and item.source_kind == "canvas_asset"
            and item.target_role == "anchored_vwap"
            and item.asset_id
        ]
        for alert in candidates:
            assert alert.asset_id is not None
            dec = finite_decimal(self._anchored_vwap_reader(alert.asset_id, timeframe))
            if dec is None or dec <= 0:
                continue
            price_str = plain_decimal_str(dec)
            if price_str == alert.price_low and price_str == alert.price_high:
                continue
            self._repo.update_single_price(alert.alert_id, price_str, now=utc_now_iso())
            self._invalidate_cache()

    def _mark_triggered(
        self, alert_id: str, *, status: PriceAlertStatus, triggered_price: str
    ) -> PriceAlertResponse | None:
        model = self._repo.mark_triggered(
            alert_id, status=status, triggered_price=triggered_price, now=utc_now_iso()
        )
        if model is None:
            return None
        self._invalidate_cache_and_notify(discard_dirty=(alert_id,))
        if self._log_service is not None:
            self._log_service.info(
                "gateway.alerts",
                f"Price alert {status}: id={model.alert_id} symbol={model.symbol} price={triggered_price}",
            )
        return model

    def flush_seen_prices(self) -> int:
        """将内存中节流暂存的 `last_seen_price` 一次性批量落盘并同步刷新缓存时间戳。"""
        with self._cache_lock:
            if not self._dirty_seen_prices:
                self._last_seen_flush_mono = self._monotonic()
                return 0
            pending = list(self._dirty_seen_prices.items())
            self._flushing_seen_prices.update(self._dirty_seen_prices)
            self._dirty_seen_prices.clear()
            self._last_seen_flush_mono = self._monotonic()
        flushed_now = utc_now_iso()
        try:
            self._repo.flush_seen_prices(pending, now=flushed_now)
        except Exception:
            with self._cache_lock:
                for alert_id, price_str in pending:
                    self._dirty_seen_prices.setdefault(alert_id, price_str)
                    if self._flushing_seen_prices.get(alert_id) == price_str:
                        self._flushing_seen_prices.pop(alert_id, None)
            raise
        flushed_dt = dt_from_iso(flushed_now)
        with self._cache_lock:
            for alert_id, price_str in pending:
                if self._flushing_seen_prices.get(alert_id) == price_str:
                    self._flushing_seen_prices.pop(alert_id, None)
                if self._armed_cache is not None and alert_id in self._armed_cache:
                    cached = self._armed_cache[alert_id]
                    self._armed_cache[alert_id] = cached.model_copy(
                        update={
                            "last_seen_price": price_str,
                            "updated_at": flushed_dt,
                        }
                    )
        return len(pending)

    def shutdown(self) -> None:
        """网关停机前强制刷出暂存的 `last_seen_price`，保持重启离线补核基线完整。"""
        self.flush_seen_prices()

    def _update_seen_price(
        self, alert_id: str, price_str: str, *, price_dec: Decimal | None = None
    ) -> None:
        should_flush = False
        with self._cache_lock:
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

    def _compiled_touch_for(
        self, symbol: str
    ) -> tuple[tuple[_CompiledArmedAlert, Decimal | None], ...]:
        while True:
            with self._cache_lock:
                if self._armed_cache is not None:
                    return tuple(
                        (entry, entry.last_seen)
                        for entry in self._armed_touch_by_symbol.get(symbol, ())
                    )
            self._armed_snapshot()

    def _compiled_close_for(
        self, symbol: str, timeframe: str
    ) -> tuple[tuple[_CompiledArmedAlert, Decimal | None], ...]:
        while True:
            with self._cache_lock:
                if self._armed_cache is not None:
                    return tuple(
                        (entry, entry.last_seen)
                        for entry in self._armed_close_by_key.get((symbol, timeframe), ())
                    )
            self._armed_snapshot()

    def _rebuild_compiled_index_locked(self, loaded: dict[str, PriceAlertResponse]) -> None:
        touch_map: dict[str, list[_CompiledArmedAlert]] = {}
        close_map: dict[tuple[str, str], list[_CompiledArmedAlert]] = {}
        compiled_by_id: dict[str, _CompiledArmedAlert] = {}
        for item in loaded.values():
            low_dec = finite_decimal(item.price_low)
            high_dec = finite_decimal(item.price_high)
            if low_dec is None or high_dec is None:
                continue
            entry = _CompiledArmedAlert(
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

    def _armed_snapshot(self) -> dict[str, PriceAlertResponse]:
        while True:
            with self._cache_lock:
                if self._armed_cache is not None:
                    if not self._dirty_seen_prices and not self._flushing_seen_prices:
                        return dict(self._armed_cache)
                    pending = dict(self._flushing_seen_prices)
                    pending.update(self._dirty_seen_prices)
                    return {
                        aid: (
                            item.model_copy(update={"last_seen_price": pending[aid]})
                            if aid in pending and item.last_seen_price != pending[aid]
                            else item
                        )
                        for aid, item in self._armed_cache.items()
                    }
                generation = self._cache_generation
            loaded = {item.alert_id: item for item in self._repo.list_armed_rows()}
            with self._cache_lock:
                if self._cache_generation != generation:
                    continue
                pending = dict(self._flushing_seen_prices)
                pending.update(self._dirty_seen_prices)
                for aid, seen_price in pending.items():
                    if aid in loaded:
                        loaded[aid] = loaded[aid].model_copy(update={"last_seen_price": seen_price})
                    else:
                        self._dirty_seen_prices.pop(aid, None)
                        self._flushing_seen_prices.pop(aid, None)
                self._armed_cache = loaded
                self._rebuild_compiled_index_locked(loaded)
                return dict(self._armed_cache)

    def _invalidate_cache(self, *, discard_dirty: Sequence[str] = ()) -> None:
        with self._cache_lock:
            for alert_id in discard_dirty:
                self._dirty_seen_prices.pop(alert_id, None)
                self._flushing_seen_prices.pop(alert_id, None)
            self._cache_generation += 1
            self._armed_cache = None
            self._armed_touch_by_symbol = {}
            self._armed_close_by_key = {}
            self._compiled_by_id = {}

    def _invalidate_cache_and_notify(self, *, discard_dirty: Sequence[str] = ()) -> None:
        self._invalidate_cache(discard_dirty=discard_dirty)
        if self._on_streams_changed is not None:
            self._on_streams_changed()

    def _current_price_str(self, symbol: str) -> str | None:
        if self._live_price_reader is None:
            return None
        raw = self._live_price_reader(symbol)
        dec = finite_decimal(raw)
        return plain_decimal_str(dec) if dec is not None and dec > 0 else None
