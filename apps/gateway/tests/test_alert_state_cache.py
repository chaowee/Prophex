"""提醒状态缓存的已观测价落盘：并发串行化与失效丢弃的回归护栏。"""

from __future__ import annotations

import threading
from datetime import datetime, timezone
from typing import cast

from _clock_helpers import FixedClock

from prophex_gateway.models.alerts import PriceAlertResponse
from prophex_gateway.services.alerts.alert_repository import AlertRepository
from prophex_gateway.services.alerts.alert_state_cache import AlertStateCache


def _alert(alert_id: str = "alt_1", last_seen: str = "100") -> PriceAlertResponse:
    return PriceAlertResponse(
        alert_id=alert_id,
        symbol="BTCUSDT",
        timeframe="1h",
        source_kind="manual",
        label="突破",
        trigger_mode="touch",
        condition="cross_up",
        price_low="100",
        price_high="100",
        status="armed",
        last_seen_price=last_seen,
        created_at=datetime(2026, 1, 1, tzinfo=timezone.utc),
        updated_at=datetime(2026, 1, 1, tzinfo=timezone.utc),
    )


class _BlockingRepo:
    def __init__(self, *, fail: bool = False) -> None:
        self.rows = [_alert()]
        self.fail = fail
        self.flush_calls: list[list[tuple[str, str]]] = []
        self.started = threading.Event()
        self.release = threading.Event()
        self._lock = threading.Lock()

    def list_armed_rows(self) -> list[PriceAlertResponse]:
        with self._lock:
            return [row.model_copy(deep=True) for row in self.rows if row.status == "armed"]

    def flush_seen_prices(self, pending: list[tuple[str, str]], *, now: str) -> None:
        del now
        with self._lock:
            self.flush_calls.append(list(pending))
        self.started.set()
        if not self.release.wait(timeout=2.0):
            raise TimeoutError("test did not release flush")
        if self.fail:
            raise RuntimeError("disk full")
        with self._lock:
            for alert_id, price in pending:
                for index, row in enumerate(self.rows):
                    if row.alert_id == alert_id:
                        self.rows[index] = row.model_copy(update={"last_seen_price": price})


def test_concurrent_seen_price_flushes_are_serialized_without_losing_newer_price() -> None:
    repo = _BlockingRepo()
    cache = AlertStateCache(
        cast(AlertRepository, repo),
        seen_price_flush_interval_seconds=9999,
        clock=FixedClock(monotonic=0.0),
    )
    cache.armed_snapshot()
    cache.update_seen_price("alt_1", "101")
    cache.update_seen_price("alt_1", "102")
    first_error: list[BaseException] = []
    second_error: list[BaseException] = []

    def run_flush(errors: list[BaseException]) -> None:
        try:
            cache.flush_seen_prices()
        except BaseException as exc:
            errors.append(exc)

    first = threading.Thread(target=run_flush, args=(first_error,), daemon=True)
    first.start()
    try:
        assert repo.started.wait(timeout=2.0)
        cache.update_seen_price("alt_1", "103")
        second = threading.Thread(target=run_flush, args=(second_error,), daemon=True)
        second.start()
        assert len(repo.flush_calls) == 1, "第二个 flush 必须等前一个落盘完成后才进入"
        repo.release.set()
        first.join(timeout=2.0)
        second.join(timeout=2.0)
    finally:
        repo.release.set()
    assert first_error == [] and second_error == []
    assert repo.flush_calls == [[("alt_1", "102")], [("alt_1", "103")]]
    assert cache.armed_snapshot()["alt_1"].last_seen_price == "103"


def test_failed_flush_does_not_restore_a_price_discarded_by_invalidate() -> None:
    repo = _BlockingRepo(fail=True)
    cache = AlertStateCache(
        cast(AlertRepository, repo),
        seen_price_flush_interval_seconds=9999,
        clock=FixedClock(monotonic=0.0),
    )
    cache.armed_snapshot()
    cache.update_seen_price("alt_1", "101")
    errors: list[BaseException] = []
    worker = threading.Thread(
        target=lambda: _flush_expect_error(cache, errors),
        daemon=True,
    )
    worker.start()
    try:
        assert repo.started.wait(timeout=2.0)
        cache.invalidate(discard_dirty=("alt_1",))
        repo.release.set()
        worker.join(timeout=2.0)
    finally:
        repo.release.set()
    assert len(errors) == 1
    assert cache.armed_snapshot()["alt_1"].last_seen_price == "100"
    assert cache.flush_seen_prices() == 0, "被失效丢弃的旧价不得在下一次 flush 时复活"


def _flush_expect_error(cache: AlertStateCache, errors: list[BaseException]) -> None:
    try:
        cache.flush_seen_prices()
    except BaseException as exc:
        errors.append(exc)
