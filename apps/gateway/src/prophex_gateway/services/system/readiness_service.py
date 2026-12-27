from __future__ import annotations

import threading
from datetime import datetime

from prophex_gateway.config import AppSettings
from prophex_gateway.contracts.generated import (
    ModelConnectionStatus,
)
from prophex_gateway.error_codes import MARKET_LIVE_UNAVAILABLE
from prophex_gateway.localization import localize, normalize_output_language, resolve_error_message
from prophex_gateway.models.settings import DeepSeekModelSettings, ModelProbeRequest
from prophex_gateway.models.system import DiagnosticCheck
from prophex_gateway.services.infra.clock import SYSTEM_CLOCK, Clock
from prophex_gateway.services.infra.log_service import LogService
from prophex_gateway.services.infra.provider_catalog import (
    fallback_models,
    filter_supported_models,
    normalize_available_models,
)
from prophex_gateway.services.infra.provider_registry_service import (
    DeepSeekProviderClient,
    ProviderCheckResult,
    ProviderRegistryError,
)
from prophex_gateway.services.market.binance_client import BinanceClientError
from prophex_gateway.services.market.market_service import MarketService
from prophex_gateway.services.settings.settings_payload import model_invocation_signature
from prophex_gateway.services.settings.settings_service import SettingsService


