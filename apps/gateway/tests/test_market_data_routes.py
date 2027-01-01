"""行情数据路由的 HTTP 契约测试（覆盖 / 下载 / 轮询 / 取消）。

用会话级 `TestClient`（与 `test_live_contracts.py` 一致），但把运行时的下载服务换成装在**假库**
上的实例：这些用例钉的是路由行为（token、状态码、错误码、信封形状），一条都不该真的去 Binance
取数——所以装置里的取数提供者一被调用就抛断言。

真正的下载行为（真实的 `MarketDataStore` + 假提供者）在 `test_market_download_service.py`
（任务生命周期）与 `test_market_download_progress.py`（段内读数、取消、取数次序）里测，两者的
共用装置在 `market_download_helpers.py`。
"""

from __future__ import annotations

import threading
from collections.abc import Callable, Iterator, Sequence
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace
from typing import cast

import pytest
from _route_helpers import iter_effective_routes
from fastapi import FastAPI
from fastapi.routing import APIRoute
from fastapi.testclient import TestClient
from market_download_helpers import _StubWatchlist, live_market_source

from prophex_gateway.runtime import GatewayRuntime
from prophex_gateway.services.market.market_download_service import MarketDownloadService
from prophex_gateway.services.market.market_storage_service import MarketStorageService
from prophex_gateway.services.market_store.store import TIMEFRAME_MS, MarketDataStore

_DOWNLOADS_PATH = "/api/v1/market-data/downloads"
_PROBE_PATH = "/api/v1/market-data/earliest-known"
_STORAGE_PATH = "/api/v1/market-data/storage"
_STORES_PATH = "/api/v1/market-data/stores"

#: 重探的答语键集：两个事实分开（这次问到什么 / 台账此刻记着什么），别少一个。
_PROBE_KEYS = {"symbol", "timeframe", "probed", "probed_earliest_epoch", "earliest_known_epoch"}

_JOB_KEYS = {"job_id", "status", "entries", "created_at", "updated_at"}
_ENTRY_KEYS = {
    "symbol",
    "timeframe",
    "status",
    "start_epoch",
    "end_epoch",
    "covered_from",
    "covered_to",
    "missing_bars",
    "fetched_bars",
    "error",
}


class _FetchForbiddenProvider:
    """路由用例不该触发真实取数：谁调用它，谁就当场失败（后台线程里也算失败）。"""

    def get_klines(
        self,
        symbol: str,
        interval: str = "1h",
        limit: int = 240,
        *,
        start_time: datetime | None = None,
        end_time: datetime | None = None,
    ) -> list[dict[str, object]]:
        raise AssertionError(f"route tests must not fetch klines: {symbol} {interval}")


class _GatedStore(MarketDataStore):
    """`ensure_range` 卡在门口，直到用例放行。

    "有一个下载正在跑"必须是**可确定观察**的瞬间：否则第一个任务可能在第二次 POST 之前就跑完
    （取数提供者被禁止，失败得极快），409 会随调度飘——那是在赌机器速度，不是在测闸门。
    """

    def __init__(
        self,
        directory: Path,
        provider: _FetchForbiddenProvider,
        *,
        max_pages_per_request: int,
        auto_fill_limit: int,
    ) -> None:
        super().__init__(
            directory,
            provider,
            max_pages_per_request=max_pages_per_request,
            auto_fill_limit=auto_fill_limit,
        )
        self.entered = threading.Semaphore(0)
        self.gate = threading.Semaphore(0)

    def ensure_range(
        self,
        symbol: str,
        timeframe: str,
        start_epoch: int,
        end_epoch: int,
        *,
        max_pages: int | None = None,
        should_stop: Callable[[], bool] | None = None,
        gaps: Sequence[tuple[int, int]] | None = None,
        on_page: Callable[[int], None] | None = None,
    ) -> bool:
        self.entered.release()
        if not self.gate.acquire(timeout=5):
            raise RuntimeError("test gate timed out")
        return super().ensure_range(
            symbol,
            timeframe,
            start_epoch,
            end_epoch,
            max_pages=max_pages,
            should_stop=should_stop,
            gaps=gaps,
            on_page=on_page,
        )

    def open_gate(self) -> None:
        self.gate.release(16)


