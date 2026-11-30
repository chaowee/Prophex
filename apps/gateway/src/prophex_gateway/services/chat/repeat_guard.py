"""重复工具调用的提醒链。

按 `(tool name, canonical JSON args)` 计数：连续第 3/5/8 次时返回一条模型可见提醒；
换一个不同的 tool/args 就重置。只提示不阻断——真正的硬上限在 `turn_budget.py`。
"""

from __future__ import annotations

import json
from dataclasses import dataclass

from prophex_gateway.models.chat import ChatToolCallPlan


def canonical_arguments(arguments: str) -> str:
    """同一 JSON 的键序/空白差异不应算成不同调用。"""
    try:
        parsed = json.loads(arguments)
    except json.JSONDecodeError:
        return arguments
    return json.dumps(parsed, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


@dataclass(frozen=True)
class RepeatNotice:
    """同一工具+参数连续触发的提醒。`model_text` 是模型面的固定中文（提示词口径，
    由测试钉住）；用户面的句子由 loop 按语言表渲染，不走这份文本。"""

    tool_name: str
    count: int

    @property
    def model_text(self) -> str:
        return (
            f"同一工具 {self.tool_name} 与相同参数已连续调用 {self.count} 次；"
            "先看已有结果，需要刷新再说。"
        )


def record_repeated_calls(
    state: dict[str, object], calls: list[ChatToolCallPlan]
) -> RepeatNotice | None:
    """同 tool+args 连续出现 3/5/8 次时返回一次提醒。

    链是“连续”的：换一个不同的 tool/args 就重置；同一批里也按调用顺序推进。
    """
    last = state.get("last")
    raw_count = state.get("count", 0)
    count = raw_count if isinstance(raw_count, int) else 0
    notice: RepeatNotice | None = None
    for call in calls:
        key = (call.name, canonical_arguments(call.arguments))
        if key == last:
            count += 1
        else:
            last, count = key, 1
        state["last"] = last
        state["count"] = count
        if count in (3, 5, 8):
            notice = RepeatNotice(tool_name=call.name, count=count)
    return notice
