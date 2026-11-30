"""Chat 路由（HTTP 层， §10）。

钉：会话 CRUD 与字段级 PATCH（model_fields_set 区分"没给"与"显式清空"）、409/404
语义、删除守卫、SSE 形状（id=seq）与重放映射、turn 生命周期在 broker 订阅者面前
完整走完（无 key 时如实以 api_key_missing 失败）。

**测试基建的能力边界（实测，不是猜）**：sync TestClient 与 httpx ASGITransport
都会把 app 跑到完成才交付响应——无限 SSE 流（keep-alive 循环）在两者下都无法消费。
所以 HTTP 层只测非流式路由；SSE 的流式消费由两部分代替：生成器/重放的单测（本文件）
与人工 UAT（真实 uvicorn，验收清单已有）。这不是跳过，是承认边界。
错误信封形状：全局处理器把 `ApiError` 放在响应**顶层**，断言取 `json["error"]`。
"""

from __future__ import annotations

from typing import Any, cast

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from prophex_gateway.api.routers._chat_stream import (
    format_sse,
    live_stream,
    replay_items,
    replay_then_live_stream,
)
from prophex_gateway.models.chat import ChatTextDeltaSse
from prophex_gateway.services.chat.turn_bus import (
    ChatEventBroker,
    ChatSseItem,
    ChatSubscriberItem,
    RunningTurn,
)

pytestmark = pytest.mark.usefixtures("isolated_rate_limit_buckets")


@pytest.fixture()
def runtime(client: TestClient) -> Any:
    return cast(Any, cast(FastAPI, client.app).state.runtime)


def _auth() -> dict[str, str]:
    return {"X-Prophex-Token": "prophex-local-test-token"}


def _create_session(client: TestClient, *, title: str | None = None) -> str:
    response = client.post(
        "/api/v1/chat/sessions", json={"title": title} if title else None, headers=_auth()
    )
    assert response.status_code == 200, response.text
    return str(response.json()["data"]["session_id"])


# --- 会话 CRUD（非流式，TestClient）---


def test_create_list_and_delete_session(client: TestClient) -> None:
    session_id = _create_session(client, title="自定义标题")
    listed = client.get("/api/v1/chat/sessions", headers=_auth()).json()
    assert listed["total"] >= 1
    assert any(item["session_id"] == session_id for item in listed["items"])

    deleted = client.delete(f"/api/v1/chat/sessions/{session_id}", headers=_auth())
    assert deleted.status_code == 200 and deleted.json()["data"]["deleted"] is True
    assert (
        client.get(f"/api/v1/chat/sessions/{session_id}/messages", headers=_auth()).status_code
        == 404
    )


def test_upload_download_and_delete_original_attachment(client: TestClient, runtime: Any) -> None:
    from test_chat_attachments import png_bytes

    session_id = _create_session(client)
    data = png_bytes(640, 480)
    uploaded = client.post(
        f"/api/v1/chat/sessions/{session_id}/attachments",
        content=data,
        headers={
            **_auth(),
            "Content-Type": "image/png",
            "X-Prophex-Filename": "shot.png",
        },
    )
    assert uploaded.status_code == 201, uploaded.text
    attachment = uploaded.json()["data"]
    assert (attachment["mime"], attachment["width"], attachment["height"]) == (
        "image/png",
        640,
        480,
    )

    fetched = client.get(f"/api/v1/chat/attachments/{attachment['attachment_id']}", headers=_auth())
    assert fetched.status_code == 200
    assert fetched.content == data, "下载的必须是原图字节"
    assert fetched.headers["content-type"] == "image/png"

    root = runtime.settings.paths.state_dir / "chat-attachments"
    assert any(path.is_file() for path in root.rglob("*"))

    deleted = client.delete(f"/api/v1/chat/sessions/{session_id}", headers=_auth())
    assert deleted.status_code == 200
    assert (
        client.get(
            f"/api/v1/chat/attachments/{attachment['attachment_id']}", headers=_auth()
        ).status_code
        == 404
    )
    assert not [path for path in root.rglob("*") if path.is_file()], "会话删除后原图文件也要清掉"


