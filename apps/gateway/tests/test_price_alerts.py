"""便携版本机触价提醒（SQLite `v36`、`AlertService`、图层联动与 `/api/v1/alerts`）测试。"""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path
from typing import cast

from fastapi import FastAPI
from fastapi.testclient import TestClient

from prophex_gateway.models.alerts import PriceAlertCreateRequest, PriceAlertResponse
from prophex_gateway.models.chart_objects import (
    ChartAnchor,
    ChartAssetCreateRequest,
    ChartAssetUpdateRequest,
)
from prophex_gateway.services.alerts.alert_service import AlertService
from prophex_gateway.services.chart.chart_object_service import ChartAssetService
from prophex_gateway.services.infra.storage import SQLiteStorage


def test_alert_service_touch_close_and_offline_gap_honesty(tmp_path: Path) -> None:
    storage = SQLiteStorage(tmp_path / "prophex.db")
    storage.initialize()
    try:
        prices = {"BTCUSDT": "100", "ETHUSDT": "2000"}
        fired: list[PriceAlertResponse] = []
        stream_changes = 0

        def on_changed() -> None:
            nonlocal stream_changes
            stream_changes += 1

        service = AlertService(
            storage,
            live_price_reader=lambda sym: prices.get(sym),
            on_streams_changed=on_changed,
            on_alert_triggered=fired.append,
        )

        touch_alert = service.create_alert(
            PriceAlertCreateRequest(
                symbol="BTCUSDT",
                timeframe="1h",
                source_kind="manual",
                label="突破 105",
                trigger_mode="touch",
                condition="cross_any",
                price_low="105",
            )
        )
        close_alert = service.create_alert(
            PriceAlertCreateRequest(
                symbol="ETHUSDT",
                timeframe="4h",
                source_kind="manual",
                label="4h 收盘站上 2100",
                trigger_mode="close",
                condition="cross_up",
                price_low="2100",
            )
        )

        tickers, klines = service.internal_streams()
        assert tickers == frozenset({"BTCUSDT"})
        assert klines == frozenset({("ETHUSDT", "4h")})
        assert stream_changes == 2

        # 盘中未收盘影线刺穿 2100 不得触发 `close` 模式提醒
        service.handle_stream_event(
            {
                "type": "kline",
                "symbol": "ETHUSDT",
                "timeframe": "4h",
                "closed": False,
                "point": {"open": "2010", "high": "2120", "low": "2005", "close": "2050"},
            }
        )
        assert len(fired) == 0

        # 4h 已收盘站上 2100 立即触发
        service.handle_stream_event(
            {
                "type": "kline",
                "symbol": "ETHUSDT",
                "timeframe": "4h",
                "closed": True,
                "point": {"open": "2050", "high": "2130", "low": "2040", "close": "2115"},
            }
        )
        assert [item.alert_id for item in fired] == [close_alert.alert_id]
        assert fired[0].status == "triggered"
        assert fired[0].triggered_price == "2115"

        # 模拟停机重启期间 BTCUSDT 从 100 越过 105 到达 108：重启核查必须标为 `triggered_offline`
        prices["BTCUSDT"] = "108"
        offline_hits = service.evaluate_startup_gaps()
        assert len(offline_hits) == 1
        assert offline_hits[0].alert_id == touch_alert.alert_id
        assert offline_hits[0].status == "triggered_offline"
        assert offline_hits[0].acknowledged is False
    finally:
        storage.close()


def test_chart_asset_update_and_delete_sync_bound_alerts(tmp_path: Path) -> None:
    storage = SQLiteStorage(tmp_path / "prophex.db")
    storage.initialize()
    try:
        assets = ChartAssetService(storage)
        alerts = AlertService(storage, live_price_reader=lambda _s: "95")
        assets.set_lifecycle_callbacks(
            on_updated=alerts.sync_asset_updated,
            on_deleted=alerts.delete_by_asset,
        )

        ts = datetime(2026, 8, 1, tzinfo=UTC)
        created_asset = assets.create_asset(
            ChartAssetCreateRequest(
                symbol="BTCUSDT",
                kind="horizontal_line",
                anchors=[ChartAnchor(time=ts, price="100")],
            )
        )
        bound_alert = alerts.create_alert(
            PriceAlertCreateRequest(
                symbol="BTCUSDT",
                timeframe="1h",
                source_kind="canvas_asset",
                asset_id=created_asset.asset_id,
                label="水平线",
                price_low="100",
            )
        )
        assert bound_alert.price_low == "100"

        assets.update_asset(
            created_asset.asset_id,
            ChartAssetUpdateRequest(
                kind="horizontal_line",
                anchors=[ChartAnchor(time=ts, price="103.5")],
                version=created_asset.version,
            ),
        )
        updated_alerts = alerts.list_alerts(symbol="BTCUSDT")
        assert len(updated_alerts) == 1
        assert updated_alerts[0].price_low == "103.5"

        assets.delete_asset(created_asset.asset_id)
        assert alerts.list_alerts(symbol="BTCUSDT") == []
    finally:
        storage.close()


