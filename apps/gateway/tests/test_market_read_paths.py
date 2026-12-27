"""市场读取面：HTTP 请求只报当前结论，不替上游的慢买单。

与 `test_chart_request_path.py` 同一族：那一册钉图表请求，这一册钉品种列表/详情。两者都在
请求线程里调 `refresh_readiness(force=False)`——快照一过期（没有新鲜 WS ticker、又过了 `CACHE_TTL`），
某一个正在等着的界面就要等一整套上游调用加重试。刷新只由后台线独占，请求读
`current_live_source`：未就绪就说 `unavailable`，过期就说 `cached`。
"""

from __future__ import annotations

from datetime import datetime

import pytest
from _chart_request_helpers import _Upstream
from _chart_request_helpers import seed_snapshot as _seed_snapshot
from _chart_request_helpers import service_for as _service


def test_symbol_detail_never_refreshes_the_snapshot_in_the_request_thread(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    service = _service(_Upstream(), store=None)
    refresh_calls: list[bool] = []

    def fail_if_called(*, force: bool = False) -> None:
        refresh_calls.append(force)
        raise AssertionError("读取路径不该刷新上游快照")

    monkeypatch.setattr(service, "refresh_readiness", fail_if_called)

    # 缓存空着 ⇒ 结论是"还没有可用行情"，立刻拒答；后台线随后会把它点亮。
    with pytest.raises(ValueError):
        service.get_symbol_detail("BTCUSDT")

    assert refresh_calls == []


def test_symbol_detail_reads_an_expired_snapshot_as_cached(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    upstream = _Upstream()
    service = _service(upstream, store=None)
    _seed_snapshot(service, upstream)
    service._snapshots.cache_ts = 0.0  # 早已过期：结论是 cached，不是 live，也不是 unavailable
    monkeypatch.setattr(
        service,
        "refresh_readiness",
        lambda **_: (_ for _ in ()).throw(AssertionError("读取路径不该刷新上游快照")),
    )

    detail = service.get_symbol_detail("BTCUSDT")

    assert detail.data_source == "cached"
    assert detail.market_available is False


def test_symbol_detail_reports_a_live_snapshot_without_asking_upstream_again() -> None:
    upstream = _Upstream()
    service = _service(upstream, store=None)
    _seed_snapshot(service, upstream)

    detail = service.get_symbol_detail("BTCUSDT")

    assert detail.data_source == "live"
    assert upstream.calls == [], "快照新鲜时读取路径更不该再打上游"
    assert isinstance(detail.snapshot_at, datetime)
