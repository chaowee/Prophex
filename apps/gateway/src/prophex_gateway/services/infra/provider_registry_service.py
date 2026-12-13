from __future__ import annotations

import json
import threading
from collections.abc import Callable
from contextlib import contextmanager
from dataclasses import dataclass
from typing import Iterator, Literal

import httpx

from prophex_gateway.config import AppSettings
from prophex_gateway.json_types import JSONObject, is_json_object
from prophex_gateway.localization import normalize_output_language
from prophex_gateway.models.settings import DeepSeekModelSettings
from prophex_gateway.services.infra.http_client_pool import HttpClientPool
from prophex_gateway.services.infra.provider_catalog import (
    DEFAULT_DEEPSEEK_MAX_TOKENS,
    fallback_models,
    filter_supported_models,
)
from prophex_gateway.services.infra.provider_persona_stream import (
    stream_persona_completion,
)
from prophex_gateway.services.infra.proxy import ProxyRuntime, redact_proxy_credentials

#: 连通性探测与模型目录刷新的专用短超时，避免沿用长分析调用的 1800s 预算卡住交互与心跳线程。
PROBE_TIMEOUT = httpx.Timeout(20.0, connect=5.0)

_SYSTEM_PROMPTS = {
    "en-US": "You are an AI analyst in Prophex. Use only supplied facts. Return exactly one valid JSON object with no Markdown. Do not invent data.",
    "zh-CN": "你是 Prophex 的 AI 分析角色。只能使用给定事实，只返回一个合法 JSON 对象，不要 Markdown，不得编造数据。",
}


class ProviderRegistryError(RuntimeError):
    def __init__(self, code: str, detail: str | None = None) -> None:
        self.code, self.detail = code, detail
        super().__init__(f"{code}:{detail}" if detail else code)


@dataclass(frozen=True)
class CompletionResult:
    """一次补全：正文 + 上游返回的停止原因 + 用量。

    `finish_reason` 标识回答终止原因（`length` 代表触发 `max_tokens` 截断）；
    `usage` 记录当次调用的 token 开销，供任务事件与诊断直接消费。
    """

    content: str
    finish_reason: str | None = None
    #: 上游的用量对象，**保持 JSON 形状**：它会被原样放进任务事件，而事件载荷是 JSON。
    usage: JSONObject | None = None


def _map_probe_error(exc: Exception) -> str:
    """Map a probe exception to a stable error code, avoiding raw exception text leakage."""
    if isinstance(exc, ProviderRegistryError):
        return exc.code
    if isinstance(exc, json.JSONDecodeError):
        return "invalid_response_json"
    if isinstance(exc, ValueError):
        return "invalid_response_value"
    return "probe_failed"


@dataclass
class ProviderCheckResult:
    runtime_status: Literal["connected", "pending", "failed"]
    available_models: list[str]
    error_message: str | None = None


