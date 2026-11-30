from __future__ import annotations

from fastapi.testclient import TestClient


def test_get_chat_session_returns_one_session(
    client: TestClient, auth_headers: dict[str, str]
) -> None:
    created = client.post(
        "/api/v1/chat/sessions",
        headers=auth_headers,
        json={"session_id": "chat_000000000001", "title": "查一下"},
    )
    assert created.status_code == 200

    response = client.get("/api/v1/chat/sessions/chat_000000000001", headers=auth_headers)

    assert response.status_code == 200
    assert response.json()["data"]["session_id"] == "chat_000000000001"
    assert response.json()["data"]["title"] == "查一下"


def test_get_deleted_chat_session_is_404(client: TestClient, auth_headers: dict[str, str]) -> None:
    client.post(
        "/api/v1/chat/sessions",
        headers=auth_headers,
        json={"session_id": "chat_000000000002"},
    )
    assert (
        client.delete("/api/v1/chat/sessions/chat_000000000002", headers=auth_headers).status_code
        == 200
    )

    response = client.get("/api/v1/chat/sessions/chat_000000000002", headers=auth_headers)

    assert response.status_code == 404
    assert response.json()["error"] == "chat_session_not_found"


def test_get_unknown_chat_session_is_404(client: TestClient, auth_headers: dict[str, str]) -> None:
    response = client.get("/api/v1/chat/sessions/chat_ffffffffffff", headers=auth_headers)

    assert response.status_code == 404
    assert response.json()["error"] == "chat_session_not_found"
