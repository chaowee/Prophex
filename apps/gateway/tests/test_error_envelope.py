"""错误信封那一层，与"失败时不许说成功"的两条形状。

这一层此前没有测试钉：422 / 409 / 429 / 503 各自的用例都从**某个业务端点**进去，
处理器本身（`app.py` 里那三个 `exception_handler`）反而没人管——所以"声明了却没送到"
这类形状能安静地活着。
"""

from typing import cast

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from prophex_gateway.models.common import ApiError
from prophex_gateway.runtime import GatewayRuntime
from prophex_gateway.services.settings.settings_service import SettingsService


def test_unmatched_route_is_the_one_shape_without_the_envelope(client: TestClient) -> None:
    """没匹配上任何路由时回的是 starlette 的裸 `detail`，不是 `ApiError`。

    这条**钉的是已知边界，不是待修**：前端的规矩是"网关没给出可念的中文就换本地那句兜底"，
    这一型正好落在兜底里，行为是对的。它存在的意义是——哪天真要给这条路径补信封，
    这里会红，逼着动手的人同步错误契约，而不是让两端各改各的。
    """
    response = client.get("/api/v1/definitely-not-a-route")

    assert response.status_code == 404
    assert response.json() == {"detail": "Not Found"}


def test_missing_token_delivers_the_declared_auth_header(client: TestClient) -> None:
    """401 带 `WWW-Authenticate`：那行是 `deps.require_local_token` 声明的（RFC 7235）。

    处理器不透传 `exc.headers` 时，这行声明从不曾到达任何客户端。
    """
    response = client.get("/api/v1/chart/assets", params={"symbol": "BTCUSDT"})

    assert response.status_code == 401
    body = response.json()
    assert body["error"] == "http_401"
    assert body["message"] == "invalid_local_token"
    assert response.headers.get("WWW-Authenticate") == 'Bearer realm="prophex"'


def test_api_error_envelope_keys_are_the_shape_both_ends_read() -> None:
    """`ApiError` 的键集合是前后端共用的形状：多一个少一个，另一侧就读到 undefined（另一半）。"""
    assert set(ApiError(error="x", message="y").model_dump()) == {"error", "message", "detail"}


def test_a_failed_connection_probe_does_not_report_ok(
    client: TestClient, auth_headers: dict[str, str], monkeypatch: pytest.MonkeyPatch
) -> None:
    """探测失败的结果上不许挂着 `ok=true`。

    `/settings/model/test` 是这个响应模型唯一的"结果可为负"的端点，而它此前一路都用
    `ok` 的默认值 `True`——于是 `message` 说"连接测试失败"、`ok` 说成功。今天没有读者，
    但它是**下一个读者**会信的那个字段。
    """
    runtime = cast(GatewayRuntime, cast(FastAPI, client.app).state.runtime)
    service = cast(SettingsService, runtime.settings_service)
    failed = service.get_model().model_copy(update={"runtime_status": "failed", "api_key": ""})
    if runtime.readiness_service is not None:
        monkeypatch.setattr(runtime.readiness_service, "probe_model", lambda _payload=None: failed)
    else:
        monkeypatch.setattr(service, "get_model", lambda: failed)

    response = client.post("/api/v1/settings/model/test", headers=auth_headers)

    assert response.status_code == 200
    body = response.json()
    assert body["message"] == "DeepSeek 连接测试失败"
    assert body["ok"] is False, (
        "失败的结果必须带 ok=false，否则这个字段在它唯一有内容可说的那一刻撒谎"
    )


def test_a_fallback_model_list_does_not_report_a_refresh(
    client: TestClient, auth_headers: dict[str, str], monkeypatch: pytest.MonkeyPatch
) -> None:
    """上游没答话时不许念"模型列表已刷新"（与 同一族）。

    `readiness_service.refresh_model_models` 遇到 `ProviderRegistryError` **不抛异常**：它回落到
    `settings_service.available_models` 并写下 `error_message`。端点此前无条件 `ok=true` +
    "已刷新"，把本地那份列表说成刚从上游取回的。`models/settings.py` 的 `ok` 注释还写着
    "另外三个端点做完即成"——一个数错、一个断言假，两处一起改。
    """
    runtime = cast(GatewayRuntime, cast(FastAPI, client.app).state.runtime)
    service = cast(SettingsService, runtime.settings_service)
    fell_back = service.get_model().model_copy(update={"error_message": "provider_unreachable"})
    if runtime.readiness_service is not None:
        monkeypatch.setattr(
            runtime.readiness_service, "refresh_model_models", lambda _payload=None: fell_back
        )
    else:
        monkeypatch.setattr(service, "get_model", lambda: fell_back)

    response = client.post("/api/v1/settings/model/models", headers=auth_headers)

    assert response.status_code == 200
    body = response.json()
    assert body["ok"] is False
    assert body["message"] == "DeepSeek 模型列表未能从上游刷新，以下是已保存的列表"


def test_a_real_model_list_refresh_still_reports_ok(
    client: TestClient, auth_headers: dict[str, str], monkeypatch: pytest.MonkeyPatch
) -> None:
    """反方向钉住：真的从上游取回列表时不许一路报"未能刷新"，否则这条判据只是一路报红。"""
    runtime = cast(GatewayRuntime, cast(FastAPI, client.app).state.runtime)
    if runtime.readiness_service is None:
        pytest.skip("该夹具没装配 readiness service，此路径在这里不可达")
    service = cast(SettingsService, runtime.settings_service)
    refreshed = service.get_model().model_copy(update={"error_message": None})
    monkeypatch.setattr(
        runtime.readiness_service, "refresh_model_models", lambda _payload=None: refreshed
    )

    response = client.post("/api/v1/settings/model/models", headers=auth_headers)

    body = response.json()
    assert body["ok"] is True
    assert body["message"] == "DeepSeek 模型列表已刷新"
