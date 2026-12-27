"""诊断摘要的 updated_at 必须是最旧的证据时刻，而不是「生成时刻」。

背景：`_oldest_evidence_at` 此前没有任何测试，而它是「状态不撒谎」的一环——
若它退化成 max 或 datetime.now，界面会把陈旧证据显示成刚刚更新过，
读者就无法判断结论的新鲜度（`checked_at` 加进来正是为了解决这个问题）。
"""

from __future__ import annotations

from collections.abc import Callable
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace
from typing import cast

from prophex_gateway.contracts.generated import (
    OutputLanguage,
)
from prophex_gateway.models.settings import DeepSeekModelSettings, SettingsData, SystemSettings
from prophex_gateway.models.system import DiagnosticCheck, MigrationState, StreamDelivery
from prophex_gateway.services.infra.protocols import StreamDeliveryProvider
from prophex_gateway.services.infra.proxy import ProxyPlan, ProxyRuntime
from prophex_gateway.services.settings.settings_service import SettingsService
from prophex_gateway.services.system.diagnostics_service import DiagnosticsService
from prophex_gateway.services.system.readiness_service import ReadinessService

_NOW = datetime(2026, 9, 12, 3, 0, tzinfo=timezone.utc)
_OLDER = _NOW - timedelta(days=3)
_OLDEST = _NOW - timedelta(days=30)


def _check(check_id: str, checked_at: datetime | None) -> DiagnosticCheck:
    return DiagnosticCheck(check_id=check_id, status="ok", detail="detail", checked_at=checked_at)


def test_oldest_evidence_wins_over_the_newest() -> None:
    checks = [_check("gateway_runtime", _NOW), _check("deepseek_model", _OLDEST)]

    assert DiagnosticsService._oldest_evidence_at(checks) == _OLDEST


def test_checks_without_a_timestamp_do_not_constrain_the_result() -> None:
    # 按需现算的检查（state_directory / log_file 等）没有 checked_at，等于「现在」。
    checks = [_check("deepseek_model", _OLDER), _check("log_file", None)]

    assert DiagnosticsService._oldest_evidence_at(checks) == _OLDER


def test_no_timestamped_check_yields_none() -> None:
    assert DiagnosticsService._oldest_evidence_at([]) is None
    assert DiagnosticsService._oldest_evidence_at([_check("log_file", None)]) is None


class _Settings:
    def __init__(self, language: OutputLanguage = "zh-CN") -> None:
        self._language: OutputLanguage = language

    def get_internal(self) -> SettingsData:
        return SettingsData(
            model=DeepSeekModelSettings(),
            prompt_templates=[],
            system=SystemSettings(language=self._language),
        )


class _Readiness:
    updated_at = _NOW

    def build_checks(self, language: str = "zh-CN") -> list[DiagnosticCheck]:
        return [_check("market_live", _NOW), _check("deepseek_model", _OLDEST)]


class _StreamDelivery:
    """上游帧送达情况的桩：报告一条"一直在静默"的上游（这一格今天就是红的）。"""

    def delivery_report(self, language: str = "zh-CN") -> StreamDelivery:
        return StreamDelivery(
            ok=False,
            detail="已 900 秒没有收到上游任何帧（订阅 4 条流）",
            last_frame_at=_OLDER,
        )


class _Proxy:
    def current(self) -> ProxyPlan:
        return ProxyPlan(source="system")


class _ProxiedProxy(_Proxy):
    def current(self) -> ProxyPlan:
        return ProxyPlan(
            source="system",
            url="http://127.0.0.1:7890",
            display="http://127.0.0.1:7890",
            egress_fingerprint="127.0.0.1:7890",
        )


def _service(
    tmp_path: Path,
    proxy: object = None,
    market_error_source: Callable[[], str | None] | None = None,
    language: OutputLanguage = "zh-CN",
) -> DiagnosticsService:
    return DiagnosticsService(
        settings_service=cast(SettingsService, _Settings(language=language)),
        readiness_service=cast(ReadinessService, _Readiness()),
        state_dir=str(tmp_path / "state"),
        migration_state=cast(MigrationState, SimpleNamespace(status="applied", version=1)),
        database_file=str(tmp_path / "gateway.sqlite"),
        log_file=str(tmp_path / "gateway.log"),
        stream_delivery=cast(StreamDeliveryProvider, _StreamDelivery()),
        proxy_runtime=cast(ProxyRuntime, proxy or _Proxy()),
        market_error_source=market_error_source,
    )


