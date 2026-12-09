"""事件日志的 UI 与模型历史投影。

投影是纯函数：输入按 seq 排好的事件，输出 UI 条目或 provider 消息；不读存储、
不写事件。放在独立模块是为了让 `ChatSessionStore` 只负责事件日志与缓存，压缩/
循环/路由都从同一份投影语义取数。
"""

from __future__ import annotations

import json
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any, Literal, cast

from pydantic import ValidationError

from prophex_gateway.localization import (
    normalize_output_language,
    resolve_error_message,
    tool_outcome_message,
)
from prophex_gateway.models.chat import (
    ChatAttachmentModel,
    ChatMessagesResponse,
    ChatToolTraceItem,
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
    _RESULT_PREVIEW_MAX_CHARS,
    TOOL_OUTCOME_UNKNOWN_CONTENT,
    as_int,
    as_str_list,
    format_reference_context_block,
    format_reference_report_title,
    format_summary_block,
    optional_str,
    summarize_arguments,
    truncate,
)
from prophex_gateway.services.infra.protocols import ChatEventView


def _join_non_empty(parts: Sequence[str]) -> str:
    return "\n\n".join(part for part in parts if part)


def _insert_before_turn_errors(
    items: list[ChatUiItem], turn_id: str, assistant_item: ChatUiAssistantMessage
) -> None:
    if turn_id:
        insert_at = len(items)
        while insert_at > 0:
            tail = items[insert_at - 1]
            if isinstance(tail, ChatUiErrorItem) and tail.turn_id == turn_id:
                insert_at -= 1
            else:
                break
        items.insert(insert_at, assistant_item)
        return
    items.append(assistant_item)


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
    items: list[ChatUiItem] = []
    referenced: dict[str, str] = {}
    step_texts: list[str] = []
    step_thinkings: list[str] = []
    pending_thinking: str | None = None
    pending_trace: list[ChatToolTraceItem] = []
    turn_step_seq: int | None = None
    open_turn: ChatEventView | None = None
    current_turn_id = ""
    last_turn_id: str | None = None
    turn_had_assistant = False
    turn_error_seen = False
    for event in events:
        if not event.payload_ok:
            continue
        payload = event.payload
        if event.type == "turn/start":
            current_turn_id = str(payload.get("turn_id") or "")
            last_turn_id = current_turn_id or None
            open_turn = event
            turn_had_assistant = False
            turn_error_seen = False
            step_texts = []
            step_thinkings = []
            pending_thinking = None
            pending_trace = []
            turn_step_seq = None
            continue
        if event.type == "turn/end":
            open_turn = None
            status = str(payload.get("status") or "")
            turn_id = str(payload.get("turn_id") or current_turn_id)
            if current_turn_id not in superseded:
                if status in {"cancelled", "interrupted", "failed"} and not turn_had_assistant:
                    merged_text = _join_non_empty(step_texts)
                    merged_thinking = (
                        _join_non_empty(
                            [*step_thinkings, *([pending_thinking] if pending_thinking else [])]
                        )
                        or None
                    )
                    if merged_text or merged_thinking is not None or pending_trace:
                        turn_had_assistant = True
                        seq_anchor = turn_step_seq if turn_step_seq is not None else event.seq
                        _insert_before_turn_errors(
                            items,
                            turn_id,
                            ChatUiAssistantMessage(
                                seq=seq_anchor,
                                message_id=f"msg_step_{turn_id or seq_anchor}",
                                turn_id=turn_id,
                                text=merged_text,
                                thinking=merged_thinking,
                                tool_trace=list(pending_trace),
                                finish_reason=status,
                                partial=True,
                            ),
                        )
                if status == "failed" and not turn_error_seen:
                    items.append(
                        ChatUiErrorItem(
                            seq=event.seq,
                            turn_id=turn_id or None,
                            code="turn_failed",
                            message=resolve_error_message("turn_failed_no_reason", language),
                        )
                    )
                elif status in {"cancelled", "interrupted"} and not turn_had_assistant:
                    error = payload.get("error")
                    message = _turn_end_message(status, error, language)
                    items.append(
                        ChatUiTurnNotice(
                            seq=event.seq,
                            turn_id=turn_id,
                            # 上面的成员检查就是校验：status 只可能是这两个字面量之一。
                            status=cast(Literal["cancelled", "interrupted"], status),
                            message=message,
                        )
                    )
            step_texts = []
            step_thinkings = []
            pending_thinking = None
            pending_trace = []
            turn_step_seq = None
            continue
        if current_turn_id in superseded and event.type not in {
            "user/message",
            "reference/report",
            "compaction/summary",
        }:
            continue
        if event.type == "user/message":
            if event.seq in superseded_users:
                continue
            items.append(
                ChatUiUserMessage(
                    seq=event.seq,
                    message_id=str(payload.get("message_id") or ""),
                    turn_id=current_turn_id,
                    content=str(payload.get("content") or ""),
                    referenced_report_ids=as_str_list(payload.get("referenced_report_ids")),
                    attachments=_attachment_models(payload),
                    edited=bool(payload.get("supersedes_message_id")),
                )
            )
        elif event.type == "reference/report":
            report_id = str(payload.get("report_id") or "")
            report = payload.get("report")
            title = format_reference_report_title(report, language)
            if report_id:
                referenced[report_id] = title
        elif event.type == "assistant/thinking":
            pending_thinking = str(payload.get("text") or "")
            turn_step_seq = event.seq
        elif event.type == "assistant/step":
            s_text = str(payload.get("text") or "")
            if s_text:
                step_texts.append(s_text)
            s_thinking = str(payload.get("thinking") or "")
            if s_thinking:
                step_thinkings.append(s_thinking)
            turn_step_seq = event.seq
        elif event.type == "tool/call":
            pending_trace.append(
                ChatToolTraceItem(
                    call_id=str(payload.get("call_id") or ""),
                    name=str(payload.get("name") or ""),
                    arguments_summary=summarize_arguments(str(payload.get("arguments") or "")),
                    is_error=False,
                )
            )
            turn_step_seq = event.seq
        elif event.type == "tool/result":
            # 结果按调用顺序回收；找不到配对调用的孤儿结果只可能来自坏日志，跳过
            # （渲染一个没有名字没有参数的"工具"是编造形状）。
            call_id = str(payload.get("call_id") or "")
            match = next((item for item in pending_trace if item.call_id == call_id), None)
            if match is None:
                continue
            match.is_error = bool(payload.get("is_error"))
            match.as_of = optional_str(payload.get("as_of"))
            match.source = optional_str(payload.get("source"))
            match.truncated = bool(payload.get("truncated"))
            match.result_preview = _tool_result_preview(payload, language)
            turn_step_seq = event.seq
        elif event.type == "assistant/message":
            turn_had_assistant = True
            msg_text = str(payload.get("text") or "")
            merged_text = _join_non_empty([*step_texts, msg_text])
            merged_thinking = (
                _join_non_empty(
                    [*step_thinkings, *([pending_thinking] if pending_thinking else [])]
                )
                or None
            )
            items.append(
                ChatUiAssistantMessage(
                    seq=event.seq,
                    message_id=str(payload.get("message_id") or ""),
                    turn_id=current_turn_id,
                    text=merged_text,
                    thinking=merged_thinking,
                    tool_trace=pending_trace,
                    finish_reason=optional_str(payload.get("finish_reason")),
                    partial=bool(payload.get("partial")),
                )
            )
            step_texts = []
            step_thinkings = []
            pending_thinking = None
            pending_trace = []
            turn_step_seq = None
        elif event.type == "compaction/summary":
            shadowed = payload.get("shadowed_seqs")
            items.append(
                ChatUiCompactionSeparator(
                    seq=event.seq,
                    summary=str(payload.get("summary") or ""),
                    shadowed_count=len(shadowed) if isinstance(shadowed, list) else 0,
                )
            )
        elif event.type == "session/error":
            turn_error_seen = True
            items.append(
                ChatUiErrorItem(
                    seq=event.seq,
                    turn_id=current_turn_id or None,
                    code=str(payload.get("code") or ""),
                    message=session_error_message(payload, language),
                )
            )
        # tool/result_pruned 只改模型历史（菜单读原文）。
    if open_turn is not None:
        items.append(
            ChatUiGenerating(
                seq=open_turn.seq,
                turn_id=str(open_turn.payload.get("turn_id") or ""),
                model=optional_str(open_turn.payload.get("model")),
            )
        )
    retryable_turn_id = None
    if open_turn is None and last_turn_id is not None:
        if retry_source_from_events(events, last_turn_id) is not None:
            retryable_turn_id = last_turn_id
    return ChatMessagesResponse(
        items=items,
        referenced_reports=referenced,
        retryable_turn_id=retryable_turn_id,
    )


