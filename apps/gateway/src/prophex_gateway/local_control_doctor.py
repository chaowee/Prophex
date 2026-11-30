"""`prophex-local doctor` 的只读体检（从 local_control 迁入）。

与 start/stop 的区别：doctor 不需要互斥锁、不改任何运行态，只做探针——
状态目录可写性、SQLite 完整性（含备份清单）、发现文件、网关进程与健康、
诊断摘要、运行模式、Web UI。唯一副作用是写一个 `.write-check` 探针文件。
"""

from __future__ import annotations

import argparse
import contextlib
import logging
import sqlite3
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

from prophex_gateway.local_runtime_core import (
    _RUNTIME_CALL_ERRORS,
    CONTROL_FILE_NAME,
    LocalCheck,
    _base_url,
    _is_gateway_healthy,
    _is_port_open,
    _load_settings,
    _process_exists,
    _read_json,
)
from prophex_gateway.local_runtime_diagnostics import (
    diagnostics_summary,
    normalize_local_check,
    runtime_mode_from_sources,
    runtime_status,
)

logger = logging.getLogger(__name__)

#: 迁移前备份文件的后缀。权威在 `services/infra/storage_schema.py::BACKUP_SUFFIX`——这一份**重复是有意的**
#: （doctor 是刻意不引服务层的独立 CLI），所以两边的一致性由 `gate:contract` 钉：
#: 只改存储层那一份，这条只读诊断就会静默报"没有备份"，而它正是你排查迁移时看的那张表。
_BACKUP_SUFFIX = ".bak-v"


def doctor(args: argparse.Namespace) -> int:
    settings = _load_settings(args)
    control = _read_json(settings.paths.state_dir / CONTROL_FILE_NAME) or {}
    discovery = _read_json(settings.paths.discovery_file)
    checks: list[LocalCheck] = []
    checks.append(
        _check(
            "state_dir_writable",
            _check_state_dir_writable(settings.paths.state_dir),
            str(settings.paths.state_dir),
        )
    )
    checks.append(_database_integrity_check(settings.paths.database_file))
    if discovery:
        base_url = str(
            discovery.get("base_url")
            or _base_url(str(discovery.get("host")), int(str(discovery.get("port") or 0)))
        )
        token = str(discovery.get("token") or settings.token or "")
        expected_port = (
            int(args.gateway_port)
            if getattr(args, "gateway_port", None)
            else int(control.get("gateway_port") or settings.port)
        )
        actual_port = int(discovery.get("port") or 0)
        checks.append(_check("discovery_present", True, str(settings.paths.discovery_file)))
        checks.append(
            _check(
                "discovery_port_matches",
                actual_port == expected_port,
                f"expected={expected_port} actual={discovery.get('port')}",
            )
        )
        checks.append(
            _check(
                "gateway_process",
                _process_exists(int(str(discovery.get("pid") or 0))),
                f"pid={discovery.get('pid')}",
            )
        )
        gateway_healthy = _is_gateway_healthy(base_url, token)
        health_detail = base_url
        if not gateway_healthy and _is_port_open(settings.host, settings.port):
            health_detail = (
                f"{base_url}; listener token mismatch, possibly another PROPHEX_STATE_DIR"
            )
        checks.append(_check("gateway_health", gateway_healthy, health_detail))
        checks.append(
            _check(
                "local_token",
                bool(token) and token == settings.token,
                "token present and matches settings",
            )
        )
        runtime_data: dict[str, Any] | None = None
        try:
            runtime_data = runtime_status(base_url, token)
            checks.append(
                _check(
                    "sqlite_migration",
                    runtime_data.get("migration_status") == "applied",
                    f"schema=v{runtime_data.get('schema_version')}",
                )
            )
        except urllib.error.HTTPError as exc:
            if exc.code in (401, 403):
                # 健康探针把 401/403 当"网关在运行"（不算不健康），但那同时意味着
                # 记录在案的 token 被运行中的网关拒绝了——多半是另一份 PROPHEX_STATE_DIR
                # 的网关占了该端口。单列一格，别让它顶着 sqlite_migration 的名字。
                checks.append(
                    LocalCheck("gateway_auth", "fail", "CLI token rejected by the running gateway")
                )
                checks.append(
                    LocalCheck("sqlite_migration", "attention", "not checked: token rejected")
                )
            else:
                checks.append(
                    LocalCheck("sqlite_migration", "fail", f"runtime status unavailable: {exc}")
                )
        except _RUNTIME_CALL_ERRORS as exc:
            checks.append(
                LocalCheck("sqlite_migration", "fail", f"runtime status unavailable: {exc}")
            )
        if gateway_healthy:
            try:
                diagnostics = diagnostics_summary(base_url, token)
                # 服务端检查**全部单列**——不再有聚合 readiness 行可吞未单列
                # 成因的 fail（软化只作用于下面单列的 market_live 一格，退出码因此
                # 与网关诊断一致，"诊断失败而 doctor 退出 0"的通道已封死）。
                for item in diagnostics.get("checks", []):
                    check_id = str(item.get("check_id"))
                    if check_id == "runtime_mode":
                        # doctor 下面自有同源的 runtime_mode 检查（读 runtime_data），避免重复行。
                        continue
                    checks.append(
                        LocalCheck(check_id, str(item.get("status")), str(item.get("detail")))
                    )
            except _RUNTIME_CALL_ERRORS as exc:
                checks.append(_attention("readiness", f"diagnostics unavailable: {exc}"))
                checks.append(
                    _attention("market_live", "Gateway available but diagnostics unavailable")
                )
                checks.append(
                    _attention("deepseek_model", "Gateway available but diagnostics unavailable")
                )
        else:
            checks.append(_attention("readiness", "Gateway unavailable; diagnostics not checked"))
            checks.append(
                _attention("market_live", "Gateway unavailable; market readiness not checked")
            )
            checks.append(
                _attention("deepseek_model", "Gateway unavailable; model readiness not checked")
            )
        # `runtime_mode_from_sources` 认不出来时回 "unknown"（不是空串），所以这里没有"没有值"这一支：
        # 读不到就已经是 `mode=unknown` + attention。
        runtime_mode = runtime_mode_from_sources(runtime_data)
        checks.append(
            LocalCheck(
                "runtime_mode",
                "ok" if runtime_mode == "live" else "attention",
                f"mode={runtime_mode}",
            )
        )
    else:
        checks.append(_check("discovery_present", False, str(settings.paths.discovery_file)))
        checks.append(_check("gateway_health", False, "discovery missing"))
        checks.append(_attention("readiness", "Gateway unavailable; diagnostics not checked"))
        checks.append(
            _attention("market_live", "Gateway unavailable; market readiness not checked")
        )
        checks.append(
            _attention("deepseek_model", "Gateway unavailable; model readiness not checked")
        )
    checks.append(_web_ui_check(control))
    checks = [normalize_local_check(check) for check in checks]
    failures = sum(1 for check in checks if check.failed)
    for check in checks:
        logger.info("[%s] %s: %s", check.status, check.name, check.detail)
    return 1 if failures else 0


