"""Chat 工具结果工厂：成功 payload 落成 JSON 文本，失败落成 `{code, message}` 并携带语义参数。"""

from __future__ import annotations

import json
from typing import Any

from prophex_gateway.localization import render_tool_outcome_text
from prophex_gateway.models.chat import ChatToolOutcome
from prophex_gateway.services.chat.search import WebSearchError
from prophex_gateway.services.infra.json_encoding import json_default


def ok_outcome(payload: dict[str, Any], meta: dict[str, object] | None = None) -> ChatToolOutcome:
    return ChatToolOutcome(
        content=json.dumps(payload, ensure_ascii=False, default=json_default),
        meta=meta or {},
    )


def error_outcome(
    code: str,
    message: str | None = None,
    *,
    params: dict[str, Any] | None = None,
    message_key: str | None = None,
    language: str | None = None,
) -> ChatToolOutcome:
    """失败结局：`meta` 保留语义码与参数，投影据此按当前语言重新渲染。"""
    structured = params is not None or message is None
    resolved_params = dict(params or {})
    resolved_message = (
        render_tool_outcome_text(
            code,
            language,
            params=resolved_params,
            message_key=message_key,
            fallback=message,
        )
        if structured
        else str(message)
    )
    meta: dict[str, object] = {"code": code}
    if structured:
        meta["params"] = resolved_params
        if message_key is not None:
            meta["message_key"] = message_key
    return ChatToolOutcome(
        content=json.dumps(
            {"code": code, "message": resolved_message},
            ensure_ascii=False,
            default=json_default,
        ),
        meta=meta,
        is_error=True,
    )


def web_error_outcome(exc: WebSearchError) -> ChatToolOutcome:
    detail = exc.detail or exc.code
    if exc.code.startswith("http_"):
        return error_outcome(
            exc.code,
            params={"detail": detail},
            message_key="chat.tool.outcome.http_error",
        )
    return error_outcome(exc.code, params={"detail": detail})