_TURN_END_INTERRUPTED_CODES = {
    # 收口写入的语义码；旧日志只有 "interrupted"，两代收口文案都带着
    # 「已流出的内容不会再补写」的承诺，归到 recovered 那一句。
    "turn_interrupted_recovered": "turn_interrupted_recovered",
    "turn_interrupted_process_exit": "turn_interrupted_process_exit",
    "interrupted": "turn_interrupted_recovered",
}


def _turn_end_message(status: str, error: object, language: str | None) -> str:
    """turn/end 终态提示：事件只存状态与语义码，句子在这里按当前语言取。

    收口码按表映射；认不得的码若带 message 则照说（未知来源的原话不替它编），
    否则按状态给通用句。"""
    generic = "turn_cancelled_no_output" if status == "cancelled" else "turn_interrupted_generic"
    message = resolve_error_message(generic, language)
    if isinstance(error, dict):
        code = error.get("code")
        if isinstance(code, str) and code in _TURN_END_INTERRUPTED_CODES:
            return resolve_error_message(_TURN_END_INTERRUPTED_CODES[code], language)
        text = error.get("message")
        if isinstance(text, str) and text:
            return text
    return message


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


def _error_code_and_message(content: str) -> tuple[str, str] | None:
    """错误结果的语义码与原文：`{"code", "message"}`（工具面）或
    `{"error": {"code", "message"}}`（悬空收尾）两种形状；读不出返回 None。"""
    try:
        parsed = json.loads(content)
    except json.JSONDecodeError:
        return None
    if not isinstance(parsed, dict):
        return None
    error = parsed.get("error")
    if isinstance(error, dict) and isinstance(error.get("code"), str):
        return error["code"], str(error.get("message") or "")
    if isinstance(parsed.get("code"), str):
        return parsed["code"], str(parsed.get("message") or "")
    return None


