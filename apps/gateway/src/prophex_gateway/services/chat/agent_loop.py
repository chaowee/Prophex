"""Chat 的 turn 生命周期：worker 线程、step 循环、SSE 广播与停止。
并发模型：worker 线程、逐块读、块间停止、内存 SSE broker；turn 与 HTTP
连接解耦，重连经 `after_seq` 重放。事件日志是唯一真源：每个 step 的 provider 输入
从投影现算，loop 不自持历史副本——压缩、重启与审计天然一致。
"""

from __future__ import annotations

import json
import sqlite3
import threading
from collections.abc import Callable
from uuid import uuid4

from prophex_gateway._utils import utc_now_iso
from prophex_gateway.localization import (
    normalize_output_language,
    resolve_error_message,
)
from prophex_gateway.models.chat import (
    ChatAttachmentModel,
    ChatContextUsage,
    ChatNoticeSse,
    ChatRunParams,
    ChatSessionModel,
    ChatStepNoticeSse,
    ChatTurnStartSse,
)
from prophex_gateway.services.chat.attachments import (
    ChatAttachmentService,
    load_attachments_for_turn,
)
from prophex_gateway.services.chat.compaction import estimate_text_tokens
from prophex_gateway.services.chat.context_usage import (
    context_sse_for_params,
    context_usage_for_session,
)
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
from prophex_gateway.services.chat.provider import (
    ChatProviderError,
    ChatStreamCancelled,
    ChatStreamResult,
)
from prophex_gateway.services.chat.repeat_guard import record_repeated_calls
from prophex_gateway.services.chat.request_snapshot import (
    build_request_snapshot,
    compose_turn_system_prompt,
)
from prophex_gateway.services.chat.retry_policy import (
    RETRYABLE_PROVIDER_CODES,
    next_retry,
)
from prophex_gateway.services.chat.session_store import (
    ChatSessionStore,
    ChatTurnNotRetryableError,
)
from prophex_gateway.services.chat.tool_step import run_tool_step
from prophex_gateway.services.chat.turn_budget import TurnBudget, TurnBudgetExceeded
from prophex_gateway.services.chat.turn_bus import (
    ChatEventBroker,
    ChatTurnActiveError,
    ChatTurnRegistry,
    RunningTurn,
)
from prophex_gateway.services.chat.turn_publisher import ChatTurnPublisher
from prophex_gateway.services.chat.turn_writes import (
    append_step_end,
    append_user_turn_inputs,
    persist_answer,
    persist_partial,
    persist_step_assistant,
)
from prophex_gateway.services.infra.log_service import LogService

#: 第 8 步发一次软提示（不阻断、不落库；设计 §5.1）。
_STEP_NOTICE_AT = 8


