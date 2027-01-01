"""全仓统一的 LLM JSON 对象提取与损坏字符检测（分析角色、战略研报、连通性探测共用）。"""

from __future__ import annotations

import json
from dataclasses import dataclass

from prophex_gateway.json_types import JSONObject, is_json_object


@dataclass(frozen=True)
class ParsedLlmJson:
    payload: JSONObject
    fenced: bool
    trailing_chars: int


def contains_replacement_char(value: object) -> bool:
    """递归检测 Unicode 替换字符（U+FFFD），防止截断/乱码文本落库。"""
    if isinstance(value, str):
        return "\ufffd" in value
    if isinstance(value, dict):
        return any(
            contains_replacement_char(k) or contains_replacement_char(v) for k, v in value.items()
        )
    if isinstance(value, list):
        return any(contains_replacement_char(item) for item in value)
    return False


def parse_llm_json_object(
    raw_output: str,
    *,
    allow_leading_prose: bool = False,
    reject_replacement_char: bool = True,
) -> ParsedLlmJson:
    """把 LLM 正文提取为单个 JSON 对象。

    - 自动去除 UTF-8 BOM 与单层 Markdown 围栏；
    - 使用 `JSONDecoder().raw_decode` 容忍对象后的解释性尾注（不被尾注里的 `}` 截坏）；
    - 默认拒绝含 U+FFFD 损坏字符的对象。
    """
    text = raw_output.strip().lstrip("\ufeff")
    fenced = text.startswith("```")
    fence_tail = ""
    if fenced:
        body = text[3:].lstrip()
        for tag in ("json", "JSON", "javascript", "JS"):
            if body.startswith(tag):
                body = body[len(tag) :].lstrip()
                break
        closing = body.rfind("```")
        if closing < 0:
            raise ValueError("provider_json_markdown_fence")
        text = body[:closing].strip()
        fence_tail = body[closing + 3 :].strip()

    if allow_leading_prose and not text.startswith("{"):
        brace_idx = text.find("{")
        if brace_idx >= 0:
            text = text[brace_idx:]

    payload, end = json.JSONDecoder().raw_decode(text)
    if not is_json_object(payload):
        raise ValueError("provider_invalid_json_shape")
    if reject_replacement_char and contains_replacement_char(payload):
        raise ValueError("provider_text_corrupted_replacement_char")
    trailing = text[end:].strip()
    if fence_tail:
        trailing = f"{trailing}\n{fence_tail}".strip()
    return ParsedLlmJson(payload=payload, fenced=fenced, trailing_chars=len(trailing))