def _tool_result_preview(payload: dict[str, object], language: str | None) -> str:
    """工具结果的 UI 预览。错误结果按码取当前语言文案再重排成同形 JSON
    （zh 面即原文，形状不变）；成功结果是会话内容，原样截断。"""
    content = str(payload.get("content") or "")
    if not payload.get("is_error"):
        return truncate(content, _RESULT_PREVIEW_MAX_CHARS)
    parsed = _error_code_and_message(content)
    if parsed is None:
        meta = payload.get("meta")
        code = str(meta.get("code")) if isinstance(meta, dict) and meta.get("code") else ""
        if not code:
            return truncate(content, _RESULT_PREVIEW_MAX_CHARS)
        parsed = (code, "")
    code, persisted = parsed
    message = tool_outcome_message(code, persisted, language)
    return truncate(
        json.dumps({"code": code, "message": message}, ensure_ascii=False),
        _RESULT_PREVIEW_MAX_CHARS,
    )


def _attachment_models(payload: dict[str, object]) -> list[ChatAttachmentModel]:
    raw = payload.get("attachments")
    if not isinstance(raw, list):
        return []
    models: list[ChatAttachmentModel] = []
    for item in raw:
        if not isinstance(item, dict):
            continue
        try:
            models.append(ChatAttachmentModel.model_validate(item))
        except ValidationError:
            # 坏日志里的附件元数据不当成"一张图"；它与 payload 读不出来同一处理。
            continue
    return models