def _check(name: str, ok: bool, detail: str) -> LocalCheck:
    return LocalCheck(name, "ok" if ok else "fail", detail)


def _attention(name: str, detail: str) -> LocalCheck:
    return LocalCheck(name, "attention", detail)


def _web_ui_check(control: dict[str, Any]) -> LocalCheck:
    if control.get("web_mode") == "disabled":
        return _attention("web_ui", "Web UI is disabled for this local control record")
    ui_url = str(control.get("ui_url") or "")
    if not ui_url:
        return _attention("web_ui", "Web UI URL is missing from the local control record")
    with contextlib.suppress(OSError, urllib.error.URLError, TimeoutError):
        with urllib.request.urlopen(f"{ui_url}/", timeout=2.0) as response:
            body = response.read(4096).decode("utf-8", "replace")
            content_type = response.headers.get("content-type", "")
            if (
                response.status == 200
                and "text/html" in content_type
                and "data-prophex-runtime-config" in body
            ):
                return LocalCheck("web_ui", "ok", ui_url)
    return _attention("web_ui", f"{ui_url} is not serving the Web UI")


def _check_state_dir_writable(state_dir: Path) -> bool:
    try:
        state_dir.mkdir(parents=True, exist_ok=True)
        probe = state_dir / ".write-check"
        probe.write_text("ok", encoding="utf-8")
        probe.unlink(missing_ok=True)
        return True
    except OSError:
        return False


def _database_integrity_check(database_file: Path) -> LocalCheck:
    """本地对 SQLite 库执行 PRAGMA quick_check 并列出备份清单。

    无需网关进程在线即可执行，用于迁移失败/损坏后的诊断。
    """
    if not database_file.exists():
        return LocalCheck("sqlite_integrity", "ok", "no database file yet")
    try:
        conn = sqlite3.connect(database_file, timeout=2)
        try:
            row = conn.execute("PRAGMA quick_check").fetchone()
        finally:
            conn.close()
        result = "ok" if row is None else str(row[0])
        backups = sorted(
            (
                p
                for p in database_file.parent.glob(f"{database_file.name}{_BACKUP_SUFFIX}*")
                if p.is_file()
            ),
            key=lambda p: int(str(p).rsplit(_BACKUP_SUFFIX, 1)[1]),
            reverse=True,
        )
        detail = f"quick_check={result}"
        if backups:
            detail += f"; backups: {', '.join(p.name for p in backups)}"
        return LocalCheck("sqlite_integrity", "ok" if result.lower() == "ok" else "fail", detail)
    except sqlite3.Error as exc:
        return LocalCheck("sqlite_integrity", "fail", f"quick_check failed: {exc}")
