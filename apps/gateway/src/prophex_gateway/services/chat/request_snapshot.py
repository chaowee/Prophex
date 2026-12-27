"""Chat 请求快照。

每个 turn 在 `turn/start` payload 里留一份 model-visible 输入的紧凑快照：
system prompt 全文 + sha256、工具 schema 全文 + sha256、provider/model/上下文窗口、
采样参数。它用于复盘、离线评估和“这次到底喂了什么”的审计；不存 api key、不存 base_url。
"""

from __future__ import annotations

import hashlib
import json

from prophex_gateway.contracts.generated import ANALYSIS_TIMEFRAMES
from prophex_gateway.localization import localize
from prophex_gateway.models.chat import ChatRunParams
from prophex_gateway.models.symbols import is_valid_symbol, normalize_symbol_code
from prophex_gateway.services.infra.provider_catalog import DEEPSEEK_PROVIDER_ID, context_window_for


def _sha256(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _canonical_json(value: object) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def normalize_workspace_view(
    workspace_symbol: str | None,
    workspace_timeframe: str | None,
) -> tuple[str | None, str | None]:
    symbol = normalize_symbol_code(workspace_symbol or "")
    valid_symbol = symbol if is_valid_symbol(symbol) else None
    timeframe = (workspace_timeframe or "").strip()
    valid_timeframe = timeframe if timeframe in ANALYSIS_TIMEFRAMES else None
    return valid_symbol, valid_timeframe


def compose_turn_system_prompt(
    base_prompt: str,
    *,
    language: str,
    workspace_symbol: str | None = None,
    workspace_timeframe: str | None = None,
) -> str:
    """按当前工作台图表视图附加只读上下文；未提供时逐字保持基础 system prompt。"""
    symbol, timeframe = normalize_workspace_view(workspace_symbol, workspace_timeframe)
    if symbol is None and timeframe is None:
        return base_prompt
    parts: list[str] = []
    if symbol is not None:
        parts.append(localize("chat.prompt.workspace_symbol", language, symbol=symbol))
    if timeframe is not None:
        parts.append(localize("chat.prompt.workspace_timeframe", language, timeframe=timeframe))
    separator = localize("format.sentence_separator", language)
    joined = separator.join(parts)
    header = localize("chat.prompt.workspace_view_header", language)
    instruction = localize("chat.prompt.workspace_view_instruction", language, parts=joined)
    return f"{base_prompt}\n\n{header}\n{instruction}"


def build_request_snapshot(
    *,
    prompt: str,
    tools: list[dict[str, object]],
    params: ChatRunParams,
    web_enabled: bool,
) -> dict[str, object]:
    """构造 `turn/start.request`；字段名是审计契约，不在别处重复。"""
    return {
        "provider": DEEPSEEK_PROVIDER_ID,
        "model": params.model,
        "context_window": context_window_for(params.model),
        "web_enabled": web_enabled,
        "params": {
            "max_tokens": params.max_tokens,
            "thinking_enabled": params.thinking_enabled,
            "reasoning_effort": params.reasoning_effort,
            "stream_idle_timeout_seconds": params.stream_idle_timeout_seconds,
        },
        "prompt": {"text": prompt, "sha256": _sha256(prompt)},
        "tools": {"schemas": tools, "sha256": _sha256(_canonical_json(tools))},
    }
