"""Chat 单轮多步推理执行器：上下文组装与压缩、首 token 前重试、工具步分发与终稿收尾。"""

from __future__ import annotations

import json
import threading
from collections.abc import Callable

from prophex_gateway._utils import utc_now_iso
from prophex_gateway.localization import resolve_error_message
from prophex_gateway.models.chat import (
    ChatNoticeSse,
    ChatRunParams,
    ChatStepNoticeSse,
)
from prophex_gateway.services.chat.compaction import estimate_text_tokens
from prophex_gateway.services.chat.context_usage import context_sse_for_params
from prophex_gateway.services.chat.contracts import (
    ChatCompactionStep,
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
from prophex_gateway.services.chat.request_snapshot import compose_turn_system_prompt
from prophex_gateway.services.chat.retry_policy import (
    RETRYABLE_PROVIDER_CODES,
    next_retry,
)
from prophex_gateway.services.chat.session_store import ChatSessionStore
from prophex_gateway.services.chat.tool_step import run_tool_step
from prophex_gateway.services.chat.turn_budget import TurnBudget, TurnBudgetExceeded
from prophex_gateway.services.chat.turn_publisher import ChatTurnPublisher
from prophex_gateway.services.chat.turn_writes import (
    append_step_end,
    persist_answer,
    persist_partial,
    persist_step_assistant,
)

#: 第 8 步发一次软提示（不阻断、不落库）。
_STEP_NOTICE_AT = 8


class TurnCancelled(Exception):
    """turn 在 step 边界被停止：内部信号，翻成 `turn/end cancelled`。"""


def run_turn_steps(
    *,
    store: ChatSessionStore,
    publisher: ChatTurnPublisher,
    chat_client: ChatStreamClient,
    tool_executor: ChatToolExecutor,
    compaction: ChatCompactionStep,
    prompt_source: ChatSystemPromptSource,
    session_id: str,
    turn_id: str,
    web_enabled: bool,
    params: ChatRunParams,
    cancel_event: threading.Event,
    budget: ToolRunBudget,
    live: ChatLiveAttempt,
    turn_budget: TurnBudget,
    language_fn: Callable[[], str],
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
            raise TurnCancelled()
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
        store.append_event(session_id, "step/start", step_start_payload)
        step_status = "ok"
        step_end_written = False

        def finish_step(status: str, step_number: int = step) -> None:
            nonlocal step_end_written
            if step_end_written:
                return
            step_end_written = True
            append_step_end(
                store,
                session_id,
                turn_id,
                step_number,
                status,
                attempts=step_attempts_by_step.get(step_number, 1),
                retry_codes=step_retries_by_step.get(step_number),
            )

        try:
            if step == _STEP_NOTICE_AT:
                publisher.control(session_id, None, ChatStepNoticeSse(step=step), live)
            tools = tool_executor.tool_schemas(web_enabled=web_enabled)
            extra_input_tokens = estimate_text_tokens(json.dumps(tools, ensure_ascii=False))
            lang = language_fn()
            base_messages: list[dict[str, object]] = [
                {
                    "role": "system",
                    "content": compose_turn_system_prompt(
                        prompt_source.system_prompt(web_enabled=web_enabled, language=lang),
                        language=lang,
                        workspace_symbol=workspace_symbol,
                        workspace_timeframe=workspace_timeframe,
                    ),
                }
            ]
            base_messages.extend(
                store.project_model_history(
                    session_id,
                    supports_vision=params.supports_vision,
                    thinking_enabled=params.thinking_enabled,
                )
            )
            messages, compaction_sse = compaction.prepare_messages(
                session_id,
                base_messages,
                model=params.model,
                reserved_output_tokens=params.max_tokens,
                web_enabled=web_enabled,
                extra_input_tokens=extra_input_tokens,
                should_stop=cancel_event.is_set,
                language=lang,
                thinking_enabled=params.thinking_enabled,
            )
            if cancel_event.is_set():
                step_status = "cancelled"
                raise TurnCancelled()
            if compaction_sse is not None:
                publisher.control(session_id, compaction_sse.summary_seq, compaction_sse, live)
            thinking_chunks: list[str] = []
            text_chunks: list[str] = []

            def on_thinking(text: str, chunks: list[str] = thinking_chunks) -> None:
                chunks.append(text)
                live.append_thinking(text)
                publisher.live(session_id, live.take_due_frames())

            def on_text(text: str, chunks: list[str] = text_chunks) -> None:
                chunks.append(text)
                live.append_text(text)
                publisher.live(session_id, live.take_due_frames())

            while True:
                try:
                    result = chat_client.stream_chat(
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
                    step_status = "cancelled"
                    persist_partial(
                        store,
                        session_id,
                        turn_id,
                        "".join(text_chunks),
                        "".join(thinking_chunks),
                        finish_reason="cancelled",
                    )
                    raise
                except ChatProviderError as exc:
                    retry = None
                    if (
                        not text_chunks
                        and not thinking_chunks
                        and exc.code in RETRYABLE_PROVIDER_CODES
                    ):
                        retry = next_retry(len(step_retries_by_step[step]))
                    if retry is None:
                        step_status = "failed"
                        persist_partial(
                            store,
                            session_id,
                            turn_id,
                            "".join(text_chunks),
                            "".join(thinking_chunks),
                            finish_reason="failed",
                        )
                        raise
                    step_retries_by_step[step].append(exc.code)
                    step_attempts_by_step[step] += 1
                    publisher.control(
                        session_id,
                        None,
                        ChatNoticeSse(
                            kind="retry",
                            message=resolve_error_message(
                                "chat_upstream_retrying",
                                language_fn(),
                                attempt=retry.attempt,
                            ),
                        ),
                        live,
                    )
                    if cancel_event.wait(retry.delay_seconds):
                        step_status = "cancelled"
                        raise TurnCancelled() from None
            if cancel_event.is_set():
                step_status = "cancelled"
                persist_partial(
                    store,
                    session_id,
                    turn_id,
                    "".join(text_chunks) or result.text,
                    "".join(thinking_chunks) or result.thinking,
                    finish_reason="cancelled",
                )
                raise TurnCancelled()
            calls = [] if result.finish_reason == "length" else result.tool_calls
            if calls:
                turn_budget.take_tool_calls(len(calls))
                notice = record_repeated_calls(repeat_state, calls)
                if notice is not None:
                    next_loop_notice = notice.model_text
                    publisher.control(
                        session_id,
                        None,
                        ChatNoticeSse(
                            kind="repeat_tool",
                            message=resolve_error_message(
                                "chat_repeat_tool",
                                language_fn(),
                                tool=notice.tool_name,
                                count=notice.count,
                            ),
                        ),
                        live,
                    )
                persist_step_assistant(store, session_id, turn_id, step, result, calls)
                _publish_context(
                    store=store,
                    publisher=publisher,
                    prompt_source=prompt_source,
                    tool_executor=tool_executor,
                    session_id=session_id,
                    params=params,
                    web_enabled=web_enabled,
                    live=live,
                    language=language_fn(),
                    workspace_symbol=workspace_symbol,
                    workspace_timeframe=workspace_timeframe,
                )
                run_tool_step(
                    store=store,
                    executor=tool_executor,
                    session_id=session_id,
                    calls=calls,
                    step=step,
                    web_enabled=web_enabled,
                    budget=budget,
                    should_stop=cancel_event.is_set,
                    publish=lambda seq, event: publisher.control(session_id, seq, event, live),
                )
                finish_step("ok")
                continue
            _finish_answer(
                store=store,
                publisher=publisher,
                prompt_source=prompt_source,
                tool_executor=tool_executor,
                session_id=session_id,
                turn_id=turn_id,
                result=result,
                params=params,
                web_enabled=web_enabled,
                before_turn_end=lambda: finish_step("ok"),
                live=live,
                language=language_fn(),
                workspace_symbol=workspace_symbol,
                workspace_timeframe=workspace_timeframe,
            )
            return
        except TurnCancelled:
            step_status = "cancelled"
            raise
        except ChatStreamCancelled:
            step_status = "cancelled"
            raise
        except ChatProviderError:
            step_status = "failed"
            raise
        except TurnBudgetExceeded:
            step_status = "failed"
            persist_partial(
                store,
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
    *,
    store: ChatSessionStore,
    publisher: ChatTurnPublisher,
    prompt_source: ChatSystemPromptSource,
    tool_executor: ChatToolExecutor,
    session_id: str,
    turn_id: str,
    result: ChatStreamResult,
    params: ChatRunParams,
    web_enabled: bool,
    before_turn_end: Callable[[], None],
    live: ChatLiveAttempt,
    language: str,
    workspace_symbol: str | None = None,
    workspace_timeframe: str | None = None,
) -> None:
    persist_answer(store, session_id, turn_id, result, before_turn_end=before_turn_end)
    _publish_context(
        store=store,
        publisher=publisher,
        prompt_source=prompt_source,
        tool_executor=tool_executor,
        session_id=session_id,
        params=params,
        web_enabled=web_enabled,
        live=live,
        language=language,
        workspace_symbol=workspace_symbol,
        workspace_timeframe=workspace_timeframe,
    )
    publisher.finish(session_id, turn_id, "completed", None, live)


def _publish_context(
    *,
    store: ChatSessionStore,
    publisher: ChatTurnPublisher,
    prompt_source: ChatSystemPromptSource,
    tool_executor: ChatToolExecutor,
    session_id: str,
    params: ChatRunParams,
    web_enabled: bool,
    live: ChatLiveAttempt,
    language: str,
    workspace_symbol: str | None = None,
    workspace_timeframe: str | None = None,
) -> None:
    context = context_sse_for_params(
        store=store,
        session_id=session_id,
        params=params,
        web_enabled=web_enabled,
        prompt_source=prompt_source,
        tool_executor=tool_executor,
        language=language,
        workspace_symbol=workspace_symbol,
        workspace_timeframe=workspace_timeframe,
    )
    if context is not None:
        publisher.control(session_id, None, context, live)
