from __future__ import annotations

import ipaddress
import urllib.parse

from prophex_gateway.contracts.generated import DEEPSEEK_BASE_URL
from prophex_gateway.models.model_ids import normalize_model_id
from prophex_gateway.services.infra.loopback import LOOPBACK_HOSTS

DEEPSEEK_PROVIDER_ID = "deepseek"
# 清单保持硬编码：权威在代码里，`/models` 的返回按它过滤，目录里不会冒出未验证的 id。
DEEPSEEK_MODELS = ["deepseek-flash", "deepseek-v4-pro"]
# 视觉能力是模型自己的能力，不是"有附件就一定有"。`deepseek-flash` 收
# OpenAI 兼容的 `image_url`；`deepseek-v4-pro` 只读文本，附件门对它关闭。
DEEPSEEK_VISION_MODELS = ("deepseek-flash",)
# 两个在售模型的上下文窗口（官方 /models 声明值，dsh 官方目录同值）。
# Chat 压缩的 80% 阈值以它为分母；模型清单变化时要同步这里。
DEEPSEEK_CONTEXT_WINDOWS = {"deepseek-flash": 1_048_576, "deepseek-v4-pro": 1_048_576}
DEFAULT_DEEPSEEK_CONTEXT_WINDOW = 1_048_576
#: 单次请求的输出上限固定值：不作为用户设置暴露。
DEFAULT_DEEPSEEK_MAX_TOKENS = 256_000


def context_window_for(model: str) -> int:
    return DEEPSEEK_CONTEXT_WINDOWS.get(model, DEFAULT_DEEPSEEK_CONTEXT_WINDOW)


_RESETTABLE_BASE_URLS = {DEEPSEEK_BASE_URL, f"{DEEPSEEK_BASE_URL}/v1"}


def fallback_models() -> list[str]:
    return list(DEEPSEEK_MODELS)


def filter_supported_models(models: list[str] | None) -> list[str]:
    if not models:
        return []
    allowed = set(DEEPSEEK_MODELS)
    normalized = [
        model for model in (normalize_model_id(item) for item in models) if model in allowed
    ]
    # 去重但保持顺序：旧名映射到新名后可能出现重复项。
    return list(dict.fromkeys(normalized))


def normalize_available_models(models: list[str] | None) -> list[str]:
    return filter_supported_models(models) or fallback_models()


def _is_loopback_host(hostname: str | None) -> bool:
    if not hostname:
        return False
    hostname = hostname.lower()
    if hostname in LOOPBACK_HOSTS:
        return True
    try:
        return ipaddress.ip_address(hostname).is_loopback
    except ValueError:
        return False


def normalize_base_url(base_url: str | None) -> str:
    candidate = (base_url or "").strip().rstrip("/")
    if not candidate or candidate.lower() in _RESETTABLE_BASE_URLS:
        return DEEPSEEK_BASE_URL
    parsed = urllib.parse.urlparse(candidate)
    if parsed.scheme not in ("https", "http"):
        raise ValueError("base_url_must_use_http_or_https")
    if not _is_loopback_host(parsed.hostname) and parsed.scheme != "https":
        raise ValueError("base_url_must_use_https_in_non_loopback")
    return candidate