@pytest.fixture
def isolated_service(client: TestClient, tmp_path: Path) -> Iterator[MarketDownloadService]:
    """把运行时的下载服务换成"自选固定 + 取数被禁止"的实例，用完还原。"""
    runtime = cast(GatewayRuntime, cast(FastAPI, client.app).state.runtime)
    store = MarketDataStore(
        tmp_path / "market-data",
        _FetchForbiddenProvider(),
        max_pages_per_request=2,
        auto_fill_limit=10,
    )
    service = MarketDownloadService(
        store,
        _StubWatchlist(["BTCUSDT", "ETHUSDT"]),
        market_source_state=live_market_source,
        pace_seconds=0.0,
    )
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(runtime, "market_download_service", service)
        yield service
    service.shutdown()
    store.close()


@pytest.fixture
def isolated_storage(
    client: TestClient, tmp_path: Path
) -> Iterator[tuple[MarketStorageService, Path, dict[str, str]]]:
    """把运行时的存储服务换成装在临时目录上的实例，并把剩余空间钉住。

    返回 `(service, market_data_dir, in_flight)`：最后一项由用例直接改，模拟"下载正在写它"。
    """
    runtime = cast(GatewayRuntime, cast(FastAPI, client.app).state.runtime)
    root = tmp_path / "market-data"
    store = MarketDataStore(
        root,
        _FetchForbiddenProvider(),
        max_pages_per_request=2,
        auto_fill_limit=10,
    )
    in_flight: dict[str, str] = {}
    service = MarketStorageService(
        store,
        _StubWatchlist(["BTCUSDT", "ETHUSDT"]),
        in_flight_symbols=lambda: in_flight,
    )
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(runtime, "market_storage_service", service)
        patch.setattr(
            "prophex_gateway.services.market_store.store.shutil.disk_usage",
            lambda _path: SimpleNamespace(free=10 * 1024**3),
        )
        yield service, root, in_flight
    store.close()


@pytest.fixture
def parked_service(client: TestClient, tmp_path: Path) -> Iterator[_GatedStore]:
    """同上，但取数被卡在门口：用于"任务确实非终态"的那些用例（闸门、429 计数）。"""
    runtime = cast(GatewayRuntime, cast(FastAPI, client.app).state.runtime)
    store = _GatedStore(
        tmp_path / "market-data",
        _FetchForbiddenProvider(),
        max_pages_per_request=2,
        auto_fill_limit=10,
    )
    service = MarketDownloadService(
        store,
        _StubWatchlist(["BTCUSDT", "ETHUSDT"]),
        market_source_state=live_market_source,
        pace_seconds=0.0,
    )
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(runtime, "market_download_service", service)
        yield store
    store.open_gate()
    service.shutdown()
    store.close()


def _valid_body(**overrides: object) -> dict[str, object]:
    body: dict[str, object] = {
        "symbols": ["BTCUSDT"],
        "timeframes": ["1h"],
        "depth": {"bars": 24},
    }
    body.update(overrides)
    return body


def _write_store_files(root: Path, symbol: str, *, main: int, wal: int = 0, shm: int = 0) -> int:
    """摆出三个文件（不需要真的建一个 SQLite 库：存储路由只认文件）。"""
    root.mkdir(parents=True, exist_ok=True)
    total = 0
    for name, size in (
        (f"{symbol}.db", main),
        (f"{symbol}.db-wal", wal),
        (f"{symbol}.db-shm", shm),
    ):
        if size:
            (root / name).write_bytes(b"x" * size)
            total += size
    return total


