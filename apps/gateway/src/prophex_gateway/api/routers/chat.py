"""Chat 会话与 SSE 路由。

SSE 形状：`data:` 行是 JSON、落库事件带 `id:` = seq（续传去重）、delta 不带 id；
每 15 秒一行 `: keep-alive` 注释防代理断流。断开不取消 turn——订阅者只是拿队列的
人，`unsubscribe` 是唯一的出口清理。重连用 `GET /stream?after_seq=`：先重放落库
事件（映射成 SSE 形状），再并入实时流，重放过的 seq 不重复发。
"""

from __future__ import annotations

import asyncio
from collections.abc import Callable

from fastapi import APIRouter, Depends, Query, Request
from fastapi.responses import Response, StreamingResponse

from prophex_gateway.api.deps import (
    get_chat_agent_loop,
    get_chat_attachments,
    get_chat_event_broker,
    get_chat_store,
    get_chat_turn_registry,
    get_output_language,
    get_settings_service,
    require_local_token,
)
from prophex_gateway.api.routers._chat_stream import live_stream, replay_then_live_stream
from prophex_gateway.api.routers._shared import raise_api_error
from prophex_gateway.contracts.generated import OutputLanguage
from prophex_gateway.error_codes import (
    CHAT_ATTACHMENT_FILE_MISSING,
    CHAT_ATTACHMENT_NOT_FOUND,
    CHAT_EVENT_FORMAT_UNSUPPORTED,
    CHAT_INVALID_CONTENT,
    CHAT_SESSION_NOT_FOUND,
    CHAT_TURN_ACTIVE,
    CHAT_TURN_NOT_FOUND,
    CHAT_TURN_NOT_LATEST,
    CHAT_TURN_NOT_RETRYABLE,
    GATEWAY_SHUTTING_DOWN,
)
from prophex_gateway.localization import resolve_error_message
from prophex_gateway.models.chat import (
    ChatAttachmentModel,
    ChatDeleteResponse,
    ChatMessageEditRequest,
    ChatMessagePostRequest,
    ChatMessagesResponse,
    ChatSessionCreateRequest,
    ChatSessionModel,
    ChatSessionPatchRequest,
    ChatStopResponse,
)
from prophex_gateway.models.common import DataEnvelope, ListEnvelope
from prophex_gateway.services.chat.agent_loop import ChatAgentLoop
from prophex_gateway.services.chat.attachments import (
    MAX_IMAGE_BYTES,
    AttachmentValidationError,
    ChatAttachmentFileMissingError,
    ChatAttachmentNotFoundError,
    ChatAttachmentService,
)
from prophex_gateway.services.chat.run_params import ChatModelUnavailableError
from prophex_gateway.services.chat.session_lifecycle import (
    ChatSessionValidationError,
    build_session_messages_view,
    create_or_reuse_session,
    delete_session_with_attachments,
    patch_session_fields,
)
from prophex_gateway.services.chat.session_store import (
    ChatEventFormatUnsupported,
    ChatEventUnknownType,
    ChatSessionStore,
    ChatTurnNotFoundError,
    ChatTurnNotLatestError,
    ChatTurnNotRetryableError,
)
from prophex_gateway.services.chat.turn_bus import (
    ChatEventBroker,
    ChatShuttingDownError,
    ChatTurnActiveError,
    ChatTurnRegistry,
)
from prophex_gateway.services.settings.settings_service import SettingsService

router = APIRouter(prefix="/api/v1", tags=["chat"], dependencies=[Depends(require_local_token)])

#: 上传原图时携带文件名的自定义头。CORS 允许清单与路由读取共用这一处，
#: 避免新增头时只改一端。
CHAT_ATTACHMENT_FILENAME_HEADER = "X-Prophex-Filename"


