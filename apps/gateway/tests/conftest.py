from __future__ import annotations

import os
import sqlite3
from collections.abc import Iterator
from typing import cast

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from prophex_gateway.app import RateLimitMiddleware, create_app
from prophex_gateway.runtime import GatewayRuntime

LIVE_TEST_TOKEN = "prophex-local-test-token"

# 每个用例要清的业务表**从 sqlite_master 派生**：schema 是唯一权威，测试里不再手抄
# 表名。手抄副本漏一张新表时，状态会跨用例泄漏，失败却表现为"偶发、跟顺序有关"。
# `migration_state` 是迁移账本，刻意保留；`sqlite_%` 是 SQLite 内部表。
_BUSINESS_TABLE_SQL = (
    "SELECT name FROM sqlite_master WHERE type = 'table' AND name NOT LIKE 'sqlite_%'"
)
_EXCLUDED_TABLES = frozenset({"migration_state"})


def _set_env(name: str, value: str) -> str | None:
    previous = os.environ.get(name)
    os.environ[name] = value
    return previous


def _restore_env(name: str, value: str | None) -> None:
    if value is None:
        os.environ.pop(name, None)
        return
    os.environ[name] = value


@pytest.fixture(scope="session", autouse=True)
def _default_gateway_env(tmp_path_factory: pytest.TempPathFactory) -> Iterator[None]:
    """兜底默认 env：不主动写 env 的纯单元用例也拿到临时 state 目录，避免误写真实数据目录。

    会话级共享库 `client` 也复用这套 env（同一份临时 state 目录只建一次，见 `client`）；
    用例间的状态隔离由 `isolated_api_state` 在每个用例前清一次业务表承担。
    """
    state_dir = tmp_path_factory.mktemp("gateway-default") / "state"
    previous_state_dir = _set_env("PROPHEX_STATE_DIR", str(state_dir))
    previous_token = _set_env("PROPHEX_LOCAL_TOKEN", LIVE_TEST_TOKEN)
    try:
        yield
    finally:
        _restore_env("PROPHEX_STATE_DIR", previous_state_dir)
        _restore_env("PROPHEX_LOCAL_TOKEN", previous_token)


@pytest.fixture(scope="session")
def client(_default_gateway_env: object) -> Iterator[TestClient]:
    """会话级共享**一个** app + **一个** SQLite 库：建一次，套件里所有用例复用。

    这就是耗时回归的根源修复——之前 function 级每个用例重建 app + 独立库，把全量拖到约 42 分钟。
    现在建一次就亚秒完成；用例间状态隔离交给 `isolated_api_state`：每个用例开始前清一次业务表，
    等价于各自打在干净空库上。`isolated_rate_limit_buckets` 仍在它上面清进程级限流桶。
    """
    app = create_app()
    with TestClient(app, base_url="http://127.0.0.1:18432") as test_client:
        yield test_client


@pytest.fixture
def auth_headers() -> dict[str, str]:
    return {"X-Prophex-Token": LIVE_TEST_TOKEN}


def _middleware_chain(app: FastAPI) -> Iterator[object]:
    """从**已构建的** ASGI 栈里逐层往下取中间件实例（每一层都把被包的 app 放在 `.app`）。"""
    node: object = app.middleware_stack
    while node is not None:
        yield node
        node = getattr(node, "app", None)


@pytest.fixture(autouse=True)
def isolated_rate_limit_buckets(request: pytest.FixtureRequest) -> None:
    """仅对请求了 `client` 的用例清空进程级限流计数桶，纯单测不连带实例化 app。"""
    if "client" not in request.fixturenames:
        return
    client = cast(TestClient, request.getfixturevalue("client"))
    app = cast(FastAPI, client.app)
    if app.middleware_stack is None:
        app.middleware_stack = app.build_middleware_stack()
    limiters = [node for node in _middleware_chain(app) if isinstance(node, RateLimitMiddleware)]
    assert limiters, "built ASGI stack contains no RateLimitMiddleware"
    for limiter in limiters:
        with limiter._lock:
            limiter._buckets.clear()


@pytest.fixture(autouse=True)
def isolated_api_state(request: pytest.FixtureRequest) -> Iterator[None]:
    """仅对请求了 `client` 的用例清空共享 SQLite 业务表与进程内图表缓存。"""
    if "client" not in request.fixturenames:
        yield
        return
    client = cast(TestClient, request.getfixturevalue("client"))
    runtime = cast(GatewayRuntime, cast(FastAPI, client.app).state.runtime)
    runtime.market_service._chart_requests.clear()
    runtime.market_data_store.close()
    for store_usage in runtime.market_data_store.list_stores():
        runtime.market_data_store.delete_store(store_usage.symbol)
    connection = sqlite3.connect(runtime.storage.database_file)
    try:
        with connection:
            tables = [
                str(row[0])
                for row in connection.execute(_BUSINESS_TABLE_SQL)
                if str(row[0]) not in _EXCLUDED_TABLES
            ]
            for table in tables:
                connection.execute(f'DELETE FROM "{table}"')
        yield
    finally:
        connection.close()