def test_market_data_endpoints_require_the_local_token(client: TestClient) -> None:
    assert client.get("/api/v1/market-data/coverage").status_code == 401
    assert client.get(_STORAGE_PATH).status_code == 401
    assert client.delete(f"{_STORES_PATH}/BTCUSDT").status_code == 401
    assert client.post(_DOWNLOADS_PATH, json=_valid_body()).status_code == 401
    assert client.get(f"{_DOWNLOADS_PATH}/active").status_code == 401
    assert client.get(f"{_DOWNLOADS_PATH}/dl_any").status_code == 401
    assert client.post(f"{_DOWNLOADS_PATH}/dl_any/cancel").status_code == 401
    assert (
        client.post(_PROBE_PATH, json={"symbol": "BTCUSDT", "timeframe": "1h"}).status_code == 401
    )


def test_reprobing_reports_this_ask_and_the_ledger_separately(
    client: TestClient, auth_headers: dict[str, str], isolated_service: MarketDownloadService
) -> None:
    """重探上游起点：`probed=false` 是"这次没问到"，**不是**"上游没有更旧的"。

    装置里的提供者被禁止取数，所以这一次问注定失败——那正是要钉的那一格：答语如实说没问到，
    台账那一格仍是 `null`（"还没探测过"），不编出任何数字。
    """
    response = client.post(
        _PROBE_PATH, headers=auth_headers, json={"symbol": "BTCUSDT", "timeframe": "1h"}
    )

    assert response.status_code == 200
    probe = response.json()["data"]
    assert set(probe) == _PROBE_KEYS
    assert probe["symbol"] == "BTCUSDT"
    assert probe["timeframe"] == "1h"
    assert probe["probed"] is False
    assert probe["probed_earliest_epoch"] is None
    assert probe["earliest_known_epoch"] is None


def test_reprobing_rejects_a_bad_key_like_the_download_route_does(
    client: TestClient, auth_headers: dict[str, str], isolated_service: MarketDownloadService
) -> None:
    unknown_timeframe = client.post(
        _PROBE_PATH, headers=auth_headers, json={"symbol": "BTCUSDT", "timeframe": "5m"}
    )
    outside_watchlist = client.post(
        _PROBE_PATH, headers=auth_headers, json={"symbol": "DOGEUSDT", "timeframe": "1h"}
    )

    assert unknown_timeframe.status_code == 422
    assert unknown_timeframe.json()["error"] == "invalid_timeframe"
    assert outside_watchlist.status_code == 400
    assert outside_watchlist.json()["error"] == "symbol_not_watchlisted"


def test_coverage_lists_every_watchlist_symbol_with_its_timeframes(
    client: TestClient, auth_headers: dict[str, str], isolated_service: MarketDownloadService
) -> None:
    response = client.get("/api/v1/market-data/coverage", headers=auth_headers)

    assert response.status_code == 200
    body = response.json()
    assert body["total"] == 2
    assert [item["symbol"] for item in body["items"]] == ["BTCUSDT", "ETHUSDT"]
    btc = body["items"][0]
    # 从没下载过：没有库文件、也没有台账 ⇒ 各周期都是"没有结论"，不是 0。
    assert btc["file_bytes"] is None
    assert [entry["timeframe"] for entry in btc["timeframes"]] == list(TIMEFRAME_MS)
    assert {entry["missing_bars"] for entry in btc["timeframes"]} == {None}
    # 上游起点同理：从没探测过就是 None（"尚未确认"，不是"上游没有更旧的"）。
    assert {entry["earliest_known_epoch"] for entry in btc["timeframes"]} == {None}
    # 分析窗口口径也是三态：没有台账 ⇒ None（无法判定），不编成"窗口够用"。
    assert {entry["window_depth"] for entry in btc["timeframes"]} == {None}


def test_an_unknown_timeframe_is_rejected_with_422(
    client: TestClient, auth_headers: dict[str, str], isolated_service: MarketDownloadService
) -> None:
    response = client.post(
        _DOWNLOADS_PATH, headers=auth_headers, json=_valid_body(timeframes=["5m"])
    )

    assert response.status_code == 422
    assert response.json()["error"] == "invalid_timeframe"


