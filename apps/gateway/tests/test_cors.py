"""跨源写请求的浏览器预检契约。

标准本地流由 Gateway 同源托管界面，不需要预检；但 `pnpm dev` 的 5174 客户端仍是
跨源请求，上传新增的自定义头必须在 `CORSMiddleware.allow_headers` 里，否则浏览器
在预检阶段就拒绝，`fetch` 只会抛 TypeError，前端拿不到任何 HTTP 错误。"""

from __future__ import annotations

from fastapi.testclient import TestClient

from prophex_gateway.api.routers.chat import CHAT_ATTACHMENT_FILENAME_HEADER


def test_attachment_upload_preflight_allows_every_header_the_client_sends(
    client: TestClient,
) -> None:
    origin = "http://127.0.0.1:5174"
    requested = {
        "content-type",
        "x-prophex-token",
        CHAT_ATTACHMENT_FILENAME_HEADER.lower(),
    }

    response = client.options(
        "/api/v1/chat/sessions/chat_any/attachments",
        headers={
            "Origin": origin,
            "Access-Control-Request-Method": "POST",
            "Access-Control-Request-Headers": ",".join(sorted(requested)),
        },
    )

    assert response.status_code == 200, response.text
    assert response.headers["access-control-allow-origin"] == origin
    allowed = {
        header.strip().lower()
        for header in response.headers["access-control-allow-headers"].split(",")
    }
    assert requested <= allowed, f"预检拒绝上传头：{sorted(requested - allowed)}"