def _agent_loop(chat_agent_loop: ChatAgentLoop | None, language: OutputLanguage) -> ChatAgentLoop:
    """startup 之前 chat 不可用（缺设置源）：如实 503，不是悄悄崩。"""
    if chat_agent_loop is None:
        raise_api_error(
            503, "chat_unavailable", resolve_error_message("chat_unavailable", language)
        )
    return chat_agent_loop


def _with_active_flag(
    turn_registry: ChatTurnRegistry, session: ChatSessionModel
) -> ChatSessionModel:
    active = turn_registry.is_active(session.session_id)
    if session.has_active_turn == active:
        return session
    return session.model_copy(update={"has_active_turn": active})


def _session_or_404(
    store: ChatSessionStore,
    turn_registry: ChatTurnRegistry,
    session_id: str,
    language: OutputLanguage,
) -> ChatSessionModel:
    session = store.get_session(session_id)
    if session is None:
        raise_api_error(
            404, CHAT_SESSION_NOT_FOUND, resolve_error_message("chat_session_not_found", language)
        )
    return _with_active_flag(turn_registry, session)


def _assert_session_format(
    store: ChatSessionStore,
    session_id: str,
    language: OutputLanguage,
    *,
    message_key: str,
) -> None:
    try:
        store.assert_supported_format(session_id)
    except (ChatEventFormatUnsupported, ChatEventUnknownType) as exc:
        raise_api_error(
            409,
            CHAT_EVENT_FORMAT_UNSUPPORTED,
            resolve_error_message(message_key, language),
            cause=exc,
        )


def _launch_turn_sse(
    *,
    store: ChatSessionStore,
    turn_registry: ChatTurnRegistry,
    event_broker: ChatEventBroker,
    chat_agent_loop: ChatAgentLoop | None,
    session_id: str,
    language: OutputLanguage,
    launch: Callable[[ChatAgentLoop], str],
    not_found_key: str = "chat_turn_not_found_retry",
    not_latest_key: str = "chat_turn_not_latest_retry",
    not_retryable_key: str = "chat_turn_not_retryable",
) -> StreamingResponse:
    """订阅先于启动 turn，保证 `turn_start` 不遗漏；启动异常统一退订并翻译 HTTP 错误。"""
    _session_or_404(store, turn_registry, session_id, language)
    _assert_session_format(store, session_id, language, message_key="chat_event_format_unsupported")
    try:
        subscriber = event_broker.subscribe(session_id)
    except ChatShuttingDownError as exc:
        raise_api_error(
            503,
            GATEWAY_SHUTTING_DOWN,
            resolve_error_message("gateway_shutting_down", language),
            cause=exc,
        )
    try:
        turn_id = launch(_agent_loop(chat_agent_loop, language))
    except ChatShuttingDownError as exc:
        event_broker.unsubscribe(session_id, subscriber)
        raise_api_error(
            503,
            GATEWAY_SHUTTING_DOWN,
            resolve_error_message("gateway_shutting_down", language),
            cause=exc,
        )
    except AttachmentValidationError as exc:
        event_broker.unsubscribe(session_id, subscriber)
        raise_api_error(
            422, exc.code, resolve_error_message(exc.code, language, **exc.params), cause=exc
        )
    except ChatAttachmentNotFoundError as exc:
        event_broker.unsubscribe(session_id, subscriber)
        raise_api_error(
            422,
            CHAT_ATTACHMENT_NOT_FOUND,
            resolve_error_message("chat_attachment_mismatch", language),
            cause=exc,
        )
    except ChatModelUnavailableError as exc:
        event_broker.unsubscribe(session_id, subscriber)
        raise_api_error(
            409,
            "model_unavailable",
            resolve_error_message(
                exc.message_key or "model_unavailable",
                language,
                fallback=exc.detail,
                **exc.message_params,
            ),
            cause=exc,
        )
    except ChatTurnActiveError as exc:
        event_broker.unsubscribe(session_id, subscriber)
        active_turn_id = str(exc) or "-"
        raise_api_error(
            409,
            CHAT_TURN_ACTIVE,
            resolve_error_message("chat_turn_active", language, reason=active_turn_id),
            cause=exc,
            detail={"turn_id": active_turn_id, "status": "running"},
        )
    except ChatTurnNotFoundError as exc:
        event_broker.unsubscribe(session_id, subscriber)
        raise_api_error(
            404,
            CHAT_TURN_NOT_FOUND,
            resolve_error_message(not_found_key, language),
            cause=exc,
        )
    except ChatTurnNotLatestError as exc:
        event_broker.unsubscribe(session_id, subscriber)
        raise_api_error(
            409,
            CHAT_TURN_NOT_LATEST,
            resolve_error_message(not_latest_key, language),
            cause=exc,
        )
    except ChatTurnNotRetryableError as exc:
        event_broker.unsubscribe(session_id, subscriber)
        raise_api_error(
            409,
            CHAT_TURN_NOT_RETRYABLE,
            resolve_error_message(not_retryable_key, language),
            cause=exc,
        )
    except (ChatEventFormatUnsupported, ChatEventUnknownType) as exc:
        event_broker.unsubscribe(session_id, subscriber)
        raise_api_error(
            409,
            CHAT_EVENT_FORMAT_UNSUPPORTED,
            resolve_error_message("chat_event_format_unsupported_plain", language),
            cause=exc,
        )
    except KeyError as exc:
        event_broker.unsubscribe(session_id, subscriber)
        raise_api_error(
            404,
            CHAT_SESSION_NOT_FOUND,
            resolve_error_message("chat_session_not_found", language),
            cause=exc,
        )
    except BaseException:
        event_broker.unsubscribe(session_id, subscriber)
        raise
    return StreamingResponse(
        live_stream(
            event_broker,
            language,
            session_id,
            subscriber,
            stop_on_turn_id=turn_id,
        ),
        media_type="text/event-stream",
    )