def test_images_are_refused_for_a_text_only_session_before_any_turn(
    client: TestClient, runtime: Any
) -> None:
    from test_chat_attachments import png_bytes

    session_id = _create_session(client)
    patched = client.patch(
        f"/api/v1/chat/sessions/{session_id}",
        json={"model": "deepseek-v4-pro"},
        headers=_auth(),
    )
    assert patched.status_code == 200, patched.text
    uploaded = client.post(
        f"/api/v1/chat/sessions/{session_id}/attachments",
        content=png_bytes(),
        headers={**_auth(), "Content-Type": "image/png"},
    )
    assert uploaded.status_code == 201
    attachment_id = uploaded.json()["data"]["attachment_id"]

    refused = client.post(
        f"/api/v1/chat/sessions/{session_id}/messages",
        json={"content": "看图", "attachment_ids": [attachment_id]},
        headers=_auth(),
    )

    assert refused.status_code == 422
    assert refused.json()["error"] == "model_does_not_support_images"
    assert runtime.chat_store.list_events(session_id) == [], "拒绝时不能先写 turn/user 消息"


def _save_model_for_test(settings_service: Any, model: Any) -> None:
    from prophex_gateway.models.settings import SettingsUpdateRequest

    current = settings_service.get()
    settings_service.update(
        SettingsUpdateRequest(
            model=model,
            system=current.system,
            workflow_defaults=current.workflow_defaults,
            trading_profile=current.trading_profile,
            chat_model=current.chat_model,
        )
    )


def test_idempotent_create_does_not_check_the_current_global_default(
    client: TestClient, runtime: Any
) -> None:
    """同 ID 重试没有要改模型；全局默认此刻不可用也不该把已有会话顶成 422。"""
    session_id = _create_session(client)
    settings_service = runtime.settings_service
    original = settings_service.get_model()
    _save_model_for_test(
        settings_service,
        original.model_copy(update={"available_models": ["deepseek-v4-pro"]}),
    )
    try:
        retried = client.post(
            "/api/v1/chat/sessions",
            json={"session_id": session_id},
            headers=_auth(),
        )
    finally:
        _save_model_for_test(settings_service, original)

    assert retried.status_code == 200, retried.text
    assert retried.json()["data"]["model"] == "deepseek-flash"


def test_attachment_send_is_refused_before_a_turn_when_the_session_model_vanished(
    client: TestClient, runtime: Any
) -> None:
    """带附件的发送会先在路由层解析视觉能力；缺模型必须是 409 而不是未捕获的 500。"""
    from test_chat_attachments import png_bytes

    session_id = _create_session(client)
    uploaded = client.post(
        f"/api/v1/chat/sessions/{session_id}/attachments",
        content=png_bytes(),
        headers={**_auth(), "Content-Type": "image/png"},
    )
    assert uploaded.status_code == 201
    attachment_id = uploaded.json()["data"]["attachment_id"]

    settings_service = runtime.settings_service
    original = settings_service.get_model()
    _save_model_for_test(
        settings_service,
        original.model_copy(update={"available_models": ["deepseek-v4-pro"]}),
    )
    try:
        refused = client.post(
            f"/api/v1/chat/sessions/{session_id}/messages",
            json={"content": "看图", "attachment_ids": [attachment_id]},
            headers=_auth(),
        )
    finally:
        _save_model_for_test(settings_service, original)

    assert refused.status_code == 409, refused.text
    assert refused.json()["error"] == "model_unavailable"
    assert runtime.chat_store.list_events(session_id) == [], "拒绝时不能先写 turn/user 消息"


