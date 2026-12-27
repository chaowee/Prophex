"""Chat 的 turn 生命周期：准入登记、残留 turn 收口、worker 线程调度与 SSE 广播收尾。

并发模型：worker 线程、逐块读、块间停止、内存 SSE broker；turn 与 HTTP
连接解耦，重连经 `after_seq` 重放。事件日志是唯一真源：每个 step 的 provider 输入
由 `step_runner` 从投影现算，loop 不自持历史副本——压缩、重启与审计天然一致。
"""

from __future__ import annotations

import sqlite3
import threading
from collections.abc import Callable
from uuid import uuid4

from prophex_gateway.localization import normalize_output_language, output_language_context
from prophex_gateway.models.chat import (
    ChatAttachmentModel,
    ChatContextUsage,
    ChatSessionModel,
    ChatTurnStartSse,
)
from prophex_gateway.services.chat.attachments import (
    ChatAttachmentService,
    load_attachments_for_turn,
)
from prophex_gateway.services.chat.context_usage import context_usage_for_session
from prophex_gateway.services.chat.contracts import (
    ChatCompactionStep,
    ChatReferenceLoader,
    ChatSettingsSource,
    ChatStreamClient,
    ChatSystemPromptSource,
    ChatToolExecutor,
    ToolRunBudget,
)
from prophex_gateway.services.chat.live_stream import ChatLiveAttempt
from prophex_gateway.services.chat.provider import ChatStreamCancelled
from prophex_gateway.services.chat.request_snapshot import (
    build_request_snapshot,
    compose_turn_system_prompt,
)
from prophex_gateway.services.chat.session_store import (
    ChatSessionStore,
    ChatTurnNotRetryableError,
)
from prophex_gateway.services.chat.step_runner import (
    TurnCancelled,
    TurnStepContext,
    run_turn_steps,
)
from prophex_gateway.services.chat.turn_budget import TurnBudget
from prophex_gateway.services.chat.turn_bus import (
    ChatEventBroker,
    ChatTurnActiveError,
    ChatTurnRegistry,
    RunningTurn,
)
from prophex_gateway.services.chat.turn_publisher import ChatTurnPublisher
from prophex_gateway.services.chat.turn_writes import append_user_turn_inputs
from prophex_gateway.services.infra.clock import SYSTEM_CLOCK, Clock
from prophex_gateway.services.infra.log_service import LogService


