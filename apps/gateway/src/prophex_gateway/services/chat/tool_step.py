"""工具批次的落库与广播。

从 `agent_loop.py` 拆出：一段“先写 tool/call、执行整批、再写 tool/result”的机械流程，
需要 store、executor、budget 与 publish 四个协作者，但不参与 step 循环的决策。
`publish` 由调用方绑定当前 turn 的活跃正文，保证控制事件前先 flush。
"""

from __future__ import annotations

from collections.abc import Callable

from prophex_gateway.models.chat import (
    ChatSseEvent,
    ChatToolCallPlan,
    ChatToolResultSse,
    ChatToolStartSse,
)
from prophex_gateway.services.chat.contracts import ChatToolExecutor, ToolRunBudget
from prophex_gateway.services.chat.session_store import ChatSessionStore, summarize_arguments
from prophex_gateway.services.infra.clock import SYSTEM_CLOCK, Clock


def run_tool_step(
    *,
    store: ChatSessionStore,
    executor: ChatToolExecutor,
    session_id: str,
    calls: list[ChatToolCallPlan],
    step: int,
    web_enabled: bool,
    budget: ToolRunBudget,
    should_stop: Callable[[], bool],
    publish: Callable[[int | None, ChatSseEvent], None],
    clock: Clock = SYSTEM_CLOCK,
) -> None:
    for call in calls:
        seq = store.append_event(
            session_id,
            "tool/call",
            {
                "call_id": call.call_id,
                "name": call.name,
                "arguments": call.arguments,
                "step": step,
                "started_at": clock.now_iso(),
            },
        )
        publish(
            seq,
            ChatToolStartSse(
                call_id=call.call_id,
                name=call.name,
                args_summary=summarize_arguments(call.arguments),
            ),
        )
    outcomes = executor.execute_batch(
        calls, web_enabled=web_enabled, budget=budget, should_stop=should_stop
    )
    if len(outcomes) != len(calls):
        raise RuntimeError(
            f"tool executor returned {len(outcomes)} outcomes for {len(calls)} calls"
        )
    for call, outcome in zip(calls, outcomes, strict=True):
        payload: dict[str, object] = {
            "call_id": call.call_id,
            "name": call.name,
            "content": outcome.content,
            "is_error": outcome.is_error,
            "as_of": outcome.meta.get("as_of"),
            "source": outcome.meta.get("source"),
            "truncated": outcome.meta.get("truncated"),
            "meta": outcome.meta,
        }
        if outcome.is_error:
            payload["error_code"] = outcome.meta.get("code")
            params = outcome.meta.get("params")
            if isinstance(params, dict):
                payload["error_params"] = params
        seq = store.append_event(session_id, "tool/result", payload)
        publish(
            seq,
            ChatToolResultSse(
                call_id=call.call_id,
                name=call.name,
                status="error" if outcome.is_error else "ok",
                as_of=optional_meta_str(outcome.meta.get("as_of")),
                source=optional_meta_str(outcome.meta.get("source")),
                truncated=bool(outcome.meta.get("truncated")),
            ),
        )


def optional_meta_str(value: object) -> str | None:
    return None if value is None else str(value)
