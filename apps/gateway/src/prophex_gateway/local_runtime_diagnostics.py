from __future__ import annotations

import logging
from typing import Any, cast

from prophex_gateway.config import AppSettings
from prophex_gateway.local_runtime_core import LocalCheck, _http_json
from prophex_gateway.models.system import CHECK_STATUSES

logger = logging.getLogger(__name__)
# 只软化**单列的** market_live 一格（外部行情不可用不算本机安装故障）。
# 不许把聚合名（readiness）放进这个集合——那会让 doctor 未单列的检查成因的 fail
# 全部被吞掉，退出码与网关诊断互相矛盾；未配置的模型在源头就是 attention
# （见 readiness_service._model_check），也不需要软化。
_LOCAL_SOFT_FAIL_CHECKS = {"market_live"}


def runtime_status(base_url: str, token: str) -> dict[str, Any]:
    return cast(
        dict[str, Any], _http_json(f"{base_url}/api/v1/runtime/status", token=token)["data"]
    )


def diagnostics_summary(
    base_url: str,
    token: str,
    *,
    refresh: bool = False,
) -> dict[str, Any]:
    query = "?refresh=true" if refresh else ""
    return cast(
        dict[str, Any],
        _http_json(f"{base_url}/api/v1/diagnostics/summary{query}", token=token)["data"],
    )


def _runtime_mode(runtime_data: dict[str, Any] | None) -> str:
    # 回传服务端的真实 runtime_mode，缺失时如实说 unknown——这里若恒返 "live"，
    # CLI 就会在服务端报 unknown 时仍打印 mode=live。
    value = runtime_data.get("runtime_mode") if runtime_data else None
    return value if isinstance(value, str) and value else "unknown"


def runtime_mode_from_sources(runtime_data: dict[str, Any] | None) -> str:
    return _runtime_mode(runtime_data)


def format_runtime_summary(
    runtime_data: dict[str, Any],
    settings: AppSettings,
    *,
    diagnostics: dict[str, Any] | None = None,
) -> str:
    # 原始值直出：status/start 直陈网关结论，不做任何本地软化重算。
    # 回落只在 readiness_status 缺失（未装配诊断服务）时发生；两个来源本就同源
    # （runtime.status 复用 build_summary 的 overall_status），不存在第二本账。
    readiness = runtime_data.get("readiness_status")
    if readiness not in CHECK_STATUSES and diagnostics:
        readiness = diagnostics.get("overall_status")
    parts = [
        f"Runtime: {runtime_data.get('app_name') or settings.app_name} "
        f"{runtime_data.get('version') or settings.version}",
    ]
    if (schema_version := runtime_data.get("schema_version")) is not None:
        parts.append(f"schema=v{schema_version}")
    parts.extend(
        [
            f"migration={runtime_data.get('migration_status') or 'unknown'}",
            f"mode={_runtime_mode(runtime_data)}",
            f"readiness={readiness if readiness in CHECK_STATUSES else 'unknown'}",
        ]
    )
    return " ".join(parts)


def print_readiness_summary(summary: dict[str, Any]) -> None:
    """原始值直出：软化只存在于 doctor 的退出码路径（单列 market_live），
    这里的每一行都是网关自己报的状态，不本地重算。"""
    logger.info("Readiness: %s", summary.get("overall_status", "unknown"))
    for check in summary.get("checks", []):
        if check.get("status") != "ok":
            logger.info(
                "[%s] %s: %s",
                check.get("status"),
                check.get("check_id"),
                check.get("detail"),
            )


def normalize_local_check(check: LocalCheck) -> LocalCheck:
    if check.status == "fail" and check.name in _LOCAL_SOFT_FAIL_CHECKS:
        return LocalCheck(check.name, "attention", check.detail)
    return check
