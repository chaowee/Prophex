"""Chat 的活跃正文流。

一个 turn 一个 `ChatLiveAttempt`：累积已流出的正文/思考、按 kind 维护 revision，
并按窗口合并 delta。它解决两件事：

- **生产端不按 chunk 计数**：provider 每个 chunk 一条 SSE 会把 1024 条订阅队列打满；
  这里按 `LIVE_FLUSH_INTERVAL_SECONDS` 合并成少量 frame。
- **重连有基线**：`snapshot` 只报**已 flush 边界**的正文与 revision；投影带上它，
  客户端先落基线、再按 revision 接后续 frame，溢出时正文保持连续。

delta 不落库：进程崩溃时本轮投影仍是 interrupted，已流出文字不补写。
基线只取 flushed 边界——pending 里尚未发布的文本不进基线，否则“基线已含、后续 frame
又带”会重复。工具/终态/控制事件之前由 agent loop 强制 flush。
"""

from __future__ import annotations

import threading
from collections.abc import Callable
from dataclasses import dataclass
from typing import Literal

from prophex_gateway.models.chat import ChatMessagesResponse, ChatUiGenerating, ChatUiItem
from prophex_gateway.services.infra.clock import SYSTEM_CLOCK

#: 合并窗口：约 20 帧/秒。SSE 没有独立于 TCP 的流控，只能由生产端限速。
LIVE_FLUSH_INTERVAL_SECONDS = 0.05


@dataclass(frozen=True)
class ChatLiveFrame:
    """一次 flush 产出的增量；revision 是该 kind 目前的累计 chunk 数。"""

    kind: Literal["text", "thinking"]
    text: str
    revision: int


@dataclass(frozen=True)
class ChatLiveSnapshot:
    """重连基线：只含已 flush 的正文，和 frame 共用同一 revision 口径。"""

    turn_id: str
    text: str
    thinking: str
    text_revision: int
    thinking_revision: int


class ChatLiveAttempt:
    """一个 turn 的活跃正文；append 与 snapshot 来自不同线程，全部走同一把锁。"""

    def __init__(
        self,
        *,
        turn_id: str,
        flush_interval: float = LIVE_FLUSH_INTERVAL_SECONDS,
        now: Callable[[], float] = SYSTEM_CLOCK.monotonic,
    ) -> None:
        self._turn_id = turn_id
        self._flush_interval = flush_interval
        self._now = now
        self._lock = threading.Lock()
        self._text_revision = 0
        self._thinking_revision = 0
        self._flushed_text_revision = 0
        self._flushed_thinking_revision = 0
        self._flushed_text_parts: list[str] = []
        self._flushed_thinking_parts: list[str] = []
        self._pending_text: list[str] = []
        self._pending_thinking: list[str] = []
        self._needs_text_step_break = False
        self._needs_thinking_step_break = False
        self._last_flush = now()

    def start_step(self) -> None:
        """进入新 step：前一步已有非空正文/思考时，下一段非空增量以空行与前步分隔。"""
        with self._lock:
            if self._flushed_text_parts or self._pending_text:
                self._needs_text_step_break = True
            if self._flushed_thinking_parts or self._pending_thinking:
                self._needs_thinking_step_break = True

    def append_text(self, text: str) -> None:
        if not text:
            return
        with self._lock:
            if self._needs_text_step_break:
                self._needs_text_step_break = False
                text = f"\n\n{text}"
            self._text_revision += 1
            self._pending_text.append(text)

    def append_thinking(self, text: str) -> None:
        if not text:
            return
        with self._lock:
            if self._needs_thinking_step_break:
                self._needs_thinking_step_break = False
                text = f"\n\n{text}"
            self._thinking_revision += 1
            self._pending_thinking.append(text)

    def take_due_frames(self, *, force: bool = False) -> list[ChatLiveFrame]:
        """到窗口就交出 pending；`force=True` 用于工具/终态之前的边界 flush。"""
        with self._lock:
            if not self._pending_text and not self._pending_thinking:
                return []
            moment = self._now()
            if not force and moment - self._last_flush < self._flush_interval:
                return []
            frames: list[ChatLiveFrame] = []
            if self._pending_thinking:
                text = "".join(self._pending_thinking)
                self._pending_thinking.clear()
                self._flushed_thinking_parts.append(text)
                self._flushed_thinking_revision = self._thinking_revision
                frames.append(
                    ChatLiveFrame(kind="thinking", text=text, revision=self._thinking_revision)
                )
            if self._pending_text:
                text = "".join(self._pending_text)
                self._pending_text.clear()
                self._flushed_text_parts.append(text)
                self._flushed_text_revision = self._text_revision
                frames.append(ChatLiveFrame(kind="text", text=text, revision=self._text_revision))
            self._last_flush = moment
            return frames

    def snapshot(self) -> ChatLiveSnapshot:
        with self._lock:
            return ChatLiveSnapshot(
                turn_id=self._turn_id,
                text="".join(self._flushed_text_parts),
                thinking="".join(self._flushed_thinking_parts),
                text_revision=self._flushed_text_revision,
                thinking_revision=self._flushed_thinking_revision,
            )


def attach_live_projection(
    response: ChatMessagesResponse, snapshot: ChatLiveSnapshot | None
) -> ChatMessagesResponse:
    """把 live 基线附到投影的 `generating` 项；turn_id 不匹配或没有 live 时原样返回。"""
    if snapshot is None:
        return response
    items: list[ChatUiItem] = []
    changed = False
    for item in response.items:
        if isinstance(item, ChatUiGenerating) and item.turn_id == snapshot.turn_id:
            items.append(
                item.model_copy(
                    update={
                        "text": snapshot.text,
                        "thinking": snapshot.thinking,
                        "text_revision": snapshot.text_revision,
                        "thinking_revision": snapshot.thinking_revision,
                    }
                )
            )
            changed = True
        else:
            items.append(item)
    if not changed:
        return response
    return response.model_copy(update={"items": items})
