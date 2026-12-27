"""ChartAsset 的持久化、校验、软删恢复与乐观锁。"""

from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from prophex_gateway.contracts.generated import (
    ChartAssetKind,
)
from prophex_gateway.models.chart_objects import (
    ChartAnchor,
    ChartAssetCreateRequest,
    ChartAssetResponse,
    ChartAssetUpdateRequest,
    ChartToolPreferenceRequest,
)
from prophex_gateway.services.chart.chart_object_service import ChartAssetService
from prophex_gateway.services.infra.storage import SQLiteStorage

_ANCHOR_TIME = datetime(2026, 8, 5, tzinfo=timezone.utc)


def _manual(
    service: ChartAssetService, *, asset_id: str | None = None, price: str = "100"
) -> ChartAssetResponse:
    return service.create_asset(
        ChartAssetCreateRequest(
            asset_id=asset_id,
            symbol="btcusdt",
            kind="horizontal_line",
            anchors=[ChartAnchor(time=_ANCHOR_TIME, price=price)],
        )
    )


def test_chart_assets_are_persisted_by_symbol_and_soft_deleted(tmp_path: Path) -> None:
    storage = SQLiteStorage(tmp_path / "prophex.db")
    storage.initialize()
    service = ChartAssetService(storage)
    created = _manual(service)

    assert created.symbol == "BTCUSDT"
    assert service.list_assets("BTCUSDT")[0].asset_id == created.asset_id
    service.delete_asset(created.asset_id)
    assert service.list_assets("BTCUSDT") == []
    assert service.list_assets("BTCUSDT", include_deleted=True)[0].deleted_at is not None
    restored = service.restore_asset(created.asset_id)
    assert restored is not None
    assert restored.asset_id == created.asset_id


def test_chart_workspace_normalizes_symbols() -> None:
    request = ChartAssetCreateRequest(
        symbol=" btcusdt ",
        kind="horizontal_line",
        anchors=[ChartAnchor(time=datetime.now(timezone.utc), price="100")],
    )

    assert request.symbol == "BTCUSDT"
    with pytest.raises(ValueError, match="invalid_symbol"):
        ChartAssetCreateRequest(
            symbol="BTC/USDT",
            kind="horizontal_line",
            anchors=[ChartAnchor(time=datetime.now(timezone.utc), price="100")],
        )


def test_chart_asset_api_rejects_client_supplied_origin(
    client: TestClient, auth_headers: dict[str, str]
) -> None:
    response = client.post(
        "/api/v1/chart/assets",
        headers=auth_headers,
        json={
            "symbol": "BTCUSDT",
            "kind": "horizontal_line",
            "anchors": [{"time": "2026-08-05T00:00:00Z", "price": "100"}],
            "origin": {"type": "recognition", "subtype": "candidate"},
        },
    )

    assert response.status_code == 422


def test_chart_asset_list_endpoint_reads_back_a_stored_asset(
    client: TestClient, auth_headers: dict[str, str]
) -> None:
    created = client.post(
        "/api/v1/chart/assets",
        headers=auth_headers,
        json={
            "symbol": "ethusdt",
            "kind": "horizontal_line",
            "anchors": [{"time": "2026-08-05T00:00:00Z", "price": "100"}],
        },
    ).json()["data"]

    listed = client.get(
        "/api/v1/chart/assets", headers=auth_headers, params={"symbol": " ETHUSDT "}
    )
    rejected = client.get(
        "/api/v1/chart/assets", headers=auth_headers, params={"symbol": "ETH/USDT"}
    )

    assert [item["asset_id"] for item in listed.json()["items"]] == [created["asset_id"]]
    assert rejected.status_code == 422
    assert rejected.json()["error"] == "invalid_symbol"