@router.post("/chat/sessions", response_model=DataEnvelope[ChatSessionModel])
def create_chat_session(
    request: ChatSessionCreateRequest | None = None,
    chat_store: ChatSessionStore = Depends(get_chat_store),
    turn_registry: ChatTurnRegistry = Depends(get_chat_turn_registry),
    settings_service: SettingsService = Depends(get_settings_service),
    language: OutputLanguage = Depends(get_output_language),
) -> DataEnvelope[ChatSessionModel]:
    """创建会话：服务端生成 ID，或接受客户端预分配 ID（草稿页签首条消息）。"""
    try:
        session = create_or_reuse_session(
            chat_store,
            request or ChatSessionCreateRequest(),
            available_models=settings_service.chat_available_models(),
            default_model=settings_service.chat_default_model(),
        )
    except ChatSessionValidationError as exc:
        raise_api_error(
            422,
            exc.code,
            resolve_error_message(exc.message_key, language, **exc.params),
            cause=exc,
        )
    return DataEnvelope(data=_with_active_flag(turn_registry, session))


@router.get("/chat/sessions", response_model=ListEnvelope[ChatSessionModel])
def list_chat_sessions(
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    chat_store: ChatSessionStore = Depends(get_chat_store),
    turn_registry: ChatTurnRegistry = Depends(get_chat_turn_registry),
) -> ListEnvelope[ChatSessionModel]:
    sessions = [
        _with_active_flag(turn_registry, session)
        for session in chat_store.list_sessions(limit=limit, offset=offset)
    ]
    return ListEnvelope(items=sessions, total=chat_store.count_sessions())


@router.get("/chat/sessions/{session_id}", response_model=DataEnvelope[ChatSessionModel])
def get_chat_session(
    session_id: str,
    chat_store: ChatSessionStore = Depends(get_chat_store),
    turn_registry: ChatTurnRegistry = Depends(get_chat_turn_registry),
    language: OutputLanguage = Depends(get_output_language),
) -> DataEnvelope[ChatSessionModel]:
    """单会话读取：页签恢复只校验一个 ID，不为一粒标题拉整页消息/分页。"""
    return DataEnvelope(data=_session_or_404(chat_store, turn_registry, session_id, language))


