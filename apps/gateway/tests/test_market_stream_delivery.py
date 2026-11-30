"""行情流的送达判据：没有订阅、连着却没帧、只死一族。"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import cast

from prophex_gateway.services.market.market_service import MarketService
from prophex_gateway.services.market.market_stream_service import MarketStreamService
from prophex_gateway.services.market.stream_health import STREAM_SILENCE_THRESHOLD_SECONDS


class _NoOpMarketCache:
    """送达判据不写行情缓存：流事件落到这里即止。"""

    def apply_stream_ticker(self, symbol: str, *, price: str, change_pct: str) -> None:
        pass

    def apply_stream_kline(self, symbol: str, timeframe: str, point: object, closed: bool) -> None:
        pass


def _service() -> MarketStreamService:
    return MarketStreamService(
        cast(MarketService, _NoOpMarketCache()), stream_url="wss://example.invalid"
    )


def test_no_active_subscription_reports_an_idle_upstream() -> None:
    """没人订阅时说"没有活动订阅"——那时上游本就该空闲，说它"没在送帧"才是撒谎。"""
    service = _service()

    report = service.delivery_report()

    assert report.ok is True
    assert report.detail == "当前没有活动订阅"
    assert report.last_frame_at is None


def test_market_stream_reports_a_silent_upstream_as_failing() -> None:
    """连着、有订阅、却收不到帧 ⇒ 失败；门槛之内收到过 ⇒ 正常。

    三档共用同一处判据（门槛就是 `STREAM_SILENCE_THRESHOLD_SECONDS`），所以这里把"最后一帧"
    摆在三个位置上直接读结论，不必真等一分钟。**2026-09-25 那次事故正是这一格该变红而当时不存在**：
    上游连接一直正常、订阅也在，而 `@ticker` / `@kline_*` 两族一帧不来。
    """
    service = _service()
    client_id, _ = service.open_client()
    service.subscribe(client_id, symbol="BTCUSDT", timeframe="1h", watchlist_symbols=["BTCUSDT"])

    never = service.delivery_report()
    assert never.ok is False
    assert "一帧都没收到" in never.detail

    # 门槛与"逐族"：两族各摆一次，任一族静默即 fail。
    stale_at = datetime.now(UTC) - timedelta(seconds=STREAM_SILENCE_THRESHOLD_SECONDS + 5)
    service._last_frame_at = stale_at
    service._last_family_frame_at = {"ticker": stale_at, "kline": stale_at}
    stale = service.delivery_report()
    assert stale.ok is False
    assert "ticker 已" in stale.detail and "kline 已" in stale.detail

    fresh_at = datetime.now(UTC)
    service._last_frame_at = fresh_at
    service._last_family_frame_at = {"ticker": fresh_at, "kline": fresh_at}
    fresh = service.delivery_report()
    assert fresh.ok is True
    assert "推送正常" in fresh.detail

    # **只死一族**：ticker 照推、kline 停了一分钟 —— 全局那一格会照旧说"正常"，这正是要拦的。
    service._last_family_frame_at = {"ticker": fresh_at, "kline": stale_at}
    half_dead = service.delivery_report()
    assert half_dead.ok is False
    assert "kline 已" in half_dead.detail
    assert "ticker 已" not in half_dead.detail
