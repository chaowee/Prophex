"""事件日志的 UI 与模型历史投影。

投影是纯函数：输入按 seq 排好的事件，输出 UI 条目或 provider 消息；不读存储、
不写事件。放在独立模块是为了让 `ChatSessionStore` 只负责事件日志与缓存，压缩/
循环/路由都从同一份投影语义取数。
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any, cast

from prophex_gateway.localization import localize, resolve_error_message
from prophex_gateway.models.chat import (
    ChatMessagesResponse,
    ChatToolTraceItem,
    ChatTurnNoticeStatus,
    ChatUiAssistantMessage,
    ChatUiCompactionSeparator,
    ChatUiErrorItem,
    ChatUiGenerating,
    ChatUiItem,
    ChatUiTurnNotice,
    ChatUiUserMessage,
)
from prophex_gateway.services.chat.event_view import (
    active_summary_events,
    retry_source_from_events,
    shadowed_event_seqs,
    superseded_turn_ids,
    superseded_user_message_seqs,
)
from prophex_gateway.services.chat.formatting import (
    TOOL_OUTCOME_UNKNOWN_CONTENT,
    as_int,
    as_str_list,
    format_reference_context_block,
    format_reference_report_title,
    format_summary_block,
    optional_str,
    summarize_arguments,
)
from prophex_gateway.services.chat.projection_text import (
    attachment_models,
    insert_before_turn_errors,
    join_non_empty,
    tool_result_preview,
    turn_end_message,
    user_model_content,
)
from prophex_gateway.services.infra.protocols import ChatEventView


@dataclass
class _UiProjectionState:
    items: list[ChatUiItem] = field(default_factory=list)
    referenced: dict[str, str] = field(default_factory=dict)
    step_texts: list[str] = field(default_factory=list)
    step_thinkings: list[str] = field(default_factory=list)
    pending_thinking: str | None = None
    pending_trace: list[ChatToolTraceItem] = field(default_factory=list)
    turn_step_seq: int | None = None
    open_turn: ChatEventView | None = None
    current_turn_id: str = ""
    last_turn_id: str | None = None
    turn_had_assistant: bool = False
    turn_error_seen: bool = False

    def reset_step(self) -> None:
        self.step_texts = []
        self.step_thinkings = []
        self.pending_thinking = None
        self.pending_trace = []
        self.turn_step_seq = None

    def merged_text(self, message_text: str = "") -> str:
        return join_non_empty([*self.step_texts, message_text])

    def merged_thinking(self) -> str | None:
        pending = [self.pending_thinking] if self.pending_thinking else []
        return join_non_empty([*self.step_thinkings, *pending]) or None

    def begin_turn(self, event: ChatEventView, payload: dict[str, object]) -> None:
        self.current_turn_id = str(payload.get("turn_id") or "")
        self.last_turn_id = self.current_turn_id or None
        self.open_turn = event
        self.turn_had_assistant = False
        self.turn_error_seen = False
        self.reset_step()

    def append_user_message(self, event: ChatEventView, payload: dict[str, object]) -> None:
        self.items.append(
            ChatUiUserMessage(
                seq=event.seq,
                message_id=str(payload.get("message_id") or ""),
                turn_id=self.current_turn_id,
                content=str(payload.get("content") or ""),
                referenced_report_ids=as_str_list(payload.get("referenced_report_ids")),
                attachments=attachment_models(payload),
                edited=bool(payload.get("supersedes_message_id")),
            )
        )

    def append_reference_report(self, payload: dict[str, object], language: str | None) -> None:
        report_id = str(payload.get("report_id") or "")
        report = payload.get("report")
        title = format_reference_report_title(report, language)
        if report_id:
            self.referenced[report_id] = title

    def append_assistant_step(self, event: ChatEventView, payload: dict[str, object]) -> None:
        s_text = str(payload.get("text") or "")
        if s_text:
            self.step_texts.append(s_text)
        s_thinking = str(payload.get("thinking") or "")
        if s_thinking:
            self.step_thinkings.append(s_thinking)
        self.turn_step_seq = event.seq

    def append_tool_call(self, event: ChatEventView, payload: dict[str, object]) -> None:
        self.pending_trace.append(
            ChatToolTraceItem(
                call_id=str(payload.get("call_id") or ""),
                name=str(payload.get("name") or ""),
                arguments_summary=summarize_arguments(str(payload.get("arguments") or "")),
                is_error=False,
            )
        )
        self.turn_step_seq = event.seq

    def apply_tool_result(
        self, event: ChatEventView, payload: dict[str, object], language: str | None
    ) -> None:
        call_id = str(payload.get("call_id") or "")
        match = next((item for item in self.pending_trace if item.call_id == call_id), None)
        if match is None:
            return
        match.is_error = bool(payload.get("is_error"))
        match.as_of = optional_str(payload.get("as_of"))
        match.source = optional_str(payload.get("source"))
        match.truncated = bool(payload.get("truncated"))
        match.result_preview = tool_result_preview(payload, language)
        self.turn_step_seq = event.seq

    def append_assistant_message(self, event: ChatEventView, payload: dict[str, object]) -> None:
        self.turn_had_assistant = True
        self.items.append(
            ChatUiAssistantMessage(
                seq=event.seq,
                message_id=str(payload.get("message_id") or ""),
                turn_id=self.current_turn_id,
                text=self.merged_text(str(payload.get("text") or "")),
                thinking=self.merged_thinking(),
                tool_trace=self.pending_trace,
                finish_reason=optional_str(payload.get("finish_reason")),
                partial=bool(payload.get("partial")),
            )
        )
        self.reset_step()

    def append_compaction_summary(self, event: ChatEventView, payload: dict[str, object]) -> None:
        shadowed = payload.get("shadowed_seqs")
        self.items.append(
            ChatUiCompactionSeparator(
                seq=event.seq,
                summary=str(payload.get("summary") or ""),
                shadowed_count=len(shadowed) if isinstance(shadowed, list) else 0,
            )
        )

    def append_session_error(
        self, event: ChatEventView, payload: dict[str, object], language: str | None
    ) -> None:
        self.turn_error_seen = True
        self.items.append(
            ChatUiErrorItem(
                seq=event.seq,
                turn_id=self.current_turn_id or None,
                code=str(payload.get("code") or ""),
                message=session_error_message(payload, language),
            )
        )

    def end_turn(
        self,
        event: ChatEventView,
        payload: dict[str, object],
        superseded: set[str],
        language: str | None,
    ) -> None:
        self.open_turn = None
        status = str(payload.get("status") or "")
        turn_id = str(payload.get("turn_id") or self.current_turn_id)
        if self.current_turn_id not in superseded:
            if status in {"cancelled", "interrupted", "failed"} and not self.turn_had_assistant:
                merged_text = self.merged_text()
                merged_thinking = self.merged_thinking()
                if merged_text or merged_thinking is not None or self.pending_trace:
                    self.turn_had_assistant = True
                    seq_anchor = self.turn_step_seq if self.turn_step_seq is not None else event.seq
                    insert_before_turn_errors(
                        self.items,
                        turn_id,
                        ChatUiAssistantMessage(
                            seq=seq_anchor,
                            message_id=f"msg_step_{turn_id or seq_anchor}",
                            turn_id=turn_id,
                            text=merged_text,
                            thinking=merged_thinking,
                            tool_trace=list(self.pending_trace),
                            finish_reason=status,
                            partial=True,
                        ),
                    )
            if status == "failed" and not self.turn_error_seen:
                self.items.append(
                    ChatUiErrorItem(
                        seq=event.seq,
                        turn_id=turn_id or None,
                        code="turn_failed",
                        message=resolve_error_message("turn_failed_no_reason", language),
                    )
                )
            elif status in {"cancelled", "interrupted"} and not self.turn_had_assistant:
                error = payload.get("error")
                message = turn_end_message(status, error, language)
                self.items.append(
                    ChatUiTurnNotice(
                        seq=event.seq,
                        turn_id=turn_id,
                        # 上面的成员检查就是校验：status 只可能是这两个字面量之一。
                        status=cast(ChatTurnNoticeStatus, status),
                        message=message,
                    )
                )
        self.reset_step()


def build_ui_projection(
    events: Sequence[ChatEventView], *, language: str | None = None
) -> ChatMessagesResponse:
    """UI 历史：用户/助手消息、思考折叠进回答、工具轨迹收进回答、
    压缩分隔条、未闭合 turn 的「生成中」占位。引用 chips 的 id→标题一并带出。

    系统撰写的文案（turn 终态提示、session/error、工具错误预览）按 `language`
    在**读取时**渲染：事件只存语义码/键，语言切换后历史读出来就是新面。
    会话内容（用户/助手消息、摘要）是生成时的语言，原样透出。

    被后续重试取代的 turn 只保留用户消息/引用上下文；旧回答、工具轨迹与错误不再
    投影，否则界面会同时摆着失败回答与重试后的新回答。"""
    superseded = superseded_turn_ids(events)
    superseded_users = superseded_user_message_seqs(events)
    state = _UiProjectionState()
    for event in events:
        if not event.payload_ok:
            continue
        payload = event.payload
        if event.type == "turn/start":
            state.begin_turn(event, payload)
            continue
        if event.type == "turn/end":
            state.end_turn(event, payload, superseded, language)
            continue
        if state.current_turn_id in superseded and event.type not in {
            "user/message",
            "reference/report",
            "compaction/summary",
        }:
            continue
        if event.type == "user/message":
            if event.seq in superseded_users:
                continue
            state.append_user_message(event, payload)
        elif event.type == "reference/report":
            state.append_reference_report(payload, language)
        elif event.type == "assistant/thinking":
            state.pending_thinking = str(payload.get("text") or "")
            state.turn_step_seq = event.seq
        elif event.type == "assistant/step":
            state.append_assistant_step(event, payload)
        elif event.type == "tool/call":
            state.append_tool_call(event, payload)
        elif event.type == "tool/result":
            # 结果按调用顺序回收；找不到配对调用的孤儿结果只可能来自坏日志，跳过
            # （渲染一个没有名字没有参数的"工具"是编造形状）。
            state.apply_tool_result(event, payload, language)
        elif event.type == "assistant/message":
            state.append_assistant_message(event, payload)
        elif event.type == "compaction/summary":
            state.append_compaction_summary(event, payload)
        elif event.type == "session/error":
            state.append_session_error(event, payload, language)
        # tool/result_pruned 只改模型历史（菜单读原文）。
    if state.open_turn is not None:
        open_payload = state.open_turn.payload
        state.items.append(
            ChatUiGenerating(
                seq=state.open_turn.seq,
                turn_id=str(open_payload.get("turn_id") or ""),
                model=optional_str(open_payload.get("model")),
            )
        )
    retryable_turn_id = None
    if state.open_turn is None and state.last_turn_id is not None:
        if retry_source_from_events(events, state.last_turn_id) is not None:
            retryable_turn_id = state.last_turn_id
    return ChatMessagesResponse(
        items=state.items,
        referenced_reports=state.referenced,
        retryable_turn_id=retryable_turn_id,
    )


def session_error_message(payload: dict[str, object], language: str | None) -> str:
    """session/error 的面向用户句子：事件带语义键时按当前语言取；旧事件只有
    合成好的 message，原样透出。`fallback_message` 是无键错误（provider 原话等）
    的稳定面，两种语言同形。历史投影与 SSE 重放共用这一份。"""
    message_key = payload.get("message_key")
    if isinstance(message_key, str) and message_key:
        raw_params = payload.get("message_params")
        params: dict[str, Any] = {
            str(name): value
            for name, value in (raw_params.items() if isinstance(raw_params, dict) else [])
            if isinstance(value, (str, int, float)) and not isinstance(value, bool)
        }
        resolved = resolve_error_message(message_key, language, **params)
        if resolved != message_key:
            return resolved
    fallback = payload.get("fallback_message")
    if isinstance(fallback, str) and fallback:
        return fallback
    message = payload.get("message")
    return message if isinstance(message, str) else ""


@dataclass(frozen=True)
class _ModelProjectionEnv:
    urls: Mapping[str, str]
    supports_vision: bool
    language: str | None
    last_turn_id: str
    superseded: set[str]
    superseded_users: set[int]
    pruned_content: dict[int, str]


def _model_pre_scan(
    events: Sequence[ChatEventView],
    *,
    shadowed: set[int],
    superseded: set[str],
    superseded_users: set[int],
) -> tuple[str, int, bool]:
    last_turn_id = ""
    last_user_seq = 0
    scan_turn_id = ""
    terminal_after_user_seq = 0
    for event in events:
        if not event.payload_ok:
            continue
        if event.type == "turn/start":
            last_turn_id = str(event.payload.get("turn_id") or "")
            scan_turn_id = last_turn_id
            continue
        if event.seq in shadowed:
            continue
        if event.type == "user/message" and event.seq not in superseded_users:
            last_user_seq = event.seq
            terminal_after_user_seq = 0
        elif (
            scan_turn_id not in superseded
            and event.type in {"assistant/message", "turn/end"}
            and event.seq > last_user_seq
        ):
            terminal_after_user_seq = event.seq
    return last_turn_id, last_user_seq, terminal_after_user_seq == 0


def _pruned_tool_content(events: Sequence[ChatEventView], shadowed: set[int]) -> dict[int, str]:
    pruned: dict[int, str] = {}
    for event in events:
        if event.type != "tool/result_pruned":
            continue
        original_seq = as_int(event.payload.get("original_seq"))
        if original_seq not in shadowed:
            pruned[original_seq] = str(event.payload.get("content") or "")
    return pruned


@dataclass
class _ModelProjectionState:
    messages: list[dict[str, object]]
    last_turn_id: str
    last_user_seq: int
    active_turn_open: bool
    thinking_enabled: bool
    pending_calls: list[_PendingCall] = field(default_factory=list)
    emitted_order: list[_PendingCall] = field(default_factory=list)
    answered_calls: set[str] = field(default_factory=set)
    step_text: dict[tuple[str, int], str] = field(default_factory=dict)
    step_thinking: dict[tuple[str, int], str] = field(default_factory=dict)
    current_turn_id: str = ""

    def emit_assistant_batch(self, batch: list[_PendingCall]) -> None:
        in_active_turn = self.active_turn_open and bool(batch) and batch[0].seq > self.last_user_seq
        self.messages.append(
            _assistant_tool_calls_message(
                batch,
                self.step_text,
                self.step_thinking,
                in_active_turn=in_active_turn,
                thinking_enabled=self.thinking_enabled,
            )
        )

    def flush_emitted_unanswered(self) -> None:
        """已发出 `assistant(tool_calls)` 但结果缺失的调用，在下一条非兄弟消息前补齐 UNKNOWN。"""
        for call in self.emitted_order:
            if call.call_id not in self.answered_calls:
                self.answered_calls.add(call.call_id)
                self.messages.append(
                    {
                        "role": "tool",
                        "tool_call_id": call.call_id,
                        "content": TOOL_OUTCOME_UNKNOWN_CONTENT,
                    }
                )

    def flush_boundary(self) -> None:
        """边界（消息切换 / 投影结束）：
        此刻之后不再有这些调用的结果事件，未答复的全部补 UNKNOWN。"""
        self.flush_emitted_unanswered()
        if not self.pending_calls:
            return
        batch = self.pending_calls[:]
        self.pending_calls.clear()
        self.emitted_order.extend(batch)
        self.emit_assistant_batch(batch)
        for call in batch:
            self.answered_calls.add(call.call_id)
            self.messages.append(
                {
                    "role": "tool",
                    "tool_call_id": call.call_id,
                    "content": TOOL_OUTCOME_UNKNOWN_CONTENT,
                }
            )

    def apply_event(self, event: ChatEventView, env: _ModelProjectionEnv) -> None:
        payload = event.payload
        if event.type == "turn/start":
            self.current_turn_id = str(payload.get("turn_id") or "")
            return
        if self.current_turn_id in env.superseded and event.type not in {
            "user/message",
            "reference/report",
            "compaction/summary",
        }:
            return
        if event.type == "user/message":
            self._append_user_message(event, payload, env)
        elif event.type == "reference/report":
            self.flush_boundary()
            self.messages.append(
                {
                    "role": "user",
                    "content": format_reference_context_block(payload, language=env.language),
                }
            )
        elif event.type == "step/start":
            self._append_loop_notice(payload, env)
        elif event.type == "assistant/step":
            self._record_assistant_step(payload)
        elif event.type == "tool/call":
            self.pending_calls.append(
                _PendingCall(
                    seq=event.seq,
                    call_id=str(payload.get("call_id") or ""),
                    name=str(payload.get("name") or ""),
                    arguments=str(payload.get("arguments") or ""),
                    step=as_int(payload.get("step")),
                    turn_id=self.current_turn_id,
                )
            )
        elif event.type == "tool/result":
            self._apply_tool_result(event, payload, env)
        elif event.type == "assistant/message":
            self.flush_boundary()
            self.messages.append({"role": "assistant", "content": str(payload.get("text") or "")})

    def _append_user_message(
        self, event: ChatEventView, payload: dict[str, object], env: _ModelProjectionEnv
    ) -> None:
        if event.seq in env.superseded_users:
            return
        self.flush_boundary()
        self.messages.append(
            {
                "role": "user",
                "content": user_model_content(
                    str(payload.get("content") or ""),
                    attachment_models(payload),
                    supports_vision=env.supports_vision,
                    attachment_data_urls=env.urls,
                    language=env.language,
                ),
            }
        )

    def _append_loop_notice(self, payload: dict[str, object], env: _ModelProjectionEnv) -> None:
        # 重复工具提醒是模型可见的，但不是一个用户消息；只进模型历史。
        # 只保留最后一轮的提醒：旧轮次的提醒在它那一轮里已经生效过，
        # 重放它们只会把陈旧的"第 N 次调用"累积成永久上下文。
        if self.current_turn_id != env.last_turn_id:
            return
        notice = payload.get("loop_notice")
        if isinstance(notice, str) and notice:
            self.flush_boundary()
            prefix = localize("chat.projection.system_notice_prefix", env.language)
            self.messages.append({"role": "user", "content": f"{prefix} {notice}"})

    def _record_assistant_step(self, payload: dict[str, object]) -> None:
        step = as_int(payload.get("step"))
        text = str(payload.get("text") or "")
        if step and text:
            self.step_text[(self.current_turn_id, step)] = text
        if step and "thinking" in payload:
            self.step_thinking[(self.current_turn_id, step)] = str(payload.get("thinking") or "")

    def _apply_tool_result(
        self, event: ChatEventView, payload: dict[str, object], env: _ModelProjectionEnv
    ) -> None:
        call_id = str(payload.get("call_id") or "")
        content = env.pruned_content.get(event.seq, str(payload.get("content") or ""))
        if any(call.call_id == call_id for call in self.emitted_order):
            # 同批调用的后续结果：调用消息已合成过，直接补 tool 消息。
            self.answered_calls.add(call_id)
            self.messages.append({"role": "tool", "tool_call_id": call_id, "content": content})
            return
        if all(call.call_id != call_id for call in self.pending_calls):
            return  # 孤儿结果（坏日志）：没有可配对的调用，不发进 provider。
        # 正常流：本步的全部调用此刻都已可见（结果按序到达），成批合成
        # 一条 assistant 消息（provider 真实发出时的形状），本结果随批补上；
        # 兄弟结果到达时走上面的"后续结果"分支。
        self.flush_emitted_unanswered()
        batch = self.pending_calls[:]
        self.pending_calls.clear()
        self.emitted_order.extend(batch)
        self.emit_assistant_batch(batch)
        self.answered_calls.add(call_id)
        self.messages.append({"role": "tool", "tool_call_id": call_id, "content": content})


def build_model_projection(
    events: Sequence[ChatEventView],
    *,
    supports_vision: bool = False,
    attachment_data_urls: Mapping[str, str] | None = None,
    thinking_enabled: bool = False,
    language: str | None = None,
) -> list[dict[str, object]]:
    """provider 消息：有效摘要块 + 未被摘要/重试遮挡的事件 → OpenAI 消息。

    - 摘要块排在最前；每个摘要的 `shadowed_seqs` 才是它遮挡的事件集合。
    - 已结束轮次的 thinking 不回传；当前未闭合轮次的 `assistant(tool_calls)` 在启用思考
      或记录了该步思考时携带 `reasoning_content`，满足 DeepSeek 思考模式多步工具链契约。
    - 引用报告是 user 上下文块。
    - 中间步骤的 tool/call 合成 assistant `tool_calls` 消息、配对 result 合成
      `role:tool` 消息；同批调用合成一条 assistant 消息。`assistant/step` 提供该步
      正文与思考，旧日志没有这条事件时 content 为 None。
    - 有调用无结果时合成 `TOOL_OUTCOME_UNKNOWN` 错误结果，不假装成功、也不藏悬空调用。
    - `tool/result_pruned` 替换对应原文（裁剪只影响这里，不改日志原文）。
    - 被重试取代的 turn：保留 user/reference，丢弃旧回答与工具轨迹。
    - 图片只出现在 user 消息：视觉模型收到 `image_url` data URL，文本模型收到明确占位。
    - repeat_guard 的 loop_notice 只属于它触发的那一轮：旧轮次的提醒是已经消化过的噪声，
      重放会让"第 N 次调用"的陈旧提醒随每次请求永久累积——只保留最后一轮的。
    """
    urls = attachment_data_urls or {}
    summaries = active_summary_events(events)
    shadowed = shadowed_event_seqs(events)
    superseded = superseded_turn_ids(events)
    superseded_users = superseded_user_message_seqs(events)
    last_turn_id, last_user_seq, active_turn_open = _model_pre_scan(
        events,
        shadowed=shadowed,
        superseded=superseded,
        superseded_users=superseded_users,
    )
    pruned_content = _pruned_tool_content(events, shadowed)
    messages: list[dict[str, object]] = [
        {"role": "user", "content": format_summary_block(summary.payload, language=language)}
        for summary in summaries
    ]
    state = _ModelProjectionState(
        messages=messages,
        last_turn_id=last_turn_id,
        last_user_seq=last_user_seq,
        active_turn_open=active_turn_open,
        thinking_enabled=thinking_enabled,
    )
    env = _ModelProjectionEnv(
        urls=urls,
        supports_vision=supports_vision,
        language=language,
        last_turn_id=last_turn_id,
        superseded=superseded,
        superseded_users=superseded_users,
        pruned_content=pruned_content,
    )
    for event in events:
        if event.seq in shadowed or not event.payload_ok:
            continue
        state.apply_event(event, env)
    state.flush_boundary()
    return state.messages


@dataclass(frozen=True)
class _PendingCall:
    call_id: str
    name: str
    arguments: str
    seq: int = 0
    step: int = 0
    turn_id: str = ""


def _assistant_tool_calls_message(
    batch: list[_PendingCall],
    step_text: dict[tuple[str, int], str],
    step_thinking: dict[tuple[str, int], str] | None = None,
    *,
    in_active_turn: bool = False,
    thinking_enabled: bool = False,
) -> dict[str, object]:
    """一批 tool/call → 一条 assistant `tool_calls` 消息（provider 真实发出时的形状）。

    `content` 取该 turn 该步 `assistant/step` 落下的正文；旧日志没有这条事件时为 None。
    当前未闭合轮次在启用思考或已记录该步思考时附带 `reasoning_content`。
    """
    key = (batch[0].turn_id, batch[0].step) if batch else ("", 0)
    content = step_text.get(key) if batch else None
    recorded_thinking = (step_thinking or {}).get(key, "") if batch else ""
    message: dict[str, object] = {
        "role": "assistant",
        "content": content or None,
        "tool_calls": [
            {
                "id": call.call_id,
                "type": "function",
                "function": {"name": call.name, "arguments": call.arguments},
            }
            for call in batch
        ],
    }
    if in_active_turn and (thinking_enabled or bool(recorded_thinking)):
        message["reasoning_content"] = recorded_thinking
    return message
