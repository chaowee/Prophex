"""绿色便携版本机触价与关键位提醒服务。

所有提醒状态 100% 存储在 `.runtime/local-state/prophex.db` 的 `price_alerts` 表中，
零注册表、零系统目录写入、零绝对路径依赖：
- 后台订阅：通过 `internal_streams` 维持已设防（`armed`）标的的实时 `ticker`（`touch` 模式）
  与对应周期 `kline`（`close` 模式 / `anchored_vwap` 曲线刷新）订阅，即使浏览器切换到其他交易对也能后台监控。
- 离线诚实性（`AGENTS.md §2`）：网关停机期间价格已越界的已设防提醒，在重启或重连首次观测到最新价时
  标记为 `triggered_offline`（离线期间已越界），绝不伪装成刚刚实时穿过。
- 画布图层联动：绑定的 `horizontal_line`、`rectangle` 或 `anchored_vwap` 图层拖动修改锚点时自动同步提醒价位，
  图层删除时自动清理关联提醒。
"""

from __future__ import annotations

import sqlite3
import threading
import uuid
from collections.abc import Callable, Mapping
from datetime import datetime
from decimal import Decimal
from typing import cast

from prophex_gateway._utils import utc_now_iso
from prophex_gateway.models.alerts import (
    MAX_ALERTS_TOTAL,
    PriceAlertCondition,
    PriceAlertCreateRequest,
    PriceAlertResponse,
    PriceAlertSourceKind,
    PriceAlertStatus,
    PriceAlertTriggerMode,
)
from prophex_gateway.models.chart_objects import ChartAssetResponse
from prophex_gateway.models.tasks import AnalysisTimeframe
from prophex_gateway.services.infra.log_service import LogService
from prophex_gateway.services.infra.price_decimal import finite_decimal, plain_decimal_str
from prophex_gateway.services.infra.protocols import StorageBackend


def _evaluate_crossing(
    *,
    condition: PriceAlertCondition,
    low: Decimal,
    high: Decimal,
    prev: Decimal | None,
    bar_low: Decimal,
    bar_high: Decimal,
    close: Decimal,
    close_only: bool,
) -> tuple[bool, Decimal]:
    """判定本次观测是否满足触发条件，返回 `(triggered, matched_price)`。"""
    probe_low = close if close_only else bar_low
    probe_high = close if close_only else bar_high

    if condition == "enter_zone":
        overlaps = probe_low <= high and probe_high >= low
        if not overlaps:
            return False, close
        if prev is not None and low <= prev <= high:
            return False, close
        matched = close if low <= close <= high else (low if close < low else high)
        return True, matched

    if condition == "cross_up":
        if prev is None:
            if probe_high >= high:
                return True, max(close, high) if not close_only else close
            return False, close
        if prev < high and probe_high >= high:
            return True, max(close, high) if not close_only else close
        return False, close

    if condition == "cross_down":
        if prev is None:
            if probe_low <= low:
                return True, min(close, low) if not close_only else close
            return False, close
        if prev > low and probe_low <= low:
            return True, min(close, low) if not close_only else close
        return False, close

    # cross_any
    if prev is None:
        if probe_low <= high and probe_high >= low:
            return True, close
        return False, close
    if prev < low and probe_high >= low:
        return True, low if not close_only and close < low else close
    if prev > high and probe_low <= high:
        return True, high if not close_only and close > high else close
    if not (low <= prev <= high) and probe_low <= high and probe_high >= low:
        return True, close
    return False, close