def test_alerts_api_crud_rearm_and_acknowledge(
    client: TestClient, auth_headers: dict[str, str]
) -> None:
    app = cast(FastAPI, client.app)
    create_res = client.post(
        "/api/v1/alerts",
        headers=auth_headers,
        json={
            "symbol": "BTCUSDT",
            "timeframe": "1h",
            "source_kind": "manual",
            "label": "关键压力 70000",
            "trigger_mode": "touch",
            "condition": "cross_any",
            "price_low": "70000",
        },
    )
    assert create_res.status_code == 200
    alert_id = create_res.json()["data"]["alert_id"]

    app.state.runtime.alert_service.handle_stream_event(
        {"type": "ticker", "symbol": "BTCUSDT", "price": "69000"}
    )
    app.state.runtime.alert_service.handle_stream_event(
        {"type": "ticker", "symbol": "BTCUSDT", "price": "70100"}
    )

    listed = client.get("/api/v1/alerts?symbol=BTCUSDT", headers=auth_headers).json()["items"]
    assert len(listed) == 1
    assert listed[0]["status"] == "triggered"
    assert listed[0]["acknowledged"] is False

    ack_res = client.post(f"/api/v1/alerts/{alert_id}/acknowledge", headers=auth_headers)
    assert ack_res.status_code == 200
    assert ack_res.json()["data"]["acknowledged"] is True

    bad_ack_all = client.post("/api/v1/alerts/acknowledge-all?symbol=bad!sym", headers=auth_headers)
    assert bad_ack_all.status_code == 422

    rearm_res = client.post(f"/api/v1/alerts/{alert_id}/rearm", headers=auth_headers)
    assert rearm_res.status_code == 200
    assert rearm_res.json()["data"]["status"] == "armed"

    del_res = client.delete(f"/api/v1/alerts/{alert_id}", headers=auth_headers)
    assert del_res.status_code == 200
    assert del_res.json()["data"] is True


def test_report_delete_clears_armed_cache_and_avwap_sync_respects_alert_timeframe(
    tmp_path: Path,
) -> None:
    from prophex_gateway.models.alerts import MAX_ALERTS_TOTAL
    from prophex_gateway.models.reports import AnalysisReport, ReportSummary
    from prophex_gateway.services.report.report_service import ReportService

    storage = SQLiteStorage(tmp_path / "prophex.db")
    storage.initialize()
    try:
        assets = ChartAssetService(storage)
        vwap_by_tf = {"1h": "101.2", "4h": "108.5"}
        fired: list[PriceAlertResponse] = []
        alerts = AlertService(
            storage,
            live_price_reader=lambda _s: None,
            anchored_vwap_reader=lambda _aid, tf: vwap_by_tf.get(tf),
            on_alert_triggered=fired.append,
        )
        reports = ReportService(storage, on_deleted=alerts.on_report_deleted)
        assets.set_lifecycle_callbacks(
            on_updated=alerts.sync_asset_updated,
            on_deleted=alerts.delete_by_asset,
        )

        # 1. 报告删除后同步失效 _armed_cache 与后台流订阅集合
        rpt = AnalysisReport(
            report_id="rpt_del_1",
            task_id="tsk_del_1",
            symbol="SOLUSDT",
            status="completed",
            summary=ReportSummary(direction="long", confidence="70%", thesis="test"),
        )
        reports.save(rpt)
        alerts.create_alert(
            PriceAlertCreateRequest(
                symbol="SOLUSDT",
                timeframe="1h",
                source_kind="report_plan",
                report_id="rpt_del_1",
                target_role="entry",
                label="报告入场",
                price_low="150",
            )
        )
        assert alerts.internal_streams()[0] == frozenset({"SOLUSDT"})
        reports.delete("rpt_del_1")
        assert alerts.internal_streams() == (frozenset(), frozenset())

        # 2. 全周期可见 anchored_vwap 图层拖动后按各自提醒的 timeframe 更新阈值
        ts = datetime(2026, 8, 1, tzinfo=UTC)
        avwap_asset = assets.create_asset(
            ChartAssetCreateRequest(
                symbol="BTCUSDT",
                kind="anchored_vwap",
                anchors=[ChartAnchor(time=ts, price="99")],
            )
        )
        a_4h = alerts.create_alert(
            PriceAlertCreateRequest(
                symbol="BTCUSDT",
                timeframe="4h",
                source_kind="canvas_asset",
                asset_id=avwap_asset.asset_id,
                target_role="anchored_vwap",
                label="4h AVWAP",
                condition="cross_up",
                price_low="100",
            )
        )
        assets.update_asset(
            avwap_asset.asset_id,
            ChartAssetUpdateRequest(
                kind="anchored_vwap",
                anchors=[ChartAnchor(time=ts, price="98")],
                version=avwap_asset.version,
            ),
        )
        refreshed = [a for a in alerts.list_alerts(symbol="BTCUSDT") if a.alert_id == a_4h.alert_id]
        assert refreshed[0].price_low == "108.5"

        # 3. 离线创建（last_seen_price=None）后首拍恰好触及 cross_up 边界时不漏记
        alerts.handle_stream_event({"type": "ticker", "symbol": "BTCUSDT", "price": "108.5"})
        assert any(item.alert_id == a_4h.alert_id and item.status == "triggered" for item in fired)

        # 4. 达到 MAX_ALERTS_TOTAL 上限时，幂等覆盖已有图层提醒不得误报上限错误
        for idx in range(MAX_ALERTS_TOTAL - len(alerts.list_alerts())):
            alerts.create_alert(
                PriceAlertCreateRequest(
                    symbol="ETHUSDT",
                    timeframe="1h",
                    source_kind="manual",
                    label=f"fill-{idx}",
                    price_low=str(2000 + idx),
                )
            )
        upserted = alerts.create_alert(
            PriceAlertCreateRequest(
                symbol="BTCUSDT",
                timeframe="4h",
                source_kind="canvas_asset",
                asset_id=avwap_asset.asset_id,
                target_role="anchored_vwap",
                label="4h AVWAP 重设防",
                condition="cross_up",
                price_low="109",
            )
        )
        assert upserted.alert_id == a_4h.alert_id
        assert upserted.status == "armed"
    finally:
        storage.close()
