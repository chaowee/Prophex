"""Chat 工具的硬上限。

单一来源：schema 描述、工具实现与测试都从这里取值，不在两个文件里各写一份。
"""

from __future__ import annotations

from prophex_gateway.contracts.generated import CHAT_KLINE_MAX_ROWS, TIMEFRAME_MS

KLINE_MAX_ROWS = CHAT_KLINE_MAX_ROWS
KLINE_MAX_BYTES = 1_000_000
#: Search 是“摘要 + 链接”，不是整页正文：每源 2k、整轮 20k。
SEARCH_SUMMARY_MAX_CHARS = 2_000
SEARCH_SNIPPET_MAX_CHARS = 500
SEARCH_TITLE_MAX_CHARS = 300
SEARCH_URL_MAX_CHARS = 2_048
SEARCH_TOTAL_MAX_CHARS = 20_000
#: Search 账号级 5 QPS：两次请求起点至少间隔 200ms。
SEARCH_MIN_INTERVAL_SECONDS = 0.2
FETCH_MAX_CHARS = 100_000
TIMEFRAME_KEYS = tuple(TIMEFRAME_MS)
