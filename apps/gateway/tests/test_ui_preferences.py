from __future__ import annotations

import json
from typing import cast

from fastapi import FastAPI
from fastapi.testclient import TestClient


def test_ui_preferences_round_trip(client: TestClient, auth_headers: dict[str, str]) -> None:
    empty = client.get("/api/v1/ui-preferences", headers=auth_headers)

    assert empty.status_code == 200
    assert empty.json()["items"] == []

    saved = client.put(
        "/api/v1/ui-preferences/chart_right_margin",
        headers=auth_headers,
        json={"payload": {"percent": 42}},
    )
    assert saved.status_code == 200
    assert saved.json()["data"] == {
        "key": "chart_right_margin",
        "payload": {"percent": 42},
        "updated_at": saved.json()["data"]["updated_at"],
    }

    listed = client.get("/api/v1/ui-preferences", headers=auth_headers)
    assert listed.status_code == 200
    assert listed.json()["items"] == [saved.json()["data"]]

    onboarding = client.put(
        "/api/v1/ui-preferences/market_data_onboarding",
        headers=auth_headers,
        json={"payload": {"dismissed": True}},
    )
    assert onboarding.status_code == 200
    assert onboarding.json()["data"]["payload"] == {"dismissed": True}


def test_unknown_ui_preference_key_is_rejected(
    client: TestClient, auth_headers: dict[str, str]
) -> None:
    response = client.put(
        "/api/v1/ui-preferences/not_a_preference",
        headers=auth_headers,
        json={"payload": {}},
    )

    assert response.status_code == 422


def test_unreadable_ui_preference_row_is_skipped(
    client: TestClient, auth_headers: dict[str, str]
) -> None:
    runtime = cast(FastAPI, client.app).state.runtime
    with runtime.storage.write_connection() as connection:
        connection.execute(
            "INSERT INTO ui_preferences(preference_key, payload_json, updated_at) "
            "VALUES ('broken', '{', '2026-11-14T00:00:00+00:00')"
        )
        connection.execute(
            "INSERT INTO ui_preferences(preference_key, payload_json, updated_at) "
            "VALUES ('chart_layer_view', ?, '2026-11-14T00:00:00+00:00')",
            (json.dumps({"hidden": True}),),
        )
        connection.commit()

    response = client.get("/api/v1/ui-preferences", headers=auth_headers)

    assert response.status_code == 200
    assert [item["key"] for item in response.json()["items"]] == ["chart_layer_view"]