def test_create_accepts_client_session_id_and_first_turn_settings(client: TestClient) -> None:
    """草稿页签预分配 ID；同一 ID 重复创建是幂等重试，不新增行。"""
    session_id = "chat_0123456789ab"
    created = client.post(
        "/api/v1/chat/sessions",
        json={
            "session_id": session_id,
            "title": "草稿标题",
            "model": "deepseek-v4-pro",
            "web_enabled": True,
        },
        headers=_auth(),
    )
    assert created.status_code == 200, created.text
    data = created.json()["data"]
    assert data["session_id"] == session_id
    assert data["title"] == "草稿标题"
    assert data["model"] == "deepseek-v4-pro"
    assert data["web_enabled"] is True

    total_before = client.get("/api/v1/chat/sessions", headers=_auth()).json()["total"]
    retried = client.post(
        "/api/v1/chat/sessions",
        json={"session_id": session_id, "model": "deepseek-v4-pro", "web_enabled": True},
        headers=_auth(),
    )
    assert retried.status_code == 200, retried.text
    assert retried.json()["data"]["session_id"] == session_id
    assert retried.json()["data"]["title"] == "草稿标题", "幂等重试不覆盖已有标题"
    total_after = client.get("/api/v1/chat/sessions", headers=_auth()).json()["total"]
    assert total_after == total_before, "幂等重试不能新增会话行"

    cleared = client.post(
        "/api/v1/chat/sessions",
        json={"session_id": session_id, "model": None, "web_enabled": False},
        headers=_auth(),
    )
    assert cleared.status_code == 200
    assert cleared.json()["data"]["model"] == "deepseek-flash", "model=null 会用 Chat 默认"
    assert cleared.json()["data"]["web_enabled"] is False

    assert (
        client.post(
            "/api/v1/chat/sessions", json={"session_id": "draft"}, headers=_auth()
        ).status_code
        == 422
    )
    bad_model = client.post(
        "/api/v1/chat/sessions",
        json={"session_id": "chat_0123456789ac", "model": "not-a-model"},
        headers=_auth(),
    )
    assert bad_model.status_code == 422
    assert bad_model.json()["error"] == "invalid_model"


def test_unknown_session_is_404(client: TestClient) -> None:
    response = client.get("/api/v1/chat/sessions/chat_ghost/messages", headers=_auth())
    assert response.status_code == 404
    assert response.json()["error"] == "chat_session_not_found"


def test_patch_is_field_level_and_validates(client: TestClient) -> None:
    session_id = _create_session(client)

    renamed = client.patch(
        f"/api/v1/chat/sessions/{session_id}", json={"title": "  改名  "}, headers=_auth()
    ).json()["data"]
    assert renamed["title"] == "改名"

    switched = client.patch(
        f"/api/v1/chat/sessions/{session_id}",
        json={"model": "deepseek-v4-pro"},
        headers=_auth(),
    ).json()["data"]
    assert switched["model"] == "deepseek-v4-pro"

    cleared = client.patch(
        f"/api/v1/chat/sessions/{session_id}", json={"model": None}, headers=_auth()
    )
    assert cleared.status_code == 422
    assert cleared.json()["error"] == "invalid_model", "会话模型不能再置空"

    toggled = client.patch(
        f"/api/v1/chat/sessions/{session_id}", json={"web_enabled": True}, headers=_auth()
    ).json()["data"]
    assert toggled["web_enabled"] is True

    for bad_payload, expected_code in (
        ({"title": "   "}, "invalid_title"),
        ({"model": "not-a-model"}, "invalid_model"),
    ):
        bad = client.patch(f"/api/v1/chat/sessions/{session_id}", json=bad_payload, headers=_auth())
        assert bad.status_code == 422
        assert bad.json()["error"] == expected_code


def test_session_list_reports_total_for_pagination(client: TestClient) -> None:
    first = _create_session(client)
    second = _create_session(client)
    third = _create_session(client)
    page = client.get("/api/v1/chat/sessions?limit=2&offset=0", headers=_auth()).json()
    assert page["total"] >= 3
    assert len(page["items"]) == 2
    tail = client.get("/api/v1/chat/sessions?limit=2&offset=2", headers=_auth()).json()
    listed = {item["session_id"] for item in page["items"]} | {
        item["session_id"] for item in tail["items"]
    }
    assert {first, second, third} <= listed


def test_retry_rejects_missing_and_non_latest_turns(client: TestClient, runtime: Any) -> None:
    session_id = _create_session(client)
    store = runtime.chat_store
    store.append_event(session_id, "turn/start", {"turn_id": "turn_a", "model": "m"})
    store.append_user_message(session_id, content="旧问题", referenced_report_ids=[], language=None)
    store.append_event(session_id, "turn/end", {"turn_id": "turn_a", "status": "completed"})
    store.append_event(session_id, "turn/start", {"turn_id": "turn_b", "model": "m"})
    store.append_user_message(session_id, content="新问题", referenced_report_ids=[], language=None)
    store.append_event(session_id, "turn/end", {"turn_id": "turn_b", "status": "completed"})

    old = client.post(f"/api/v1/chat/sessions/{session_id}/turns/turn_a/retry", headers=_auth())
    assert old.status_code == 409
    assert old.json()["error"] == "chat_turn_not_latest"

    missing = client.post(
        f"/api/v1/chat/sessions/{session_id}/turns/turn_ghost/retry", headers=_auth()
    )
    assert missing.status_code == 404
    assert missing.json()["error"] == "chat_turn_not_found"