@pytest.mark.parametrize(
    "kind, anchors",
    [
        ("trend_line", [ChartAnchor(time=datetime.now(timezone.utc), price="100")]),
        ("horizontal_line", [ChartAnchor(time=datetime.now(timezone.utc), price="NaN")]),
        ("horizontal_line", [ChartAnchor(price="100")]),
    ],
)
def test_chart_asset_writes_require_complete_finite_anchors(
    kind: ChartAssetKind, anchors: list[ChartAnchor]
) -> None:
    with pytest.raises(ValueError, match="chart_asset_invalid_anchors"):
        ChartAssetCreateRequest(symbol="BTCUSDT", kind=kind, anchors=anchors)


def test_chart_preferences_persist(tmp_path: Path) -> None:
    storage = SQLiteStorage(tmp_path / "prophex.db")
    storage.initialize()
    service = ChartAssetService(storage)
    saved = service.save_preference(
        "horizontal_line", ChartToolPreferenceRequest(style={"color": "#ff0000", "line_width": 2})
    )
    assert saved.style["color"] == "#ff0000"
    assert service.list_preferences()[0].tool == "horizontal_line"


def test_chart_workspace_lists_skip_malformed_persisted_rows(tmp_path: Path) -> None:
    storage = SQLiteStorage(tmp_path / "prophex.db")
    storage.initialize()
    service = ChartAssetService(storage)
    valid = _manual(service, asset_id="valid-line")
    service.save_preference(
        "horizontal_line", ChartToolPreferenceRequest(style={"color": "#ff0000"})
    )
    with storage.write_connection() as connection:
        connection.execute(
            "INSERT INTO chart_assets(asset_id, symbol, payload_json, created_at, updated_at) "
            "VALUES (?, ?, ?, ?, ?)",
            (
                "invalid-line",
                "BTCUSDT",
                "{",
                "2026-08-05T00:00:00+00:00",
                "2026-08-05T00:00:00+00:00",
            ),
        )
        connection.execute(
            "INSERT INTO chart_tool_preferences(tool, style_json, updated_at) VALUES (?, ?, ?)",
            ("trend_line", "{", "2026-08-05T00:00:00+00:00"),
        )
        connection.commit()

    assert [item.asset_id for item in service.list_assets("BTCUSDT")] == [valid.asset_id]
    assert [item.tool for item in service.list_preferences()] == ["horizontal_line"]


def test_chart_asset_ids_are_idempotent(tmp_path: Path) -> None:
    storage = SQLiteStorage(tmp_path / "prophex.db")
    storage.initialize()
    service = ChartAssetService(storage)
    original = _manual(service, asset_id="line-idem")

    assert _manual(service, asset_id="line-idem").anchors[0].price == "100"
    with pytest.raises(ValueError, match="chart_asset_id_conflict"):
        _manual(service, asset_id="line-idem", price="200")

    assert service.delete_asset("missing-asset") is False
    assert service.get_asset(original.asset_id) is not None
    assert service.delete_asset(original.asset_id) is True
    assert service.get_asset(original.asset_id) is None


def test_chart_asset_delete_endpoint_reports_whether_it_deleted(
    client: TestClient, auth_headers: dict[str, str]
) -> None:
    created = client.post(
        "/api/v1/chart/assets",
        headers=auth_headers,
        json={
            "symbol": "BTCUSDT",
            "kind": "horizontal_line",
            "anchors": [{"time": "2026-08-05T00:00:00Z", "price": "100"}],
        },
    ).json()["data"]

    first = client.delete(f"/api/v1/chart/assets/{created['asset_id']}", headers=auth_headers)
    second = client.delete("/api/v1/chart/assets/never-existed", headers=auth_headers)

    assert first.status_code == 200
    assert first.json()["data"] is True
    assert second.status_code == 200
    assert second.json()["data"] is False


