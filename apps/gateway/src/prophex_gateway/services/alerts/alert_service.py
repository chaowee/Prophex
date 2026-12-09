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
from datetime import datetime
from decimal import Decimal

from prophex_gateway._utils import utc_now_iso
from prophex_gateway.models.alerts import (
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
        self._dirty_seen_prices: dict[str, str] = {}
        self._last_seen_flush_mono = self._monotonic()

    def set_stream_callbacks(
        self,
        *,
        on_streams_changed: Callable[[], None] | None = None,
        on_alert_triggered: Callable[[PriceAlertResponse], None] | None = None,
    ) -> None:
        self._on_streams_changed = on_streams_changed
        self._on_alert_triggered = on_alert_triggered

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
            if not self._dirty_seen_prices:
                return models
            dirty = dict(self._dirty_seen_prices)
        return [
            item.model_copy(update={"last_seen_price": dirty[item.alert_id]})
            if item.status == "armed" and item.alert_id in dirty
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
        self._discard_dirty_seen(model.alert_id)
        self._invalidate_cache_and_notify()
        return model

    def rearm_alert(self, alert_id: str) -> PriceAlertResponse:
        symbol = self._repo.get_symbol(alert_id)
        if symbol is None:
            raise KeyError(alert_id)
        initial_price = self._current_price_str(symbol)
        model = self._repo.rearm(alert_id, initial_price=initial_price, now=utc_now_iso())
        self._discard_dirty_seen(alert_id)
        self._invalidate_cache_and_notify()
        return model

    def acknowledge_alert(self, alert_id: str) -> PriceAlertResponse:
        return self._repo.acknowledge(alert_id, now=utc_now_iso())

    def acknowledge_all(self, *, symbol: str | None = None) -> int:
        return self._repo.acknowledge_all(symbol=symbol, now=utc_now_iso())

    def delete_alert(self, alert_id: str) -> bool:
        deleted = self._repo.delete(alert_id)
        if deleted:
            self._discard_dirty_seen(alert_id)
            self._invalidate_cache_and_notify()
        return deleted

    def soft_delete_by_asset(self, asset_id: str) -> int:
        affected_ids = self._repo.soft_delete_by_asset(asset_id, now=utc_now_iso())
        if affected_ids:
            self._discard_dirty_seen(*affected_ids)
            self._invalidate_cache_and_notify()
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
            updates: list[tuple[str, str, str | None, str, str]] = []
            for alert_id, timeframe in vwap_rows:
                row_tf = (
                    asset.visibility_timeframes[0]
                    if len(asset.visibility_timeframes) == 1
                    else timeframe
                )
                vwap_dec = finite_decimal(self._anchored_vwap_reader(asset.asset_id, row_tf))
                if vwap_dec is None or vwap_dec <= 0:
                    continue
                vwap_plain = plain_decimal_str(vwap_dec)
                updates.append((vwap_plain, vwap_plain, initial_price, now, alert_id))
            if not updates:
                return
            self._repo.update_vwap_bounds(updates)
            self._discard_dirty_seen(*(item[4] for item in updates))
            self._invalidate_cache()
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
            self._discard_dirty_seen(*affected_ids)
            self._invalidate_cache()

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
            if prev_dec is None:
                continue
            curr_dec = finite_decimal(self._current_price_str(alert.symbol))
            if curr_dec is None:
                continue
            crossed, matched = evaluate_crossing(
                condition=alert.condition,
                low=low_dec,
                high=high_dec,
                prev=prev_dec,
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
                if updated is not None:
                    triggered_list.append(updated)
                    if self._on_alert_triggered is not None:
                        self._on_alert_triggered(updated)
            else:
                self._update_seen_price(alert.alert_id, plain_decimal_str(curr_dec))
        return triggered_list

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
        armed = [
            item
            for item in self._armed_snapshot().values()
            if item.symbol == symbol and item.trigger_mode == "touch"
        ]
        if not armed:
            return
        probe_low = bar_low if bar_low is not None else price
        probe_high = bar_high if bar_high is not None else price
        for alert in armed:
            low_dec = finite_decimal(alert.price_low)
            high_dec = finite_decimal(alert.price_high)
            prev_dec = finite_decimal(alert.last_seen_price)
            if low_dec is None or high_dec is None:
                continue
            if prev_dec is None and not (probe_low <= high_dec and probe_high >= low_dec):
                self._update_seen_price(alert.alert_id, plain_decimal_str(price))
                continue
            crossed, matched = evaluate_crossing(
                condition=alert.condition,
                low=low_dec,
                high=high_dec,
                prev=prev_dec,
                bar_low=probe_low,
                bar_high=probe_high,
                close=price,
                close_only=False,
            )
            if crossed:
                triggered = self._mark_triggered(
                    alert.alert_id,
                    status="triggered",
                    triggered_price=plain_decimal_str(matched),
                )
                if triggered is not None and self._on_alert_triggered is not None:
                    self._on_alert_triggered(triggered)
            else:
                self._update_seen_price(alert.alert_id, plain_decimal_str(price))

    def _evaluate_closed_kline(
        self,
        symbol: str,
        timeframe: str,
        bar_low: Decimal,
        bar_high: Decimal,
        close: Decimal,
    ) -> None:
        armed = [
            item
            for item in self._armed_snapshot().values()
            if item.symbol == symbol
            and item.timeframe == timeframe
            and item.trigger_mode == "close"
        ]
        if not armed:
            return
        for alert in armed:
            low_dec = finite_decimal(alert.price_low)
            high_dec = finite_decimal(alert.price_high)
            prev_dec = finite_decimal(alert.last_seen_price)
            if low_dec is None or high_dec is None:
                continue
            if prev_dec is None and not (low_dec <= close <= high_dec):
                self._update_seen_price(alert.alert_id, plain_decimal_str(close))
                continue
            crossed, matched = evaluate_crossing(
                condition=alert.condition,
                low=low_dec,
                high=high_dec,
                prev=prev_dec,
                bar_low=bar_low,
                bar_high=bar_high,
                close=close,
                close_only=True,
            )
            if crossed:
                triggered = self._mark_triggered(
                    alert.alert_id,
                    status="triggered",
                    triggered_price=plain_decimal_str(matched),
                )
                if triggered is not None and self._on_alert_triggered is not None:
                    self._on_alert_triggered(triggered)
            else:
                self._update_seen_price(alert.alert_id, plain_decimal_str(close))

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
        self._discard_dirty_seen(alert_id)
        self._invalidate_cache_and_notify()
        if self._log_service is not None:
            self._log_service.info(
                "gateway.alerts",
                f"Price alert {status}: id={model.alert_id} symbol={model.symbol} price={triggered_price}",
            )
        return model

    def flush_seen_prices(self) -> int:
        """将内存中节流暂存的 `last_seen_price` 一次性批量落盘。"""
        with self._cache_lock:
            if not self._dirty_seen_prices:
                self._last_seen_flush_mono = self._monotonic()
                return 0
            pending = list(self._dirty_seen_prices.items())
            self._dirty_seen_prices.clear()
            self._last_seen_flush_mono = self._monotonic()
        try:
            self._repo.flush_seen_prices(pending)
        except Exception:
            with self._cache_lock:
                for alert_id, price_str in pending:
                    self._dirty_seen_prices.setdefault(alert_id, price_str)
            raise
        return len(pending)

    def shutdown(self) -> None:
        """网关停机前强制刷出暂存的 `last_seen_price`，保持重启离线补核基线完整。"""
        self.flush_seen_prices()

    def _update_seen_price(self, alert_id: str, price_str: str) -> None:
        should_flush = False
        with self._cache_lock:
            if self._armed_cache is not None and alert_id in self._armed_cache:
                existing = self._armed_cache[alert_id]
                if existing.last_seen_price == price_str:
                    return
                self._armed_cache[alert_id] = existing.model_copy(
                    update={"last_seen_price": price_str}
                )
            self._dirty_seen_prices[alert_id] = price_str
            if (
                self._monotonic() - self._last_seen_flush_mono
            ) >= self._seen_flush_interval_seconds:
                should_flush = True
        if should_flush:
            self.flush_seen_prices()

    def _discard_dirty_seen(self, *alert_ids: str) -> None:
        if not alert_ids:
            return
        with self._cache_lock:
            for alert_id in alert_ids:
                self._dirty_seen_prices.pop(alert_id, None)

    def _armed_snapshot(self) -> dict[str, PriceAlertResponse]:
        with self._cache_lock:
            if self._armed_cache is not None:
                return dict(self._armed_cache)
        loaded = {item.alert_id: item for item in self._repo.list_armed_rows()}
        with self._cache_lock:
            for aid, seen_price in list(self._dirty_seen_prices.items()):
                if aid in loaded:
                    loaded[aid] = loaded[aid].model_copy(update={"last_seen_price": seen_price})
                else:
                    self._dirty_seen_prices.pop(aid, None)
            self._armed_cache = loaded
            return dict(self._armed_cache)

    def _invalidate_cache(self) -> None:
        with self._cache_lock:
            self._armed_cache = None

    def _invalidate_cache_and_notify(self) -> None:
        self._invalidate_cache()
        if self._on_streams_changed is not None:
            self._on_streams_changed()

    def _current_price_str(self, symbol: str) -> str | None:
        if self._live_price_reader is None:
            return None
        raw = self._live_price_reader(symbol)
        dec = finite_decimal(raw)
        return plain_decimal_str(dec) if dec is not None and dec > 0 else None