def test_summary_reports_the_oldest_evidence_and_forwards_checked_at(tmp_path: Path) -> None:
    summary = _service(tmp_path).build_summary()

    assert summary.updated_at == _OLDEST, "摘要时效必须由最旧证据决定，而不是最新或现在"
    assert [check.checked_at for check in summary.checks if check.checked_at is not None] == [
        _OLDER,
        _NOW,
        _OLDEST,
    ], "每项检查的 checked_at 必须原样带给前端，否则无法逐项判断新鲜度"


def test_the_stream_check_forwards_the_last_frame_as_its_evidence(tmp_path: Path) -> None:
    """上游送达那一格的证据时刻就是"最后一帧"，不是"刚才那次请求"。

    它决定两件事：界面能否看出这条判决有多旧，以及 `updated_at` 会不会被它拖回去
    （上游静默时**应该**被拖回去——那正是"最旧证据"的意思）。
    """
    check = next(
        item
        for item in _service(tmp_path).build_summary().checks
        if item.check_id == "upstream_stream"
    )

    assert check.status == "fail"
    assert check.checked_at == _OLDER


def test_a_system_proxy_is_reported_by_name(tmp_path: Path) -> None:
    """出口那一格只说当前事实：走系统代理就点名代理，不区分"生效/未生效"（出口即查即读）。"""
    check = next(
        item
        for item in _service(tmp_path, _ProxiedProxy()).build_summary().checks
        if item.check_id == "market_network"
    )

    assert check.status == "ok"
    assert "127.0.0.1:7890" in check.detail


def test_a_direct_connection_is_not_reported_as_a_proxy(tmp_path: Path) -> None:
    summary = _service(tmp_path).build_summary()
    check = next(item for item in summary.checks if item.check_id == "market_network")

    assert check.status == "ok"
    assert check.detail == "直连（未使用系统代理）"
    assert summary.market_egress is not None
    assert summary.market_egress.mode == "direct"
    assert summary.market_egress.proxy_url is None


def test_summary_exposes_structured_proxy_egress_and_marks_timeout_attention(
    tmp_path: Path,
) -> None:
    proxied_summary = _service(
        tmp_path,
        proxy=_ProxiedProxy(),
        market_error_source=lambda: "request_timeout",
    ).build_summary()
    proxied_check = next(
        item for item in proxied_summary.checks if item.check_id == "market_network"
    )
    assert proxied_summary.market_egress is not None
    assert proxied_summary.market_egress.mode == "proxy"
    assert proxied_summary.market_egress.proxy_url == "http://127.0.0.1:7890"
    assert proxied_check.status == "attention"
    assert "代理节点" in proxied_check.detail

    direct_summary = _service(
        tmp_path,
        market_error_source=lambda: "request_timeout",
    ).build_summary()
    direct_check = next(item for item in direct_summary.checks if item.check_id == "market_network")
    assert direct_check.status == "attention"
    assert "HTTP / 混合端口" in direct_check.detail


class _SocksProxy(_Proxy):
    def current(self) -> ProxyPlan:
        return ProxyPlan(
            source="system",
            url=None,
            display="socks5://127.0.0.1:1080",
            egress_fingerprint="direct",
            unsupported_scheme="socks5",
        )


def test_market_network_reports_actionable_451_and_socks5_guidance(tmp_path: Path) -> None:
    zh_451 = _service(
        tmp_path, proxy=_ProxiedProxy(), market_error_source=lambda: "http_451", language="zh-CN"
    ).build_summary()
    zh_check = next(item for item in zh_451.checks if item.check_id == "market_network")
    assert zh_check.status == "attention"
    assert "HTTP 451" in zh_check.detail
    assert "台湾" in zh_check.detail

    en_451 = _service(
        tmp_path, proxy=_ProxiedProxy(), market_error_source=lambda: "http_451", language="en-US"
    ).build_summary()
    en_check = next(item for item in en_451.checks if item.check_id == "market_network")
    assert en_check.status == "attention"
    assert "Taiwan" in en_check.detail

    socks_zh = _service(tmp_path, proxy=_SocksProxy(), language="zh-CN").build_summary()
    socks_check = next(item for item in socks_zh.checks if item.check_id == "market_network")
    assert socks_check.status == "attention"
    assert socks_check.reason == "unsupported_proxy_scheme"
    assert "混合端口" in socks_check.detail
