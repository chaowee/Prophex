"""Centralized error code constants.

Single source of truth for error codes and their associated messages that are
shared across API routers, services, and readiness checks. Importing these
constants instead of inlining string literals prevents drift across layers.

这些码都只活在 **HTTP 错误信封**里（`raise_api_error(码, ...)` 的第一个参数）：`MARKET_LIVE_UNAVAILABLE`
服务于行情路由、分析准入与就绪检查，`DOWNLOAD_ALREADY_RUNNING` 服务于显式下载的那道闸门。
任务失败不在这张表里——任务上只有
`Task.error` 的那句原话，没有机器可读的失败码。
"""

from __future__ import annotations

# Binance live market data is unavailable.
# - Used as the `code` field of `raise_api_error(503, ...)` in API routers.
# - Used as the message of `ValueError` raised by MarketService/MarketOperations
# (caught by routers and translated back to this code).
# - Used as the first element of the `(code, detail)` tuple returned by
# `ReadinessService.analysis_blocker`.
# 面向用户的句子（双语）都在 `localization.py` 的 `market_live_unavailable` 键：
# HTTP 错误消息、`status_message` 兜底与 analysis_blocker 的 detail 都按语言从那里取。
MARKET_LIVE_UNAVAILABLE = "market_live_unavailable"

# 任务闸门的两句话：`POST /tasks` 的 409/429 信封与 `TaskService` 的拒绝理由共用一份。
# 它们只在 HTTP 响应与队列拒绝理由里出现（任务失败本身仍只有 `Task.error` 那句原话）。
TASK_ALREADY_ACTIVE = "task_already_active"
QUEUE_FULL = "queue_full"

# 已有下载任务在跑：显式下载同一时刻只允许一个（`MarketDownloadService` 的闸门）。
# - Used as the `code` field of `raise_api_error(409, ...)` in `api/routers/market_data.py`.
# - Used as the *type* of `DownloadAlreadyRunningError` raised by MarketDownloadService
# (caught by the router and translated back to this code).
# 面向用户的中文由路由现拼（不像上面那句是固定文案）：它必须**点名在跑的那个 job_id**，
# 并把它放进 `ApiError.detail`，前端 409 时才接得住那个任务。
DOWNLOAD_ALREADY_RUNNING = "download_already_running"

# 行情库清理（设置页「存储」区）的三个码：没有这个库（404）、下载正在使用它（409）、
# 文件被占用删不掉（409）。三者与"行情源不可用"无关，不能混进 503。
MARKET_STORE_NOT_FOUND = "market_store_not_found"
MARKET_STORE_IN_USE = "market_store_in_use"
MARKET_STORE_BUSY = "market_store_busy"

# 角色提示词由**代码**拥有：设置页只能查看。载荷里带了与代码默认值不同的模板 = 一次
# 改不动的编辑，所以整次保存被拒（422），而不是静默忽略。
# 静默忽略也是谎的一种：界面说"设置已保存"，而用户改的那几行一个字都没生效。
PROMPT_TEMPLATES_ARE_NOT_EDITABLE = "prompt_templates_are_not_editable"
BASE_URL_CHANGED_REQUIRES_API_KEY = "base_url_changed_requires_api_key"

# Chat 会话错误码：同一会话同时只允许一个进行中的 turn（409）；会话不存在是 404。
CHAT_TURN_ACTIVE = "turn_active"
CHAT_SESSION_NOT_FOUND = "chat_session_not_found"
CHAT_TURN_NOT_FOUND = "chat_turn_not_found"
CHAT_TURN_NOT_LATEST = "chat_turn_not_latest"
CHAT_TURN_NOT_RETRYABLE = "chat_turn_not_retryable"
CHAT_INVALID_CONTENT = "invalid_content"
CHAT_EVENT_FORMAT_UNSUPPORTED = "chat_event_format_unsupported"
CHAT_ATTACHMENT_NOT_FOUND = "chat_attachment_not_found"
CHAT_ATTACHMENT_FILE_MISSING = "chat_attachment_file_missing"

# 网关已进入停机回收态，不再接收新的异步后台作业或对话回合（HTTP 503）。
GATEWAY_SHUTTING_DOWN = "gateway_shutting_down"
