"""Chat 运行参数的解析。

会话模型 → Chat 全局模型；思考等级直接读 Chat 设置（off 关思考，low/high/max 开启并
发送 effort）。温度/Top P 不发送，最大输出固定 256000。`api_key` / `base_url` 仍取分析
模型的那份（Chat 不单独配置）。读的是 `get_internal`——解析发生在网关进程内，参数要
真密钥；它们只进 provider 请求头，不进日志、不进事件、不进任何响应。

模型必须以 `/models` 成功返回的清单为准；缺模型时抛 `model_unavailable`，不静默换 flash。
"""

from __future__ import annotations

from typing import Any

from prophex_gateway.models.chat import ChatRunParams
from prophex_gateway.models.model_ids import normalize_model_id
from prophex_gateway.services.chat.provider import ChatProviderError
from prophex_gateway.services.infra.provider_catalog import (
    DEEPSEEK_VISION_MODELS,
    DEFAULT_DEEPSEEK_MAX_TOKENS,
)
from prophex_gateway.services.settings.settings_service import SettingsService


class ChatModelUnavailableError(ChatProviderError):
    """会话/默认模型不在 `/models` 成功返回的清单里。

    `message_key`/`message_params` 是**语义面**：路由按它们从语言表取面向用户的句子；
    `detail` 保留一句中文原话（日志与既有判空逻辑）；HTTP 信封文案由 localization 按错误码生成。
    """

    def __init__(
        self, detail: str, *, message_key: str, message_params: dict[str, Any] | None = None
    ) -> None:
        super().__init__("model_unavailable", detail)
        self.message_key = message_key
        # 值是 Any：路由层按 `**params` 展开进 `resolve_error_message`，那里的显式参数
        # （fallback 等）要求展开键与之兼容。
        self.message_params: dict[str, Any] = message_params or {}


class ChatRunParamsResolver:
    """`ChatSettingsSource` 的实现。"""

    def __init__(self, settings_service: SettingsService) -> None:
        self._settings_service = settings_service

    def resolve_run_params(self, session_model: str | None) -> ChatRunParams:
        settings = self._settings_service.get_internal()
        model_settings = settings.model
        chat = settings.chat_model
        requested = normalize_model_id(session_model or chat.model)
        if not requested:
            raise ChatModelUnavailableError(
                "会话没有可用模型",
                message_key="chat_model_missing",
            )
        try:
            self._settings_service.assert_model_available(requested)
        except ValueError as exc:
            raise ChatModelUnavailableError(
                f"模型 {requested} 不在 /models 返回的可用清单里",
                message_key="chat_model_not_listed",
                message_params={"model": requested},
            ) from exc
        return ChatRunParams(
            model=requested,
            base_url=model_settings.base_url,
            api_key=(model_settings.api_key.get_secret_value() if model_settings.api_key else None),
            max_tokens=DEFAULT_DEEPSEEK_MAX_TOKENS,
            thinking_enabled=chat.thinking_level != "off",
            reasoning_effort=None if chat.thinking_level == "off" else chat.thinking_level,
            supports_vision=requested in DEEPSEEK_VISION_MODELS,
        )
