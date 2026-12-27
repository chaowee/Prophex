"""Chat turn 的硬预算。

 明确“不设硬步数上限”； 采用24 步 / 60 次工具 / 15 分钟：
只读助手没有理由无限循环，超限要以 `budget_exhausted` 终止并说明原因。
检查在 step 边界和工具批派发前；provider 单次调用的超时仍由 `stream_idle_timeout` 管。
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

from prophex_gateway.services.infra.clock import SYSTEM_CLOCK

MAX_STEPS = 24
MAX_TOOL_CALLS = 60
MAX_WALL_SECONDS = 900.0


class TurnBudgetExceeded(RuntimeError):
    """本轮超过硬预算。

    `reason_key`/`reason_params` 是**语义面**：编排按它们从语言表取面向用户的句子；
    异常文本只保留键名，进日志够定位，不再自带一种语言的原话。
    """

    def __init__(self, reason_key: str, params: dict[str, Any] | None = None) -> None:
        self.reason_key = reason_key
        self.reason_params: dict[str, Any] = params or {}
        super().__init__(reason_key)


@dataclass
class TurnBudget:
    max_steps: int = MAX_STEPS
    max_tool_calls: int = MAX_TOOL_CALLS
    max_wall_seconds: float = MAX_WALL_SECONDS
    now: Callable[[], float] = SYSTEM_CLOCK.monotonic
    steps: int = 0
    tool_calls: int = 0
    started_at: float = field(init=False)

    def __post_init__(self) -> None:
        self.started_at = self.now()

    def ensure_within_wall(self) -> None:
        if self.now() - self.started_at > self.max_wall_seconds:
            raise TurnBudgetExceeded(
                "chat_budget_exhausted_wall", {"seconds": self.max_wall_seconds}
            )

    def take_step(self) -> None:
        self.ensure_within_wall()
        if self.steps >= self.max_steps:
            raise TurnBudgetExceeded("chat_budget_exhausted_steps", {"limit": self.max_steps})
        self.steps += 1

    def take_tool_calls(self, count: int) -> None:
        self.ensure_within_wall()
        if self.tool_calls + count > self.max_tool_calls:
            raise TurnBudgetExceeded(
                "chat_budget_exhausted_tool_calls", {"limit": self.max_tool_calls}
            )
        self.tool_calls += count
