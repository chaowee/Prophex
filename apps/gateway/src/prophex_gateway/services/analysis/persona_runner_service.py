from __future__ import annotations

import hashlib
import json
import logging
import sys
from concurrent.futures import Future, ThreadPoolExecutor
from dataclasses import dataclass
from threading import Semaphore
from typing import Any, Callable

import httpx

from prophex_gateway.json_types import JSONObject, is_json_object
from prophex_gateway.localization import output_language_context
from prophex_gateway.models.prompting import PromptBuildResult
from prophex_gateway.models.settings import DeepSeekModelSettings
from prophex_gateway.services.infra.cache_utils import TTLLRUCache
from prophex_gateway.services.infra.clock import SYSTEM_CLOCK, Clock
from prophex_gateway.services.infra.log_service import LogService
from prophex_gateway.services.infra.provider_persona_stream import PersonaStreamCancelled
from prophex_gateway.services.infra.provider_registry_service import (
    DeepSeekProviderClient,
    ProviderRegistryError,
)
from prophex_gateway.services.prompt_builder.prompt_builder_service import PromptBuilderService
from prophex_gateway.services.settings.settings_service import SettingsService

logger = logging.getLogger(__name__)

#: 会改变上游回答的模型字段，因此**必须一起进 persona 缓存键**。
#:
#: 只按提示词做键的话：开着 `PROPHEX_PERSONA_CACHE_TTL` 时，用户在设置里换个模型、
#: 或把 `thinking_level` 调一档，再跑同一个画布——提示词逐字相同，
#: 于是命中的是**上一个模型给的答案**，而报告与 `token_usage` 都会把它算到新模型头上。
#: 这正是"结果没变却声称是新模型判的"那种谎。
#:
#: `api_key` 与探测状态（`runtime_status` / `api_key_present` / `error_message` /
#: `last_checked_at` / `available_models`）不改变回答，也**绝不进哈希**——密钥不能被喂进任何
#: 可被日志复现的摘要里。
_CACHE_MODEL_FIELDS = (
    "provider_id",
    "model",
    "base_url",
    "thinking_level",
    "output_format",
)


@dataclass(frozen=True)
class _ProviderJson:
    """一次 provider 正文解析的结果：载荷 + 被容忍的外层包装。"""

    payload: JSONObject
    fenced: bool = False
    trailing_chars: int = 0


@dataclass
class PersonaExecutionPayload:
    data: JSONObject
    raw_output: str | None = None
    token_usage: JSONObject | None = None
    finish_reason: str | None = None


class ProviderParseError(Exception):
    """上游返回的正文过不了本地 JSON 形状校验（坏 JSON / 截断 / 非对象）。

    单层 Markdown 围栏与第一个完整对象之后的尾部内容会被容忍（见
    `_parse_provider_output`），不算失败；只有解不出完整对象或对象形状不对才走到这里。
    携带**失败现场**（停止原因、用量、原文）：编排层的"解析失败重试一次"靠
    `finish_reason` 区分"截断"与"格式坏"，靠原文避免把现场丢进异常消息里。
    """

    def __init__(
        self,
        reason: str,
        *,
        finish_reason: str | None = None,
        token_usage: JSONObject | None = None,
        raw_output: str | None = None,
    ) -> None:
        super().__init__(reason)
        self.reason = reason
        self.finish_reason = finish_reason
        self.token_usage = token_usage
        self.raw_output = raw_output


@dataclass
class PersonaResult:
    success: bool
    error: str | None = None
    timed_out: bool = False
    data: JSONObject | None = None
    degraded_reason: str | None = None
    raw_output: str | None = None
    provider_elapsed_ms: int | None = None
    token_usage: JSONObject | None = None
    #: 上游的停止原因（`stop` / `length` / …）。它**只被记录**，不参与判定：
    #: 被截断的表现已经是"JSON 坏掉"，而记下来才分得清那是截断还是模型输出坏了。
    finish_reason: str | None = None


class QueueFull(Exception):
    """Raised when the bounded persona executor cannot accept more work."""


class _BoundedThreadPoolExecutor(ThreadPoolExecutor):
    def __init__(self, max_workers: int, max_queue_size: int) -> None:
        super().__init__(max_workers=max_workers)
        self._semaphore = Semaphore(max_workers + max_queue_size)

    def submit(self, fn: Callable[..., Any], /, *args: Any, **kwargs: Any) -> Future[Any]:
        if not self._semaphore.acquire(blocking=False):
            raise QueueFull("persona executor queue full")
        try:
            future = super().submit(fn, *args, **kwargs)
        except Exception:
            self._semaphore.release()
            raise
        future.add_done_callback(lambda _: self._semaphore.release())
        return future


