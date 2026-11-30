from __future__ import annotations

from typing import cast

from fastapi import FastAPI
from fastapi.testclient import TestClient

from prophex_gateway.models.alerts import PriceAlertCreateRequest
from prophex_gateway.models.reports import AnalysisReport, ReportReference


def _save_report(client: TestClient, report_id: str, symbol: str = "BTCUSDT") -> None:
    report = AnalysisReport(
        report_id=report_id, task_id=f"task_{report_id}", symbol=symbol, status="completed"
    )
    cast(FastAPI, client.app).state.runtime.report_service.save(report)


def test_delete_report_removes_report(client: TestClient, auth_headers: dict[str, str]) -> None:
    _save_report(client, "rpt_delete_ok")

    response = client.delete("/api/v1/reports/rpt_delete_ok", headers=auth_headers)
    assert response.status_code == 200
    assert response.json()["data"] == {"report_id": "rpt_delete_ok", "deleted": True}

    detail = client.get("/api/v1/reports/rpt_delete_ok", headers=auth_headers)
    assert detail.status_code == 404
    assert detail.json()["error"] == "report_not_found"


def test_delete_report_removes_its_input_snapshot(
    client: TestClient, auth_headers: dict[str, str]
) -> None:
    _save_report(client, "rpt_delete_inputs")
    storage = cast(FastAPI, client.app).state.runtime.storage
    with storage.write_connection() as connection:
        connection.execute(
            "INSERT INTO report_inputs (report_id, symbol, payload_json, created_at, updated_at)"
            " VALUES ('rpt_delete_inputs', 'BTCUSDT', '{}',"
            " '2026-08-05T00:00:00+00:00', '2026-08-05T00:00:00+00:00')"
        )
        connection.commit()

    response = client.delete("/api/v1/reports/rpt_delete_inputs", headers=auth_headers)

    assert response.status_code == 200
    with storage.read_connection() as connection:
        assert (
            connection.execute(
                "SELECT COUNT(*) FROM report_inputs WHERE report_id = 'rpt_delete_inputs'"
            ).fetchone()[0]
            == 0
        )


def test_delete_missing_report_returns_404(
    client: TestClient, auth_headers: dict[str, str]
) -> None:
    response = client.delete("/api/v1/reports/rpt_never_existed", headers=auth_headers)
    assert response.status_code == 404
    assert response.json()["error"] == "report_not_found"


def test_delete_referenced_report_returns_409_and_keeps_report(
    client: TestClient, auth_headers: dict[str, str]
) -> None:
    _save_report(client, "rpt_referenced_source")
    later = AnalysisReport(
        report_id="rpt_referencing_later",
        task_id="task_referencing_later",
        symbol="BTCUSDT",
        status="completed",
        reference=ReportReference(report_id="rpt_referenced_source"),
    )
    cast(FastAPI, client.app).state.runtime.report_service.save(later)

    response = client.delete("/api/v1/reports/rpt_referenced_source", headers=auth_headers)
    assert response.status_code == 409
    assert response.json()["error"] == "report_referenced"

    # 引用保护：源报告仍可读取，未被删除
    detail = client.get("/api/v1/reports/rpt_referenced_source", headers=auth_headers)
    assert detail.status_code == 200


def test_delete_unreferenced_report_allows_later_report_to_survive(
    client: TestClient, auth_headers: dict[str, str]
) -> None:
    _save_report(client, "rpt_plain_source")
    later = AnalysisReport(
        report_id="rpt_plain_later",
        task_id="task_plain_later",
        symbol="BTCUSDT",
        status="completed",
        reference=ReportReference(report_id="rpt_plain_source"),
    )
    cast(FastAPI, client.app).state.runtime.report_service.save(later)

    # 删除未引用报告成功；引用它的后续报告不受影响
    response = client.delete("/api/v1/reports/rpt_plain_later", headers=auth_headers)
    assert response.status_code == 200
    detail = client.get("/api/v1/reports/rpt_plain_source", headers=auth_headers)
    assert detail.status_code == 200


def test_deleting_a_report_removes_its_plan_price_alerts(
    client: TestClient, auth_headers: dict[str, str]
) -> None:
    """方案提醒归属该报告；删报告时同步移除该报告的方案提醒，保留用户手动提醒。"""
    runtime = cast(FastAPI, client.app).state.runtime
    report = AnalysisReport(
        report_id="rpt_with_alerts",
        task_id="task_with_alerts",
        symbol="BTCUSDT",
        status="completed",
    )
    runtime.report_service.save(report)
    plan_alert = runtime.alert_service.create_alert(
        PriceAlertCreateRequest(
            symbol="BTCUSDT",
            timeframe="1h",
            source_kind="report_plan",
            report_id="rpt_with_alerts",
            label="入场",
            trigger_mode="touch",
            condition="cross_any",
            price_low="105",
        )
    )
    manual_alert = runtime.alert_service.create_alert(
        PriceAlertCreateRequest(
            symbol="BTCUSDT",
            timeframe="1h",
            source_kind="manual",
            label="手动",
            trigger_mode="touch",
            condition="cross_any",
            price_low="110",
        )
    )
    del plan_alert

    response = client.delete("/api/v1/reports/rpt_with_alerts", headers=auth_headers)

    assert response.status_code == 200
    remaining = [item.alert_id for item in runtime.alert_service.list_alerts(symbol="BTCUSDT")]
    assert remaining == [manual_alert.alert_id]


def test_a_malformed_report_row_does_not_block_deleting_another_report(
    client: TestClient, auth_headers: dict[str, str]
) -> None:
    """F-06：读侧早已容忍的一条坏行，过去能把**写侧**整条路堵死。

    `_report_is_referenced` 对 `reports.payload_json` 无条件 `json_extract`，库里只要有一行不是
    合法 JSON，`is_report_referenced` 就抛 `malformed JSON` ——删除任何报告都变 500，
    而那条坏行既不是被删对象、也没引用任何东西。
    """
    _save_report(client, "rpt_to_delete")
    _save_report(client, "rpt_corrupt")
    storage = cast(FastAPI, client.app).state.runtime.storage
    with storage.write_connection() as connection:
        connection.execute(
            "UPDATE reports SET payload_json = ? WHERE report_id = ?", ("{", "rpt_corrupt")
        )
        connection.commit()

    response = client.delete("/api/v1/reports/rpt_to_delete", headers=auth_headers)

    assert response.status_code == 200, "无关的畸形行不该把删除拖成 500"
    assert response.json()["data"]["deleted"] is True

    # 反向对照：加了守卫之后真引用仍要查得到，否则这条 SQL 只是"什么都不匹配"。
    _save_report(client, "rpt_still_referenced")
    later = AnalysisReport(
        report_id="rpt_later_with_reference",
        task_id="task_later_with_reference",
        symbol="BTCUSDT",
        status="completed",
        reference=ReportReference(report_id="rpt_still_referenced"),
    )
    cast(FastAPI, client.app).state.runtime.report_service.save(later)

    assert storage.is_report_referenced("rpt_still_referenced") is True
    assert storage.is_report_referenced("rpt_corrupt") is False