class DeepSeekProviderClient:
    """DeepSeek-only OpenAI-compatible provider client."""

    def __init__(
        self,
        app_settings: AppSettings,
        *,
        proxy_runtime: ProxyRuntime | None = None,
        client_factory: Callable[[], httpx.Client] | None = None,
    ) -> None:
        self._client_lock = threading.Lock()
        self.request_timeout_seconds = float(app_settings.provider_request_timeout_seconds)
        self._timeout = httpx.Timeout(self.request_timeout_seconds)
        self._proxy_runtime = proxy_runtime or ProxyRuntime()
        self._client_factory = client_factory
        self._direct_clients: set[httpx.Client] = set()
        self._closed = False
        self._pool = HttpClientPool(
            self._build_client, generation=lambda: self._proxy_runtime.generation
        )

    def _build_client(self) -> httpx.Client:
        if self._client_factory is not None:
            return self._client_factory()
        return self._proxy_runtime.build_client(timeout=self._timeout)

    def update_request_timeout(self, timeout_seconds: float) -> None:
        with self._client_lock:
            self._timeout = httpx.Timeout(timeout_seconds)
            self.request_timeout_seconds = timeout_seconds
        self._pool.reconfigure(self._build_client)

    def shutdown(self) -> None:
        self._pool.close()
        with self._client_lock:
            self._closed = True
            active_direct = list(self._direct_clients)
            self._direct_clients.clear()
        for client in active_direct:
            client.close()

    @contextmanager
    def _lease_for_url(self, target_url: str) -> Iterator[httpx.Client]:
        if self._client_factory is not None:
            with self._pool.lease() as pooled:
                yield pooled
            return
        default_plan = self._proxy_runtime.current()
        target_plan = self._proxy_runtime.current_for(target_url)
        if target_plan.egress_fingerprint != default_plan.egress_fingerprint:
            with self._client_lock:
                if self._closed:
                    raise RuntimeError("http_client_pool_closed")
            direct_client = self._proxy_runtime.build_client(
                timeout=self._timeout, target_url=target_url
            )
            with self._client_lock:
                if self._closed:
                    direct_client.close()
                    raise RuntimeError("http_client_pool_closed")
                self._direct_clients.add(direct_client)
            try:
                yield direct_client
            finally:
                with self._client_lock:
                    self._direct_clients.discard(direct_client)
                direct_client.close()
            return
        with self._pool.lease() as pooled:
            yield pooled

    def invoke_completion(
        self,
        model: DeepSeekModelSettings,
        *,
        prompt: str,
        language: str = "en-US",
        timeout_seconds: float | None = None,
        cancel_check: Callable[[], bool] | None = None,
    ) -> CompletionResult:
        """一次补全的完整结果：走 SSE 真流读取正文 + **停止原因** + 用量，并在块间即时响应 `cancel_check`。"""
        if not model.api_key:
            raise ProviderRegistryError("api_key_missing")
        payload = self._build_completion_payload(
            model, prompt=prompt, language=language, stream=True
        )
        key = model.api_key.get_secret_value().replace("\n", "").replace("\r", "").strip()
        headers = {
            "Authorization": f"Bearer {key}",
            "Content-Type": "application/json",
            "Accept": "text/event-stream",
        }
        url = f"{model.base_url.rstrip('/')}/chat/completions"
        read_timeout = (
            float(timeout_seconds) if timeout_seconds is not None else self.request_timeout_seconds
        )
        with self._lease_for_url(url) as client:
            streamed = stream_persona_completion(
                client,
                url=url,
                payload_bytes=json.dumps(payload).encode("utf-8"),
                headers=headers,
                read_timeout_seconds=read_timeout,
                cancel_check=cancel_check,
                error_factory=lambda code, detail: ProviderRegistryError(code, detail),
            )
        return CompletionResult(
            content=streamed.content,
            finish_reason=streamed.finish_reason,
            usage=streamed.usage,
        )

    def invoke(
        self,
        model: DeepSeekModelSettings,
        *,
        prompt: str,
        language: str = "en-US",
        timeout_seconds: float | httpx.Timeout | None = None,
    ) -> str:
        """只取正文的同步探测入口（连接探测与既有调用点用）；分析角色执行一律走流式 `invoke_completion`。"""
        response = self._request_completion(
            model, prompt=prompt, language=language, timeout_seconds=timeout_seconds
        )
        choices = response.get("choices")
        if not isinstance(choices, list) or not choices or not is_json_object(choices[0]):
            raise ProviderRegistryError("invalid_completion_payload")
        message = choices[0].get("message")
        if not is_json_object(message):
            raise ProviderRegistryError("invalid_completion_payload")
        content = message.get("content")
        if not isinstance(content, str) or not content.strip():
            raise ProviderRegistryError("empty_completion_text")
        return content

    def test_connection(self, model: DeepSeekModelSettings) -> ProviderCheckResult:
        if not model.api_key:
            return ProviderCheckResult("failed", [], "api_key_missing")
        try:
            raw = self.invoke(
                model.model_copy(update={"thinking_level": "off"}),
                prompt='Return {"ok": true}.',
                language="en-US",
                timeout_seconds=PROBE_TIMEOUT,
            )
            if not isinstance(json.loads(raw), dict):
                raise ProviderRegistryError("probe_invalid_shape")
            # A successful inference proves the configured model is usable. An optional
            # missing /models endpoint must not turn that result into a failed check,
            # whereas an explicit catalogue with zero supported DeepSeek models is a failure.
            try:
                available_models = self.list_models(model)
            except ProviderRegistryError as exc:
                if exc.code == "no_supported_models":
                    raise
                available_models = fallback_models()
            return ProviderCheckResult("connected", available_models)
        except (ProviderRegistryError, ValueError, json.JSONDecodeError) as exc:
            return ProviderCheckResult("failed", [], _map_probe_error(exc))

    def list_models(self, model: DeepSeekModelSettings) -> list[str]:
        if not model.api_key:
            raise ProviderRegistryError("api_key_missing")
        response = self._request_json(model, "/models", "GET", None, PROBE_TIMEOUT)
        items = response.get("data")
        raw_models = (
            [str(item["id"]) for item in items if isinstance(item, dict) and item.get("id")]
            if isinstance(items, list)
            else []
        )
        if not raw_models:
            # 空列表是上游的真实答案，交给调用方决定保留旧清单；不在此处伪造 fallback。
            return []
        supported = filter_supported_models(raw_models)
        if not supported:
            raise ProviderRegistryError("no_supported_models")
        return supported

    @staticmethod
    def _build_completion_payload(
        model: DeepSeekModelSettings,
        *,
        prompt: str,
        language: str,
        stream: bool,
    ) -> JSONObject:
        payload: JSONObject = {
            "model": model.model,
            "messages": [
                {
                    "role": "system",
                    "content": _SYSTEM_PROMPTS[normalize_output_language(language)],
                },
                {"role": "user", "content": f"{prompt}\n\nReturn valid JSON only."},
            ],
            "max_tokens": DEFAULT_DEEPSEEK_MAX_TOKENS,
            "response_format": {"type": "json_object"},
            "thinking": {"type": "disabled" if model.thinking_level == "off" else "enabled"},
        }
        if stream:
            payload["stream"] = True
            payload["stream_options"] = {"include_usage": True}
        # 官方文档把推理强度放在 `thinking.reasoning_effort`（取值 low/high/max）。
        if model.thinking_level != "off":
            thinking = payload["thinking"]
            if isinstance(thinking, dict):
                thinking["reasoning_effort"] = model.thinking_level
        return payload

    def _request_completion(
        self,
        model: DeepSeekModelSettings,
        *,
        prompt: str,
        language: str,
        timeout_seconds: float | httpx.Timeout | None,
    ) -> JSONObject:
        payload = self._build_completion_payload(
            model, prompt=prompt, language=language, stream=False
        )
        return self._request_json(
            model, "/chat/completions", "POST", json.dumps(payload).encode("utf-8"), timeout_seconds
        )

    def _request_json(
        self,
        model: DeepSeekModelSettings,
        path: str,
        method: str,
        payload: bytes | None = None,
        timeout_seconds: float | httpx.Timeout | None = None,
    ) -> JSONObject:
        if not model.api_key:
            raise ProviderRegistryError("api_key_missing")
        key = model.api_key.get_secret_value().replace("\n", "").replace("\r", "").strip()
        headers = {"Authorization": f"Bearer {key}", "Content-Type": "application/json"}
        url = f"{model.base_url.rstrip('/')}{path}"
        request_timeout = (
            timeout_seconds
            if isinstance(timeout_seconds, httpx.Timeout)
            else (httpx.Timeout(timeout_seconds) if timeout_seconds else None)
        )
        try:
            with self._lease_for_url(url) as client:
                response = client.request(
                    method,
                    url,
                    content=payload,
                    headers=headers,
                    timeout=request_timeout,
                )
        except httpx.ProxyError as exc:
            raise ProviderRegistryError("proxy_error", redact_proxy_credentials(str(exc))) from exc
        except httpx.TimeoutException as exc:
            raise ProviderRegistryError("request_timeout") from exc
        except (httpx.NetworkError, httpx.RemoteProtocolError) as exc:
            raise ProviderRegistryError("network_error") from exc
        except httpx.HTTPError as exc:
            raise ProviderRegistryError(
                "network_error", redact_proxy_credentials(str(exc))
            ) from exc
        if response.is_success:
            try:
                parsed = json.loads(response.text)
            except json.JSONDecodeError as exc:
                raise ProviderRegistryError("invalid_response_json") from exc
            if is_json_object(parsed):
                return parsed
            raise ProviderRegistryError("invalid_response_shape")
        if response.status_code == 429:
            raise ProviderRegistryError("http_429_rate_limited")
        raise ProviderRegistryError(f"http_{response.status_code}")
