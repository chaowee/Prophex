"""触价提醒的流式事件判定与离线越界核查。"""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from datetime import datetime
from decimal import Decimal

from prophex_gateway.contracts.generated import PriceAlertStatus
from prophex_gateway.models.alerts import PriceAlertResponse
from prophex_gateway.services.alerts.alert_repository import AlertRepository
from prophex_gateway.services.alerts.alert_state_cache import AlertStateCache
from prophex_gateway.services.alerts.crossing import (
    ClosedCandleSample,
    evaluate_crossing,
)
from prophex_gateway.services.infra.clock import SYSTEM_CLOCK, Clock
from prophex_gateway.services.infra.log_service import LogService
from prophex_gateway.services.infra.price_decimal import finite_decimal, plain_decimal_str


class AlertEvaluator:
    """把实时 `ticker` / `kline` 帧与断流样本判定为触发，并写回提醒状态。"""

    def __init__(
        self,
        *,
        repo: AlertRepository,
        cache: AlertStateCache,
        current_price_str: Callable[[str], str | None],
        anchored_vwap_reader: Callable[[str, str], str | None] | None,
        closed_candles_reader: Callable[[str, str, datetime], Sequence[ClosedCandleSample]] | None,
        on_alert_triggered: Callable[[PriceAlertResponse], None] | None,
        log_service: LogService | None,
        clock: Clock = SYSTEM_CLOCK,
    ) -> None:
        self._repo = repo
        self._cache = cache
        self._current_price_str = current_price_str
        self._anchored_vwap_reader = anchored_vwap_reader
        self._closed_candles_reader = closed_candles_reader
        self._on_alert_triggered = on_alert_triggered
        self._log_service = log_service
        self._clock = clock

    def evaluate_startup_gaps(self, *, symbol: str | None = None) -> list[PriceAlertResponse]:
        """启动或重连时核查断流期间是否已越界，并诚实标记 `triggered_offline`。

        - `touch` 模式：基于最新实时价核查上次已知价至今是否越界；
        - `close` 模式：仅基于本地已收盘 K 线核查，绝不用盘中未收盘现价误判收盘提醒。
        """
        target_symbol = symbol.upper() if symbol else None
        armed = [
            item
            for item in self._cache.armed_snapshot().values()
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
                    return self._complete_trigger(
                        alert.alert_id,
                        status="triggered_offline",
                        triggered_price=plain_decimal_str(matched),
                    )
                cursor = bar.close
        curr_dec = finite_decimal(self._current_price_str(alert.symbol))
        if curr_dec is None:
            if cursor is not None and cursor != prev_dec:
                self._cache.update_seen_price(alert.alert_id, plain_decimal_str(cursor))
            return None
        if cursor is None:
            if not (low_dec <= curr_dec <= high_dec):
                self._cache.update_seen_price(alert.alert_id, plain_decimal_str(curr_dec))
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
            return self._complete_trigger(
                alert.alert_id,
                status="triggered_offline",
                triggered_price=plain_decimal_str(matched),
            )
        self._cache.update_seen_price(alert.alert_id, plain_decimal_str(curr_dec))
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
                return self._complete_trigger(
                    alert.alert_id,
                    status="triggered_offline",
                    triggered_price=plain_decimal_str(matched),
                )
            cursor = bar.close
        if cursor is not None:
            self._cache.update_seen_price(alert.alert_id, plain_decimal_str(cursor))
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

    def _evaluate_symbol_tick(self, symbol: str, price: Decimal) -> None:
        armed = self._cache.touch_entries(symbol)
        if not armed:
            return
        price_str: str | None = None
        for entry, prev_dec in armed:
            if prev_dec is None and not (entry.low <= price <= entry.high):
                if price_str is None:
                    price_str = plain_decimal_str(price)
                self._cache.update_seen_price(entry.alert_id, price_str, price_dec=price)
                continue
            crossed, matched = evaluate_crossing(
                condition=entry.condition,
                low=entry.low,
                high=entry.high,
                prev=prev_dec,
                bar_low=price,
                bar_high=price,
                close=price,
                close_only=False,
            )
            if crossed:
                self._complete_trigger(
                    entry.alert_id,
                    status="triggered",
                    triggered_price=plain_decimal_str(matched),
                )
            else:
                if price_str is None:
                    price_str = plain_decimal_str(price)
                self._cache.update_seen_price(entry.alert_id, price_str, price_dec=price)

    def _evaluate_closed_kline(
        self,
        symbol: str,
        timeframe: str,
        bar_low: Decimal,
        bar_high: Decimal,
        close: Decimal,
    ) -> None:
        armed = self._cache.close_entries(symbol, timeframe)
        if not armed:
            return
        close_str: str | None = None
        for entry, prev_dec in armed:
            if prev_dec is None and not (entry.low <= close <= entry.high):
                if close_str is None:
                    close_str = plain_decimal_str(close)
                self._cache.update_seen_price(entry.alert_id, close_str, price_dec=close)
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
                self._complete_trigger(
                    entry.alert_id,
                    status="triggered",
                    triggered_price=plain_decimal_str(matched),
                )
            else:
                if close_str is None:
                    close_str = plain_decimal_str(close)
                self._cache.update_seen_price(entry.alert_id, close_str, price_dec=close)

    def _refresh_anchored_vwap_alerts(self, symbol: str, timeframe: str) -> None:
        if self._anchored_vwap_reader is None:
            return
        candidates = [
            item
            for item in self._cache.armed_snapshot().values()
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
            self._repo.update_single_price(alert.alert_id, price_str, now=self._clock.now_iso())
            self._cache.invalidate()

    def _complete_trigger(
        self, alert_id: str, *, status: PriceAlertStatus, triggered_price: str
    ) -> PriceAlertResponse | None:
        model = self._repo.mark_triggered(
            alert_id, status=status, triggered_price=triggered_price, now=self._clock.now_iso()
        )
        if model is None:
            return None
        self._cache.invalidate(discard_dirty=(alert_id,), notify_streams=True)
        if self._log_service is not None:
            self._log_service.info(
                "gateway.alerts",
                f"Price alert {status}: id={model.alert_id} symbol={model.symbol} price={triggered_price}",
            )
        if self._on_alert_triggered is not None:
            self._on_alert_triggered(model)
        return model
