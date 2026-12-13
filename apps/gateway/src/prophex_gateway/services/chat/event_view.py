"""Chat 事件日志的只读视图：摘要遮挡、重试链与附件读取。

这些函数只读 `ChatEventView`（`seq` / `type` / `payload` / `payload_ok`），不碰存储、
不依赖 `ChatSessionStore`。`projection` 与 `session_store` 都向下依赖这里，
两者之间因此不再有环。
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, field

from prophex_gateway.services.chat.formatting import as_str_list, optional_str
from prophex_gateway.services.infra.protocols import ChatEventView


@dataclass(frozen=True)
class ChatRetrySource:
    """重试要复用的一份输入：用户消息、引用、语言及工作台标的/周期上下文。"""

    message_id: str
    content: str
    referenced_report_ids: list[str]
    language: str | None
    attachment_ids: list[str] = field(default_factory=list)
    workspace_symbol: str | None = None
    workspace_timeframe: str | None = None


def _summary_shadowed_seqs(event: ChatEventView) -> set[int]:
    raw = event.payload.get("shadowed_seqs")
    if not isinstance(raw, list):
        return set()
    return {item for item in raw if isinstance(item, int) and not isinstance(item, bool)}


def active_summary_events(events: Sequence[ChatEventView]) -> list[ChatEventView]:
    """仍有效的压缩摘要，按 seq 升序。

    摘要的 `shadowed_seqs` 是它遮挡的事件集合。新的累积摘要会把旧摘要的 seq 也收进
    自己的遮挡集；那种旧摘要已被新摘要取代，不再单独投影。旧数据里两轮摘要的遮挡集
    互不包含时，两份都保留——宁可多一段摘要，也不静默丢历史。
    """
    summaries = [
        event
        for event in events
        if event.type == "compaction/summary"
        and event.payload_ok
        and str(event.payload.get("summary") or "").strip()
    ]
    if len(summaries) <= 1:
        return summaries
    shadowed_by_later: set[int] = set()
    active_reversed: list[ChatEventView] = []
    for summary in reversed(summaries):
        if summary.seq not in shadowed_by_later:
            active_reversed.append(summary)
        shadowed_by_later.update(_summary_shadowed_seqs(summary))
    active_reversed.reverse()
    return active_reversed


def shadowed_event_seqs(events: Sequence[ChatEventView]) -> set[int]:
    """当前所有有效摘要共同遮挡的事件 seq。"""
    shadowed: set[int] = set()
    for summary in active_summary_events(events):
        shadowed.update(_summary_shadowed_seqs(summary))
    return shadowed


def superseded_turn_ids(events: Sequence[ChatEventView]) -> set[str]:
    """被后续重试取代的 turn（含重试链上的祖先）。"""
    retry_of: dict[str, str] = {}
    for event in events:
        if event.type != "turn/start" or not event.payload_ok:
            continue
        turn_id = str(event.payload.get("turn_id") or "")
        retry_of_turn_id = str(event.payload.get("retry_of_turn_id") or "")
        if turn_id and retry_of_turn_id:
            retry_of[turn_id] = retry_of_turn_id
    superseded: set[str] = set()
    for retry_of_turn_id in retry_of.values():
        current = retry_of_turn_id
        while current and current not in superseded:
            superseded.add(current)
            current = retry_of.get(current, "")
    return superseded


def superseded_user_message_seqs(events: Sequence[ChatEventView]) -> set[int]:
    """被编辑重发取代的旧用户消息 seq（新消息用 `supersedes_message_id` 指认旧消息）。"""
    superseded_ids = {
        str(event.payload.get("supersedes_message_id") or "")
        for event in events
        if event.type == "user/message" and event.payload_ok
    }
    superseded_ids.discard("")
    if not superseded_ids:
        return set()
    return {
        event.seq
        for event in events
        if event.type == "user/message"
        and str(event.payload.get("message_id") or "") in superseded_ids
    }


def superseded_event_seqs(events: Sequence[ChatEventView]) -> set[int]:
    """被重试/编辑取代的 turn 中，除引用上下文与保留用户输入之外的事件 seq。"""
    superseded = superseded_turn_ids(events)
    seqs = superseded_user_message_seqs(events)
    if not superseded:
        return seqs
    current_turn = ""
    for event in events:
        if event.type == "turn/start":
            current_turn = str(event.payload.get("turn_id") or "")
            continue
        if current_turn not in superseded:
            continue
        if event.type in {"user/message", "reference/report"}:
            continue
        seqs.add(event.seq)
    return seqs


def attachment_ids(payload: dict[str, object]) -> list[str]:
    raw = payload.get("attachments")
    if not isinstance(raw, list):
        return []
    ids: list[str] = []
    for item in raw:
        if isinstance(item, dict):
            attachment_id = str(item.get("attachment_id") or "")
            if attachment_id:
                ids.append(attachment_id)
    return ids


def retry_source_from_events(
    events: Sequence[ChatEventView], turn_id: str
) -> ChatRetrySource | None:
    """沿重试链找回用户消息与工作台标的/周期上下文：重试 turn 自己没有 `user/message`。"""
    user_by_turn: dict[str, ChatRetrySource] = {}
    workspace_by_turn: dict[str, tuple[str | None, str | None]] = {}
    retry_of: dict[str, str] = {}
    current_turn = ""
    for event in events:
        if not event.payload_ok:
            continue
        payload = event.payload
        if event.type == "turn/start":
            current_turn = str(payload.get("turn_id") or "")
            retry_of_turn_id = str(payload.get("retry_of_turn_id") or "")
            if current_turn:
                workspace_by_turn[current_turn] = (
                    optional_str(payload.get("workspace_symbol")),
                    optional_str(payload.get("workspace_timeframe")),
                )
            if current_turn and retry_of_turn_id:
                retry_of[current_turn] = retry_of_turn_id
        elif event.type == "user/message" and current_turn:
            ws_symbol, ws_tf = workspace_by_turn.get(current_turn, (None, None))
            user_by_turn[current_turn] = ChatRetrySource(
                message_id=str(payload.get("message_id") or ""),
                content=str(payload.get("content") or ""),
                referenced_report_ids=as_str_list(payload.get("referenced_report_ids")),
                language=optional_str(payload.get("language")),
                attachment_ids=attachment_ids(payload),
                workspace_symbol=ws_symbol,
                workspace_timeframe=ws_tf,
            )
    resolved_symbol: str | None = None
    resolved_timeframe: str | None = None
    seen: set[str] = set()
    current = turn_id
    while current and current not in seen:
        seen.add(current)
        ws_symbol, ws_tf = workspace_by_turn.get(current, (None, None))
        if resolved_symbol is None and ws_symbol is not None:
            resolved_symbol = ws_symbol
        if resolved_timeframe is None and ws_tf is not None:
            resolved_timeframe = ws_tf
        source = user_by_turn.get(current)
        if source is not None:
            return ChatRetrySource(
                message_id=source.message_id,
                content=source.content,
                referenced_report_ids=source.referenced_report_ids,
                language=source.language,
                attachment_ids=source.attachment_ids,
                workspace_symbol=resolved_symbol or source.workspace_symbol,
                workspace_timeframe=resolved_timeframe or source.workspace_timeframe,
            )
        current = retry_of.get(current, "")
    return None
