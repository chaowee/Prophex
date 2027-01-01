"""用户显式重连的编排服务：刷代理、重证行情、重连流并探测模型。"""

from __future__ import annotations

from collections.abc import Callable
from typing import Protocol

from prophex_gateway.models.system import CheckStatus, NetworkReconnectResponse
from prophex_gateway.services.infra.log_service import LogService
from prophex_gateway.services.infra.proxy import ProxyRuntime


class _MarketReconnectResult(Protocol):
    @property
    def status(self) -> CheckStatus: ...

    @property
    def detail(self) -> str: ...


class _MarketService(Protocol):
    def reconnect(self) -> _MarketReconnectResult: ...

    def refresh_backoff_retry_after(self) -> float | None: ...


class _AlertService(Protocol):
    def evaluate_startup_gaps(self, *, symbol: str | None = None) -> object: ...


class _MarketStreamService(Protocol):
    def request_reconnect(self) -> None: ...


class _ModelProbeResult(Protocol):
    @property
    def runtime_status(self) -> str: ...

    @property
    def error_message(self) -> str | None: ...


class _ReadinessProbe(Protocol):
    def probe_model_connectivity(self) -> _ModelProbeResult: ...


class NetworkReconnectService:
    def __init__(
        self,
        *,
        proxy_runtime: ProxyRuntime,
        market_service: _MarketService,
        alert_service: _AlertService,
        market_stream_service: _MarketStreamService,
        readiness_provider: Callable[[], _ReadinessProbe | None],
        macro_cooldown_resetter: Callable[[], int] | None = None,
        log_service: LogService | None = None,
    ) -> None:
        self._proxy_runtime = proxy_runtime
        self._market_service = market_service
        self._alert_service = alert_service
        self._market_stream_service = market_stream_service
        self._readiness_provider = readiness_provider
        self._macro_cooldown_resetter = macro_cooldown_resetter
        self._log_service = log_service

    def reconnect(self) -> NetworkReconnectResponse:
        previous = self._proxy_runtime.current()
        plan = self._proxy_runtime.refresh()
        egress_changed = plan.egress_fingerprint != previous.egress_fingerprint
        # 同端口切换代理出口节点时指纹不变，但上游地区受限状态已变：重连时统一解除宏观地区冷却。
        if self._macro_cooldown_resetter is not None:
            try:
                self._macro_cooldown_resetter()
            except Exception as exc:
                if self._log_service is not None:
                    self._log_service.warning(
                        "gateway.network",
                        f"Failed to reset macro region cooldowns on reconnect: {exc}",
                    )
        market = self._market_service.reconnect()
        if market.status == "ok":
            self._alert_service.evaluate_startup_gaps()
        self._market_stream_service.request_reconnect()
        model_status = "not_probed"
        model_error: str | None = None
        readiness = self._readiness_provider()
        if readiness is not None:
            probe = readiness.probe_model_connectivity()
            model_status = probe.runtime_status
            model_error = probe.error_message
        if self._log_service is not None:
            self._log_service.info(
                "gateway.network",
                "Upstreams reconnected "
                f"proxy={plan.display or 'direct'} egress_changed={egress_changed} "
                f"market={market.status} model={model_status}",
            )
        return NetworkReconnectResponse(
            proxy=plan.display or "direct",
            proxy_generation=plan.generation,
            egress_changed=egress_changed,
            market_status=market.status,
            market_detail=market.detail,
            market_retry_after_seconds=self._market_service.refresh_backoff_retry_after(),
            model_status=model_status,
            model_error=model_error,
        )
