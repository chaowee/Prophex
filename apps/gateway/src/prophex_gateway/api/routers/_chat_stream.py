"""Chat SSE 流的形状与重放（`chat.py` 的路由共用管线，本模块不注册路由）。

`chat.py` 持有路由与会话动作；这里负责：
- `data:` 行 JSON、落库事件带 `id:` = seq、delta 不带 id；
- 每 15 秒一行 `: keep-alive` 注释；
- 重连时先重放落库事件（映射成 SSE 形状），再并入实时流，重放过的 seq 不重复发。
"""

from __future__ import annotations

import asyncio
import json
import queue
from collections.abc import AsyncGenerator

from prophex_gateway.api.deps import output_language_of_runtime
from prophex_gateway.localization import resolve_error_message
from prophex_gateway.models.chat import (
    ChatCompactionSse,
    ChatErrorSse,
    ChatLiveSnapshotSse,
    ChatToolResultSse,
    ChatToolStartSse,
    ChatTurnEndSse,
    ChatTurnStartSse,
    parse_turn_status,
)
from prophex_gateway.runtime import GatewayRuntime
from prophex_gateway.services.chat.live_stream import ChatLiveSnapshot
from prophex_gateway.services.chat.projection import session_error_message
from prophex_gateway.services.chat.session_store import summarize_arguments
from prophex_gateway.services.chat.turn_bus import (
    ChatSseItem,
    ChatStreamOverflow,
    ChatSubscriberItem,
    ChatSubscriberQueue,
)

KEEP_ALIVE_SECONDS = 15


def format_sse(item: ChatSseItem) -> str:
    payload = json.dumps(item.event.model_dump(), ensure_ascii=False)
    prefix = f"id: {item.seq}\n" if item.seq is not None else ""
    return f"{prefix}data: {payload}\n\n"


async def _next_subscriber_item(
    subscriber: queue.Queue[ChatSubscriberItem], timeout: float
) -> ChatSubscriberItem:
    if isinstance(subscriber, ChatSubscriberQueue):
        return await subscriber.async_get(timeout=timeout)
    return await asyncio.to_thread(subscriber.get, True, timeout)


async def live_stream(
    runtime: GatewayRuntime,
    session_id: str,
    subscriber: queue.Queue[ChatSubscriberItem],
    *,
    stop_on_turn_id: str | None = None,
) -> AsyncGenerator[str, None]:
    try:
        while True:
            try:
                item = await _next_subscriber_item(subscriber, KEEP_ALIVE_SECONDS)
            except queue.Empty:
                yield ": keep-alive\n\n"
                continue
            if item is None:
                return
            if isinstance(item, ChatStreamOverflow):
                yield format_sse(
                    ChatSseItem(
                        seq=None,
                        event=ChatErrorSse(
                            code="stream_overflow",
                            message=resolve_error_message(
                                "chat_stream_overflow", output_language_of_runtime(runtime)
                            ),
                            recoverable=True,
                        ),
                    )
                )
                return
            yield format_sse(item)
            if (
                stop_on_turn_id is not None
                and isinstance(item.event, ChatTurnEndSse)
                and item.event.turn_id == stop_on_turn_id
            ):
                return
    finally:
        runtime.chat_event_broker.unsubscribe(session_id, subscriber)


async def replay_then_live_stream(
    runtime: GatewayRuntime,
    session_id: str,
    subscriber: queue.Queue[ChatSubscriberItem],
    after_seq: int,
    *,
    initial_snapshot: ChatLiveSnapshot | None = None,
) -> AsyncGenerator[str, None]:
    try:
        snapshot = initial_snapshot
        if snapshot is None:
            turn_registry = getattr(runtime, "chat_turn_registry", None)
            running = turn_registry.get(session_id) if turn_registry is not None else None
            if running is not None:
                snapshot = running.live.snapshot()
        replayed = await asyncio.to_thread(replay_items, runtime, session_id, after_seq)
        last_seq = after_seq
        ended_turn_ids: set[str] = set()
        for replay_item in replayed:
            if replay_item.seq is not None:
                last_seq = max(last_seq, replay_item.seq)
            if isinstance(replay_item.event, ChatTurnEndSse):
                ended_turn_ids.add(replay_item.event.turn_id)
            yield format_sse(replay_item)
        if snapshot is not None and snapshot.turn_id not in ended_turn_ids:
            yield format_sse(
                ChatSseItem(
                    seq=None,
                    event=ChatLiveSnapshotSse(
                        turn_id=snapshot.turn_id,
                        text=snapshot.text,
                        thinking=snapshot.thinking,
                        text_revision=snapshot.text_revision,
                        thinking_revision=snapshot.thinking_revision,
                    ),
                )
            )
        while True:
            try:
                item = await _next_subscriber_item(subscriber, KEEP_ALIVE_SECONDS)
            except queue.Empty:
                yield ": keep-alive\n\n"
                continue
            if item is None:
                return
            if isinstance(item, ChatStreamOverflow):
                yield format_sse(
                    ChatSseItem(
                        seq=None,
                        event=ChatErrorSse(
                            code="stream_overflow",
                            message=resolve_error_message(
                                "chat_stream_overflow", output_language_of_runtime(runtime)
                            ),
                            recoverable=True,
                        ),
                    )
                )
                return
            if item.seq is not None and item.seq <= last_seq:
                continue  # 重放已覆盖：实时流里跳过，不重复发。
            yield format_sse(item)
    finally:
        runtime.chat_event_broker.unsubscribe(session_id, subscriber)


