"""提示词的**体积账**：一份提示词有多大、花在哪几层、有没有超预算。

为什么需要它：一次分析的 prompt 是逐层拼出来的，而层可以长（历史实测里最长的一层到过
三十几万字符）。没有账的表现是"某天开始一次分析变慢变贵了"而没人知道从哪一层长的——
没有测量，这一格就**只剩注释说它重要**。

`PROMPT_SIZE_BUDGET_CHARS` 是**预算**，与色预算同一条纪律：**只降不升**。改大它必须是一次
有意识的决定，并在这里写清理由；改小随时可以。
"""

from __future__ import annotations

from typing import Final

from prophex_gateway.services.prompt_builder.zh_role_contracts import ZH_SECTION_HEADINGS

PROMPT_SIZE_BUDGET_CHARS: Final = 200_000
"""一份提示词的字符预算。

在消除评估层文字+JSON双印、剔除内部 debug 字典、收紧受众边界并压缩上游摘要后，
全层满载提示词体积显著下降，预算收紧至 200,000 字符（严守只降不升纪律）。
"""

_MAX_REPORTED_LAYERS: Final = 4

#: 渲染层写出的标题全集。逐层量体积时按它们切段。
#:
#: 只收中文标题：英文那一侧由 `section_heading(key, "en-US")` 取，键集相同、文本不同。
#: 漏掉英文标题的后果只是"英文 prompt 逐层量不到"（总量仍然量得到），而把它也列进来
#: 等于在这里多养一份要跟着改的表。
_HEADINGS: Final[frozenset[str]] = frozenset(ZH_SECTION_HEADINGS.values())


def layer_sizes(full_prompt: str) -> dict[str, int]:
    """按 `=== 标题 ===` 切开，逐层的字符数（每层含它自己的标题行）。

    标题之前的头部文字（角色指令那几行）不进任何一层：它不是"层"，量它只会让
    "最大的一层"看起来是它。
    """
    sizes: dict[str, int] = {}
    current: str | None = None
    for line in full_prompt.splitlines(keepends=True):
        stripped = line.strip()
        if stripped in _HEADINGS:
            current = stripped
        if current is not None:
            sizes[current] = sizes.get(current, 0) + len(line)
    return sizes


def largest_layers(full_prompt: str, *, limit: int = _MAX_REPORTED_LAYERS) -> list[tuple[str, int]]:
    """最大的几层（标题, 字符数），降序。告警里带上它才有可操作性。"""
    return sorted(layer_sizes(full_prompt).items(), key=lambda item: -item[1])[:limit]


def exceeds_budget(full_prompt: str) -> bool:
    return len(full_prompt) > PROMPT_SIZE_BUDGET_CHARS