class ChatAgentLoop:
    def __init__(
        self,
        *,
        store: ChatSessionStore,
        registry: ChatTurnRegistry,
        broker: ChatEventBroker,
        chat_client: ChatStreamClient,
        tool_executor: ChatToolExecutor,
        compaction: ChatCompactionStep,
        settings_source: ChatSettingsSource,
        reference_loader: ChatReferenceLoader,
        prompt_source: ChatSystemPromptSource,
        log_service: LogService | None = None,
        live_factory: Callable[[str], ChatLiveAttempt] | None = None,
        turn_budget_factory: Callable[[], TurnBudget] | None = None,
        attachment_service: ChatAttachmentService | None = None,
        language_source: Callable[[], str] | None = None,
        clock: Clock = SYSTEM_CLOCK,
    ) -> None:
        self._store = store
        self._attachment_service = attachment_service
        self._registry = registry
        self._clock = clock
        self._publisher = ChatTurnPublisher(broker, store, clock=clock)
        self._chat_client = chat_client
        self._tool_executor = tool_executor
        self._compaction = compaction
        self._settings_source = settings_source
        self._reference_loader = reference_loader
        self._prompt_source = prompt_source
        self._log_service = log_service
        self._live_factory = live_factory
        self._turn_budget_factory = turn_budget_factory
        self._start_lock = threading.Lock()
        self._language_source = language_source

    def start_turn(
        self,
        session_id: str,
        *,
        content: str,
        referenced_report_ids: list[str],
        language: str | None,
        attachment_ids: list[str] | None = None,
        workspace_symbol: str | None = None,
        workspace_timeframe: str | None = None,
    ) -> str:
        """注册并起 worker 线程，返回 `turn_id`。"""
        session = self._store.get_session(session_id)
        if session is None:
            raise KeyError(session_id)
        with self._start_lock:
            return self._start_worker_locked(
                session,
                content=content,
                referenced_report_ids=list(referenced_report_ids),
                language=language,
                retry_of_turn_id=None,
                write_user_message=True,
                load_references=True,
                supersedes_message_id=None,
                attachment_ids=list(attachment_ids or []),
                workspace_symbol=workspace_symbol,
                workspace_timeframe=workspace_timeframe,
            )

    def start_retry(self, session_id: str, turn_id: str) -> str:
        """重试最后一条 turn：复用其用户消息与引用，不重复写 user/message。"""
        session = self._store.get_session(session_id)
        if session is None:
            raise KeyError(session_id)
        with self._start_lock:
            active = self._registry.get(session_id)
            if active is not None:
                raise ChatTurnActiveError(active.turn_id)
            source = self._store.retry_source(session_id, turn_id)
            return self._start_worker_locked(
                session,
                content=source.content,
                referenced_report_ids=source.referenced_report_ids,
                language=source.language,
                retry_of_turn_id=turn_id,
                write_user_message=False,
                load_references=False,
                supersedes_message_id=None,
                attachment_ids=source.attachment_ids,
                workspace_symbol=source.workspace_symbol,
                workspace_timeframe=source.workspace_timeframe,
            )

    def start_edit(
        self,
        session_id: str,
        turn_id: str,
        *,
        content: str,
        workspace_symbol: str | None = None,
        workspace_timeframe: str | None = None,
    ) -> str:
        """编辑最后一条用户消息并重发：旧消息由新消息的 `supersedes_message_id` 遮蔽。"""
        session = self._store.get_session(session_id)
        if session is None:
            raise KeyError(session_id)
        with self._start_lock:
            active = self._registry.get(session_id)
            if active is not None:
                raise ChatTurnActiveError(active.turn_id)
            source = self._store.retry_source(session_id, turn_id)
            if not source.message_id:
                raise ChatTurnNotRetryableError(turn_id)
            return self._start_worker_locked(
                session,
                content=content,
                referenced_report_ids=source.referenced_report_ids,
                language=source.language,
                retry_of_turn_id=turn_id,
                write_user_message=True,
                load_references=False,
                supersedes_message_id=source.message_id,
                attachment_ids=source.attachment_ids,
                workspace_symbol=workspace_symbol or source.workspace_symbol,
                workspace_timeframe=workspace_timeframe or source.workspace_timeframe,
            )

    def _start_worker_locked(
        self,
        session: ChatSessionModel,
        *,
        content: str,
        referenced_report_ids: list[str],
        language: str | None,
        retry_of_turn_id: str | None,
        write_user_message: bool,
        load_references: bool,
        supersedes_message_id: str | None,
        attachment_ids: list[str],
        workspace_symbol: str | None = None,
        workspace_timeframe: str | None = None,
    ) -> str:
        session_id = session.session_id
        active = self._registry.get(session_id)
        if active is not None:
            raise ChatTurnActiveError(active.turn_id)
        attachments: list[ChatAttachmentModel] = []
        if attachment_ids:
            params = self._settings_source.resolve_run_params(session.model)
            attachments = load_attachments_for_turn(
                self._attachment_service,
                session_id,
                attachment_ids,
                supports_vision=params.supports_vision,
            )
        try:
            stale = self._store.close_open_turn(session_id)
        except sqlite3.IntegrityError as exc:
            raise KeyError(session_id) from exc
        if stale is not None and self._log_service is not None:
            self._log_service.warning(
                "gateway.chat",
                f"Closed stale turn {stale} for session {session_id} before starting a new turn",
            )
        running = RunningTurn(
            turn_id=f"turn_{uuid4().hex[:12]}",
            workspace_symbol=workspace_symbol,
            workspace_timeframe=workspace_timeframe,
        )
        if self._live_factory is not None:
            running.live = self._live_factory(running.turn_id)
        self._registry.register(session_id, running)
        thread = threading.Thread(
            target=self._run_turn,
            args=(
                session,
                running,
                content,
                list(referenced_report_ids),
                language,
                retry_of_turn_id,
                write_user_message,
                load_references,
                supersedes_message_id,
                attachments,
            ),
            name=f"chat-turn-{running.turn_id}",
            daemon=True,
        )
        running.thread = thread
        try:
            thread.start()
        except Exception:
            self._registry.unregister(session_id, running.turn_id)
            raise
        return running.turn_id

    def _run_turn(
        self,
        session: ChatSessionModel,
        running: RunningTurn,
        content: str,
        referenced_report_ids: list[str],
        language: str | None,
        retry_of_turn_id: str | None = None,
        write_user_message: bool = True,
        load_references: bool = True,
        supersedes_message_id: str | None = None,
        attachments: list[ChatAttachmentModel] | None = None,
    ) -> None:
        with output_language_context(self._language()):
            self._run_turn_inner(
                session,
                running,
                content,
                referenced_report_ids,
                language,
                retry_of_turn_id,
                write_user_message,
                load_references,
                supersedes_message_id,
                attachments,
            )

    def _run_turn_inner(
        self,
        session: ChatSessionModel,
        running: RunningTurn,
        content: str,
        referenced_report_ids: list[str],
        language: str | None,
        retry_of_turn_id: str | None = None,
        write_user_message: bool = True,
        load_references: bool = True,
        supersedes_message_id: str | None = None,
        attachments: list[ChatAttachmentModel] | None = None,
    ) -> None:
        session_id = session.session_id
        turn_id = running.turn_id
        budget = ToolRunBudget(turn_question=content)
        turn_budget = (self._turn_budget_factory or TurnBudget)()
        try:
            params = self._settings_source.resolve_run_params(session.model)
            turn_start_payload: dict[str, object] = {
                "turn_id": turn_id,
                "model": params.model,
                "web_enabled": session.web_enabled,
                "started_at": self._clock.now_iso(),
            }
            if retry_of_turn_id is not None:
                turn_start_payload["retry_of_turn_id"] = retry_of_turn_id
            if running.workspace_symbol is not None:
                turn_start_payload["workspace_symbol"] = running.workspace_symbol
            if running.workspace_timeframe is not None:
                turn_start_payload["workspace_timeframe"] = running.workspace_timeframe
            turn_prompt = compose_turn_system_prompt(
                self._prompt_source.system_prompt(
                    web_enabled=session.web_enabled, language=self._language()
                ),
                language=self._language(),
                workspace_symbol=running.workspace_symbol,
                workspace_timeframe=running.workspace_timeframe,
            )
            turn_start_payload["request"] = build_request_snapshot(
                prompt=turn_prompt,
                tools=self._tool_executor.tool_schemas(web_enabled=session.web_enabled),
                params=params,
                web_enabled=session.web_enabled,
            )
            turn_start_seq = self._store.append_event(session_id, "turn/start", turn_start_payload)
            self._publisher.control(
                session_id,
                turn_start_seq,
                ChatTurnStartSse(turn_id=turn_id, model=params.model),
                running.live,
            )
            if write_user_message:
                append_user_turn_inputs(
                    self._store,
                    session_id,
                    content=content,
                    referenced_report_ids=referenced_report_ids,
                    language=language,
                    supersedes_message_id=supersedes_message_id,
                    attachments=attachments,
                    attachment_service=self._attachment_service,
                    reference_loader=self._reference_loader,
                    load_references=load_references,
                    clock=self._clock,
                )
            run_turn_steps(
                TurnStepContext(
                    store=self._store,
                    publisher=self._publisher,
                    chat_client=self._chat_client,
                    tool_executor=self._tool_executor,
                    compaction=self._compaction,
                    prompt_source=self._prompt_source,
                    session_id=session_id,
                    turn_id=turn_id,
                    web_enabled=session.web_enabled,
                    params=params,
                    cancel_event=running.cancel_event,
                    budget=budget,
                    live=running.live,
                    turn_budget=turn_budget,
                    language_fn=self._language,
                    workspace_symbol=running.workspace_symbol,
                    workspace_timeframe=running.workspace_timeframe,
                    clock=self._clock,
                )
            )
        except (ChatStreamCancelled, TurnCancelled):
            self._publisher.finish(session_id, turn_id, "cancelled", None, running.live)
        except Exception as exc:
            self._publisher.handle_turn_failure(
                session_id,
                turn_id,
                exc,
                language=self._language(),
                live=running.live,
                log_service=self._log_service,
            )
        finally:
            self._registry.unregister(session_id, turn_id)

    def context_usage(self, session: ChatSessionModel) -> ChatContextUsage | None:
        return context_usage_for_session(
            store=self._store,
            session=session,
            settings_source=self._settings_source,
            prompt_source=self._prompt_source,
            tool_executor=self._tool_executor,
            language=self._language(),
        )

    def _language(self) -> str:
        """当前设置的语言；没装配 language_source（窄用例）时按缺省 zh-CN。"""
        return normalize_output_language(self._language_source() if self._language_source else None)
