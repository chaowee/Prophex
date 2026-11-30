"""Chat 的 provider 重试策略。

只在 **step 边界、且本步还没有任何 text/thinking 流出** 时重试：已经给用户看过的
增量不重新生成。重试是同步等待，等待期间响应取消；不把失败的部分输出写进上下文。
"""

from __future__ import annotations

import random
from collections.abc import Callable
from dataclasses import dataclass

#: 这些错误对用户是“可重试”的（UI 仍给显式重试）；自动重试只在首 token 之前。
RECOVERABLE_PROVIDER_CODES = frozenset(
    {
        "http_429_rate_limited",
        "http_5xx_server",
        "stream_closed",
        "request_timeout",
        "network_error",
        "provider_request_failed",
    }
)
#: 自动重试还额外接受空回答；它没有副作用，重试不会重复文本。
RETRYABLE_PROVIDER_CODES = RECOVERABLE_PROVIDER_CODES | {"empty_response", "stream_closed"}

MAX_RETRIES = 2
INITIAL_DELAY_SECONDS = 0.5
MAX_DELAY_SECONDS = 2.0
JITTER_RATIO = 0.1


@dataclass(frozen=True)
class ChatRetry:
    """一次计划中的重试：`attempt` 从 1 起，`delay_seconds` 已含 jitter。"""

    attempt: int
    delay_seconds: float


def next_retry(
    retry_index: int,
    *,
    random_value: Callable[[], float] = random.random,
) -> ChatRetry | None:
    """第 `retry_index` 次重试（0 起）；超过上限返回 None。"""
    if retry_index >= MAX_RETRIES:
        return None
    base = min(INITIAL_DELAY_SECONDS * (2**retry_index), MAX_DELAY_SECONDS)
    jitter = 1 - JITTER_RATIO + 2 * JITTER_RATIO * random_value()
    return ChatRetry(attempt=retry_index + 1, delay_seconds=min(base * jitter, MAX_DELAY_SECONDS))