def test_a_symbol_outside_the_watchlist_is_rejected_with_400(
    client: TestClient, auth_headers: dict[str, str], isolated_service: MarketDownloadService
) -> None:
    response = client.post(
        _DOWNLOADS_PATH, headers=auth_headers, json=_valid_body(symbols=["DOGEUSDT"])
    )

    assert response.status_code == 400
    body = response.json()
    assert body["error"] == "symbol_not_watchlisted"
    assert "DOGEUSDT" in body["message"]


def test_an_unknown_job_id_is_a_clear_404(
    client: TestClient, auth_headers: dict[str, str], isolated_service: MarketDownloadService
) -> None:
    found = client.get(f"{_DOWNLOADS_PATH}/dl_never_existed", headers=auth_headers)
    assert found.status_code == 404
    assert found.json()["error"] == "download_not_found"

    cancelled = client.post(f"{_DOWNLOADS_PATH}/dl_never_existed/cancel", headers=auth_headers)
    assert cancelled.status_code == 404
    assert cancelled.json()["error"] == "download_not_found"


def test_depth_is_required_and_an_ambiguous_depth_is_rejected(
    client: TestClient, auth_headers: dict[str, str], isolated_service: MarketDownloadService
) -> None:
    missing_depth = client.post(
        _DOWNLOADS_PATH,
        headers=auth_headers,
        json={"symbols": ["BTCUSDT"], "timeframes": ["1h"]},
    )
    assert missing_depth.status_code == 422
    assert missing_depth.json()["error"] == "validation_error"

    both_depths = client.post(
        _DOWNLOADS_PATH,
        headers=auth_headers,
        json=_valid_body(depth={"preset": "1y", "bars": 24}),
    )
    assert both_depths.status_code == 422

    unknown_preset = client.post(
        _DOWNLOADS_PATH, headers=auth_headers, json=_valid_body(depth={"preset": "10y"})
    )
    assert unknown_preset.status_code == 422


def test_a_download_returns_a_job_id_that_can_be_polled_and_cancelled(
    client: TestClient, auth_headers: dict[str, str], isolated_service: MarketDownloadService
) -> None:
    started = client.post(_DOWNLOADS_PATH, headers=auth_headers, json=_valid_body())

    assert started.status_code == 200
    job = started.json()["data"]
    assert set(job) == _JOB_KEYS
    assert job["job_id"].startswith("dl_")
    assert [entry["symbol"] for entry in job["entries"]] == ["BTCUSDT"]
    assert set(job["entries"][0]) == _ENTRY_KEYS

    polled = client.get(f"{_DOWNLOADS_PATH}/{job['job_id']}", headers=auth_headers)
    assert polled.status_code == 200
    assert polled.json()["data"]["job_id"] == job["job_id"]

    cancelled = client.post(f"{_DOWNLOADS_PATH}/{job['job_id']}/cancel", headers=auth_headers)
    assert cancelled.status_code == 200
    assert cancelled.json()["data"]["job_id"] == job["job_id"]


def test_a_second_download_while_one_is_active_is_a_409_naming_the_running_job(
    client: TestClient, auth_headers: dict[str, str], parked_service: _GatedStore
) -> None:
    """闸门：同一个时刻只允许一个下载，再发一次回 **409**，并在 `detail` 里点名在跑的那个 id。

    409 不是失败——它给的那个 id 立刻就能查到进度（前端"接管"走的就是这一步），所以这条用例把
    "拿这个 id 去 GET 能用"也一并钉住。
    """
    first = client.post(_DOWNLOADS_PATH, headers=auth_headers, json=_valid_body())
    assert first.status_code == 200
    active_id = first.json()["data"]["job_id"]
    assert parked_service.entered.acquire(timeout=5)  # 第一段正在飞 = 这个任务确实非终态

    second = client.post(_DOWNLOADS_PATH, headers=auth_headers, json=_valid_body())

    assert second.status_code == 409
    body = second.json()
    assert body["error"] == "download_already_running"
    assert body["detail"] == {"job_id": active_id, "status": "running"}
    assert active_id in body["message"]
    # 不承诺重试：这句话只说"本次没有开始新的下载 + 拿这个 id 能查到它"。
    assert "重试" not in body["message"]

    polled = client.get(f"{_DOWNLOADS_PATH}/{active_id}", headers=auth_headers)
    assert polled.status_code == 200
    assert polled.json()["data"]["job_id"] == active_id