@router.patch("/chat/sessions/{session_id}", response_model=DataEnvelope[ChatSessionModel])
def patch_chat_session(
    session_id: str,
    request: ChatSessionPatchRequest,
    chat_store: ChatSessionStore = Depends(get_chat_store),
    turn_registry: ChatTurnRegistry = Depends(get_chat_turn_registry),
    settings_service: SettingsService = Depends(get_settings_service),
    language: OutputLanguage = Depends(get_output_language),
) -> DataEnvelope[ChatSessionModel]:
    """PATCH 字段级语义：`model` 不能显式清空——会话必须有具体模型。改名给空串被拒。"""
    session = _session_or_404(chat_store, turn_registry, session_id, language)
    try:
        updated = patch_session_fields(
            chat_store,
            session,
            request,
            available_models=settings_service.chat_available_models(),
        )
    except ChatSessionValidationError as exc:
        raise_api_error(
            422,
            exc.code,
            resolve_error_message(exc.message_key, language, **exc.params),
            cause=exc,
        )
    return DataEnvelope(data=_with_active_flag(turn_registry, updated))


@router.delete("/chat/sessions/{session_id}", response_model=DataEnvelope[ChatDeleteResponse])
def delete_chat_session(
    session_id: str,
    chat_store: ChatSessionStore = Depends(get_chat_store),
    turn_registry: ChatTurnRegistry = Depends(get_chat_turn_registry),
    chat_attachments: ChatAttachmentService = Depends(get_chat_attachments),
    language: OutputLanguage = Depends(get_output_language),
) -> DataEnvelope[ChatDeleteResponse]:
    _session_or_404(chat_store, turn_registry, session_id, language)
    try:
        delete_session_with_attachments(
            chat_store,
            turn_registry,
            chat_attachments,
            session_id,
        )
    except ChatTurnActiveError as exc:
        raise_api_error(
            409,
            CHAT_TURN_ACTIVE,
            resolve_error_message("chat_turn_active_delete", language),
            cause=exc,
        )
    return DataEnvelope(data=ChatDeleteResponse(deleted=True))


@router.post(
    "/chat/sessions/{session_id}/attachments",
    response_model=DataEnvelope[ChatAttachmentModel],
    status_code=201,
)
async def upload_chat_attachment(
    session_id: str,
    request: Request,
    chat_store: ChatSessionStore = Depends(get_chat_store),
    turn_registry: ChatTurnRegistry = Depends(get_chat_turn_registry),
    chat_attachments: ChatAttachmentService = Depends(get_chat_attachments),
    language: OutputLanguage = Depends(get_output_language),
) -> DataEnvelope[ChatAttachmentModel]:
    """原图上传：body 是图片字节，文件名走 `X-Prophex-Filename`（可百分号编码）。"""
    await asyncio.to_thread(_session_or_404, chat_store, turn_registry, session_id, language)
    declared_length = request.headers.get("content-length")
    if (
        declared_length is not None
        and declared_length.isdigit()
        and int(declared_length) > MAX_IMAGE_BYTES
    ):
        raise_api_error(
            422,
            "image_too_large",
            resolve_error_message(
                "image_too_large", language, max_mb=MAX_IMAGE_BYTES // (1024 * 1024)
            ),
        )
    data = await request.body()
    try:
        attachment = await asyncio.to_thread(
            chat_attachments.create,
            session_id,
            data,
            request.headers.get(CHAT_ATTACHMENT_FILENAME_HEADER),
        )
    except AttachmentValidationError as exc:
        raise_api_error(422, exc.code, resolve_error_message(exc.code, language, **exc.params))
    return DataEnvelope(data=attachment)


