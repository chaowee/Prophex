"""投影环节的文本、附件与工具结果构造辅助。"""

from __future__ import annotations

import json
from collections.abc import Mapping, Sequence

from pydantic import ValidationError

from prophex_gateway.localization import localize, resolve_error_message, tool_outcome_message
from prophex_gateway.models.chat import (
    ChatAttachmentModel,
    ChatUiAssistantMessage,
    ChatUiErrorItem,
    ChatUiItem,
)
from prophex_gateway.services.chat.formatting import (
    _RESULT_PREVIEW_MAX_CHARS,
    truncate,
)


def join_non_empty(parts: Sequence[str]) -> str:
    return "\n\n".join(part for part in parts if part)


def insert_before_turn_errors(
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


_TURN_END_INTERRUPTED_CODES = {
    # 收口写入的语义码；旧日志只有 "interrupted"，两代收口文案都带着
    # 「已流出的内容不会再补写」的承诺，归到 recovered 那一句。
    "turn_interrupted_recovered": "turn_interrupted_recovered",
    "turn_interrupted_process_exit": "turn_interrupted_process_exit",
    "interrupted": "turn_interrupted_recovered",
}


def turn_end_message(status: str, error: object, language: str | None) -> str:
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


def tool_result_preview(payload: dict[str, object], language: str | None) -> str:
    """工具结果的 UI 预览。错误结果按码取当前语言文案再重排成同形 JSON
    （zh 面即原文，形状不变）；成功结果是会话内容，原样截断。"""
    content = str(payload.get("content") or "")
    if not payload.get("is_error"):
        return truncate(content, _RESULT_PREVIEW_MAX_CHARS)
    parsed = _error_code_and_message(content)
    if parsed is None:
        meta_value = payload.get("meta")
        code = (
            str(meta_value.get("code"))
            if isinstance(meta_value, dict) and meta_value.get("code")
            else ""
        )
        if not code:
            return truncate(content, _RESULT_PREVIEW_MAX_CHARS)
        parsed = (code, "")
    code, persisted = parsed
    meta = payload.get("meta")
    meta_map = meta if isinstance(meta, dict) else {}
    raw_params = meta_map.get("params", payload.get("error_params"))
    params = raw_params if isinstance(raw_params, dict) else None
    message_key_value = meta_map.get("message_key")
    message_key = message_key_value if isinstance(message_key_value, str) else None
    message = tool_outcome_message(
        code,
        persisted,
        language,
        params=params,
        message_key=message_key,
    )
    return truncate(
        json.dumps({"code": code, "message": message}, ensure_ascii=False),
        _RESULT_PREVIEW_MAX_CHARS,
    )


def attachment_models(payload: dict[str, object]) -> list[ChatAttachmentModel]:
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


def user_model_content(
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
    if not supports_vision:
        note = localize("chat.user_message.vision_unsupported", language, count=len(attachments))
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
        note = localize("chat.user_message.images_missing", language, count=missing)
        if parts and parts[0].get("type") == "text":
            parts[0]["text"] = f"{parts[0]['text']}\n\n{note}"
        else:
            parts.insert(0, {"type": "text", "text": note})
    return parts