class ReadinessService:
    MODEL_PROBE_BEAT_SECONDS = 30

    def __init__(
        self,
        app_settings: AppSettings,
        settings_service: SettingsService,
        provider_registry_service: DeepSeekProviderClient,
        market_service: MarketService,
        log_service: LogService | None = None,
        clock: Clock = SYSTEM_CLOCK,
    ) -> None:
        del app_settings
        self._settings_service = settings_service
        self._provider_registry_service = provider_registry_service
        self._market_service = market_service
        self._log_service = log_service
        self._clock = clock
        # None = 尚未完成任何探测。在 __init__ 就写入当前时间会让
        # diagnostics 的「尚未探测」分支永远不可达、"updated_at" 冒充已被检查过。
        self._updated_at: datetime | None = None
        # 当前连通性状态：只由最近一次真实探测写入，不设有效期、不读历史标志位。
        self._model_probe: ProviderCheckResult | None = None
        self._model_probed_at: datetime | None = None
        # 同一调用签名下若真实推理探测（probe_model）失败，后续仅检查目录的 GET /models 200
        # 不得把推理失败（如余额不足 402、模型拒绝 403、输出形状异常）冲回 connected。
        self._inference_failure: tuple[tuple[str, str, str, str, str], str | None] | None = None
        self._model_probe_lock = threading.Lock()
        self._probe_thread: threading.Thread | None = None
        self._stop_probe_event = threading.Event()

    @property
    def runtime_mode(self) -> str:
        return "live"

    @property
    def updated_at(self) -> datetime | None:
        return self._updated_at

    def refresh(self, *, full_probe: bool = False) -> None:
        self._market_service.refresh_readiness(force=True)
        if full_probe:
            try:
                self._market_service.full_market_probe()
            except (BinanceClientError, OSError, ValueError) as exc:
                if self._log_service is not None:
                    self._log_service.warning(
                        "gateway.readiness", f"Binance full probe failed: {exc}"
                    )
        self.probe_model_connectivity()
        self._updated_at = self._clock.now()

    def start_probe_beat(self) -> None:
        """启动模型连通性的服务端节拍（幂等；由 `GatewayRuntime.startup` 调用）。

        上游可达性是外部事实：UI 关着、没人触发探测时状态也要自己跟着走——否则断网后
        `runtime_status` 长期停在 connected，`POST /tasks` 的准入闸会据此放行必然失败的
        分析。写库有变更抑制（`_sync_persisted_model_status`），这一拍不带来写放大。
        **先等一拍再探**：启动时的一次性探测已经给过当前状态，节拍不重复。
        """
        if self._probe_thread is not None and self._probe_thread.is_alive():
            return
        self._stop_probe_event.clear()
        self._probe_thread = threading.Thread(
            target=self._probe_beat_loop, name="model-probe-beat", daemon=True
        )
        self._probe_thread.start()

    def shutdown(self) -> None:
        """停节拍线程；**join 超时就不丢引用**（同形纪律见 `MarketService` 的刷新线）。"""
        self._stop_probe_event.set()
        thread = self._probe_thread
        if thread is None:
            return
        thread.join(timeout=2)
        if not thread.is_alive():
            self._probe_thread = None

    def _probe_beat_loop(self) -> None:
        while not self._stop_probe_event.is_set():
            if self._stop_probe_event.wait(self.MODEL_PROBE_BEAT_SECONDS):
                return
            try:
                self.probe_model_connectivity()
            except Exception as exc:
                if self._log_service is not None:
                    self._log_service.warning(
                        "gateway.readiness",
                        f"Background model connectivity probe failed: {exc}",
                    )

    def mark_model_unconfigured(self) -> None:
        """清除或重置密钥后立即同步内存就绪态为待配置，不触发外部网络探测。"""
        now = self._clock.now()
        with self._model_probe_lock:
            self._inference_failure = None
            self._model_probe = ProviderCheckResult(
                "failed", self._settings_service.available_models(), "api_key_missing"
            )
            self._model_probed_at = now
            self._updated_at = now

    def probe_model_connectivity(self) -> ProviderCheckResult:
        """零 token 的连通性探测：GET /models 验证端点可达且密钥被接受。

        「连上了就是连上了」——每次调用都会真实发起请求，结果即当前状态，
        不存在"上次探测有效期内沿用旧结论"的缓存。无密钥时不发请求，直接判为未配置；
        若同一调用签名上存在尚未解除的推理级失败（如 402/403），GET /models 200 不会覆盖该失败。
        """
        model = self._settings_service.get_model()
        signature = model_invocation_signature(model)
        with self._model_probe_lock:
            if self._inference_failure is not None and self._inference_failure[0] != signature:
                self._inference_failure = None
        fallback = self._settings_service.available_models()
        if not model.api_key:
            result = ProviderCheckResult("failed", fallback, "api_key_missing")
        else:
            try:
                listed = self._provider_registry_service.list_models(model)
                if listed:
                    supported = filter_supported_models(listed)
                    if not supported:
                        raise ProviderRegistryError("no_supported_models")
                    result = ProviderCheckResult("connected", supported)
                else:
                    result = ProviderCheckResult("connected", fallback)
            except ProviderRegistryError as exc:
                models_on_error = [] if exc.code == "no_supported_models" else fallback
                result = ProviderCheckResult("failed", models_on_error, exc.code)
            except (OSError, ValueError):
                result = ProviderCheckResult("failed", fallback, "probe_failed")
        probed_at = self._clock.now()
        with self._model_probe_lock:
            if (
                result.runtime_status == "connected"
                and self._inference_failure is not None
                and self._inference_failure[0] == signature
            ):
                result = ProviderCheckResult(
                    "failed", result.available_models, self._inference_failure[1]
                )
            if model_invocation_signature(self._settings_service.get_model()) == signature:
                self._model_probe = result
                self._model_probed_at = probed_at
                self._sync_persisted_model_status(model, signature, result, probed_at)
                self._updated_at = probed_at
        return result

    def _sync_persisted_model_status(
        self,
        model: DeepSeekModelSettings,
        signature: tuple[str, str, str, str, str],
        result: ProviderCheckResult,
        probed_at: datetime,
    ) -> None:
        """把探测结果按签名 CAS 写回持久化模型元数据；状态与清单均未变时不落盘。"""
        runtime_status: ModelConnectionStatus = (
            "pending" if result.error_message == "api_key_missing" else result.runtime_status
        )
        error_message = None if runtime_status == "connected" else result.error_message
        available_models = (
            []
            if result.error_message == "no_supported_models"
            else normalize_available_models(result.available_models or model.available_models)
        )
        self._settings_service.record_model_probe(
            signature,
            runtime_status=runtime_status,
            error_message=error_message,
            update_error=True,
            available_models=available_models,
            last_checked_at=probed_at,
        )

    def probe_model(self, candidate: ModelProbeRequest | None = None) -> DeepSeekModelSettings:
        model, matches_saved = self._settings_service.resolve_probe_candidate(candidate)
        signature = model_invocation_signature(model)
        result = self._provider_registry_service.test_connection(model)
        probed_at = self._clock.now()
        if result.error_message == "no_supported_models":
            available_models: list[str] = []
        elif result.available_models:
            available_models = normalize_available_models(result.available_models)
        else:
            available_models = model.available_models or self._settings_service.available_models()
        if matches_saved:
            with self._model_probe_lock:
                if model_invocation_signature(self._settings_service.get_model()) == signature:
                    if result.runtime_status == "connected":
                        self._inference_failure = None
                    elif result.error_message != "api_key_missing":
                        self._inference_failure = (signature, result.error_message)
                    self._updated_at = probed_at
                    self._model_probe = result
                    self._model_probed_at = probed_at
                    return self._settings_service.record_model_probe(
                        signature,
                        runtime_status=result.runtime_status,
                        error_message=result.error_message,
                        update_error=True,
                        available_models=available_models,
                        last_checked_at=probed_at,
                    )
        return model.model_copy(
            update={
                "runtime_status": result.runtime_status,
                "error_message": result.error_message,
                "available_models": available_models,
                "api_key_present": bool(model.api_key),
                "last_checked_at": probed_at,
            }
        )

    def refresh_model_models(
        self, candidate: ModelProbeRequest | None = None
    ) -> DeepSeekModelSettings:
        model, matches_saved = self._settings_service.resolve_probe_candidate(candidate)
        signature = model_invocation_signature(model)
        status_override: ModelConnectionStatus | None = None
        probed_at: datetime | None = None
        try:
            if model.api_key:
                refreshed = self._provider_registry_service.list_models(model)
                if refreshed:
                    supported = filter_supported_models(refreshed)
                    if not supported:
                        raise ProviderRegistryError("no_supported_models")
                    normalized_models = supported
                    error_message = None
                else:
                    # 成功但空列表不覆盖上一次成功清单；否则会退回 fallback 并假装两份都可用。
                    normalized_models = normalize_available_models(
                        model.available_models or fallback_models()
                    )
                    error_message = "model_list_empty"
            else:
                normalized_models = normalize_available_models(
                    self._settings_service.available_models()
                )
                error_message = "api_key_missing"
        except ProviderRegistryError as exc:
            if exc.code == "no_supported_models":
                normalized_models = []
                error_message = "no_supported_models"
                status_override = "failed"
                probed_at = self._clock.now()
            else:
                normalized_models = normalize_available_models(
                    model.available_models or self._settings_service.available_models()
                )
                error_message = str(exc)
        if matches_saved and (
            model_invocation_signature(self._settings_service.get_model()) == signature
        ):
            now = probed_at or self._clock.now()
            with self._model_probe_lock:
                self._updated_at = now
                if status_override == "failed":
                    self._model_probe = ProviderCheckResult("failed", [], error_message)
                    self._model_probed_at = now
            return self._settings_service.record_model_probe(
                signature,
                runtime_status=status_override,
                error_message=error_message,
                update_error=True,
                available_models=normalized_models,
                last_checked_at=probed_at,
            )
        updates: dict[str, object] = {
            "available_models": normalized_models,
            "error_message": error_message,
            "api_key_present": bool(model.api_key),
        }
        if status_override is not None:
            updates["runtime_status"] = status_override
        if probed_at is not None:
            updates["last_checked_at"] = probed_at
        return model.model_copy(update=updates)

    def _language(self) -> str:
        """诊断 detail 的语言面：读当前 `system.language`（归一化，缺省 zh-CN）。"""
        return normalize_output_language(self._settings_service.get().system.language)

    def build_checks(self, language: str | None = None) -> list[DiagnosticCheck]:
        lang = normalize_output_language(language) if language else self._language()
        mode = self.runtime_mode
        return [
            # 模式检查按事实推导，而不是把结论同时写进事实与检查（写死恒 ok 的话）。
            DiagnosticCheck(
                check_id="runtime_mode",
                status="ok" if mode == "live" else "attention",
                detail=resolve_error_message(
                    "runtime_mode_live" if mode == "live" else "runtime_mode_unknown",
                    lang,
                    mode=mode,
                ),
            ),
            self._market_service.build_readiness_check(force_refresh=False),
            self._model_check(self._settings_service.get_model(), lang),
        ]

    def analysis_blocker(self, language: str = "zh-CN") -> tuple[str, str] | None:
        lang = normalize_output_language(language)
        probe = self._model_probe
        if probe is None:
            return (
                "deepseek_model_not_ready",
                resolve_error_message("deepseek_model_not_ready", lang),
            )
        if probe.runtime_status != "connected":
            if probe.error_message == "api_key_missing":
                return (
                    "deepseek_model_not_ready",
                    resolve_error_message("deepseek_model_not_ready", lang),
                )
            return (
                "deepseek_model_not_ready",
                resolve_error_message(
                    "deepseek_model_unavailable",
                    lang,
                    reason=probe.error_message or localize("system.reason_unknown", lang),
                ),
            )
        if not self._market_service.analysis_ready():
            return (MARKET_LIVE_UNAVAILABLE, resolve_error_message("market_live_unavailable", lang))
        return None

    def _model_check(self, model: DeepSeekModelSettings, language: str) -> DiagnosticCheck:
        """状态来自最近一次真实探测，而不是存下来的 runtime_status 标志位。

        未配置密钥不算故障：不发请求，判 attention/待配置；
        已配置但探测失败才是 fail；未探测过也是 attention（未知不等于失败）。
        """
        probe = self._model_probe
        if probe is None:
            return DiagnosticCheck(
                check_id="deepseek_model",
                status="attention",
                detail=resolve_error_message("deepseek_not_probed", language),
                reason="not_probed",
            )
        stamp = self._model_probed_at.isoformat() if self._model_probed_at is not None else "--"
        if probe.runtime_status == "connected":
            return DiagnosticCheck(
                check_id="deepseek_model",
                status="ok",
                detail=resolve_error_message(
                    "deepseek_connected", language, model=model.model, stamp=stamp
                ),
                checked_at=self._model_probed_at,
                reason="connected",
            )
        if probe.error_message == "api_key_missing":
            # 未配置不是故障：设置页写「待配置」（见 _sync_persisted_model_status 的
            # pending 口径），诊断同一件事必须是同一档——attention，而不是 fail。
            return DiagnosticCheck(
                check_id="deepseek_model",
                status="attention",
                detail=resolve_error_message("deepseek_key_missing", language, model=model.model),
                checked_at=self._model_probed_at,
                reason="api_key_missing",
            )
        fallback_reason = localize("system.reason_unknown", language)
        return DiagnosticCheck(
            check_id="deepseek_model",
            status="fail",
            detail=resolve_error_message(
                "deepseek_failed",
                language,
                model=model.model,
                reason=probe.error_message or fallback_reason,
            ),
            checked_at=self._model_probed_at,
            reason="probe_failed",
        )