@router.get("/chat/attachments/{attachment_id}", response_class=Response)
def get_chat_attachment(
    attachment_id: str,
    chat_attachments: ChatAttachmentService = Depends(get_chat_attachments),
    language: OutputLanguage = Depends(get_output_language),
) -> Response:
    try:
        attachment, data = chat_attachments.read(attachment_id)
    except ChatAttachmentNotFoundError as exc:
        raise_api_error(
            404,
            CHAT_ATTACHMENT_NOT_FOUND,
            resolve_error_message("chat_attachment_not_found", language),
            cause=exc,
        )
    except ChatAttachmentFileMissingError as exc:
        raise_api_error(
            410,
            CHAT_ATTACHMENT_FILE_MISSING,
            resolve_error_message("chat_attachment_file_missing", language),
            cause=exc,
        )
    return Response(
        content=data,
        media_type=attachment.mime,
        headers={
            "Cache-Control": "private, max-age=3600",
            "X-Content-Type-Options": "nosniff",
        },
    )


@router.get(
    "/chat/sessions/{session_id}/messages", response_model=DataEnvelope[ChatMessagesResponse]
)
def get_chat_messages(
    session_id: str,
    chat_store: ChatSessionStore = Depends(get_chat_store),
    turn_registry: ChatTurnRegistry = Depends(get_chat_turn_registry),
    chat_agent_loop: ChatAgentLoop | None = Depends(get_chat_agent_loop),
    language: OutputLanguage = Depends(get_output_language),
) -> DataEnvelope[ChatMessagesResponse]:
    session = _session_or_404(chat_store, turn_registry, session_id, language)
    try:
        projection = build_session_messages_view(
            chat_store,
            turn_registry,
            chat_agent_loop,
            session,
            language=language,
        )
    except (ChatEventFormatUnsupported, ChatEventUnknownType) as exc:
        raise_api_error(
            409,
            CHAT_EVENT_FORMAT_UNSUPPORTED,
            resolve_error_message("chat_event_format_newer", language),
            cause=exc,
        )
    return DataEnvelope(data=projection)


@router.post("/chat/sessions/{session_id}/messages")
def post_chat_message(
    session_id: str,
    request: ChatMessagePostRequest,
    chat_store: ChatSessionStore = Depends(get_chat_store),
    turn_registry: ChatTurnRegistry = Depends(get_chat_turn_registry),
    event_broker: ChatEventBroker = Depends(get_chat_event_broker),
    chat_agent_loop: ChatAgentLoop | None = Depends(get_chat_agent_loop),
    language: OutputLanguage = Depends(get_output_language),
) -> StreamingResponse:
    """发消息并返回 SSE。"""
    return _launch_turn_sse(
        store=chat_store,
        turn_registry=turn_registry,
        event_broker=event_broker,
        chat_agent_loop=chat_agent_loop,
        session_id=session_id,
        language=language,
        launch=lambda loop: loop.start_turn(
            session_id,
            content=request.content,
            referenced_report_ids=request.referenced_report_ids,
            language=request.language,
            attachment_ids=request.attachment_ids,
            workspace_symbol=request.workspace_symbol,
            workspace_timeframe=request.workspace_timeframe,
        ),
    )


@router.post("/chat/sessions/{session_id}/turns/{turn_id}/retry")
def retry_chat_turn(
    session_id: str,
    turn_id: str,
    chat_store: ChatSessionStore = Depends(get_chat_store),
    turn_registry: ChatTurnRegistry = Depends(get_chat_turn_registry),
    event_broker: ChatEventBroker = Depends(get_chat_event_broker),
    chat_agent_loop: ChatAgentLoop | None = Depends(get_chat_agent_loop),
    language: OutputLanguage = Depends(get_output_language),
) -> StreamingResponse:
    """重试/重新生成最后一条 turn：复用原用户消息与引用，不追加第二条 user/message。"""
    return _launch_turn_sse(
        store=chat_store,
        turn_registry=turn_registry,
        event_broker=event_broker,
        chat_agent_loop=chat_agent_loop,
        session_id=session_id,
        language=language,
        launch=lambda loop: loop.start_retry(session_id, turn_id),
        not_found_key="chat_turn_not_found_retry",
        not_latest_key="chat_turn_not_latest_retry",
        not_retryable_key="chat_turn_not_retryable",
    )


