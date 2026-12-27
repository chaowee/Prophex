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

import uuid
from collections.abc import Callable, Mapping, Sequence
from datetime import datetime

from prophex_gateway.contracts.generated import (
    PriceAlertStatus,
)
from prophex_gateway.models.alerts import (
    PriceAlertCreateRequest,
    PriceAlertResponse,
)
from prophex_gateway.models.chart_objects import ChartAssetResponse
from prophex_gateway.services.alerts.alert_asset_sync import AlertAssetSync
from prophex_gateway.services.alerts.alert_evaluator import AlertEvaluator
from prophex_gateway.services.alerts.alert_repository import AlertRepository
from prophex_gateway.services.alerts.alert_state_cache import AlertStateCache
from prophex_gateway.services.alerts.crossing import ClosedCandleSample
from prophex_gateway.services.infra.clock import SYSTEM_CLOCK, Clock
from prophex_gateway.services.infra.log_service import LogService
from prophex_gateway.services.infra.price_decimal import finite_decimal, plain_decimal_str
from prophex_gateway.services.infra.protocols import StorageConnections

#: 实时行情跳动更新 `last_seen_price` 时的批量落盘最小间隔（秒）；停机时通过 `shutdown()` 强制刷盘。
SEEN_PRICE_FLUSH_INTERVAL_SECONDS = 20.0


class AlertService:
    """本机触价提醒持久化、图层同步与流式监控服务。"""

    def __init__(
        self,
        storage: StorageConnections,
        *,
        live_price_reader: Callable[[str], str | None] | None = None,
        anchored_vwap_reader: Callable[[str, str], str | None] | None = None,
        closed_candles_reader: Callable[[str, str, datetime], Sequence[ClosedCandleSample]]
        | None = None,
        on_streams_changed: Callable[[], None] | None = None,
        on_alert_triggered: Callable[[PriceAlertResponse], None] | None = None,
        log_service: LogService | None = None,
        seen_price_flush_interval_seconds: float = SEEN_PRICE_FLUSH_INTERVAL_SECONDS,
        monotonic: Callable[[], float] | None = None,
        clock: Clock = SYSTEM_CLOCK,
    ) -> None:
        self._live_price_reader = live_price_reader
        self._clock = clock
        repo = AlertRepository(storage)
        cache = AlertStateCache(
            repo,
            on_streams_changed=on_streams_changed,
            seen_price_flush_interval_seconds=seen_price_flush_interval_seconds,
            monotonic=monotonic,
            clock=clock,
        )
        self._repo = repo
        self._cache = cache
        self._evaluator = AlertEvaluator(
            repo=repo,
            cache=cache,
            current_price_str=self._current_price_str,
            anchored_vwap_reader=anchored_vwap_reader,
            closed_candles_reader=closed_candles_reader,
            on_alert_triggered=on_alert_triggered,
            log_service=log_service,
            clock=clock,
        )
        self._asset_sync = AlertAssetSync(
            repo=repo,
            cache=cache,
            anchored_vwap_reader=anchored_vwap_reader,
            current_price_str=self._current_price_str,
            clock=clock,
        )

    def internal_streams(self) -> tuple[frozenset[str], frozenset[tuple[str, str]]]:
        """返回当前所有 `armed` 提醒所需的后台 `(ticker_symbols, kline_keys)` 订阅集合。"""
        armed = self._cache.armed_snapshot()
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
        return self._cache.merge_pending_prices(models)

    def create_alert(self, payload: PriceAlertCreateRequest) -> PriceAlertResponse:
        now = self._clock.now_iso()
        initial_price = self._current_price_str(payload.symbol)
        alert_id = f"alt_{uuid.uuid4().hex[:12]}"
        model = self._repo.create_or_upsert(
            alert_id=alert_id,
            payload=payload,
            initial_price=initial_price,
            now=now,
        )
        self._cache.invalidate(discard_dirty=(model.alert_id,), notify_streams=True)
        return model

    def rearm_alert(self, alert_id: str) -> PriceAlertResponse:
        symbol = self._repo.get_symbol(alert_id)
        if symbol is None:
            raise KeyError(alert_id)
        initial_price = self._current_price_str(symbol)
        model = self._repo.rearm(alert_id, initial_price=initial_price, now=self._clock.now_iso())
        self._cache.invalidate(discard_dirty=(alert_id,), notify_streams=True)
        return model

    def acknowledge_alert(self, alert_id: str) -> PriceAlertResponse:
        return self._repo.acknowledge(alert_id, now=self._clock.now_iso())

    def acknowledge_all(self, *, symbol: str | None = None) -> int:
        return self._repo.acknowledge_all(symbol=symbol, now=self._clock.now_iso())

    def delete_alert(self, alert_id: str) -> bool:
        deleted = self._repo.delete(alert_id)
        if deleted:
            self._cache.invalidate(discard_dirty=(alert_id,), notify_streams=True)
        return deleted

    def soft_delete_by_asset(self, asset_id: str) -> int:
        affected_ids = self._repo.soft_delete_by_asset(asset_id, now=self._clock.now_iso())
        if affected_ids:
            self._cache.invalidate(discard_dirty=affected_ids, notify_streams=True)
        return len(affected_ids)

    def restore_by_asset_paused(self, asset_id: str) -> int:
        paused_count = self._repo.restore_by_asset_paused(asset_id, now=self._clock.now_iso())
        if paused_count > 0:
            self._cache.invalidate()
        return paused_count

    def on_report_deleted(self, _report_id: str) -> None:
        """报告删除事务已清理关联 `price_alerts` 行后，同步清空内存缓存并刷新后台流订阅。"""
        self._cache.invalidate(notify_streams=True)

    def sync_asset_updated(self, asset: ChartAssetResponse) -> None:
        """画布图层编辑/拖动后自动同步其绑定的已设防或已暂停提醒阈值。"""
        self._asset_sync.sync_asset_updated(asset)

    def evaluate_startup_gaps(self, *, symbol: str | None = None) -> list[PriceAlertResponse]:
        return self._evaluator.evaluate_startup_gaps(symbol=symbol)

    def handle_stream_event(self, event: Mapping[str, object]) -> None:
        """处理来自 `MarketStreamService` 的实时 `ticker` 或 `kline` 帧。"""
        self._evaluator.handle_stream_event(event)

    def flush_seen_prices(self) -> int:
        """将内存中节流暂存的 `last_seen_price` 一次性批量落盘并同步刷新缓存时间戳。"""
        return self._cache.flush_seen_prices()

    def shutdown(self) -> None:
        """网关停机前强制刷出暂存的 `last_seen_price`，保持重启离线补核基线完整。"""
        self.flush_seen_prices()

    def _armed_snapshot(self) -> dict[str, PriceAlertResponse]:
        return self._cache.armed_snapshot()

    def _current_price_str(self, symbol: str) -> str | None:
        if self._live_price_reader is None:
            return None
        raw = self._live_price_reader(symbol)
        dec = finite_decimal(raw)
        return plain_decimal_str(dec) if dec is not None and dec > 0 else None
