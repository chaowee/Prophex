"""画布图层编辑/拖动后的绑定触价提醒阈值同步。"""

from __future__ import annotations

from collections.abc import Callable

from prophex_gateway.models.chart_objects import ChartAssetResponse
from prophex_gateway.services.alerts.alert_repository import AlertRepository
from prophex_gateway.services.alerts.alert_state_cache import AlertStateCache
from prophex_gateway.services.alerts.crossing import extract_asset_bounds
from prophex_gateway.services.infra.clock import SYSTEM_CLOCK, Clock
from prophex_gateway.services.infra.price_decimal import finite_decimal, plain_decimal_str


class AlertAssetSync:
    """把画布图层的新价位同步到绑定的已设防或已暂停提醒。"""

    def __init__(
        self,
        *,
        repo: AlertRepository,
        cache: AlertStateCache,
        anchored_vwap_reader: Callable[[str, str], str | None] | None,
        current_price_str: Callable[[str], str | None],
        clock: Clock = SYSTEM_CLOCK,
    ) -> None:
        self._repo = repo
        self._cache = cache
        self._anchored_vwap_reader = anchored_vwap_reader
        self._current_price_str = current_price_str
        self._clock = clock

    def sync_asset_updated(self, asset: ChartAssetResponse) -> None:
        now = self._clock.now_iso()
        initial_price = self._current_price_str(asset.symbol)
        if asset.kind == "anchored_vwap" and self._anchored_vwap_reader is not None:
            self._sync_anchored_vwap(asset, initial_price=initial_price, now=now)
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
            self._cache.invalidate(discard_dirty=affected_ids)

    def _sync_anchored_vwap(
        self, asset: ChartAssetResponse, *, initial_price: str | None, now: str
    ) -> None:
        assert self._anchored_vwap_reader is not None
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
        self._cache.invalidate(discard_dirty=affected, notify_streams=timeframe_changed)