class _TurnCancelled(Exception):
    """turn 在 step 边界被停止：内部信号，翻成 `turn/end cancelled`。"""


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
    ) -> None:
        self._store = store
        self._attachment_service = attachment_service
        self._registry = registry
        self._publisher = ChatTurnPublisher(broker, store)
        self._chat_client = chat_client
        self._tool_executor = tool_executor
        self._compaction = compaction
        self._settings_source = settings_source
        self._reference_loader = reference_loader
        self._prompt_source = prompt_source
        self._log_service = log_service
        #: 测试注入假时钟/小上限用；生产走 `TurnBudget` 默认值。
        self._live_factory = live_factory
        self._turn_budget_factory = turn_budget_factory
        # 登记 + 收口数据库里的未闭合 turn 必须原子：不能把别的线程正在跑的 turn 收掉。
        self._start_lock = threading.Lock()
        # system prompt 的语言面随 `system.language` 走：每次调用时现读设置，
        # 保存语言后新 turn 即换面（构造时快照会让改语言要重启才生效）。
        self._language_source = language_source

    # --- 对外入口 ---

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
        """注册并起 worker 线程，返回 `turn_id`。

        会话不存在抛 `KeyError`（路由层 404）；已有 active turn 抛 `ChatTurnActiveError`
        （路由层 409）；附件归属/数量/视觉能力不符抛 `AttachmentValidationError`（422）。
        事件从 worker 线程写：本方法只做登记，不做 IO。"""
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
        """重试/重新生成最后一条 turn：复用其用户消息与引用，不重复写 user/message。

        只允许最后一条 turn（旧 turn 之后已有新问题，重试会打乱历史顺序）；解析在
        `ChatSessionStore.retry_source`，这里只负责单写者登记与起线程。错误由路由层
        翻译成 404/409。"""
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
        """编辑最后一条用户消息并重发：复用引用/语言，旧消息由新消息的
        `supersedes_message_id` 遮蔽；旧回答/工具轨迹仍按 `retry_of_turn_id` 遮蔽。"""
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
        """调用方必须持有 `_start_lock`：active 检查 + 收口 + 登记是一段原子操作。"""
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
        # worker 线程异常死亡会留下未闭合 turn；下次 start 先收口，DB 才不会永远
        # 投影出「生成中」。启动时的全库扫描是同一语义的兜底。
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

    # --- worker 线程 ---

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
                "started_at": utc_now_iso(),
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
                )
            self._step_loop(
                session_id,
                turn_id,
                session.web_enabled,
                params,
                running.cancel_event,
                budget,
                running.live,
                turn_budget,
                running.workspace_symbol,
                running.workspace_timeframe,
            )
        except (ChatStreamCancelled, _TurnCancelled):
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

    def _step_loop(
        self,
        session_id: str,
        turn_id: str,
        web_enabled: bool,
        params: ChatRunParams,
        cancel_event: threading.Event,
        budget: ToolRunBudget,
        live: ChatLiveAttempt,
        turn_budget: TurnBudget,
        workspace_symbol: str | None = None,
        workspace_timeframe: str | None = None,
    ) -> None:
        step = 0
        repeat_state: dict[str, object] = {"last": None, "count": 0}
        next_loop_notice: str | None = None
        step_attempts_by_step: dict[int, int] = {}
        step_retries_by_step: dict[int, list[str]] = {}
        while True:
            if cancel_event.is_set():
                raise _TurnCancelled()
            turn_budget.take_step()
            step += 1
            if step > 1:
                live.start_step()
            step_attempts_by_step[step] = 1
            step_retries_by_step[step] = []
            step_start_payload: dict[str, object] = {
                "turn_id": turn_id,
                "step": step,
                "started_at": utc_now_iso(),
            }
            if next_loop_notice is not None:
                step_start_payload["loop_notice"] = next_loop_notice
                next_loop_notice = None
            self._store.append_event(session_id, "step/start", step_start_payload)
            step_status = "ok"
            step_end_written = False

            def finish_step(status: str, step_number: int = step) -> None:
                nonlocal step_end_written
                if step_end_written:
                    return
                step_end_written = True
                append_step_end(
                    self._store,
                    session_id,
                    turn_id,
                    step_number,
                    status,
                    attempts=step_attempts_by_step.get(step_number, 1),
                    retry_codes=step_retries_by_step.get(step_number),
                )

            try:
                if step == _STEP_NOTICE_AT:
                    self._publisher.control(session_id, None, ChatStepNoticeSse(step=step), live)
                tools = self._tool_executor.tool_schemas(web_enabled=web_enabled)
                extra_input_tokens = estimate_text_tokens(json.dumps(tools, ensure_ascii=False))
                base_messages: list[dict[str, object]] = [
                    {
                        "role": "system",
                        "content": compose_turn_system_prompt(
                            self._prompt_source.system_prompt(
                                web_enabled=web_enabled, language=self._language()
                            ),
                            language=self._language(),
                            workspace_symbol=workspace_symbol,
                            workspace_timeframe=workspace_timeframe,
                        ),
                    }
                ]
                base_messages.extend(
                    self._store.project_model_history(
                        session_id,
                        supports_vision=params.supports_vision,
                        thinking_enabled=params.thinking_enabled,
                    )
                )
                messages, compaction_sse = self._compaction.prepare_messages(
                    session_id,
                    base_messages,
                    model=params.model,
                    reserved_output_tokens=params.max_tokens,
                    web_enabled=web_enabled,
                    extra_input_tokens=extra_input_tokens,
                    should_stop=cancel_event.is_set,
                    language=self._language(),
                    thinking_enabled=params.thinking_enabled,
                )
                # 摘要期间点了停止：不要再发一次 provider 请求。
                if cancel_event.is_set():
                    step_status = "cancelled"
                    raise _TurnCancelled()
                if compaction_sse is not None:
                    # 落库事件带自己的 seq，实时与重放同一形状。
                    self._publisher.control(
                        session_id, compaction_sse.summary_seq, compaction_sse, live
                    )
                thinking_chunks: list[str] = []
                text_chunks: list[str] = []

                def on_thinking(text: str, chunks: list[str] = thinking_chunks) -> None:
                    chunks.append(text)
                    live.append_thinking(text)
                    self._publisher.live(session_id, live.take_due_frames())

                def on_text(text: str, chunks: list[str] = text_chunks) -> None:
                    chunks.append(text)
                    live.append_text(text)
                    self._publisher.live(session_id, live.take_due_frames())

                while True:
                    try:
                        result = self._chat_client.stream_chat(
                            base_url=params.base_url,
                            api_key=params.api_key,
                            model=params.model,
                            messages=messages,
                            tools=tools,
                            max_tokens=params.max_tokens,
                            thinking_enabled=params.thinking_enabled,
                            reasoning_effort=params.reasoning_effort,
                            stream_idle_timeout_seconds=params.stream_idle_timeout_seconds,
                            should_stop=cancel_event.is_set,
                            on_thinking_delta=on_thinking,
                            on_text_delta=on_text,
                        )
                        break
                    except ChatStreamCancelled:
                        # 用户停止：已流出的正文是真实发生过的内容，落成 partial，重开仍可见。
                        step_status = "cancelled"
                        persist_partial(
                            self._store,
                            session_id,
                            turn_id,
                            "".join(text_chunks),
                            "".join(thinking_chunks),
                            finish_reason="cancelled",
                        )
                        raise
                    except ChatProviderError as exc:
                        retry = None
                        # 只有首 token 之前才自动重试：已经流出的正文不能重放一遍。
                        if (
                            not text_chunks
                            and not thinking_chunks
                            and exc.code in RETRYABLE_PROVIDER_CODES
                        ):
                            retry = next_retry(len(step_retries_by_step[step]))
                        if retry is None:
                            step_status = "failed"
                            persist_partial(
                                self._store,
                                session_id,
                                turn_id,
                                "".join(text_chunks),
                                "".join(thinking_chunks),
                                finish_reason="failed",
                            )
                            raise
                        step_retries_by_step[step].append(exc.code)
                        step_attempts_by_step[step] += 1
                        self._publisher.control(
                            session_id,
                            None,
                            ChatNoticeSse(
                                kind="retry",
                                message=resolve_error_message(
                                    "chat_upstream_retrying",
                                    self._language(),
                                    attempt=retry.attempt,
                                ),
                            ),
                            live,
                        )
                        if cancel_event.wait(retry.delay_seconds):
                            step_status = "cancelled"
                            raise _TurnCancelled() from None
                if cancel_event.is_set():
                    # 停止旗标与流结束擦肩而过：按取消收尾，不用这次完整结果冒充完成。
                    step_status = "cancelled"
                    persist_partial(
                        self._store,
                        session_id,
                        turn_id,
                        "".join(text_chunks) or result.text,
                        "".join(thinking_chunks) or result.thinking,
                        finish_reason="cancelled",
                    )
                    raise _TurnCancelled()
                # max_tokens 截断时 tool_call 的参数可能只写了一半：不执行，按截断回答收尾。
                calls = [] if result.finish_reason == "length" else result.tool_calls
                if calls:
                    turn_budget.take_tool_calls(len(calls))
                    notice = record_repeated_calls(repeat_state, calls)
                    if notice is not None:
                        next_loop_notice = notice.model_text
                        # SSE 面按语言表渲染：模型面是固定中文，用户面不能跟着是中文。
                        self._publisher.control(
                            session_id,
                            None,
                            ChatNoticeSse(
                                kind="repeat_tool",
                                message=resolve_error_message(
                                    "chat_repeat_tool",
                                    self._language(),
                                    tool=notice.tool_name,
                                    count=notice.count,
                                ),
                            ),
                            live,
                        )
                    # 工具步骤的 assistant 正文与 usage 必须落库：模型历史里的
                    # tool_calls 消息要带上模型当步说过的话，不能只剩调用形状。
                    persist_step_assistant(self._store, session_id, turn_id, step, result, calls)
                    self._publish_context(
                        session_id,
                        params,
                        web_enabled=web_enabled,
                        live=live,
                        workspace_symbol=workspace_symbol,
                        workspace_timeframe=workspace_timeframe,
                    )
                    run_tool_step(
                        store=self._store,
                        executor=self._tool_executor,
                        session_id=session_id,
                        calls=calls,
                        step=step,
                        web_enabled=web_enabled,
                        budget=budget,
                        should_stop=cancel_event.is_set,
                        publish=lambda seq, event: self._publisher.control(
                            session_id, seq, event, live
                        ),
                    )
                    finish_step("ok")
                    continue
                self._finish_answer(
                    session_id,
                    turn_id,
                    result,
                    params=params,
                    web_enabled=web_enabled,
                    before_turn_end=lambda: finish_step("ok"),
                    live=live,
                    workspace_symbol=workspace_symbol,
                    workspace_timeframe=workspace_timeframe,
                )
                return
            except _TurnCancelled:
                step_status = "cancelled"
                raise
            except ChatStreamCancelled:
                step_status = "cancelled"
                raise
            except ChatProviderError:
                step_status = "failed"
                raise
            except TurnBudgetExceeded:
                # 预算在本步工具调用处超限：本步正文已流给用户，照"停止/失败"同一口径
                # 落 partial，否则刷新后这段话蒸发、模型历史里也没有。
                step_status = "failed"
                persist_partial(
                    self._store,
                    session_id,
                    turn_id,
                    "".join(text_chunks),
                    "".join(thinking_chunks),
                    finish_reason=result.finish_reason or "failed",
                )
                raise
            except Exception:
                step_status = "failed"
                raise
            finally:
                finish_step(step_status)

    def _finish_answer(
        self,
        session_id: str,
        turn_id: str,
        result: ChatStreamResult,
        *,
        params: ChatRunParams,
        web_enabled: bool,
        before_turn_end: Callable[[], None],
        live: ChatLiveAttempt,
        workspace_symbol: str | None = None,
        workspace_timeframe: str | None = None,
    ) -> None:
        persist_answer(self._store, session_id, turn_id, result, before_turn_end=before_turn_end)
        self._publish_context(
            session_id,
            params,
            web_enabled=web_enabled,
            live=live,
            workspace_symbol=workspace_symbol,
            workspace_timeframe=workspace_timeframe,
        )
        self._publisher.finish(session_id, turn_id, "completed", None, live)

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

    def _publish_context(
        self,
        session_id: str,
        params: ChatRunParams,
        *,
        web_enabled: bool,
        live: ChatLiveAttempt,
        workspace_symbol: str | None = None,
        workspace_timeframe: str | None = None,
    ) -> None:
        context = context_sse_for_params(
            store=self._store,
            session_id=session_id,
            params=params,
            web_enabled=web_enabled,
            prompt_source=self._prompt_source,
            tool_executor=self._tool_executor,
            language=self._language(),
            workspace_symbol=workspace_symbol,
            workspace_timeframe=workspace_timeframe,
        )
        if context is not None:
            self._publisher.control(session_id, None, context, live)
