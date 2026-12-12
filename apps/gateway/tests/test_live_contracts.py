from __future__ import annotations

import time
from typing import cast

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from prophex_gateway.models.reports import AnalysisReport

MINIMAL_REPORT_KEYS = {
    "report_id",
    "task_id",
    "symbol",
    "status",
    "output_language",
    # 报告内容边界标记（current_only / 未知）随报告公开——C 与前端要据此
    # 判断 facts/thesis 能不能当独立当前证据。
    "content_scope",
    # 新增公开字段就要同步这份白名单——那是有意的：它逼着"要不要把它暴露出去"成为一次决定。
    "created_at",
    "updated_at",
    "summary",
    "digest",
    "structured_levels",
    "price_ladder",
    "signal_events",
    "persona_views",
    # 四状态的判定值（Sentiment 角色的结构化结论）随报告公开——采集与判定分区后，
    # 这是判定那一侧的唯一公开落点。
    "sentiment_states",
    "execution_plans",
    # 箱体结构（箱体/位置/离开箱体/参考周期位置）随报告公开——它是机器读数，
    # 报告页的「箱体结构」块要直接核对，不经模型转述。
    "segment_context",
    # 多周期读数（高周期背景 / 低周期时机）随报告公开——右栏直接核对，
    # 不经模型转述；旧报告没有这一块。
    "timeframe_alignment",
    "position_result",
    "quality_score",
    "quality_issues",
    "data_quality",
    "derivatives_context",
    "reference",
    # 这两个字段是有意公开的——报告页要拿它们说清"为什么是部分结果"。
    # 它们带默认值，旧载荷缺它们照旧读得出来。
    "partial_reason",
    "failed_stage",
    # 同理，页头要说清"哪几个阶段是降级产出的"。
    "degraded_stages",
    # 这一次分析实际收到的输入与结构授权账；正文之外的溯源层。
    "provenance",
    # 按下分析那一刻冻结的实时价及其时刻：方案现价复核与质量账的"现价"都以它为基准，
    # 报告页的「分析时现价」行直接读它。旧报告没有这两格。
    "live_price",
    "live_price_at",
    # 同交易对相邻报告 id：报告详情页上一份/下一份切换直接读这两个公开游标。
    "older_report_id",
    "newer_report_id",
    # 战略基线卡摘要、战略-战术张力与用户主观决定便签（物理分表实时拼装）。
    "strategic_anchor_id",
    "strategic_anchor_title",
    "strategic_anchor_bias",
    "strategic_tension",
    "user_decision",
    "document_no",
    # `legacy` 已退役：它由读路径注入、前后端都没有读者，白名单跟着删——
    # 这份名单的有意之处正是"字段进出都要做一次决定"。
}


@pytest.mark.live
def test_market_symbols_are_live(client: TestClient, auth_headers: dict[str, str]) -> None:
    response = client.get("/api/v1/market/symbols?limit=5", headers=auth_headers)
    assert response.status_code == 200
    body = response.json()
    assert body["total"] > 0
    assert body["items"]
    assert {item["data_source"] for item in body["items"]} == {"live"}
    assert all(item["market_available"] is True for item in body["items"])


@pytest.mark.live
def test_btc_detail_and_chart_are_live(client: TestClient, auth_headers: dict[str, str]) -> None:
    detail_response = client.get("/api/v1/market/symbol/BTCUSDT", headers=auth_headers)
    assert detail_response.status_code == 200
    detail = detail_response.json()["data"]
    assert detail["symbol"] == "BTCUSDT"
    assert detail["data_source"] == "live"
    assert detail["market_available"] is True
    assert detail["market"]["price"] != "--"

    chart_response = client.get(
        "/api/v1/market/symbol/BTCUSDT/chart?limit=100", headers=auth_headers
    )
    assert chart_response.status_code == 200
    chart = chart_response.json()["data"]
    assert chart["symbol"] == "BTCUSDT"
    assert chart["data_source"] == "live"
    assert chart["market_available"] is True
    assert len(chart["points"]) >= 100


@pytest.mark.live
def test_live_stream_delivers_the_families_the_app_subscribes(client: TestClient) -> None:
    """对着**真实上游**核对："我们订的那两族还能从这个端点收到帧"。

    这条是 2026-09-25 那次静默的产物：Binance 在 2026-04-23 迁移了期货 WebSocket 的路由，
    老的无分组端点（`/ws`、`/stream`）此后只推 `/public` 组，而本服务订的 `@ticker` 与
    `@kline_*` 属 `/market` 组——**症状是"连接正常、握手成功、一帧不来"**，而她旁边的
    REST、自选、诊断全都是好的（那一整天的排查过程与结论）。

    所以它走的必须是**应用自己的那条路**：同一个 `stream_url`、同一个 `build_streams`、
    同一份代理解析。默认不跑（`-m 'not live'`），需要本机显式执行 `pnpm gateway:test:live`；
    核对不成立时**先查 Binance 的端点变更公告，再改 `config.py` 里那个默认值**，本用例不动。
    """
    runtime = cast(FastAPI, client.app).state.runtime
    service = runtime.market_stream_service
    client_id, client_queue = service.open_client()
    try:
        service.subscribe(
            client_id, symbol="BTCUSDT", timeframe="1h", watchlist_symbols=["BTCUSDT"]
        )
        seen: set[str] = set()
        deadline = time.monotonic() + 30
        while time.monotonic() < deadline and len(seen) < 2:
            event = service.get_event(client_queue, timeout=2)
            if event is not None and event.get("type") in {"ticker", "kline"}:
                seen.add(str(event["type"]))
        assert seen == {"ticker", "kline"}, (
            f"默认上游端点（{runtime.settings.binance_stream_url}）只送来 {sorted(seen)} 族："
            "端点/分组可能又变了"
        )
    finally:
        service.close_client(client_id)


def test_reports_start_as_a_minimal_empty_list(
    client: TestClient, auth_headers: dict[str, str]
) -> None:
    reports_response = client.get("/api/v1/reports", headers=auth_headers)
    assert reports_response.status_code == 200
    reports = reports_response.json()
    assert reports == {"items": [], "total": 0}

    assert client.get("/api/v1/history", headers=auth_headers).status_code == 404


def test_report_detail_404_does_not_expose_old_report_body(
    client: TestClient, auth_headers: dict[str, str]
) -> None:
    response = client.get("/api/v1/reports/rpt_missing", headers=auth_headers)
    assert response.status_code == 404
    body = response.json()
    assert body["error"] == "report_not_found"
    assert not (MINIMAL_REPORT_KEYS & set(body.keys()))


def test_saved_reports_expose_minimal_records_without_export_or_history_routes(
    client: TestClient, auth_headers: dict[str, str]
) -> None:
    report = AnalysisReport(
        report_id="rpt_live_minimal",
        task_id="task_live_minimal",
        symbol="BTCUSDT",
        status="completed",
    )
    cast(FastAPI, client.app).state.runtime.report_service.save(report)

    report_response = client.get(f"/api/v1/reports/{report.report_id}", headers=auth_headers)
    assert report_response.status_code == 200
    assert set(report_response.json()["data"]) == MINIMAL_REPORT_KEYS

    assert client.get("/api/v1/history", headers=auth_headers).status_code == 404
    assert (
        client.get(f"/api/v1/reports/{report.report_id}/export", headers=auth_headers).status_code
        == 404
    )
