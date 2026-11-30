from __future__ import annotations

import json
import re
from typing import cast
from unittest.mock import patch

import pytest
from fastapi import Response
from starlette.requests import Request
from starlette.types import ASGIApp

from prophex_gateway.app import RateLimitMiddleware, _path_matches


class _FakeClock:
    """只提供 `app.py` 读的 `monotonic`，让 1 秒窗口的用例不再赌机器速度。

    `app.py` 里是 `import time` + `time.monotonic`，所以把**那个模块命名空间里的 `time`**
    换成这个假货就够了（`patch("prophex_gateway.app.time", clock)`），中间件取的 `now` 便完全
    由用例驱动——"6 次请求必须落在同一秒内"这种前提不该由处理器快慢保证。
    """

    def __init__(self, start: float = 1_000.0) -> None:
        self.now = start

    def monotonic(self) -> float:
        return self.now

    def advance(self, seconds: float) -> None:
        self.now += seconds


def _make_request(host: str, *, method: str = "POST", path: str = "/api/v1/tasks") -> Request:
    scope = {
        "type": "http",
        "method": method,
        "path": path,
        "headers": [],
        "query_string": b"",
        "client": (host, 12345),
    }
    return Request(scope)


async def _dispatch_response(
    middleware: RateLimitMiddleware,
    host: str,
    *,
    method: str = "POST",
    path: str = "/api/v1/tasks",
) -> Response:
    """返回 dispatch 的响应本身（call_next 直通返回 200），供状态码与响应头两类断言使用。"""
    request = _make_request(host, method=method, path=path)

    async def _passthrough(_request: Request) -> Response:
        return Response(status_code=200)

    return await middleware.dispatch(request, _passthrough)


async def _call_dispatch(
    middleware: RateLimitMiddleware,
    host: str,
    *,
    method: str = "POST",
    path: str = "/api/v1/tasks",
) -> int:
    """返回 dispatch 的响应状态码（call_next 直通返回 200）。"""
    return (await _dispatch_response(middleware, host, method=method, path=path)).status_code


def test_prefix_matching_stops_at_path_boundaries() -> None:
    """裸 startswith 会让 `/api/v1/market` 吞掉 `/api/v1/market-data`。"""
    prefixes = {"/api/v1/market"}
    assert _path_matches("/api/v1/market", prefixes)
    assert _path_matches("/api/v1/market/symbols", prefixes)
    assert not _path_matches("/api/v1/market-data/coverage", prefixes)
    assert not _path_matches("/api/v1/market-data/downloads/x", prefixes)


@pytest.mark.anyio
async def test_rate_limit_applies_to_non_loopback_clients() -> None:
    middleware = RateLimitMiddleware(cast(ASGIApp, object()), window_seconds=60, max_requests=10)
    for _ in range(10):
        assert await _call_dispatch(middleware, "10.0.0.5") == 200
    # 第 11 次（窗口内）触发 429
    assert await _call_dispatch(middleware, "10.0.0.5") == 429


@pytest.mark.anyio
async def test_loopback_client_gets_relaxed_rate_limit() -> None:
    middleware = RateLimitMiddleware(cast(ASGIApp, object()), window_seconds=60, max_requests=10)
    # 回环阈值 = 10 * 5 = 50：打到原非回环上限（10）之上仍放行
    for _ in range(11):
        assert await _call_dispatch(middleware, "127.0.0.1") == 200
    # 继续打到放宽阈值 50 上限
    for _ in range(39):
        assert await _call_dispatch(middleware, "127.0.0.1") == 200
    # 第 51 次（超过 50）触发 429
    assert await _call_dispatch(middleware, "127.0.0.1") == 429


@pytest.mark.anyio
async def test_market_data_reads_use_their_own_budget() -> None:
    """`/api/v1/market-data` GET 走自己的 1s/10，不再蹭 market 的 1s/5。

    时钟被钉住：前 10 次全部落在**同一秒**里（旧行为共享 market 的 1s/5、非回环 1×，第 6 次就会
    429），第 11 次才触发。窗口真的是 1 秒——把时钟推 1 秒后同一个来源又能通过。
    """
    middleware = RateLimitMiddleware(cast(ASGIApp, object()), window_seconds=60, max_requests=10)
    coverage = "/api/v1/market-data/coverage"
    clock = _FakeClock()
    with patch("prophex_gateway.app.time", clock):
        for _ in range(10):
            assert await _call_dispatch(middleware, "10.0.0.5", method="GET", path=coverage) == 200
        blocked = await _dispatch_response(middleware, "10.0.0.5", method="GET", path=coverage)
        assert blocked.status_code == 429
        # 429 路径上唯一的算术：还要等多久 = 最老那条滑出 1s 窗口（不是整窗长度）。
        assert blocked.headers["Retry-After"] == "1"
        clock.advance(1.0)
        assert await _call_dispatch(middleware, "10.0.0.5", method="GET", path=coverage) == 200


