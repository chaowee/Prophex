"""Chat 会话生命周期编排：创建模型收敛、属性更新、带附件清理的删除与消息视图投影。

将跨 `ChatSessionStore`、`ChatAttachmentService`、`ChatTurnRegistry` 与 `ChatAgentLoop`
的多步协同留在服务层，使 HTTP 路由只负责参数解析与错误状态码翻译。
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

from prophex_gateway.models.chat import (
    ChatMessagesResponse,
    ChatSessionCreateRequest,
    ChatSessionModel,
    ChatSessionPatchRequest,
)
from prophex_gateway.models.model_ids import normalize_model_id
from prophex_gateway.services.chat.agent_loop import ChatAgentLoop
from prophex_gateway.services.chat.attachments import ChatAttachmentService
from prophex_gateway.services.chat.live_stream import attach_live_projection
from prophex_gateway.services.chat.session_store import ChatSessionStore
from prophex_gateway.services.chat.turn_bus import ChatTurnActiveError, ChatTurnRegistry


class ChatSessionValidationError(ValueError):
    """会话字段校验失败（路由统一翻成 422）。"""

    def __init__(
        self, code: str, message_key: str, *, params: dict[str, Any] | None = None
    ) -> None:
        super().__init__(code)
        self.code = code
        self.message_key = message_key
        self.params: dict[str, Any] = params or {}


def ensure_listed_chat_model(model: str, available_models: Sequence[str]) -> str:
    """规范化模型名并校验落在当前可用清单内。"""
    normalized = normalize_model_id(model)
    if normalized not in available_models:
        raise ChatSessionValidationError(
            "invalid_model",
            "chat_model_not_listed",
            params={"model": model},
        )
    return normalized


def create_or_reuse_session(
    store: ChatSessionStore,
    request: ChatSessionCreateRequest,
    *,
    available_models: Sequence[str],
    default_model: str,
) -> ChatSessionModel:
    """创建会话或幂等更新已有草稿会话参数。"""
    existing = store.get_session(request.session_id) if request.session_id is not None else None
    if request.model is not None:
        model = ensure_listed_chat_model(request.model, available_models)
    elif "model" in request.model_fields_set:
        model = ensure_listed_chat_model(default_model, available_models)
    elif existing is not None:
        model = existing.model
    else:
        model = ensure_listed_chat_model(default_model, available_models)
    if request.web_enabled is not None:
        web_enabled = request.web_enabled
    elif existing is not None:
        web_enabled = existing.web_enabled
    else:
        web_enabled = False
    return store.create_session(
        title=request.title,
        session_id=request.session_id,
        model=model,
        web_enabled=web_enabled,
        apply_existing="model" in request.model_fields_set or request.web_enabled is not None,
    )


def patch_session_fields(
    store: ChatSessionStore,
    session: ChatSessionModel,
    request: ChatSessionPatchRequest,
    *,
    available_models: Sequence[str],
) -> ChatSessionModel:
    """校验 PATCH 字段并持久化会话更新。"""
    updates: dict[str, object] = {}
    if "title" in request.model_fields_set:
        title = (request.title or "").strip()
        if not title:
            raise ChatSessionValidationError("invalid_title", "chat_invalid_title")
        updates["title"] = title
    if "model" in request.model_fields_set:
        if request.model is None:
            raise ChatSessionValidationError("invalid_model", "chat_model_required")
        updates["model"] = ensure_listed_chat_model(request.model, available_models)
    if "web_enabled" in request.model_fields_set and request.web_enabled is not None:
        updates["web_enabled"] = request.web_enabled
    return store.save_session(session.model_copy(update=updates))


def delete_session_with_attachments(
    store: ChatSessionStore,
    turn_registry: ChatTurnRegistry,
    attachments: ChatAttachmentService,
    session_id: str,
) -> None:
    """在无活跃 turn 前提下删除会话并清理不再被引用的附件文件。"""
    if turn_registry.get(session_id) is not None:
        raise ChatTurnActiveError(session_id)
    shas = attachments.session_shas(session_id)
    store.delete_session(session_id)
    attachments.remove_unreferenced(shas)


def build_session_messages_view(
    store: ChatSessionStore,
    turn_registry: ChatTurnRegistry,
    agent_loop: ChatAgentLoop | None,
    session: ChatSessionModel,
    *,
    language: str,
) -> ChatMessagesResponse:
    """装配完整会话消息视图：事件投影 + 实时流式片段 + 上下文用量。"""
    projection = store.project_ui_messages(session.session_id, language=language)
    running = turn_registry.get(session.session_id)
    if running is not None:
        projection = attach_live_projection(projection, running.live.snapshot())
    if agent_loop is not None:
        context = agent_loop.context_usage(session)
        if context is not None:
            projection = projection.model_copy(update={"context": context})
    return projection