def test_edit_rejects_empty_missing_and_non_latest_turns(client: TestClient, runtime: Any) -> None:
    session_id = _create_session(client)
    empty = client.post(
        f"/api/v1/chat/sessions/{session_id}/turns/turn_ghost/edit",
        json={"content": "   "},
        headers=_auth(),
    )
    assert empty.status_code == 422
    assert empty.json()["error"] == "invalid_content"

    missing = client.post(
        f"/api/v1/chat/sessions/{session_id}/turns/turn_ghost/edit",
        json={"content": "新问题"},
        headers=_auth(),
    )
    assert missing.status_code == 404
    assert missing.json()["error"] == "chat_turn_not_found"

    store = runtime.chat_store
    store.append_event(session_id, "turn/start", {"turn_id": "turn_a", "model": "m"})
    store.append_user_message(session_id, content="旧问题", referenced_report_ids=[], language=None)
    store.append_event(session_id, "turn/end", {"turn_id": "turn_a", "status": "completed"})
    store.append_event(session_id, "turn/start", {"turn_id": "turn_b", "model": "m"})
    store.append_user_message(session_id, content="新问题", referenced_report_ids=[], language=None)
    store.append_event(session_id, "turn/end", {"turn_id": "turn_b", "status": "completed"})
    old = client.post(
        f"/api/v1/chat/sessions/{session_id}/turns/turn_a/edit",
        json={"content": "改旧问题"},
        headers=_auth(),
    )
    assert old.status_code == 409
    assert old.json()["error"] == "chat_turn_not_latest"


def test_edit_is_rejected_while_a_turn_is_active(client: TestClient, runtime: Any) -> None:
    session_id = _create_session(client)
    running = RunningTurnProxy(runtime, session_id, "turn_x")
    try:
        response = client.post(
            f"/api/v1/chat/sessions/{session_id}/turns/turn_any/edit",
            json={"content": "新问题"},
            headers=_auth(),
        )
        assert response.status_code == 409
        assert response.json()["error"] == "turn_active"
    finally:
        running.release()


def test_retry_is_rejected_while_a_turn_is_active(client: TestClient, runtime: Any) -> None:
    session_id = _create_session(client)
    running = RunningTurnProxy(runtime, session_id, "turn_x")
    try:
        response = client.post(
            f"/api/v1/chat/sessions/{session_id}/turns/turn_any/retry", headers=_auth()
        )
        assert response.status_code == 409
        assert response.json()["error"] == "turn_active"
    finally:
        running.release()


def test_post_message_is_rejected_while_a_turn_is_active(client: TestClient, runtime: Any) -> None:
    session_id = _create_session(client)
    # 直接在登记表占位（turn 本体是 loop 层的测试职责）：POST 要 409，不能开第二个。
    running = RunningTurnProxy(runtime, session_id, "turn_x")
    try:
        response = client.post(
            f"/api/v1/chat/sessions/{session_id}/messages",
            json={"content": "并发"},
            headers=_auth(),
        )
        assert response.status_code == 409
        assert response.json()["error"] == "turn_active"
    finally:
        running.release()


def test_delete_is_refused_while_a_turn_is_active(client: TestClient, runtime: Any) -> None:
    session_id = _create_session(client)
    running = RunningTurnProxy(runtime, session_id, "turn_blocked")
    try:
        response = client.delete(f"/api/v1/chat/sessions/{session_id}", headers=_auth())
        assert response.status_code == 409
        assert response.json()["error"] == "turn_active"
    finally:
        running.release()
    # 释放后可删。
    assert client.delete(f"/api/v1/chat/sessions/{session_id}", headers=_auth()).status_code == 200