def test_chart_asset_patch_optimistic_version_control(tmp_path: Path) -> None:
    storage = SQLiteStorage(tmp_path / "prophex.db")
    storage.initialize()
    service = ChartAssetService(storage)
    anchor_time = datetime.now(timezone.utc)
    created = service.create_asset(
        ChartAssetCreateRequest(
            asset_id="line-ver",
            symbol="BTCUSDT",
            kind="horizontal_line",
            anchors=[ChartAnchor(time=anchor_time, price="100")],
        )
    )
    assert created.version == 1

    def patch(price: str, version: int | None) -> ChartAssetUpdateRequest:
        return ChartAssetUpdateRequest(
            kind="horizontal_line",
            anchors=[ChartAnchor(time=anchor_time, price=price)],
            style={},
            note=None,
            version=version,
        )

    updated = service.update_asset(created.asset_id, patch("101", 1))
    assert updated.version == 2
    assert updated.anchors[0].price == "101"

    with pytest.raises(ValueError, match="chart_asset_version_conflict"):
        service.update_asset(created.asset_id, patch("102", 1))
    saved_after = service.get_asset(created.asset_id)
    assert saved_after is not None
    assert saved_after.anchors[0].price == "101"

    legacy = service.update_asset(created.asset_id, patch("102", None))
    assert legacy.version == 3
    assert legacy.anchors[0].price == "102"

    with pytest.raises(ValueError, match="chart_asset_version_conflict"):
        service.update_asset(created.asset_id, patch("103", 2))


def test_chart_asset_restore_enforces_per_symbol_limit_and_returns_paused_alert_count(
    client: TestClient, auth_headers: dict[str, str], monkeypatch: pytest.MonkeyPatch
) -> None:
    import prophex_gateway.services.chart.chart_object_service as svc_mod

    monkeypatch.setattr(svc_mod, "MAX_ASSETS_PER_SYMBOL", 2)
    first = client.post(
        "/api/v1/chart/assets",
        headers=auth_headers,
        json={
            "symbol": "BTCUSDT",
            "kind": "horizontal_line",
            "anchors": [{"time": "2026-08-05T00:00:00Z", "price": "100"}],
        },
    ).json()["data"]
    client.post(
        "/api/v1/alerts",
        headers=auth_headers,
        json={
            "symbol": "BTCUSDT",
            "timeframe": "1h",
            "source_kind": "canvas_asset",
            "asset_id": first["asset_id"],
            "label": "水平线",
            "price_low": "100",
        },
    )
    second = client.post(
        "/api/v1/chart/assets",
        headers=auth_headers,
        json={
            "symbol": "BTCUSDT",
            "kind": "horizontal_line",
            "anchors": [{"time": "2026-08-05T00:00:00Z", "price": "110"}],
        },
    ).json()["data"]

    assert (
        client.delete(f"/api/v1/chart/assets/{first['asset_id']}", headers=auth_headers).json()[
            "data"
        ]
        is True
    )
    # 补建一条使当前活跃数达到上限 2
    third = client.post(
        "/api/v1/chart/assets",
        headers=auth_headers,
        json={
            "symbol": "BTCUSDT",
            "kind": "horizontal_line",
            "anchors": [{"time": "2026-08-05T00:00:00Z", "price": "120"}],
        },
    ).json()["data"]
    blocked = client.post(f"/api/v1/chart/assets/{first['asset_id']}/restore", headers=auth_headers)
    assert blocked.status_code == 409
    assert blocked.json()["error"] == "chart_asset_limit_exceeded"

    # 删掉一条腾出配额后，恢复成功并附带 restored_paused_alerts=1
    client.delete(f"/api/v1/chart/assets/{second['asset_id']}", headers=auth_headers)
    restored = client.post(
        f"/api/v1/chart/assets/{first['asset_id']}/restore", headers=auth_headers
    )
    assert restored.status_code == 200
    assert restored.json()["data"]["restored_paused_alerts"] == 1
    assert third["asset_id"] != first["asset_id"]
    alerts = client.get("/api/v1/alerts?symbol=BTCUSDT", headers=auth_headers).json()["items"]
    assert len(alerts) == 1
    assert alerts[0]["status"] == "paused"