@router.post("/chat/sessions/{session_id}/turns/{turn_id}/edit")
def edit_chat_turn(
    session_id: str,
    turn_id: str,
    request: ChatMessageEditRequest,
    chat_store: ChatSessionStore = Depends(get_chat_store),
    turn_registry: ChatTurnRegistry = Depends(get_chat_turn_registry),
    event_broker: ChatEventBroker = Depends(get_chat_event_broker),
    chat_agent_loop: ChatAgentLoop | None = Depends(get_chat_agent_loop),
    language: OutputLanguage = Depends(get_output_language),
) -> StreamingResponse:
    """编辑最后一条用户消息并重发：引用沿用原消息，旧消息/旧回答被遮蔽。"""
    content = request.content.strip()
    if not content:
        raise_api_error(
            422, CHAT_INVALID_CONTENT, resolve_error_message("chat_invalid_content", language)
        )
    return _launch_turn_sse(
        store=chat_store,
        turn_registry=turn_registry,
        event_broker=event_broker,
        chat_agent_loop=chat_agent_loop,
        session_id=session_id,
        language=language,
        launch=lambda loop: loop.start_edit(
            session_id,
            turn_id,
            content=content,
            workspace_symbol=request.workspace_symbol,
            workspace_timeframe=request.workspace_timeframe,
        ),
        not_found_key="chat_turn_not_found_edit",
        not_latest_key="chat_turn_not_latest_edit",
        not_retryable_key="chat_turn_not_editable",
    )


@router.get("/chat/sessions/{session_id}/stream")
def stream_chat_session(
    session_id: str,
    after_seq: int = Query(default=0, ge=0),
    chat_store: ChatSessionStore = Depends(get_chat_store),
    turn_registry: ChatTurnRegistry = Depends(get_chat_turn_registry),
    event_broker: ChatEventBroker = Depends(get_chat_event_broker),
    language: OutputLanguage = Depends(get_output_language),
) -> StreamingResponse:
    _session_or_404(chat_store, turn_registry, session_id, language)
    _assert_session_format(
        chat_store, session_id, language, message_key="chat_event_format_newer_resume"
    )
    try:
        subscriber = event_broker.subscribe(session_id)
    except ChatShuttingDownError as exc:
        raise_api_error(
            503,
            GATEWAY_SHUTTING_DOWN,
            resolve_error_message("gateway_shutting_down", language),
            cause=exc,
        )
    running = turn_registry.get(session_id)
    initial_snapshot = running.live.snapshot() if running is not None else None
    return StreamingResponse(
        replay_then_live_stream(
            chat_store,
            turn_registry,
            event_broker,
            language,
            session_id,
            subscriber,
            after_seq,
            initial_snapshot=initial_snapshot,
        ),
        media_type="text/event-stream",
    )


@router.post("/chat/sessions/{session_id}/stop", response_model=DataEnvelope[ChatStopResponse])
def stop_chat_turn(
    session_id: str,
    chat_store: ChatSessionStore = Depends(get_chat_store),
    turn_registry: ChatTurnRegistry = Depends(get_chat_turn_registry),
    language: OutputLanguage = Depends(get_output_language),
) -> DataEnvelope[ChatStopResponse]:
    _session_or_404(chat_store, turn_registry, session_id, language)
    stopped = turn_registry.cancel(session_id)
    return DataEnvelope(data=ChatStopResponse(stopped=stopped))