def test_active_download_is_null_when_nothing_is_running(
    client: TestClient, auth_headers: dict[str, str], isolated_service: MarketDownloadService
) -> None:
    """没有在跑的任务就是 `null`——一个读操作的正常答案，不是 404。"""
    response = client.get(f"{_DOWNLOADS_PATH}/active", headers=auth_headers)

    assert response.status_code == 200
    assert response.json() == {"data": None}


def test_active_download_reports_the_running_job(
    client: TestClient, auth_headers: dict[str, str], parked_service: _GatedStore
) -> None:
    """重挂的调用方靠它找回在跑的任务：`job_id` 只经 409 的响应体到过客户端。

    `parked_service` 把取数卡在门口，所以"非终态"是一个可确定观察的瞬间，而不是赌调度。
    """
    started = client.post(_DOWNLOADS_PATH, headers=auth_headers, json=_valid_body())
    assert started.status_code == 200
    job_id = started.json()["data"]["job_id"]
    assert parked_service.entered.acquire(timeout=5)  # 第一段正在飞 = 这个任务确实非终态

    response = client.get(f"{_DOWNLOADS_PATH}/active", headers=auth_headers)

    assert response.status_code == 200
    active = response.json()["data"]
    assert set(active) == _JOB_KEYS
    assert active["job_id"] == job_id
    assert active["status"] == "running"


def test_the_active_download_path_is_not_read_as_a_job_id(
    client: TestClient, auth_headers: dict[str, str], isolated_service: MarketDownloadService
) -> None:
    """路由顺序守卫：`/downloads/active` 必须声明在 `/downloads/{job_id}` **之前**。

    FastAPI 按声明顺序匹配；顺序反了，`active` 会被 `{job_id}` 当成一个任务 id 吃掉，这条请求就回
    404「未找到下载任务」——把"现在有没有在跑的下载"答成"你要的那个下载不存在"。所以这里既钉行为
    （200，且不是那个 404 信封），也钉结构（声明顺序）——后者才是下一次不踩同一脚的那一条。
    """
    paths = [
        path
        for route, path in iter_effective_routes(cast(FastAPI, client.app))
        if isinstance(route, APIRoute)
    ]
    assert paths.index("/api/v1/market-data/downloads/active") < paths.index(
        "/api/v1/market-data/downloads/{job_id}"
    )

    response = client.get(f"{_DOWNLOADS_PATH}/active", headers=auth_headers)

    assert response.status_code == 200, "顺序反了的话 active 会被当成 job_id，这里就是 404"
    assert "error" not in response.json()


def test_the_rate_limit_budget_is_shared_within_a_test_and_reset_between_tests(
    client: TestClient, auth_headers: dict[str, str], parked_service: _GatedStore
) -> None:
    """钉住 `conftest.isolated_rate_limit_buckets` 那个 autouse fixture 的前提。

    限流桶是**进程级**的、按来源 IP 计数，而 TestClient 的来源恒为 `testclient`；`:60s/10` 的
    规则意味着本文件里的 POST 会跨用例累计，早晚撞上 429。所以每个用例前必须清桶——而"清桶"
    不能把限流本身关掉：**同一个用例内**第 11 次 POST 仍然必须 429。若哪天 fixture 走错了栈
    （或悄悄 no-op），这条会以"更早拿到 429"或"拿不到 429"两种方式当场变红。
    """
    assert client.post(_DOWNLOADS_PATH, headers=auth_headers, json=_valid_body()).status_code == 200
    for _ in range(9):  # 第 2..10 次：闸门挡下（409），但限额照旧计数
        blocked = client.post(_DOWNLOADS_PATH, headers=auth_headers, json=_valid_body())
        assert blocked.status_code == 409

    assert client.post(_DOWNLOADS_PATH, headers=auth_headers, json=_valid_body()).status_code == 429