def test_stop_without_active_turn_is_409(client: TestClient) -> None:
    session_id = _create_session(client)
    response = client.post(f"/api/v1/chat/sessions/{session_id}/stop", headers=_auth())
    assert response.status_code == 409
    assert response.json()["error"] == "no_active_turn"


def test_chat_routes_are_registered_for_the_web(client: TestClient) -> None:
    """自证下限：chat 的 8 条路由都已注册（route parity 会另行核前缀）。"""
    chat_routes = [
        route
        for route in cast(FastAPI, client.app).routes
        if hasattr(route, "path") and "/chat/" in str(route.path)
    ]
    assert len(chat_routes) >= 8


# --- 消息投影（非流式，TestClient）---


def test_messages_projection_exposes_items_and_reference_titles(
    client: TestClient, runtime: Any
) -> None:
    session_id = _create_session(client)
    store = runtime.chat_store
    store.append_user_message(
        session_id, content="看报告", referenced_report_ids=["rpt_a"], language=None
    )
    store.append_event(
        session_id,
        "reference/report",
        {"report_id": "rpt_a", "report": {"title": "BTC 日报"}, "inputs": {}},
    )

    response = client.get(f"/api/v1/chat/sessions/{session_id}/messages", headers=_auth())
    assert response.status_code == 200
    data = response.json()["data"]
    kinds = [item["kind"] for item in data["items"]]
    assert kinds == ["user"]
    assert data["items"][0]["referenced_report_ids"] == ["rpt_a"]
    assert data["referenced_reports"] == {"rpt_a": "BTC 日报"}


def test_messages_projection_refuses_a_newer_event_format(client: TestClient, runtime: Any) -> None:
    session_id = _create_session(client)
    runtime.chat_store.append_event(session_id, "turn/start", {"turn_id": "t1", "model": "m"})
    with runtime.storage.write_connection() as conn:
        conn.execute(
            "UPDATE chat_events SET format_version = 2 WHERE session_id = ?", (session_id,)
        )
        conn.commit()

    response = client.get(f"/api/v1/chat/sessions/{session_id}/messages", headers=_auth())
    assert response.status_code == 409
    assert response.json()["error"] == "chat_event_format_unsupported"


def test_messages_projection_marks_a_running_turn(client: TestClient, runtime: Any) -> None:
    session_id = _create_session(client)
    runtime.chat_store.append_event(session_id, "turn/start", {"turn_id": "t-live", "model": "m"})
    data = client.get(f"/api/v1/chat/sessions/{session_id}/messages", headers=_auth()).json()[
        "data"
    ]
    assert [item["kind"] for item in data["items"]] == ["generating"]
    assert data["items"][0]["turn_id"] == "t-live"


def test_messages_projection_carries_the_live_baseline(client: TestClient, runtime: Any) -> None:
    session_id = _create_session(client)
    runtime.chat_store.append_event(session_id, "turn/start", {"turn_id": "t-live", "model": "m"})
    running = RunningTurn(turn_id="t-live")
    running.live.append_text("已流出")
    running.live.take_due_frames(force=True)
    runtime.chat_turn_registry.register(session_id, running)
    try:
        data = client.get(f"/api/v1/chat/sessions/{session_id}/messages", headers=_auth()).json()[
            "data"
        ]
        assert data["items"][0]["kind"] == "generating"
        assert data["items"][0]["text"] == "已流出"
        assert data["items"][0]["text_revision"] == 1
        assert data["items"][0]["thinking"] == ""
    finally:
        runtime.chat_turn_registry.unregister(session_id, "t-live")

    # live 不进投影缓存：turn 一结束，同一条投影回到空基线。
    after = client.get(f"/api/v1/chat/sessions/{session_id}/messages", headers=_auth()).json()[
        "data"
    ]
    assert after["items"][0]["text"] == ""
    assert after["items"][0]["text_revision"] == 0


# --- SSE：turn 生命周期在 broker 订阅者面前走完（真实 loop，无 key → 如实失败）---


class RunningTurnProxy:
    """把一个**不结束**的 turn 占进真登记表：路由层的 409 守卫测得到，且可释放。"""

    def __init__(self, runtime: Any, session_id: str, turn_id: str) -> None:
        from prophex_gateway.services.chat.turn_bus import RunningTurn

        self._runtime = runtime
        self._session_id = session_id
        self._turn_id = turn_id
        runtime.chat_turn_registry.register(session_id, RunningTurn(turn_id=turn_id))

    def release(self) -> None:
        self._runtime.chat_turn_registry.unregister(self._session_id, self._turn_id)


