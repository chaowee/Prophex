"""便携版本机触价提醒（SQLite `v36`、`AlertService`、图层联动与 `/api/v1/alerts`）测试。"""

from __future__ import annotations

from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path
from typing import cast

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from prophex_gateway.app import create_app
from prophex_gateway.contracts.desktop_copy_generated import DESKTOP_COPY
from prophex_gateway.models.alerts import PriceAlertCreateRequest, PriceAlertResponse
from prophex_gateway.models.chart_objects import (
    ChartAnchor,
    ChartAssetCreateRequest,
    ChartAssetUpdateRequest,
)
from prophex_gateway.services.alerts.alert_service import AlertService
from prophex_gateway.services.alerts.crossing import ClosedCandleSample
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
        fired: list[PriceAlertResponse] = []
        alerts = AlertService(
            storage, live_price_reader=lambda _s: "95", on_alert_triggered=fired.append
        )
        assets.set_lifecycle_callbacks(
            on_updated=alerts.sync_asset_updated,
            on_deleted=alerts.soft_delete_by_asset,
            on_restored=alerts.restore_by_asset_paused,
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
        assert alerts.internal_streams() == (frozenset(), frozenset())

        # 软删期间禁止 rearm
        with pytest.raises(KeyError):
            alerts.rearm_alert(bound_alert.alert_id)

        # 撤销删除：图层与绑定提醒一同恢复，但提醒保持 `paused` 防止误触发
        restored = assets.restore_asset(created_asset.asset_id)
        assert restored is not None
        assert restored.restored_paused_alerts == 1
        restored_alerts = alerts.list_alerts(symbol="BTCUSDT")
        assert len(restored_alerts) == 1
        assert restored_alerts[0].alert_id == bound_alert.alert_id
        assert restored_alerts[0].status == "paused"
        assert alerts.internal_streams() == (frozenset(), frozenset())

        # 暂停态越界不触发；拖动图层仍保持价位同步
        fired.clear()
        alerts.handle_stream_event({"type": "ticker", "symbol": "BTCUSDT", "price": "110"})
        assert fired == []
        assert alerts.evaluate_startup_gaps(symbol="BTCUSDT") == []

        assets.update_asset(
            created_asset.asset_id,
            ChartAssetUpdateRequest(
                kind="horizontal_line",
                anchors=[ChartAnchor(time=ts, price="106")],
                version=restored.version,
            ),
        )
        assert alerts.list_alerts(symbol="BTCUSDT")[0].price_low == "106"

        # 一键重新启用后恢复监控并正常触发
        rearmed = alerts.rearm_alert(bound_alert.alert_id)
        assert rearmed.status == "armed"
        assert alerts.internal_streams()[0] == frozenset({"BTCUSDT"})
        alerts.handle_stream_event({"type": "ticker", "symbol": "BTCUSDT", "price": "107"})
        assert [item.alert_id for item in fired] == [bound_alert.alert_id]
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
            on_deleted=alerts.soft_delete_by_asset,
            on_restored=alerts.restore_by_asset_paused,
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


def test_unclosed_kline_wick_never_misfires_touch_and_close_gap_uses_closed_bars_only(
    tmp_path: Path,
) -> None:
    storage = SQLiteStorage(tmp_path / "prophex.db")
    storage.initialize()
    try:
        prices = {"BTCUSDT": "100", "ETHUSDT": "2000"}
        closed_bars: dict[tuple[str, str], list[ClosedCandleSample]] = {}
        fired: list[PriceAlertResponse] = []
        service = AlertService(
            storage,
            live_price_reader=lambda sym: prices.get(sym),
            closed_candles_reader=lambda sym, tf, _since: closed_bars.get((sym, tf), []),
            on_alert_triggered=fired.append,
        )

        # 1. 新设防的 touch 提醒落在当根未收盘大周期影线内部，但现价仍在下方：不得被历史影线误触发。
        touch_alert = service.create_alert(
            PriceAlertCreateRequest(
                symbol="BTCUSDT",
                timeframe="4h",
                source_kind="manual",
                label="突破 105",
                trigger_mode="touch",
                condition="cross_up",
                price_low="105",
            )
        )
        service.handle_stream_event(
            {
                "type": "kline",
                "symbol": "BTCUSDT",
                "timeframe": "4h",
                "closed": False,
                "point": {"open": "100", "high": "108", "low": "99", "close": "101"},
            }
        )
        assert fired == []
        assert [a.status for a in service.list_alerts(symbol="BTCUSDT")] == ["armed"]

        # 2. 停机/重连期间盘中现价越过 4h close 提醒位，但本地尚无已收盘越界 K 线：不得误判 triggered_offline。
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
        prices["ETHUSDT"] = "2150"
        assert service.evaluate_startup_gaps(symbol="ETHUSDT") == []
        assert [a.status for a in service.list_alerts(symbol="ETHUSDT")] == ["armed"]

        # 3. 当本地存在离线期间已收盘且收盘价越界的 K 线时，准确标为 triggered_offline。
        closed_bars[("ETHUSDT", "4h")] = [
            ClosedCandleSample(low=Decimal("2010"), high=Decimal("2160"), close=Decimal("2125"))
        ]
        hits = service.evaluate_startup_gaps(symbol="ETHUSDT")
        assert [h.alert_id for h in hits] == [close_alert.alert_id]
        assert hits[0].status == "triggered_offline"
        assert hits[0].triggered_price == "2125"
        # 未触发的 BTC touch 提醒仍保持 armed。
        assert touch_alert.alert_id in {a.alert_id for a in service.list_alerts(symbol="BTCUSDT")}
    finally:
        storage.close()


def test_seen_price_writes_are_throttled_and_flushed_on_shutdown(tmp_path: Path) -> None:
    storage = SQLiteStorage(tmp_path / "prophex.db")
    storage.initialize()
    try:
        clock = [100.0]
        service = AlertService(
            storage,
            live_price_reader=lambda _s: "100",
            seen_price_flush_interval_seconds=20.0,
            monotonic=lambda: clock[0],
        )
        alert = service.create_alert(
            PriceAlertCreateRequest(
                symbol="BTCUSDT",
                timeframe="1h",
                source_kind="manual",
                label="上破 150",
                trigger_mode="touch",
                condition="cross_up",
                price_low="150",
            )
        )

        # 节流窗口内多次跳价只更新内存，不逐笔落盘。
        for price in ("101", "102", "103"):
            service.handle_stream_event({"type": "ticker", "symbol": "BTCUSDT", "price": price})
        with storage.read_connection() as conn:
            row = conn.execute(
                "SELECT last_seen_price FROM price_alerts WHERE alert_id = ?", (alert.alert_id,)
            ).fetchone()
        assert row is not None and row["last_seen_price"] == "100"
        assert service.list_alerts(symbol="BTCUSDT")[0].last_seen_price == "103"

        # 超过节流间隔后批量落盘。
        clock[0] = 125.0
        service.handle_stream_event({"type": "ticker", "symbol": "BTCUSDT", "price": "104"})
        with storage.read_connection() as conn:
            row = conn.execute(
                "SELECT last_seen_price FROM price_alerts WHERE alert_id = ?", (alert.alert_id,)
            ).fetchone()
        assert row is not None and row["last_seen_price"] == "104"

        # 停机前 shutdown() 必须刷出剩余未落盘价格。
        clock[0] = 130.0
        service.handle_stream_event({"type": "ticker", "symbol": "BTCUSDT", "price": "105"})
        service.shutdown()
        with storage.read_connection() as conn:
            row = conn.execute(
                "SELECT last_seen_price FROM price_alerts WHERE alert_id = ?", (alert.alert_id,)
            ).fetchone()
        assert row is not None and row["last_seen_price"] == "105"
    finally:
        storage.close()


def test_system_tray_summary_aggregates_language_mute_and_alerts(
    client: TestClient, auth_headers: dict[str, str]
) -> None:
    app = cast(FastAPI, client.app)
    mute_res = client.put(
        "/api/v1/ui-preferences/alert_sound_muted",
        headers=auth_headers,
        json={"payload": True},
    )
    assert mute_res.status_code == 200

    for label, price in (("突破 70000", "70000"), ("突破 80000", "80000")):
        res = client.post(
            "/api/v1/alerts",
            headers=auth_headers,
            json={
                "symbol": "BTCUSDT",
                "timeframe": "1h",
                "source_kind": "manual",
                "label": label,
                "trigger_mode": "touch",
                "condition": "cross_up",
                "price_low": price,
            },
        )
        assert res.status_code == 200

    app.state.runtime.alert_service.handle_stream_event(
        {"type": "ticker", "symbol": "BTCUSDT", "price": "69000"}
    )
    app.state.runtime.alert_service.handle_stream_event(
        {"type": "ticker", "symbol": "BTCUSDT", "price": "70500"}
    )

    summary_res = client.get("/api/v1/system/tray-summary", headers=auth_headers)
    assert summary_res.status_code == 200
    body = summary_res.json()["data"]
    assert body["language"] in ("zh-CN", "en-US")
    assert body["sound_muted"] is True
    assert body["armed_count"] == 1
    assert body["unread_count"] == 1
    assert body["offline_unread_ids"] == []
    assert body["latest_unread"] is not None
    assert body["latest_unread"]["symbol"] == "BTCUSDT"
    assert body["latest_unread"]["label"] == "突破 70000"
    assert body["latest_unread"]["price"] == "70500"
    expected_copy = DESKTOP_COPY[body["language"]]
    tray_copy = body["tray_copy"]
    assert tray_copy["tooltip_starting"] == expected_copy["tray.tooltip.starting"]
    assert tray_copy["tooltip_idle"] == expected_copy["tray.tooltip.idle"]
    assert tray_copy["tooltip_unread"] == expected_copy["tray.tooltip.unread"]
    assert tray_copy["tooltip_armed"] == expected_copy["tray.tooltip.armed"]
    assert tray_copy["status_starting"] == expected_copy["tray.status.starting"]
    assert tray_copy["status_unread"] == expected_copy["tray.status.unread"]
    assert tray_copy["status_no_armed"] == expected_copy["tray.status.no_armed"]
    assert tray_copy["status_monitoring"] == expected_copy["tray.status.monitoring"]
    assert tray_copy["status_waiting"] == expected_copy["tray.status.waiting"]
    assert tray_copy["menu"]["open"] == expected_copy["tray.menu.open"]
    assert tray_copy["menu"]["sound_on"] == expected_copy["tray.menu.sound_on"]
    assert tray_copy["menu"]["sound_off"] == expected_copy["tray.menu.sound_off"]
    assert tray_copy["menu"]["open_data"] == expected_copy["tray.menu.open_data"]
    assert tray_copy["menu"]["quit"] == expected_copy["tray.menu.quit"]
    assert tray_copy["menu"]["latest"] == expected_copy["tray.menu.latest"]
    assert tray_copy["menu"]["ack_all"] == expected_copy["tray.menu.ack_all"]
    notifications = tray_copy["notifications"]
    assert notifications["alert_title"] == expected_copy["notification.alert.title"]
    assert notifications["alert_offline_title"] == expected_copy["notification.alert_offline.title"]
    assert notifications["alert_body"] == expected_copy["notification.alert.body"]
    assert notifications["offline_title"] == expected_copy["notification.offline.title"]
    assert notifications["offline_body"] == expected_copy["notification.offline.body"]
    assert notifications["tray_title"] == expected_copy["notification.tray.title"]
    assert notifications["tray_body"] == expected_copy["notification.tray.body"]
    assert notifications["watchdog_title"] == expected_copy["notification.watchdog.title"]
    assert notifications["watchdog_body"] == expected_copy["notification.watchdog.body"]


def test_system_tray_summary_copy_follows_saved_language(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("PROPHEX_STATE_DIR", str(tmp_path / "state"))
    monkeypatch.setenv("PROPHEX_LOCAL_TOKEN", "tray-copy-test-token")
    headers = {"X-Prophex-Token": "tray-copy-test-token"}
    with TestClient(create_app(), base_url="http://127.0.0.1:18432") as isolated:
        settings_res = isolated.get("/api/v1/settings", headers=headers)
        assert settings_res.status_code == 200
        settings_data = settings_res.json()["data"]
        update_payload = {
            "model": settings_data["model"],
            "system": {**settings_data["system"], "language": "en-US"},
            "workflow_defaults": settings_data["workflow_defaults"],
            "trading_profile": settings_data["trading_profile"],
            "chat_model": settings_data["chat_model"],
        }
        saved_res = isolated.put("/api/v1/settings", headers=headers, json=update_payload)
        assert saved_res.status_code == 200

        summary_res = isolated.get("/api/v1/system/tray-summary", headers=headers)
        assert summary_res.status_code == 200
        body = summary_res.json()["data"]
        assert body["language"] == "en-US"
        expected_copy = DESKTOP_COPY["en-US"]
        assert body["tray_copy"]["status_no_armed"] == expected_copy["tray.status.no_armed"]
        assert body["tray_copy"]["menu"]["quit"] == expected_copy["tray.menu.quit"]
        assert (
            body["tray_copy"]["notifications"]["watchdog_title"]
            == expected_copy["notification.watchdog.title"]
        )


def test_flush_seen_prices_updates_armed_cache_and_offline_touch_skips_pre_arming_wick(
    tmp_path: Path,
) -> None:
    from prophex_gateway.services.alerts.crossing import ClosedCandleSample

    storage = SQLiteStorage(tmp_path / "alerts-cache-wick.db")
    storage.initialize()
    clock = [100.0]
    try:
        # 1. flush_seen_prices 必须同步刷新内存缓存中的 last_seen_price，不回退到建仓初始价。
        bars_to_return: list[ClosedCandleSample] = []
        service = AlertService(
            storage,
            live_price_reader=lambda _sym: "110",
            closed_candles_reader=lambda _sym, _tf, _since: list(bars_to_return),
            monotonic=lambda: clock[0],
        )
        alert = service.create_alert(
            PriceAlertCreateRequest(
                symbol="BTCUSDT",
                timeframe="1h",
                source_kind="manual",
                label="跌破 100",
                trigger_mode="touch",
                condition="cross_down",
                price_low="100",
            )
        )
        # 价格先涨到 120 后触发落盘；即使内存脏表已清空，武装快照仍应保持 120。
        service.handle_stream_event({"type": "ticker", "symbol": "BTCUSDT", "price": "120"})
        clock[0] = 130.0
        service.flush_seen_prices()
        snap = service._armed_snapshot()
        assert snap[alert.alert_id].last_seen_price == "120"
        assert service.list_alerts(symbol="BTCUSDT")[0].last_seen_price == "120"

        # 2. 离线回查时，早于设防时刻开盘的 K 线影线（low=90 < 100，close=104）不得误触 triggered_offline。
        from decimal import Decimal

        bars_to_return.append(
            ClosedCandleSample(
                low=Decimal("90"),
                high=Decimal("106"),
                close=Decimal("104"),
                opened_before_since=True,
            )
        )
        triggered = service.evaluate_startup_gaps()
        assert triggered == []
        assert service.list_alerts(symbol="BTCUSDT")[0].status == "armed"
    finally:
        storage.close()