@pytest.mark.anyio
async def test_market_data_writes_are_throttled() -> None:
    """POST /market-data/downloads 与 `/api/v1/tasks` 同形：60s/10。"""
    middleware = RateLimitMiddleware(cast(ASGIApp, object()), window_seconds=60, max_requests=10)
    path = "/api/v1/market-data/downloads"
    for _ in range(10):
        assert await _call_dispatch(middleware, "10.0.0.5", method="POST", path=path) == 200
    assert await _call_dispatch(middleware, "10.0.0.5", method="POST", path=path) == 429


@pytest.mark.anyio
async def test_explicit_reconnect_is_throttled_like_a_task_action() -> None:
    """POST /network/reconnect 会重建全部上游 client：与起任务同形（60s/10），连点不放大重建。"""
    middleware = RateLimitMiddleware(cast(ASGIApp, object()), window_seconds=60, max_requests=10)
    path = "/api/v1/network/reconnect"
    for _ in range(10):
        assert await _call_dispatch(middleware, "10.0.0.5", method="POST", path=path) == 200
    assert await _call_dispatch(middleware, "10.0.0.5", method="POST", path=path) == 429


@pytest.mark.anyio
async def test_market_reads_still_use_the_market_rule() -> None:
    """边界修复没有把 market 这条活路由从限流里摘掉：仍是 1s/5（同样钉住时钟）。"""
    middleware = RateLimitMiddleware(cast(ASGIApp, object()), window_seconds=60, max_requests=10)
    symbols = "/api/v1/market/symbols"
    clock = _FakeClock()
    with patch("prophex_gateway.app.time", clock):
        for _ in range(5):
            assert await _call_dispatch(middleware, "10.0.0.5", method="GET", path=symbols) == 200
        blocked = await _dispatch_response(middleware, "10.0.0.5", method="GET", path=symbols)
        assert blocked.status_code == 429
        clock.advance(1.0)
        assert await _call_dispatch(middleware, "10.0.0.5", method="GET", path=symbols) == 200


@pytest.mark.anyio
async def test_a_zero_budget_rule_answers_429_instead_of_raising() -> None:
    """`max_requests <= 0` 时桶是空的，而 `len([]) >= 0` 为真——读"最老那条"会 IndexError。

    那样一次干净该回 429 的请求会变成 500：边界配置不该把限流器本身变成故障源。这里钉住的是
    "空桶也不能抛"，退化的等待时间取整窗长度。
    """
    middleware = RateLimitMiddleware(cast(ASGIApp, object()), window_seconds=60, max_requests=0)
    clock = _FakeClock()
    with patch("prophex_gateway.app.time", clock):
        blocked = await _dispatch_response(middleware, "10.0.0.5")

    assert blocked.status_code == 429
    assert blocked.headers["Retry-After"] == "60"


@pytest.mark.anyio
async def test_the_429_body_is_something_the_web_is_willing_to_show() -> None:
    """429 的**正文**必须自己带等待秒数，且是中文。

    两条事实叠在一起才需要这条用例：前端读不 `Retry-After` 头，而它的可显示性判据是"这句含中文"
    （`gateway-client.ts` 的中文检测）——一句英文原话会被整条丢掉，界面只剩"当前不可用"，
    用户既不知道要等多久也不知道是被限流。
    """
    middleware = RateLimitMiddleware(cast(ASGIApp, object()), window_seconds=60, max_requests=0)
    clock = _FakeClock()
    with patch("prophex_gateway.app.time", clock):
        blocked = await _dispatch_response(middleware, "10.0.0.5")

    payload = json.loads(bytes(blocked.body).decode("utf-8"))
    assert payload["error"] == "rate_limit_exceeded"
    assert "60" in payload["message"]
    assert re.search(r"[一-鿿]", payload["message"])