def test_turn_lifecycle_streams_to_a_broker_subscriber(client: TestClient, runtime: Any) -> None:
    """无 key 的真实路径：turn_start → error(api_key_missing) → turn_end failed。

    订阅**先于**启动（与路由同一顺序），生命周期事件一条不漏地到达订阅者。
    provider 在发请求前就如实失败——这是"测试环境不联网"能走到的最远端到端。"""
    session_id = _create_session(client)
    subscriber = runtime.chat_event_broker.subscribe(session_id)
    turn_id = runtime.chat_agent_loop.start_turn(
        session_id, content="你好", referenced_report_ids=[], language=None
    )
    events: list[dict[str, Any]] = []
    while True:
        item = subscriber.get(timeout=10)
        assert item is not None, "收到关闭哨兵但还没等到 turn_end"
        events.append(item.event.model_dump())
        if item.event.type == "turn_end":
            break
    types = [event["type"] for event in events]
    assert types[0] == "turn_start"
    assert "error" in types
    assert types[-1] == "turn_end"
    error = next(event for event in events if event["type"] == "error")
    assert error["code"] == "api_key_missing"
    turn_start = events[0]
    assert turn_start["turn_id"] == turn_id
    # 事件落库可投影：用户消息在；turn 失败没有 assistant/message。
    projection = client.get(f"/api/v1/chat/sessions/{session_id}/messages", headers=_auth()).json()[
        "data"
    ]
    kinds = [item["kind"] for item in projection["items"]]
    assert "user" in kinds
    assert "assistant" not in kinds


def _collect_async(gen: Any) -> list[str]:
    import asyncio

    async def _run() -> list[str]:
        return [chunk async for chunk in gen]

    return asyncio.run(_run())


def test_live_stream_reports_overflow_then_closes() -> None:
    broker = ChatEventBroker(max_queue_size=1)
    subscriber = broker.subscribe("chat_slow")
    broker.publish("chat_slow", ChatSseItem(seq=1, event=ChatTextDeltaSse(text="一")))
    broker.publish("chat_slow", ChatSseItem(seq=2, event=ChatTextDeltaSse(text="二")))
    # settings_service 为 None = 设置还没装配：流溢出的文案按缺省 zh-CN 兜底。
    runtime = type("RuntimeStub", (), {"chat_event_broker": broker, "settings_service": None})()

    chunks = _collect_async(live_stream(cast(Any, runtime), "chat_slow", subscriber))
    assert len(chunks) == 1
    assert "stream_overflow" in chunks[0]
    assert "text_delta" not in chunks[0]


# --- SSE：重放映射与 id 语义（纯函数级）---


def test_replay_items_map_persisted_events_to_sse(client: TestClient, runtime: Any) -> None:
    session_id = _create_session(client)
    store = runtime.chat_store
    store.append_event(session_id, "turn/start", {"turn_id": "t1", "model": "deepseek-flash"})
    store.append_event(
        session_id,
        "tool/call",
        {"call_id": "c1", "name": "get_kline_range", "arguments": "{}", "step": 1},
    )
    store.append_event(
        session_id,
        "tool/result",
        {
            "call_id": "c1",
            "content": "x",
            "is_error": False,
            "as_of": "10:00",
            "source": "market_store",
            "truncated": False,
        },
    )
    store.append_event(
        session_id, "user/message", {"message_id": "m1", "content": "不该出现在重放里"}
    )
    store.append_event(session_id, "turn/end", {"turn_id": "t1", "status": "completed"})

    items = replay_items(runtime, session_id, 0)
    types = [item.event.type for item in items]
    assert types == ["turn_start", "tool_start", "tool_result", "turn_end"], (
        "user/message 不进重放；其余按 seq 顺序"
    )
    assert [item.seq for item in items] == [1, 2, 3, 5], "每个重放项带落库 seq"
    tool_result = items[2].event
    assert tool_result.model_dump()["name"] == "get_kline_range", (
        "重放的 tool_result 名字从配对的 call 里取"
    )
    # after_seq 只重放其后。
    tail = replay_items(runtime, session_id, 3)
    assert [item.event.type for item in tail] == ["turn_end"]


