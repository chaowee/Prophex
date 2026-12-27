"""中断 turn 的工具调用收尾。

进程崩溃/线程异常时，日志里可能留下“有 tool/call 没 result”或“assistant/step 有
call id 但没 tool/call”的悬空调用。这里在 turn/end 之前补齐成对结果，让模型历史
永远没有悬空 tool_calls：

- 已记录 `tool/call` 无结果 → `TOOL_OUTCOME_UNKNOWN`；
- 只有 `assistant/step.tool_calls`、没有 `tool/call` → 先补 `tool/call`，再补
  `TOOL_NOT_STARTED`。

只读工具可以安全重试；这也是模型可见措辞。恢复是幂等的：已有 result 的 call 不再补。
"""

from __future__ import annotations

import json
from collections.abc import Sequence

from prophex_gateway.localization import current_output_language, render_tool_outcome_text
from prophex_gateway.services.infra.clock import SYSTEM_CLOCK, Clock
from prophex_gateway.services.infra.protocols import ChatEventReader, ChatEventView

TOOL_OUTCOME_UNKNOWN = "TOOL_OUTCOME_UNKNOWN"
TOOL_NOT_STARTED = "TOOL_NOT_STARTED"


def _recovery_content(code: str) -> str:
    message = render_tool_outcome_text(code, current_output_language(), params={})
    return json.dumps(
        {"error": {"code": code, "message": message}},
        ensure_ascii=False,
    )


def _collect_turn_call_state(
    events: Sequence[ChatEventView], turn_id: str
) -> tuple[dict[str, dict[str, object]], list[dict[str, object]], set[str]]:
    recorded_calls: dict[str, dict[str, object]] = {}
    assistant_calls: list[dict[str, object]] = []
    results: set[str] = set()
    turn_steps: set[int] = set()
    for event in events:
        if not event.payload_ok:
            continue
        payload = event.payload
        event_turn = str(payload.get("turn_id") or "")
        if event.type in ("step/start", "assistant/step") and event_turn == turn_id:
            step = payload.get("step")
            if isinstance(step, int):
                turn_steps.add(step)
        if event.type == "tool/call":
            call_id = str(payload.get("call_id") or "")
            step = payload.get("step")
            # 旧日志的 tool/call 没有 turn_id：用同 turn 的 step 归属。
            belongs = event_turn == turn_id or (
                event_turn == "" and isinstance(step, int) and step in turn_steps
            )
            if call_id and belongs:
                recorded_calls[call_id] = payload
        elif event.type == "tool/result":
            results.add(str(payload.get("call_id") or ""))
        elif event.type == "assistant/step" and event_turn == turn_id:
            raw_calls = payload.get("tool_calls")
            if not isinstance(raw_calls, list):
                continue
            for raw_call in raw_calls:
                if not isinstance(raw_call, dict):
                    continue
                call = dict(raw_call)
                call.setdefault("step", payload.get("step"))
                assistant_calls.append(call)
    return recorded_calls, assistant_calls, results


def _ordered_tool_calls(
    recorded_calls: dict[str, dict[str, object]],
    assistant_calls: list[dict[str, object]],
) -> list[dict[str, object]]:
    ordered: list[dict[str, object]] = []
    seen: set[str] = set()
    for call in assistant_calls:
        call_id = str(call.get("call_id") or "")
        if not call_id or call_id in seen:
            continue
        seen.add(call_id)
        ordered.append(recorded_calls.get(call_id, call))
    for call_id, call in recorded_calls.items():
        if call_id not in seen:
            ordered.append(call)
    return ordered


def _append_call_recovery(
    store: ChatEventReader,
    session_id: str,
    call: dict[str, object],
    recorded_calls: dict[str, dict[str, object]],
    results: set[str],
    *,
    clock: Clock,
) -> None:
    call_id = str(call.get("call_id") or "")
    if not call_id or call_id in results:
        return
    if call_id not in recorded_calls:
        step = call.get("step")
        step_number = step if isinstance(step, int) else 0
        store.append_event(
            session_id,
            "tool/call",
            {
                "call_id": call_id,
                "name": str(call.get("name") or ""),
                "arguments": str(call.get("arguments") or ""),
                "step": step_number,
                "started_at": clock.now_iso(),
            },
        )
        code = TOOL_NOT_STARTED
    else:
        code = TOOL_OUTCOME_UNKNOWN
    store.append_event(
        session_id,
        "tool/result",
        {
            "call_id": call_id,
            "name": str(call.get("name") or ""),
            "content": _recovery_content(code),
            "is_error": True,
            "as_of": None,
            "source": None,
            "truncated": False,
            "meta": {"recovered": True, "code": code},
        },
    )
    results.add(call_id)


def append_interrupted_tool_results(
    store: ChatEventReader,
    session_id: str,
    turn_id: str,
    *,
    clock: Clock = SYSTEM_CLOCK,
) -> None:
    """在 turn/end 之前补齐该 turn 所有悬空工具调用；重复调用是安全的。"""
    events = store.list_events(session_id)
    recorded_calls, assistant_calls, results = _collect_turn_call_state(events, turn_id)
    for call in _ordered_tool_calls(recorded_calls, assistant_calls):
        _append_call_recovery(store, session_id, call, recorded_calls, results, clock=clock)
