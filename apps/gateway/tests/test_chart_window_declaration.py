# 私有字段访问为受控回归护栏：`store.now` 覆写系钉住本文件契约的受控观测（冻住"现在"，
# 让判定窗口的右端与自动补数上限在同一条格线上）。
"""K 线窗口的**完整性声明**：缺什么、为什么缺，由网关在每一屏里说出来。

这一半与 `test_chart_request_path.py` 讲的是同一件事的另一半（那边管"这一屏怎么来的"），
替身与夹具同源自 `_chart_request_helpers`。钉三件事：完整的一屏声明没有缺口；库里只有一段时
把缺的那段与理由一起报出来（`pending_fill` = 再问一次有意义）；空历史那段是 `upstream_empty`
（取数成功但上游这段没有 K 线，不是欠账）。
"""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path

from _chart_request_helpers import (
    END_MS,
    HOUR_MS,
    _FailingUpstream,
    _Upstream,
    at,
    service_for,
    write_window,
)

from prophex_gateway.services.market_store.store import MarketDataStore


def _store(tmp_path: Path, upstream: _Upstream) -> MarketDataStore:
    return MarketDataStore(tmp_path, upstream, max_pages_per_request=2, auto_fill_limit=10_000)


def test_a_complete_window_declares_no_missing_runs(tmp_path: Path) -> None:
    """不缺一根的一屏 ⇒ 声明存在且 `missing` 为空——前端据此不必重取任何东西。"""
    upstream = _Upstream()
    store = _store(tmp_path, upstream)
    service = service_for(upstream, store=store)
    store.now = lambda: END_MS + HOUR_MS
    write_window(store, limit=400)

    chart = service.get_chart_window("BTCUSDT", timeframe="1h", limit=400)

    assert chart.coverage is not None
    assert chart.coverage.missing == []


def test_a_partial_window_declares_the_missing_run_and_why(tmp_path: Path) -> None:
    """库里只有一段（缺 301 根）⇒ 声明把那一段报出来，理由是 `pending_fill`（再问一次有意义）。

    这正是那条"永久断层"的病根所在：带洞的载荷此前**不带任何声明**，前端只能自己数洞、还得替
    上游猜原因；现在缺口与理由都由知道它的那一层写出来。
    """
    upstream = _FailingUpstream()
    store = _store(tmp_path, upstream)
    service = service_for(upstream, store=store)
    write_window(store, limit=100)

    chart = service.get_chart_window(
        "BTCUSDT",
        timeframe="1h",
        limit=400,
        end_time=at(END_MS),
    )

    assert chart.coverage is not None
    assert len(chart.coverage.missing) == 1
    gap = chart.coverage.missing[0]
    assert gap.reason == "pending_fill"
    # 缺的那一段：从这一屏的左端一直补到库里最旧那一根之前一格（边界都是格点上的开盘时间）。
    assert int(gap.start.timestamp() * 1000) == END_MS - 400 * HOUR_MS
    assert gap.missing == 301


def test_an_empty_historical_range_declares_upstream_empty(tmp_path: Path) -> None:
    """空的历史段 ⇒ 取数成功但上游没有这一段，理由是 `upstream_empty`，不是"还会补"。"""
    upstream = _Upstream()
    store = MarketDataStore(tmp_path, upstream, max_pages_per_request=2, auto_fill_limit=100)
    service = service_for(upstream, store=store)
    write_window(store, limit=400)

    chart = service.get_chart_window(
        "BTCUSDT",
        timeframe="1h",
        limit=100,
        end_time=datetime.fromtimestamp((END_MS - 5_000 * HOUR_MS) / 1000, tz=UTC),
    )

    assert chart.points == []
    assert chart.coverage is not None
    assert [gap.reason for gap in chart.coverage.missing] == ["upstream_empty"]