class AlertService:
    """本机触价提醒持久化、图层同步与流式监控服务。"""

    def __init__(
        self,
        storage: StorageBackend,
        *,
        live_price_reader: Callable[[str], str | None] | None = None,
        anchored_vwap_reader: Callable[[str, str], str | None] | None = None,
        on_streams_changed: Callable[[], None] | None = None,
        on_alert_triggered: Callable[[PriceAlertResponse], None] | None = None,
        log_service: LogService | None = None,
    ) -> None:
        self._storage = storage
        self._live_price_reader = live_price_reader
        self._anchored_vwap_reader = anchored_vwap_reader
        self._on_streams_changed = on_streams_changed
        self._on_alert_triggered = on_alert_triggered
        self._log_service = log_service
        self._cache_lock = threading.RLock()
        self._armed_cache: dict[str, PriceAlertResponse] | None = None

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

    def list_alerts(self, *, symbol: str | None = None) -> list[PriceAlertResponse]:
        with self._storage.read_connection() as conn:
            if symbol:
                rows = conn.execute(
                    "SELECT * FROM price_alerts WHERE symbol = ? ORDER BY created_at DESC, alert_id DESC",
                    (symbol.upper(),),
                ).fetchall()
            else:
                rows = conn.execute(
                    "SELECT * FROM price_alerts ORDER BY created_at DESC, alert_id DESC"
                ).fetchall()
        return [self._row_to_model(row) for row in rows]

    def create_alert(self, payload: PriceAlertCreateRequest) -> PriceAlertResponse:
        now = utc_now_iso()
        initial_price = self._current_price_str(payload.symbol)
        alert_id = f"alt_{uuid.uuid4().hex[:12]}"
        with self._storage.write_connection() as conn:
            existing: sqlite3.Row | None = None
            if payload.source_kind == "canvas_asset" and payload.asset_id:
                existing = conn.execute(
                    """
                    SELECT * FROM price_alerts
                    WHERE source_kind = 'canvas_asset' AND asset_id = ? AND trigger_mode = ?
                    LIMIT 1
                    """,
                    (payload.asset_id, payload.trigger_mode),
                ).fetchone()
            elif payload.source_kind == "report_plan" and payload.report_id and payload.target_role:
                existing = conn.execute(
                    """
                    SELECT * FROM price_alerts
                    WHERE source_kind = 'report_plan' AND report_id = ? AND target_role = ? AND trigger_mode = ?
                    LIMIT 1
                    """,
                    (payload.report_id, payload.target_role, payload.trigger_mode),
                ).fetchone()
            if existing is not None:
                conn.execute(
                    """
                    UPDATE price_alerts
                    SET timeframe = ?, plan_id = ?, label = ?, condition = ?, price_low = ?, price_high = ?,
                        status = 'armed', acknowledged = 0, last_seen_price = ?,
                        triggered_price = NULL, triggered_at = NULL, updated_at = ?
                    WHERE alert_id = ?
                    """,
                    (
                        payload.timeframe,
                        payload.plan_id,
                        payload.label,
                        payload.condition,
                        payload.price_low,
                        payload.price_high or payload.price_low,
                        initial_price,
                        now,
                        str(existing["alert_id"]),
                    ),
                )
                conn.commit()
                updated_row = conn.execute(
                    "SELECT * FROM price_alerts WHERE alert_id = ?",
                    (str(existing["alert_id"]),),
                ).fetchone()
                assert updated_row is not None
                model = self._row_to_model(updated_row)
                self._invalidate_cache_and_notify()
                return model

            total = int(conn.execute("SELECT COUNT(*) FROM price_alerts").fetchone()[0])
            if total >= MAX_ALERTS_TOTAL:
                raise ValueError("alert_limit_exceeded")

            conn.execute(
                """
                INSERT INTO price_alerts (
                    alert_id, symbol, timeframe, source_kind, asset_id, report_id, plan_id,
                    target_role, label, trigger_mode, condition, price_low, price_high,
                    status, acknowledged, last_seen_price, triggered_price, triggered_at,
                    created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'armed', 0, ?, NULL, NULL, ?, ?)
                """,
                (
                    alert_id,
                    payload.symbol,
                    payload.timeframe,
                    payload.source_kind,
                    payload.asset_id,
                    payload.report_id,
                    payload.plan_id,
                    payload.target_role,
                    payload.label,
                    payload.trigger_mode,
                    payload.condition,
                    payload.price_low,
                    payload.price_high or payload.price_low,
                    initial_price,
                    now,
                    now,
                ),
            )
            conn.commit()
            row = conn.execute(
                "SELECT * FROM price_alerts WHERE alert_id = ?", (alert_id,)
            ).fetchone()
            assert row is not None
            model = self._row_to_model(row)
        self._invalidate_cache_and_notify()
        return model

    def rearm_alert(self, alert_id: str) -> PriceAlertResponse:
        now = utc_now_iso()
        with self._storage.write_connection() as conn:
            row = conn.execute(
                "SELECT * FROM price_alerts WHERE alert_id = ?", (alert_id,)
            ).fetchone()
            if row is None:
                raise KeyError(alert_id)
            symbol = str(row["symbol"])
            initial_price = self._current_price_str(symbol)
            conn.execute(
                """
                UPDATE price_alerts
                SET status = 'armed', acknowledged = 0, last_seen_price = ?,
                    triggered_price = NULL, triggered_at = NULL, updated_at = ?
                WHERE alert_id = ?
                """,
                (initial_price, now, alert_id),
            )
            conn.commit()
            refreshed = conn.execute(
                "SELECT * FROM price_alerts WHERE alert_id = ?", (alert_id,)
            ).fetchone()
            assert refreshed is not None
            model = self._row_to_model(refreshed)
        self._invalidate_cache_and_notify()
        return model

    def acknowledge_alert(self, alert_id: str) -> PriceAlertResponse:
        now = utc_now_iso()
        with self._storage.write_connection() as conn:
            row = conn.execute(
                "SELECT * FROM price_alerts WHERE alert_id = ?", (alert_id,)
            ).fetchone()
            if row is None:
                raise KeyError(alert_id)
            conn.execute(
                "UPDATE price_alerts SET acknowledged = 1, updated_at = ? WHERE alert_id = ?",
                (now, alert_id),
            )
            conn.commit()
            refreshed = conn.execute(
                "SELECT * FROM price_alerts WHERE alert_id = ?", (alert_id,)
            ).fetchone()
            assert refreshed is not None
            return self._row_to_model(refreshed)

    def acknowledge_all(self, *, symbol: str | None = None) -> int:
        now = utc_now_iso()
        with self._storage.write_connection() as conn:
            if symbol:
                cur = conn.execute(
                    """
                    UPDATE price_alerts
                    SET acknowledged = 1, updated_at = ?
                    WHERE symbol = ? AND status IN ('triggered', 'triggered_offline') AND acknowledged = 0
                    """,
                    (now, symbol.upper()),
                )
            else:
                cur = conn.execute(
                    """
                    UPDATE price_alerts
                    SET acknowledged = 1, updated_at = ?
                    WHERE status IN ('triggered', 'triggered_offline') AND acknowledged = 0
                    """,
                    (now,),
                )
            conn.commit()
            return int(cur.rowcount)

    def delete_alert(self, alert_id: str) -> bool:
        with self._storage.write_connection() as conn:
            cur = conn.execute("DELETE FROM price_alerts WHERE alert_id = ?", (alert_id,))
            conn.commit()
            deleted = cur.rowcount > 0
        if deleted:
            self._invalidate_cache_and_notify()
        return deleted

    def delete_by_asset(self, asset_id: str) -> int:
        with self._storage.write_connection() as conn:
            cur = conn.execute("DELETE FROM price_alerts WHERE asset_id = ?", (asset_id,))
            conn.commit()
            count = int(cur.rowcount)
        if count > 0:
            self._invalidate_cache_and_notify()
        return count

    def on_report_deleted(self, _report_id: str) -> None:
        """报告删除事务已清理关联 `price_alerts` 行后，同步清空内存缓存并刷新后台流订阅。"""
        self._invalidate_cache_and_notify()

    def sync_asset_updated(self, asset: ChartAssetResponse) -> None:
        """画布图层编辑/拖动后自动同步其绑定的已设防提醒阈值。"""
        now = utc_now_iso()
        initial_price = self._current_price_str(asset.symbol)
        if asset.kind == "anchored_vwap" and self._anchored_vwap_reader is not None:
            with self._storage.read_connection() as conn:
                armed_rows = conn.execute(
                    """
                    SELECT alert_id, timeframe FROM price_alerts
                    WHERE source_kind = 'canvas_asset' AND asset_id = ? AND status = 'armed'
                    """,
                    (asset.asset_id,),
                ).fetchall()
            if not armed_rows:
                return
            updates: list[tuple[str, str, str | None, str, str]] = []
            for row in armed_rows:
                row_tf = (
                    asset.visibility_timeframes[0]
                    if len(asset.visibility_timeframes) == 1
                    else str(row["timeframe"])
                )
                vwap_dec = finite_decimal(self._anchored_vwap_reader(asset.asset_id, row_tf))
                if vwap_dec is None or vwap_dec <= 0:
                    continue
                vwap_plain = plain_decimal_str(vwap_dec)
                updates.append((vwap_plain, vwap_plain, initial_price, now, str(row["alert_id"])))
            if not updates:
                return
            with self._storage.write_connection() as conn:
                conn.executemany(
                    """
                    UPDATE price_alerts
                    SET price_low = ?, price_high = ?, last_seen_price = COALESCE(?, last_seen_price), updated_at = ?
                    WHERE alert_id = ? AND status = 'armed'
                    """,
                    updates,
                )
                conn.commit()
            self._invalidate_cache()
            return

        bounds = self._extract_asset_bounds(asset)
        if bounds is None:
            return
        low_str, high_str = bounds
        with self._storage.write_connection() as conn:
            cur = conn.execute(
                """
                UPDATE price_alerts
                SET price_low = ?, price_high = ?, last_seen_price = COALESCE(?, last_seen_price), updated_at = ?
                WHERE source_kind = 'canvas_asset' AND asset_id = ? AND status = 'armed'
                """,
                (low_str, high_str, initial_price, now, asset.asset_id),
            )
            conn.commit()
            changed = cur.rowcount > 0
        if changed:
            self._invalidate_cache()

    def evaluate_startup_gaps(self) -> list[PriceAlertResponse]:
        """启动或重连时核查断流期间是否已越界；若上次已知价在一侧而当前价已越过，诚实标记 `triggered_offline`。"""
        armed = list(self._armed_snapshot().values())
        triggered_list: list[PriceAlertResponse] = []
        for alert in armed:
            if alert.last_seen_price is None:
                continue
            curr_str = self._current_price_str(alert.symbol)
            curr_dec = finite_decimal(curr_str)
            prev_dec = finite_decimal(alert.last_seen_price)
            low_dec = finite_decimal(alert.price_low)
            high_dec = finite_decimal(alert.price_high)
            if curr_dec is None or prev_dec is None or low_dec is None or high_dec is None:
                continue
            crossed, matched = _evaluate_crossing(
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
        return triggered_list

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
            self._evaluate_symbol_tick(symbol, close_dec, bar_low=low_dec, bar_high=high_dec)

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
            crossed, matched = _evaluate_crossing(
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
            crossed, matched = _evaluate_crossing(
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
            next_price = self._anchored_vwap_reader(alert.asset_id, timeframe)
            dec = finite_decimal(next_price)
            if dec is None or dec <= 0:
                continue
            price_str = plain_decimal_str(dec)
            if price_str == alert.price_low and price_str == alert.price_high:
                continue
            now = utc_now_iso()
            with self._storage.write_connection() as conn:
                conn.execute(
                    "UPDATE price_alerts SET price_low = ?, price_high = ?, updated_at = ? WHERE alert_id = ?",
                    (price_str, price_str, now, alert.alert_id),
                )
                conn.commit()
            self._invalidate_cache()

    def _extract_asset_bounds(self, asset: ChartAssetResponse) -> tuple[str, str] | None:
        if asset.kind == "horizontal_line" and asset.anchors:
            dec = finite_decimal(asset.anchors[0].price)
            if dec is not None and dec > 0:
                s = plain_decimal_str(dec)
                return s, s
        if asset.kind == "rectangle" and len(asset.anchors) >= 2:
            d0 = finite_decimal(asset.anchors[0].price)
            d1 = finite_decimal(asset.anchors[1].price)
            if d0 is not None and d1 is not None and d0 > 0 and d1 > 0:
                return plain_decimal_str(min(d0, d1)), plain_decimal_str(max(d0, d1))
        return None

    def _mark_triggered(
        self, alert_id: str, *, status: PriceAlertStatus, triggered_price: str
    ) -> PriceAlertResponse | None:
        now = utc_now_iso()
        with self._storage.write_connection() as conn:
            cur = conn.execute(
                """
                UPDATE price_alerts
                SET status = ?, acknowledged = 0, triggered_price = ?, last_seen_price = ?,
                    triggered_at = ?, updated_at = ?
                WHERE alert_id = ? AND status = 'armed'
                """,
                (status, triggered_price, triggered_price, now, now, alert_id),
            )
            conn.commit()
            if cur.rowcount == 0:
                return None
            row = conn.execute(
                "SELECT * FROM price_alerts WHERE alert_id = ?", (alert_id,)
            ).fetchone()
            model = self._row_to_model(row) if row is not None else None
        self._invalidate_cache_and_notify()
        if self._log_service is not None and model is not None:
            self._log_service.info(
                "gateway.alerts",
                f"Price alert {status}: id={model.alert_id} symbol={model.symbol} price={triggered_price}",
            )
        return model

    def _update_seen_price(self, alert_id: str, price_str: str) -> None:
        with self._cache_lock:
            if self._armed_cache is not None and alert_id in self._armed_cache:
                existing = self._armed_cache[alert_id]
                if existing.last_seen_price == price_str:
                    return
                self._armed_cache[alert_id] = existing.model_copy(
                    update={"last_seen_price": price_str}
                )
        with self._storage.write_connection() as conn:
            conn.execute(
                "UPDATE price_alerts SET last_seen_price = ? WHERE alert_id = ? AND status = 'armed'",
                (price_str, alert_id),
            )
            conn.commit()

    def _armed_snapshot(self) -> dict[str, PriceAlertResponse]:
        with self._cache_lock:
            if self._armed_cache is not None:
                return dict(self._armed_cache)
        with self._storage.read_connection() as conn:
            rows = conn.execute("SELECT * FROM price_alerts WHERE status = 'armed'").fetchall()
        loaded = {str(row["alert_id"]): self._row_to_model(row) for row in rows}
        with self._cache_lock:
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

    @staticmethod
    def _row_to_model(row: sqlite3.Row) -> PriceAlertResponse:
        return PriceAlertResponse(
            alert_id=str(row["alert_id"]),
            symbol=str(row["symbol"]),
            timeframe=cast(AnalysisTimeframe, str(row["timeframe"])),
            source_kind=cast(PriceAlertSourceKind, str(row["source_kind"])),
            asset_id=str(row["asset_id"]) if row["asset_id"] is not None else None,
            report_id=str(row["report_id"]) if row["report_id"] is not None else None,
            plan_id=str(row["plan_id"]) if row["plan_id"] is not None else None,
            target_role=str(row["target_role"]) if row["target_role"] is not None else None,
            label=str(row["label"]),
            trigger_mode=cast(PriceAlertTriggerMode, str(row["trigger_mode"])),
            condition=cast(PriceAlertCondition, str(row["condition"])),
            price_low=str(row["price_low"]),
            price_high=str(row["price_high"]),
            status=cast(PriceAlertStatus, str(row["status"])),
            acknowledged=bool(int(row["acknowledged"])),
            last_seen_price=(
                str(row["last_seen_price"]) if row["last_seen_price"] is not None else None
            ),
            triggered_price=(
                str(row["triggered_price"]) if row["triggered_price"] is not None else None
            ),
            triggered_at=(
                datetime.fromisoformat(str(row["triggered_at"]))
                if row["triggered_at"] is not None
                else None
            ),
            created_at=datetime.fromisoformat(str(row["created_at"])),
            updated_at=datetime.fromisoformat(str(row["updated_at"])),
        )