def test_replay_items_map_compaction_and_error_events(client: TestClient, runtime: Any) -> None:
    session_id = _create_session(client)
    store = runtime.chat_store
    store.append_event(session_id, "compaction/summary", {"summary": "s", "shadowed_seqs": [1, 2]})
    store.append_event(session_id, "session/error", {"code": "boom", "message": "坏了"})

    items = replay_items(runtime, session_id, 0)
    assert [item.event.type for item in items] == ["compaction", "error"]
    assert items[0].event.model_dump() == {
        "type": "compaction",
        "summary_seq": items[0].seq,
        "shadowed_count": 2,
    }
    assert items[1].event.model_dump() == {
        "type": "error",
        "code": "boom",
        "message": "坏了",
        "recoverable": False,
    }


def test_format_sse_carries_seq_as_id_and_bare_deltas() -> None:
    turn_end = format_sse(ChatSseItem(seq=7, event=_turn_end("t1", "completed")))
    assert turn_end.startswith("id: 7\n"), "落库事件带 id=seq（续传去重的锚点）"
    assert '"turn_end"' in turn_end

    delta = format_sse(ChatSseItem(seq=None, event=ChatTextDeltaSse(text="你")))
    assert not delta.startswith("id:"), "delta 不带 id"


def _turn_end(turn_id: str, status: str) -> Any:
    from prophex_gateway.models.chat import ChatTurnEndSse

    return ChatTurnEndSse(turn_id=turn_id, status=status)  # type: ignore[arg-type]


def test_replay_then_live_stream_dedupes_and_unsubscribes() -> None:
    import queue
    from types import SimpleNamespace

    from prophex_gateway.models.chat import ChatTurnEndSse, ChatTurnStartSse
    from prophex_gateway.services.chat.session_store import ChatEventRecord

    class FakeStore:
        def list_events(self, session_id: str, *, after_seq: int = 0) -> list[ChatEventRecord]:
            assert after_seq == 0
            return [
                ChatEventRecord(
                    seq=2,
                    event_id="e2",
                    type="turn/start",
                    payload={"turn_id": "t-replay", "model": "deepseek-flash"},
                    created_at="now",
                )
            ]

    class FakeBroker:
        unsubscribed = False

        def unsubscribe(self, session_id: str, subscriber: object) -> None:
            self.unsubscribed = True

    broker = FakeBroker()
    runtime = SimpleNamespace(chat_store=FakeStore(), chat_event_broker=broker)
    subscriber: queue.Queue[ChatSubscriberItem] = queue.Queue()
    subscriber.put(ChatSseItem(seq=2, event=ChatTurnStartSse(turn_id="dup", model="m")))
    subscriber.put(ChatSseItem(seq=3, event=ChatTurnEndSse(turn_id="t-live", status="completed")))
    subscriber.put(None)

    chunks = _collect_async(replay_then_live_stream(cast(Any, runtime), "chat", subscriber, 0))

    assert len(chunks) == 2, "重放已覆盖的 seq 跳过；更新的实时事件继续发"
    assert "t-replay" in chunks[0]
    assert "t-live" in chunks[1]
    assert broker.unsubscribed is True, "生成器结束必须清理订阅"


def test_live_stream_ends_on_the_close_sentinel(client: TestClient) -> None:
    """`live_stream` 的有限性：哨兵（unsubscribe 的产物）终结流，且退出时清理订阅。"""
    from types import SimpleNamespace

    from prophex_gateway.services.chat.turn_bus import ChatEventBroker

    broker = ChatEventBroker()
    session_id = "chat_test"
    subscriber = broker.subscribe(session_id)
    subscriber.put(ChatSseItem(seq=None, event=ChatTextDeltaSse(text="片段")))
    subscriber.put(None)  # 关闭哨兵（unsubscribe 的产物）

    fake_runtime = cast(Any, SimpleNamespace(chat_event_broker=broker))
    chunks = _collect_async(live_stream(fake_runtime, session_id, subscriber))

    assert len(chunks) == 1
    assert '"text"' in chunks[0] and "片段" in chunks[0]