def test_storage_report_counts_sidecars_and_marks_orphans(
    client: TestClient,
    auth_headers: dict[str, str],
    isolated_storage: tuple[MarketStorageService, Path, dict[str, str]],
) -> None:
    """总量含 WAL/SHM；不在自选的库仍然出现在列表里（它照样占盘、照样可清）。"""
    _, root, _ = isolated_storage
    _write_store_files(root, "BTCUSDT", main=10, wal=5, shm=1)
    _write_store_files(root, "DOGEUSDT", main=7)

    response = client.get(_STORAGE_PATH, headers=auth_headers)

    assert response.status_code == 200
    data = response.json()["data"]
    assert set(data) == {"total_bytes", "free_bytes", "threshold_bytes", "low_space", "stores"}
    assert data["total_bytes"] == 23
    assert data["free_bytes"] == 10 * 1024**3
    assert data["low_space"] is False
    assert data["threshold_bytes"] == 2 * 1024**3
    assert [item["symbol"] for item in data["stores"]] == ["BTCUSDT", "DOGEUSDT"]
    assert data["stores"][0]["bytes"] == 16
    assert data["stores"][0]["in_watchlist"] is True
    assert data["stores"][1]["in_watchlist"] is False


def test_deleting_a_store_removes_it_and_the_second_delete_is_404(
    client: TestClient,
    auth_headers: dict[str, str],
    isolated_storage: tuple[MarketStorageService, Path, dict[str, str]],
) -> None:
    _, root, _ = isolated_storage
    reclaimed = _write_store_files(root, "BTCUSDT", main=10, wal=5, shm=1)

    deleted = client.delete(f"{_STORES_PATH}/BTCUSDT", headers=auth_headers)

    assert deleted.status_code == 200
    assert deleted.json()["data"] == {"symbol": "BTCUSDT", "reclaimed_bytes": reclaimed}
    assert not any(root.glob("BTCUSDT.db*"))

    again = client.delete(f"{_STORES_PATH}/BTCUSDT", headers=auth_headers)
    assert again.status_code == 404
    assert again.json()["error"] == "market_store_not_found"


def test_deleting_an_invalid_symbol_is_422(
    client: TestClient,
    auth_headers: dict[str, str],
    isolated_storage: tuple[MarketStorageService, Path, dict[str, str]],
) -> None:
    response = client.delete(f"{_STORES_PATH}/BTC-USDT", headers=auth_headers)

    assert response.status_code == 422
    assert response.json()["error"] == "invalid_symbol"


def test_deleting_while_a_download_uses_the_symbol_is_409(
    client: TestClient,
    auth_headers: dict[str, str],
    isolated_storage: tuple[MarketStorageService, Path, dict[str, str]],
) -> None:
    _, root, in_flight = isolated_storage
    _write_store_files(root, "BTCUSDT", main=10)
    in_flight["BTCUSDT"] = "dl_running"

    response = client.delete(f"{_STORES_PATH}/BTCUSDT", headers=auth_headers)

    assert response.status_code == 409
    body = response.json()
    assert body["error"] == "market_store_in_use"
    assert body["detail"] == {"job_id": "dl_running"}
    # 拒绝时文件必须原样还在。
    assert (root / "BTCUSDT.db").exists()


def test_a_busy_store_file_is_409_not_500(
    client: TestClient,
    auth_headers: dict[str, str],
    isolated_storage: tuple[MarketStorageService, Path, dict[str, str]],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _, root, _ = isolated_storage
    _write_store_files(root, "BTCUSDT", main=10)

    def denied(_path: Path) -> None:
        raise PermissionError("file is open")

    monkeypatch.setattr(Path, "unlink", denied)

    response = client.delete(f"{_STORES_PATH}/BTCUSDT", headers=auth_headers)

    assert response.status_code == 409
    assert response.json()["error"] == "market_store_busy"