def _user_model_content(
    content: str,
    attachments: list[ChatAttachmentModel],
    *,
    supports_vision: bool,
    attachment_data_urls: Mapping[str, str],
    language: str | None = None,
) -> str | list[dict[str, object]]:
    """`user/message` → provider content。

    视觉模型：text part + 每张图一个 `image_url`（`detail=high`，K 线文字/坐标轴要原分辨率）。
    文本模型：明确说图片未随本轮发送，不删历史、也不假装模型看过。
    """
    if not attachments:
        return content
    english = normalize_output_language(language) == "en-US"
    if not supports_vision:
        note = (
            f"[The user attached {len(attachments)} image(s); the current model does not support "
            "vision, so the image(s) were not sent in this turn.]"
            if english
            else f"[用户发送了 {len(attachments)} 张图片；当前模型不支持读图，图片未随本轮发送。]"
        )
        return f"{content}\n\n{note}" if content else note
    parts: list[dict[str, object]] = []
    if content:
        parts.append({"type": "text", "text": content})
    missing = 0
    for attachment in attachments:
        data_url = attachment_data_urls.get(attachment.attachment_id)
        if data_url:
            parts.append({"type": "image_url", "image_url": {"url": data_url, "detail": "high"}})
        else:
            missing += 1
    if missing:
        note = (
            f"[{missing} image file(s) are missing and could not be sent in this turn.]"
            if english
            else f"[有 {missing} 张图片文件缺失，未能随本轮发送。]"
        )
        if parts and parts[0].get("type") == "text":
            parts[0]["text"] = f"{parts[0]['text']}\n\n{note}"
        else:
            parts.insert(0, {"type": "text", "text": note})
    return parts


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
    active_turn_open = terminal_after_user_seq == 0
    pruned_content: dict[int, str] = {}
    for event in events:
        if event.type != "tool/result_pruned":
            continue
        original_seq = as_int(event.payload.get("original_seq"))
        if original_seq not in shadowed:
            pruned_content[original_seq] = str(event.payload.get("content") or "")
    messages: list[dict[str, object]] = [
        {"role": "user", "content": format_summary_block(summary.payload, language=language)}
        for summary in summaries
    ]
    pending_calls: list[_PendingCall] = []
    # 已合成进 assistant 消息的调用（按序）与已发出结果消息的调用：两者的差集
    # 就是"兄弟调用还没等到结果"，流末尾统一补 UNKNOWN。
    emitted_order: list[_PendingCall] = []
    answered_calls: set[str] = set()
    step_text: dict[tuple[str, int], str] = {}
    step_thinking: dict[tuple[str, int], str] = {}
    current_turn_id = ""

    def emit_assistant_batch(batch: list[_PendingCall]) -> None:
        in_active_turn = active_turn_open and bool(batch) and batch[0].seq > last_user_seq
        messages.append(
            _assistant_tool_calls_message(
                batch,
                step_text,
                step_thinking,
                in_active_turn=in_active_turn,
                thinking_enabled=thinking_enabled,
            )
        )

    def flush_emitted_unanswered() -> None:
        """已发出 `assistant(tool_calls)` 但结果缺失的调用，在下一条非兄弟消息前补齐 UNKNOWN。"""
        for call in emitted_order:
            if call.call_id not in answered_calls:
                answered_calls.add(call.call_id)
                messages.append(
                    {
                        "role": "tool",
                        "tool_call_id": call.call_id,
                        "content": TOOL_OUTCOME_UNKNOWN_CONTENT,
                    }
                )

    def flush_boundary() -> None:
        """边界（消息切换 / 投影结束）：
        此刻之后不再有这些调用的结果事件，未答复的全部补 UNKNOWN。"""
        flush_emitted_unanswered()
        if not pending_calls:
            return
        batch = pending_calls[:]
        pending_calls.clear()
        emitted_order.extend(batch)
        emit_assistant_batch(batch)
        for call in batch:
            answered_calls.add(call.call_id)
            messages.append(
                {
                    "role": "tool",
                    "tool_call_id": call.call_id,
                    "content": TOOL_OUTCOME_UNKNOWN_CONTENT,
                }
            )

    for event in events:
        if event.seq in shadowed or not event.payload_ok:
            continue
        payload = event.payload
        if event.type == "turn/start":
            current_turn_id = str(payload.get("turn_id") or "")
            continue
        if current_turn_id in superseded and event.type not in {
            "user/message",
            "reference/report",
            "compaction/summary",
        }:
            continue
        if event.type == "user/message":
            if event.seq in superseded_users:
                continue
            flush_boundary()
            messages.append(
                {
                    "role": "user",
                    "content": _user_model_content(
                        str(payload.get("content") or ""),
                        _attachment_models(payload),
                        supports_vision=supports_vision,
                        attachment_data_urls=urls,
                        language=language,
                    ),
                }
            )
        elif event.type == "reference/report":
            flush_boundary()
            messages.append(
                {
                    "role": "user",
                    "content": format_reference_context_block(payload, language=language),
                }
            )
        elif event.type == "step/start":
            # 重复工具提醒是模型可见的，但不是一个用户消息；只进模型历史。
            # 只保留最后一轮的提醒：旧轮次的提醒在它那一轮里已经生效过，
            # 重放它们只会把陈旧的"第 N 次调用"累积成永久上下文。
            if current_turn_id != last_turn_id:
                continue
            notice = payload.get("loop_notice")
            if isinstance(notice, str) and notice:
                flush_boundary()
                prefix = (
                    "[System notice]"
                    if normalize_output_language(language) == "en-US"
                    else "[系统提醒]"
                )
                messages.append({"role": "user", "content": f"{prefix} {notice}"})
        elif event.type == "assistant/step":
            step = as_int(payload.get("step"))
            text = str(payload.get("text") or "")
            if step and text:
                step_text[(current_turn_id, step)] = text
            if step and "thinking" in payload:
                step_thinking[(current_turn_id, step)] = str(payload.get("thinking") or "")
        elif event.type == "tool/call":
            pending_calls.append(
                _PendingCall(
                    seq=event.seq,
                    call_id=str(payload.get("call_id") or ""),
                    name=str(payload.get("name") or ""),
                    arguments=str(payload.get("arguments") or ""),
                    step=as_int(payload.get("step")),
                    turn_id=current_turn_id,
                )
            )
        elif event.type == "tool/result":
            call_id = str(payload.get("call_id") or "")
            content = pruned_content.get(event.seq, str(payload.get("content") or ""))
            if any(call.call_id == call_id for call in emitted_order):
                # 同批调用的后续结果：调用消息已合成过，直接补 tool 消息。
                answered_calls.add(call_id)
                messages.append({"role": "tool", "tool_call_id": call_id, "content": content})
                continue
            if all(call.call_id != call_id for call in pending_calls):
                continue  # 孤儿结果（坏日志）：没有可配对的调用，不发进 provider。
            # 正常流：本步的全部调用此刻都已可见（结果按序到达），成批合成
            # 一条 assistant 消息（provider 真实发出时的形状），本结果随批补上；
            # 兄弟结果到达时走上面的"后续结果"分支。
            flush_emitted_unanswered()
            batch = pending_calls[:]
            pending_calls.clear()
            emitted_order.extend(batch)
            emit_assistant_batch(batch)
            answered_calls.add(call_id)
            messages.append({"role": "tool", "tool_call_id": call_id, "content": content})
        elif event.type == "assistant/message":
            flush_boundary()
            messages.append({"role": "assistant", "content": str(payload.get("text") or "")})
        # compaction/summary（已在开头放出）、assistant/thinking、turn/*、
        # assistant/step（只提供 tool_calls 消息的 content/reasoning_content）、
        # session/error、tool/result_pruned：不单独成消息。
    flush_boundary()
    return messages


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
