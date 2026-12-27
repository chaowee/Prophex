"""Chat turn 的 SSE 发布与收口。

控制事件（工具、终态、容量）之前先 flush live 帧，保证正文不会排到它后面；
`turn/end` 是落库事件，SSE 带 `id:`=seq，落库失败时 seq=None。
"""

from __future__ import annotations

import sqlite3
from collections.abc import Mapping

from prophex_gateway.localization import provider_error_face, resolve_error_message
from prophex_gateway.models.chat import (
    ChatErrorSse,
    ChatSseEvent,
    ChatTextDeltaSse,
    ChatThinkingDeltaSse,
    ChatTurnEndSse,
    ChatTurnStatus,
)
from prophex_gateway.services.chat.live_stream import ChatLiveAttempt, ChatLiveFrame
from prophex_gateway.services.chat.provider import ChatProviderError
from prophex_gateway.services.chat.retry_policy import RECOVERABLE_PROVIDER_CODES
from prophex_gateway.services.chat.session_store import ChatSessionStore
from prophex_gateway.services.chat.turn_budget import TurnBudgetExceeded
from prophex_gateway.services.chat.turn_bus import ChatEventBroker, ChatSseItem
from prophex_gateway.services.chat.turn_writes import persist_error, persist_turn_end
from prophex_gateway.services.infra.clock import SYSTEM_CLOCK, Clock
from prophex_gateway.services.infra.log_service import LogService


class ChatTurnPublisher:
    def __init__(
        self,
        broker: ChatEventBroker,
        store: ChatSessionStore,
        *,
        clock: Clock = SYSTEM_CLOCK,
    ) -> None:
        self._broker = broker
        self._store = store
        self._clock = clock

    def live(self, session_id: str, frames: list[ChatLiveFrame]) -> None:
        for frame in frames:
            if frame.kind == "text":
                event: ChatSseEvent = ChatTextDeltaSse(text=frame.text, revision=frame.revision)
            else:
                event = ChatThinkingDeltaSse(text=frame.text, revision=frame.revision)
            self._broker.publish(session_id, ChatSseItem(seq=None, event=event))

    def control(
        self, session_id: str, seq: int | None, event: ChatSseEvent, live: ChatLiveAttempt
    ) -> None:
        self.live(session_id, live.take_due_frames(force=True))
        self._broker.publish(session_id, ChatSseItem(seq=seq, event=event))

    def finish(
        self,
        session_id: str,
        turn_id: str,
        status: ChatTurnStatus,
        error: Mapping[str, object] | None,
        live: ChatLiveAttempt,
    ) -> None:
        seq = persist_turn_end(self._store, session_id, turn_id, status, error, clock=self._clock)
        self.control(session_id, seq, ChatTurnEndSse(turn_id=turn_id, status=status), live)

    def fail(
        self,
        session_id: str,
        turn_id: str,
        *,
        code: str,
        message: str,
        stage: str,
        recoverable: bool,
        live: ChatLiveAttempt,
        message_key: str | None = None,
        message_params: Mapping[str, object] | None = None,
        fallback_message: str | None = None,
    ) -> None:
        """失败收口的三连：落 session/error（带语义面，投影读取时按语言重渲染）、
        广播 error、按 failed 收 turn。"""
        error_seq = persist_error(
            self._store,
            session_id,
            turn_id=turn_id,
            code=code,
            message=message,
            stage=stage,
            recoverable=recoverable,
            message_key=message_key,
            message_params=message_params,
            fallback_message=fallback_message,
        )
        self.control(
            session_id,
            error_seq,
            ChatErrorSse(code=code, message=message, recoverable=recoverable),
            live,
        )
        self.finish(session_id, turn_id, "failed", {"code": code, "message": message}, live)

    def handle_turn_failure(
        self,
        session_id: str,
        turn_id: str,
        exc: BaseException,
        *,
        language: str,
        live: ChatLiveAttempt,
        log_service: LogService | None = None,
    ) -> None:
        if isinstance(exc, TurnBudgetExceeded):
            message = resolve_error_message(exc.reason_key, language, **exc.reason_params)
            self.fail(
                session_id,
                turn_id,
                code="budget_exhausted",
                message=message,
                stage="budget",
                recoverable=False,
                live=live,
                message_key=exc.reason_key,
                message_params=exc.reason_params,
            )
            return
        if isinstance(exc, ChatProviderError):
            message = provider_error_face(
                code=exc.code,
                detail=exc.detail,
                message_key=exc.message_key,
                message_params=exc.message_params,
                language=language,
            )
            if log_service is not None and exc.detail:
                log_service.warning(
                    "gateway.chat", f"Turn {turn_id} provider error {exc.code}: {exc.detail}"
                )
            self.fail(
                session_id,
                turn_id,
                code=exc.code,
                message=message,
                stage="provider",
                recoverable=exc.code in RECOVERABLE_PROVIDER_CODES,
                live=live,
                message_key=exc.message_key,
                message_params=exc.message_params,
                fallback_message=None if exc.message_key is not None else (exc.detail or exc.code),
            )
            return
        if isinstance(exc, sqlite3.IntegrityError):
            message = resolve_error_message("chat_session_deleted", language)
            self.control(
                session_id,
                None,
                ChatErrorSse(code="session_deleted", message=message, recoverable=False),
                live,
            )
            self.finish(
                session_id,
                turn_id,
                "cancelled",
                {"code": "session_deleted", "message": message},
                live,
            )
            return
        if log_service is not None:
            log_service.error(
                "gateway.chat",
                f"Turn {turn_id} failed unexpectedly: {type(exc).__name__}: {exc}",
            )
        fallback = f"{type(exc).__name__}: {exc}"
        self.fail(
            session_id,
            turn_id,
            code="turn_failed",
            message=fallback,
            stage="agent_loop",
            recoverable=False,
            live=live,
            fallback_message=fallback,
        )