class PersonaRunnerService:
    """Run every persona through the configured DeepSeek model."""

    _MAX_PROVIDER_RETRIES = 2
    _RETRYABLE_PROVIDER_ERRORS = ("http_429", "http_5", "network_error", "request_timeout")

    def __init__(
        self,
        *,
        executor_max_workers: int = 8,
        queue_size: int = 16,
        cache_ttl_seconds: float = 0.0,
        cache_max_entries: int = 1000,
        log_service: LogService | None = None,
        clock: Clock = SYSTEM_CLOCK,
    ) -> None:
        # 这四个旋钮的唯一读者是 `AppSettings`（`config.py` 的 `load` 里连 `1..64` 钳制一起做）；
        # 运行期由 `runtime.py` 传入，裸构造仅用于测试并沿用与文档一致的默认值。
        workers = max(1, min(executor_max_workers, 64))
        self._executor = _BoundedThreadPoolExecutor(workers, max(1, queue_size))
        self._cache_ttl = cache_ttl_seconds
        self._cache = TTLLRUCache[PersonaExecutionPayload](
            max_size=cache_max_entries,
            ttl_seconds=cache_ttl_seconds or 1.0,
            clock=clock,
        )
        self._clock = clock
        self._settings_service: SettingsService | None = None
        self._provider_registry: DeepSeekProviderClient | None = None
        self._prompt_builder: PromptBuilderService | None = None
        self._log_service = log_service
        self._closed = False

    def configure(
        self,
        *,
        settings_service: SettingsService,
        provider_registry: DeepSeekProviderClient,
        prompt_builder: PromptBuilderService,
    ) -> None:
        self._settings_service = settings_service
        self._provider_registry = provider_registry
        self._prompt_builder = prompt_builder

    def shutdown(self) -> None:
        self._closed = True
        kwargs: dict[str, Any] = {"wait": False}
        if sys.version_info >= (3, 9):
            kwargs["cancel_futures"] = True
        self._executor.shutdown(**kwargs)

    def run_persona(
        self,
        prompt: PromptBuildResult,
        *,
        cancel_check: Callable[[], bool] | None = None,
        timeout_seconds: float | None = None,
    ) -> PersonaResult:
        if self._closed:
            return self._record_failure(prompt.persona, "runner_shutting_down")
        if cancel_check is not None and cancel_check():
            return self._record_failure(prompt.persona, "cancelled_before_start")

        started_at = self._clock.monotonic()
        try:
            future = self._executor.submit(
                self._run_with_prompt_context,
                prompt,
                timeout_seconds=timeout_seconds,
                cancel_check=cancel_check,
            )
        except QueueFull:
            return self._record_failure(prompt.persona, "queue_full")
        except RuntimeError:
            return self._record_failure(prompt.persona, "runner_shutting_down")

        deadline = None if timeout_seconds is None else self._clock.monotonic() + timeout_seconds
        try:
            while True:
                if cancel_check is not None and cancel_check():
                    future.cancel()
                    return self._record_failure(prompt.persona, "cancelled")
                wait_slice = 0.2
                if deadline is not None:
                    remaining = deadline - self._clock.monotonic()
                    if remaining <= 0:
                        raise TimeoutError()
                    wait_slice = min(wait_slice, remaining)
                try:
                    artifact = future.result(timeout=wait_slice)
                    break
                except TimeoutError:
                    if deadline is not None and self._clock.monotonic() >= deadline:
                        raise
                    continue
        except TimeoutError:
            future.cancel()
            return self._record_failure(prompt.persona, "provider_timeout", timed_out=True)
        except PersonaStreamCancelled:
            future.cancel()
            return self._record_failure(prompt.persona, "cancelled")
        except ProviderParseError as exc:
            # 解析失败与传输失败分型：`error` 用 `provider_parse_failure`，
            # 编排层据此触发"带提示重试一次"；失败现场（停止原因/用量/原文）随结果保留。
            if self._log_service is not None:
                self._log_service.error(
                    "gateway.persona",
                    f"DeepSeek persona output failed parse: {exc.reason}",
                    persona=prompt.persona,
                )
            return PersonaResult(
                success=False,
                error="provider_parse_failure",
                degraded_reason=exc.reason,
                raw_output=exc.raw_output,
                token_usage=exc.token_usage,
                finish_reason=exc.finish_reason,
                provider_elapsed_ms=max(int((self._clock.monotonic() - started_at) * 1000), 0),
            )
        except (
            ProviderRegistryError,
            RuntimeError,
            ValueError,
            json.JSONDecodeError,
            httpx.HTTPError,
        ) as exc:
            if self._log_service is not None:
                self._log_service.error(
                    "gateway.persona",
                    f"DeepSeek persona execution error: {exc}",
                    persona=prompt.persona,
                )
            return self._record_failure(prompt.persona, str(exc) or "provider_failure")

        result = PersonaResult(
            success=True,
            data=artifact.data,
            raw_output=artifact.raw_output,
            token_usage=artifact.token_usage,
            finish_reason=artifact.finish_reason,
            provider_elapsed_ms=max(int((self._clock.monotonic() - started_at) * 1000), 0),
        )
        return result

    def _run_with_prompt_context(
        self,
        prompt: PromptBuildResult,
        *,
        timeout_seconds: float | None = None,
        cancel_check: Callable[[], bool] | None = None,
    ) -> PersonaExecutionPayload:
        with output_language_context(prompt.output_language):
            return self.run_with_artifact(
                prompt,
                timeout_seconds=timeout_seconds,
                cancel_check=cancel_check,
            )

    def run(self, prompt: PromptBuildResult) -> JSONObject:
        return self.run_with_artifact(prompt).data

    def run_with_artifact(
        self,
        prompt: PromptBuildResult,
        *,
        timeout_seconds: float | None = None,
        cancel_check: Callable[[], bool] | None = None,
    ) -> PersonaExecutionPayload:
        if (
            self._settings_service is None
            or self._provider_registry is None
            or self._prompt_builder is None
        ):
            raise RuntimeError("persona_runner_not_configured")
        model = self._settings_service.get_model()
        if model.api_key is None:
            raise RuntimeError("provider_api_key_missing")

        prompt_text = self._render_prompt(prompt)
        cache_key = self._build_cache_key(
            prompt.persona, prompt_text, prompt.output_language, self._model_identity(model)
        )
        if self._cache_ttl > 0:
            cached = self._cache.get(cache_key)
            if cached is not None:
                return cached

        # 透传给流式传输的停止谓词包含用户取消与当前 persona 超时，确保任一条件触发即刻断流归还工作线程。
        deadline_at = None if timeout_seconds is None else self._clock.monotonic() + timeout_seconds

        def _should_abort_stream() -> bool:
            if cancel_check is not None and cancel_check():
                return True
            return deadline_at is not None and self._clock.monotonic() >= deadline_at

        has_abort_guard = cancel_check is not None or deadline_at is not None
        last_error: Exception | None = None
        for attempt in range(self._MAX_PROVIDER_RETRIES + 1):
            if cancel_check is not None and cancel_check():
                raise PersonaStreamCancelled("cancelled")
            if deadline_at is not None and self._clock.monotonic() >= deadline_at:
                raise TimeoutError()
            try:
                if has_abort_guard:
                    completion = self._provider_registry.invoke_completion(
                        model,
                        prompt=prompt_text,
                        language=prompt.output_language,
                        timeout_seconds=timeout_seconds,
                        cancel_check=_should_abort_stream,
                    )
                else:
                    completion = self._provider_registry.invoke_completion(
                        model,
                        prompt=prompt_text,
                        language=prompt.output_language,
                        timeout_seconds=timeout_seconds,
                    )
            except PersonaStreamCancelled:
                if (
                    deadline_at is not None
                    and self._clock.monotonic() >= deadline_at
                    and not (cancel_check is not None and cancel_check())
                ):
                    raise TimeoutError() from None
                raise
            except (ProviderRegistryError, RuntimeError, httpx.HTTPError) as exc:
                last_error = exc
                if attempt >= self._MAX_PROVIDER_RETRIES or not self._is_retryable_provider_error(
                    exc
                ):
                    break
                backoff_deadline = self._clock.monotonic() + float(2**attempt)
                while self._clock.monotonic() < backoff_deadline:
                    if cancel_check is not None and cancel_check():
                        raise PersonaStreamCancelled("cancelled") from exc
                    if deadline_at is not None and self._clock.monotonic() >= deadline_at:
                        raise TimeoutError() from exc
                    self._clock.sleep(
                        min(0.1, max(0.0, backoff_deadline - self._clock.monotonic()))
                    )
                continue
            try:
                data = self._normalize_provider_output(
                    prompt, completion.content, clock=self._clock
                )
            except (ValueError, json.JSONDecodeError) as exc:
                # 解析失败**不进** provider 级重试：同样的输入重发大概率同样坏——
                # 重试的决定权交给编排层（带提示换一次采样）。
                # 停止原因与用量随异常带走：`length` 说明被 max_tokens 截断，
                # 编排层的重试提示据此分岔"压缩篇幅"还是"只回合法 JSON"。
                raise ProviderParseError(
                    str(exc) or "provider_parse_failure",
                    finish_reason=completion.finish_reason,
                    token_usage=completion.usage,
                    raw_output=completion.content,
                ) from exc
            payload = PersonaExecutionPayload(
                data=data,
                raw_output=completion.content,
                finish_reason=completion.finish_reason,
                token_usage=completion.usage,
            )
            if self._log_service is not None and isinstance(completion.usage, dict):
                hit = completion.usage.get("prompt_cache_hit_tokens")
                miss = completion.usage.get("prompt_cache_miss_tokens")
                prompt_tokens = completion.usage.get("prompt_tokens")
                if isinstance(hit, int):
                    self._log_service.info(
                        "gateway.persona",
                        f"DeepSeek KV cache usage prompt_tokens={prompt_tokens} "
                        f"prompt_cache_hit_tokens={hit} prompt_cache_miss_tokens={miss}",
                        persona=prompt.persona,
                    )
            if self._cache_ttl > 0:
                self._cache.set(cache_key, payload)
            return payload
        raise last_error or RuntimeError("provider_invocation_failed")

    def _render_prompt(self, prompt: PromptBuildResult) -> str:
        # build is the single source of truth — full_prompt is already rendered.
        # Only correction_hints need to be appended at render time.
        hints = prompt.metadata.get("correction_hints")
        if not hints:
            return prompt.full_prompt
        hints_text = "\n".join(f"- {hint}" for hint in hints)
        return f"{prompt.full_prompt}\n\n=== CORRECTION HINTS ===\n{hints_text}\n"

    @staticmethod
    def _parse_provider_output(raw_output: str) -> _ProviderJson:
        """把 provider 正文读成**一个** JSON 对象。

        容忍两类模型包装，因为它们不改变对象本身：单层 Markdown 围栏、第一个完整对象
        之后的解释文字/第二个对象。两类都只记 INFO（由调用方写），不算降级、不重试。
        边界刻意不扩大到"从散文里抠 JSON"：正文开头不是 JSON 仍按坏格式失败。

        真正不可恢复的（截断、坏 JSON、数组/标量）继续抛错；`finish_reason=length`
        的压缩提示仍只应出现在这些真截断上。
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

        payload, end = json.JSONDecoder().raw_decode(text)
        if not is_json_object(payload):
            raise ValueError("provider_invalid_json_shape")
        trailing = text[end:].strip()
        if fence_tail:
            trailing = f"{trailing}\n{fence_tail}".strip()
        return _ProviderJson(payload=payload, fenced=fenced, trailing_chars=len(trailing))

    @staticmethod
    def _contains_replacement_char(value: object) -> bool:
        if isinstance(value, str):
            return "\ufffd" in value
        if isinstance(value, dict):
            return any(
                PersonaRunnerService._contains_replacement_char(k)
                or PersonaRunnerService._contains_replacement_char(v)
                for k, v in value.items()
            )
        if isinstance(value, list):
            return any(PersonaRunnerService._contains_replacement_char(item) for item in value)
        return False

    @staticmethod
    def _normalize_provider_output(
        prompt: PromptBuildResult,
        raw_output: str,
        *,
        clock: Clock = SYSTEM_CLOCK,
    ) -> JSONObject:
        parsed = PersonaRunnerService._parse_provider_output(raw_output)
        if PersonaRunnerService._contains_replacement_char(parsed.payload):
            raise ValueError("provider_text_corrupted_replacement_char")
        if parsed.fenced or parsed.trailing_chars:
            logger.info(
                "provider_json_tolerated persona=%s fenced=%s trailing_chars=%d",
                prompt.persona,
                parsed.fenced,
                parsed.trailing_chars,
            )
        payload = parsed.payload
        payload.setdefault("persona", prompt.persona)
        payload.setdefault("generated_at", clock.now_iso())
        return payload

    @staticmethod
    def _model_identity(model: DeepSeekModelSettings) -> str:
        """把"这次回答是哪个配置给的"压成一个字符串（只含会改变回答的字段）。"""
        dumped = model.model_dump(include=set(_CACHE_MODEL_FIELDS))
        return "|".join(f"{field}={dumped[field]}" for field in _CACHE_MODEL_FIELDS)

    @staticmethod
    def _build_cache_key(persona: str, prompt_text: str, language: str, model_identity: str) -> str:
        digest = hashlib.sha256(
            f"{persona}:{language}:{model_identity}:{prompt_text}".encode()
        ).hexdigest()
        return f"{persona}:{digest}"

    def _record_failure(
        self, persona: str, reason: str, *, timed_out: bool = False
    ) -> PersonaResult:
        result = PersonaResult(
            success=False,
            error="provider_timeout" if timed_out else "provider_failure",
            timed_out=timed_out,
            degraded_reason=reason,
        )
        return result

    def _is_retryable_provider_error(self, exc: Exception) -> bool:
        error_text = str(exc).lower()
        return any(token in error_text for token in self._RETRYABLE_PROVIDER_ERRORS)