def replay_items(runtime: GatewayRuntime, session_id: str, after_seq: int) -> list[ChatSseItem]:
    """落库事件 → SSE 形状的重放列表（六种：turn/start、tool/call、tool/result、
    compaction/summary、turn/end、session/error）。

    tool/result 自带工具名；重放旧日志或跨 `after_seq` 续传时回退查询会话内的 tool/call。"""
    items: list[ChatSseItem] = []
    call_names: dict[str, str] = {}
    prior_call_names: dict[str, str] | None = None

    def resolve_tool_name(call_id: str, payload: dict[str, object]) -> str:
        nonlocal prior_call_names
        persisted = str(payload.get("name") or "")
        if persisted:
            return persisted
        known = call_names.get(call_id)
        if known:
            return known
        if not call_id or after_seq <= 0:
            return ""
        if prior_call_names is None:
            prior_call_names = {
                str(ev.payload.get("call_id") or ""): str(ev.payload.get("name") or "")
                for ev in runtime.chat_store.list_events(session_id)
                if ev.seq <= after_seq and ev.type == "tool/call" and ev.payload_ok
            }
        return prior_call_names.get(call_id, "")

    for event in runtime.chat_store.list_events(session_id, after_seq=after_seq):
        payload = event.payload
        event_type = event.type
        if event_type == "turn/start":
            items.append(
                ChatSseItem(
                    seq=event.seq,
                    event=ChatTurnStartSse(
                        turn_id=str(payload.get("turn_id") or ""),
                        model=str(payload.get("model") or ""),
                    ),
                )
            )
        elif event_type == "tool/call":
            call_id = str(payload.get("call_id") or "")
            call_names[call_id] = str(payload.get("name") or "")
            items.append(
                ChatSseItem(
                    seq=event.seq,
                    event=ChatToolStartSse(
                        call_id=call_id,
                        name=str(payload.get("name") or ""),
                        args_summary=summarize_arguments(str(payload.get("arguments") or "")),
                    ),
                )
            )
        elif event_type == "tool/result":
            call_id = str(payload.get("call_id") or "")
            items.append(
                ChatSseItem(
                    seq=event.seq,
                    event=ChatToolResultSse(
                        call_id=call_id,
                        name=resolve_tool_name(call_id, payload),
                        status="error" if payload.get("is_error") else "ok",
                        as_of=str(payload["as_of"]) if payload.get("as_of") is not None else None,
                        source=str(payload["source"])
                        if payload.get("source") is not None
                        else None,
                        truncated=bool(payload.get("truncated")),
                    ),
                )
            )
        elif event_type == "compaction/summary":
            shadowed = payload.get("shadowed_seqs")
            items.append(
                ChatSseItem(
                    seq=event.seq,
                    event=ChatCompactionSse(
                        summary_seq=event.seq,
                        shadowed_count=len(shadowed) if isinstance(shadowed, list) else 0,
                    ),
                )
            )
        elif event_type == "turn/end":
            items.append(
                ChatSseItem(
                    seq=event.seq,
                    event=ChatTurnEndSse(
                        turn_id=str(payload.get("turn_id") or ""),
                        status=parse_turn_status(payload.get("status")),
                    ),
                )
            )
        elif event_type == "session/error":
            # 重放按当前语言重渲染语义面：语言切换后重连的客户端拿到的是新面。
            items.append(
                ChatSseItem(
                    seq=event.seq,
                    event=ChatErrorSse(
                        code=str(payload.get("code") or "session_error"),
                        message=session_error_message(payload, output_language_of_runtime(runtime)),
                        recoverable=bool(payload.get("recoverable")),
                    ),
                )
            )
        # user/message、reference/report、assistant/thinking、assistant/message、
        # assistant/step、step/start、step/end、tool/result_pruned：不进 SSE 重放。
        # UI 从 /messages 投影拿历史；进行中正文由 generating 基线 + live delta 接续。
    return items
