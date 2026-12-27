"""Chat turn 的事件日志写入。

这里只把事实写进 `chat_events`，不发布 SSE、不决定 turn 状态；agent_loop 保留
编排、广播与终态。拆开的原因是 live 流的合并/基线逻辑让 loop 变长，而这三段写入
本来就是一个独立职责。
"""

from __future__ import annotations

import contextlib
import sqlite3
from collections.abc import Callable, Mapping
from uuid import uuid4

from prophex_gateway.models.chat import ChatAttachmentModel, ChatToolCallPlan, ChatTurnStatus
from prophex_gateway.services.chat.attachments import ChatAttachmentService
from prophex_gateway.services.chat.contracts import ChatReferenceLoader
from prophex_gateway.services.chat.provider import ChatStreamResult
from prophex_gateway.services.chat.session_store import ChatSessionStore
from prophex_gateway.services.chat.turn_recovery import append_interrupted_tool_results
from prophex_gateway.services.infra.clock import SYSTEM_CLOCK, Clock


def append_user_turn_inputs(
    store: ChatSessionStore,
    session_id: str,
    *,
    content: str,
    referenced_report_ids: list[str],
    language: str | None,
    supersedes_message_id: str | None,
    attachments: list[ChatAttachmentModel] | None,
    attachment_service: ChatAttachmentService | None,
    reference_loader: ChatReferenceLoader,
    load_references: bool,
    clock: Clock = SYSTEM_CLOCK,
) -> None:
    """落用户消息、绑定图片附件、按需装载首次引用的报告快照。"""
    _, message_id = store.append_user_message(
        session_id,
        content=content,
        referenced_report_ids=referenced_report_ids,
        language=language,
        supersedes_message_id=supersedes_message_id,
        attachments=attachments,
    )
    if attachments and attachment_service is not None:
        attachment_service.mark_message(
            session_id,
            [attachment.attachment_id for attachment in attachments],
            message_id,
        )
    if load_references:
        for report_id in referenced_report_ids:
            payload = reference_loader.load_reference(report_id)
            payload["loaded_at"] = clock.now_iso()
            store.append_event(session_id, "reference/report", payload)


def append_step_end(
    store: ChatSessionStore,
    session_id: str,
    turn_id: str,
    step_number: int,
    status: str,
    *,
    attempts: int = 1,
    retry_codes: list[str] | None = None,
) -> None:
    """写本步 `step/end`；会话已在中途被删时静默跳过外键拒绝。"""
    payload: dict[str, object] = {
        "turn_id": turn_id,
        "step": step_number,
        "status": status,
    }
    if attempts > 1:
        payload["attempts"] = attempts
        payload["retry_codes"] = list(retry_codes or [])
    with contextlib.suppress(sqlite3.IntegrityError):
        store.append_event(session_id, "step/end", payload)


def persist_step_assistant(
    store: ChatSessionStore,
    session_id: str,
    turn_id: str,
    step: int,
    result: ChatStreamResult,
    calls: list[ChatToolCallPlan],
    *,
    clock: Clock = SYSTEM_CLOCK,
) -> None:
    """落一条 `assistant/step`：中间步骤的正文/思考/usage/调用 id（工具参数仍在 tool/call）。"""
    store.append_event(
        session_id,
        "assistant/step",
        {
            "turn_id": turn_id,
            "step": step,
            "text": result.text,
            "thinking": result.thinking,
            "finish_reason": result.finish_reason,
            "usage": result.usage,
            "tool_call_ids": [call.call_id for call in calls],
            # 让“crash 时还没写 tool/call”的调用也能重建 name/args。
            "tool_calls": [
                {"call_id": call.call_id, "name": call.name, "arguments": call.arguments}
                for call in calls
            ],
            "created_at": clock.now_iso(),
        },
    )


def persist_answer(
    store: ChatSessionStore,
    session_id: str,
    turn_id: str,
    result: ChatStreamResult,
    *,
    before_turn_end: Callable[[], None],
) -> None:
    """落完成的回答：思考（若有）+ `assistant/message`，然后让调用方写本步 `step/end`。

    顺序是契约：`step/end` 要排在本步 assistant/message 之后、`turn/end` 之前。"""
    if result.thinking:
        store.append_event(
            session_id, "assistant/thinking", {"turn_id": turn_id, "text": result.thinking}
        )
    store.append_event(
        session_id,
        "assistant/message",
        {
            "turn_id": turn_id,
            "message_id": f"msg_{uuid4().hex[:12]}",
            "text": result.text,
            "finish_reason": result.finish_reason,
            "usage": result.usage,
        },
    )
    before_turn_end()


def persist_partial(
    store: ChatSessionStore,
    session_id: str,
    turn_id: str,
    text: str,
    thinking: str,
    *,
    finish_reason: str,
) -> None:
    """停止/失败时把已流出的正文落成 partial assistant，重开仍可见。

    这是设计 §5.2 的“已流出的正文保留，不补写”：它不是完成的回答，事件带
    `partial=true` 与真实的 finish_reason，模型历史也看得到用户当时已经看过的内容。
    """
    if not text and not thinking:
        return
    try:
        if thinking:
            store.append_event(
                session_id, "assistant/thinking", {"turn_id": turn_id, "text": thinking}
            )
        store.append_event(
            session_id,
            "assistant/message",
            {
                "turn_id": turn_id,
                "message_id": f"msg_{uuid4().hex[:12]}",
                "text": text,
                "finish_reason": finish_reason,
                "partial": True,
            },
        )
    except sqlite3.IntegrityError:
        # 会话已被删：没有历史可写，终止事件由 _finish_turn 兜底广播。
        return


def persist_turn_end(
    store: ChatSessionStore,
    session_id: str,
    turn_id: str,
    status: ChatTurnStatus,
    error: Mapping[str, object] | None,
    *,
    clock: Clock = SYSTEM_CLOCK,
) -> int | None:
    """收口：先补悬空工具结果，再写 `turn/end`；会话已删时返回 None 让调用方只广播。"""
    append_interrupted_tool_results(store, session_id, turn_id, clock=clock)
    try:
        return store.append_event(
            session_id,
            "turn/end",
            {"turn_id": turn_id, "status": status, "error": error},
        )
    except sqlite3.IntegrityError:
        return None


def persist_error(
    store: ChatSessionStore,
    session_id: str,
    *,
    turn_id: str,
    code: str,
    message: str,
    stage: str,
    recoverable: bool,
    message_key: str | None = None,
    message_params: Mapping[str, object] | None = None,
    fallback_message: str | None = None,
) -> int | None:
    """失败原因落库（session/error）；会话已删时返回 None，仍由调用方广播 SSE。

    `message` 是写入时刻按语言合成的句子（进 SSE）；事件同时带语义面
    （`message_key`/`message_params`）或稳定面（`fallback_message`，provider 原话等
    无键错误），投影读取时按当前语言重新渲染，语言切换后历史不残留旧语言的句子。"""
    payload: dict[str, object] = {
        "turn_id": turn_id,
        "code": code,
        "message": message,
        "stage": stage,
        "recoverable": recoverable,
    }
    if message_key is not None:
        payload["message_key"] = message_key
    if message_params:
        payload["message_params"] = dict(message_params)
    if fallback_message is not None:
        payload["fallback_message"] = fallback_message
    try:
        return store.append_event(session_id, "session/error", payload)
    except sqlite3.IntegrityError:
        return None
