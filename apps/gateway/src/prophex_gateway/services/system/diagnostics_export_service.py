from __future__ import annotations

import contextlib
import json
import os
import platform
import re
import tempfile
from collections.abc import Sequence
from datetime import datetime
from pathlib import Path
from typing import Any
from zipfile import ZIP_DEFLATED, ZipFile

from prophex_gateway.config import AppSettings
from prophex_gateway.localization import resolve_error_message
from prophex_gateway.models.system import DiagnosticsExportResponse, MigrationState
from prophex_gateway.services.infra.clock import SYSTEM_CLOCK, Clock
from prophex_gateway.services.infra.log_service import LogService
from prophex_gateway.services.infra.proxy import redact_proxy_credentials, redact_proxy_url
from prophex_gateway.services.settings.settings_service import SettingsService

# 仅匹配本机文件系统路径（Windows 盘符路径与常见系统用户根），保留 `/api/v1/...` 等业务路由与日志后文可读。
_PATH_PATTERNS = [
    re.compile(r"(?<=[\"'])[A-Za-z]:(?:\\\\|\\|/)[^\"'\r\n]+(?=[\"'])"),
    re.compile(r"(?<![A-Za-z0-9_])[A-Za-z]:(?:\\\\|\\|/)[^\s\"'<>|,;()\[\]{}]+(?<![.,;:])"),
    re.compile(
        r"(?<![A-Za-z0-9_])/(?:Users|home|var|tmp|etc|opt|private|mnt)(?:/[^\s\"'<>|,;()\[\]{}]+)+(?<![.,;:])"
    ),
]
_QUERY_SECRET_PATTERN = re.compile(
    r"(?i)([?&](?:api_key|apikey|token|access_token|secret|password|key)=)[^&\s\"'#]+"
)
_BEARER_PATTERN = re.compile(r"(?i)\bBearer\s+[A-Za-z0-9._~+/=-]+")
_SK_KEY_PATTERN = re.compile(r"\bsk-[A-Za-z0-9_-]{3,}")
_PROPHEX_TOKEN_PATTERN = re.compile(r"(?i)(x-prophex-token[\"']?\s*[:=]\s*[\"']?)[^\s\"',;)}\]]+")
_IPV4_PATTERN = re.compile(r"\b(?:\d{1,3}\.){3}\d{1,3}\b")
_IPV6_PATTERN = re.compile(
    r"(?<![0-9A-Fa-f:])(?:"
    r"(?:[0-9A-Fa-f]{1,4}:){7}[0-9A-Fa-f]{1,4}"
    r"|(?:[0-9A-Fa-f]{1,4}:){1,7}:"
    r"|(?:[0-9A-Fa-f]{1,4}:){1,6}:[0-9A-Fa-f]{1,4}"
    r"|(?:[0-9A-Fa-f]{1,4}:){1,5}(?::[0-9A-Fa-f]{1,4}){1,2}"
    r"|(?:[0-9A-Fa-f]{1,4}:){1,4}(?::[0-9A-Fa-f]{1,4}){1,3}"
    r"|(?:[0-9A-Fa-f]{1,4}:){1,3}(?::[0-9A-Fa-f]{1,4}){1,4}"
    r"|(?:[0-9A-Fa-f]{1,4}:){1,2}(?::[0-9A-Fa-f]{1,4}){1,5}"
    r"|[0-9A-Fa-f]{1,4}:(?::[0-9A-Fa-f]{1,4}){1,6}"
    r"|:(?:(?::[0-9A-Fa-f]{1,4}){1,7}|:)"
    r")(?![0-9A-Fa-f:])"
)
_PASSTHROUGH_LOG_KEYS = frozenset(
    {"ts", "level", "source", "task_id", "persona", "symbol", "report_id", "request_id"}
)
_SENSITIVE_JSON_KEYS = frozenset(
    {
        "api_key",
        "apikey",
        "authorization",
        "x-prophex-token",
        "token",
        "access_token",
        "refresh_token",
        "auth_token",
        "bearer_token",
        "secret",
        "password",
        "passwd",
        "cookie",
        "set-cookie",
    }
)


def _compile_root_patterns(sensitive_roots: Sequence[Path]) -> list[re.Pattern[str]]:
    patterns: list[re.Pattern[str]] = []
    seen: set[str] = set()
    for root in sensitive_roots:
        resolved = str(root).rstrip("\\/")
        for variant in (resolved, resolved.replace("\\", "/"), resolved.replace("\\", "\\\\")):
            if not variant or len(variant) <= 3 or variant in seen:
                continue
            seen.add(variant)
            patterns.append(
                re.compile(
                    re.escape(variant) + r"(?:(?:\\\\|\\|/)[^\s\"'<>|,;()\[\]{}]*)*(?<![.,;:])",
                    re.IGNORECASE,
                )
            )
    return patterns


def _sanitize_log_text(
    raw: str,
    *,
    sensitive_roots: Sequence[Path] = (),
    _root_patterns: Sequence[re.Pattern[str]] | None = None,
) -> str:
    """Redact credentials, tokens, local filesystem paths, and IPv4/IPv6 addresses from log text."""
    sanitized = redact_proxy_credentials(raw)
    sanitized = _QUERY_SECRET_PATTERN.sub(r"\1[redacted]", sanitized)
    sanitized = _BEARER_PATTERN.sub("Bearer [redacted]", sanitized)
    sanitized = _SK_KEY_PATTERN.sub("[redacted]", sanitized)
    sanitized = _PROPHEX_TOKEN_PATTERN.sub(r"\1[redacted]", sanitized)
    root_patterns = (
        _root_patterns if _root_patterns is not None else _compile_root_patterns(sensitive_roots)
    )
    for pattern in root_patterns:
        sanitized = pattern.sub("[path]", sanitized)
    for pattern in _PATH_PATTERNS:
        sanitized = pattern.sub("[path]", sanitized)
    sanitized = _IPV4_PATTERN.sub("[ip]", sanitized)
    return _IPV6_PATTERN.sub("[ip]", sanitized)


def _sanitize_json_value(
    value: object,
    *,
    sensitive_roots: Sequence[Path],
    root_patterns: Sequence[re.Pattern[str]],
    top_level: bool = False,
) -> object:
    if isinstance(value, str):
        return _sanitize_log_text(
            value, sensitive_roots=sensitive_roots, _root_patterns=root_patterns
        )
    if isinstance(value, dict):
        sanitized_dict: dict[str, object] = {}
        for raw_key, item in value.items():
            key_str = str(raw_key)
            if top_level and key_str in _PASSTHROUGH_LOG_KEYS:
                sanitized_dict[key_str] = item
                continue
            if key_str.lower() in _SENSITIVE_JSON_KEYS:
                sanitized_dict[key_str] = (
                    "[redacted]"
                    if not isinstance(item, (dict, list))
                    else _sanitize_json_value(
                        item,
                        sensitive_roots=sensitive_roots,
                        root_patterns=root_patterns,
                    )
                )
                continue
            sanitized_dict[key_str] = _sanitize_json_value(
                item,
                sensitive_roots=sensitive_roots,
                root_patterns=root_patterns,
            )
        return sanitized_dict
    if isinstance(value, list):
        return [
            _sanitize_json_value(
                item,
                sensitive_roots=sensitive_roots,
                root_patterns=root_patterns,
            )
            for item in value
        ]
    return value


def _sanitize_jsonl_log(raw: str, *, sensitive_roots: Sequence[Path] = ()) -> str:
    """逐行解码 JSONL 日志，对任意嵌套 dict/list 递归执行脱敏后再序列化，避免 `\\uXXXX` 与深层字段漏网。"""
    root_patterns = _compile_root_patterns(sensitive_roots)
    out_lines: list[str] = []
    for raw_line in raw.splitlines(keepends=True):
        newline = "\r\n" if raw_line.endswith("\r\n") else ("\n" if raw_line.endswith("\n") else "")
        stripped = raw_line[: len(raw_line) - len(newline)] if newline else raw_line
        if not stripped.strip():
            out_lines.append(raw_line)
            continue
        try:
            parsed = json.loads(stripped)
        except json.JSONDecodeError:
            out_lines.append(
                _sanitize_log_text(
                    stripped, sensitive_roots=sensitive_roots, _root_patterns=root_patterns
                )
                + newline
            )
            continue
        if not isinstance(parsed, dict):
            out_lines.append(
                _sanitize_log_text(
                    stripped, sensitive_roots=sensitive_roots, _root_patterns=root_patterns
                )
                + newline
            )
            continue
        sanitized = _sanitize_json_value(
            parsed,
            sensitive_roots=sensitive_roots,
            root_patterns=root_patterns,
            top_level=True,
        )
        out_lines.append(json.dumps(sanitized, ensure_ascii=False) + newline)
    return "".join(out_lines)


class DiagnosticsExportService:
    _MAX_EXPORT_FILES = 10

    def __init__(
        self,
        app_settings: AppSettings,
        settings_service: SettingsService,
        log_service: LogService,
        *,
        clock: Clock = SYSTEM_CLOCK,
    ) -> None:
        self._app_settings = app_settings
        self._settings_service = settings_service
        self._log_service = log_service
        self._clock = clock

    def export_bundle(
        self,
        started_at: datetime,
        migration_state: MigrationState,
        language: str = "zh-CN",
    ) -> DiagnosticsExportResponse:
        export_dir = self._app_settings.paths.diagnostics_export_dir
        export_dir.mkdir(parents=True, exist_ok=True)
        timestamp = self._clock.now().strftime("%Y%m%d_%H%M%S_%f")
        export_path = export_dir / f"diag_{timestamp}.zip"

        # 诊断包的用途就是"把本地证据一次带走"：日志、设置、系统信息三类恒齐全，
        # 不设"是否包含"的开关——一个界面上改不动的开关只会是死设置。
        sensitive_roots: list[Path] = [self._app_settings.paths.state_dir]
        try:
            sensitive_roots.append(Path.home())
        except RuntimeError:
            sensitive_roots.extend(())
        fd, tmp_name = tempfile.mkstemp(dir=export_dir, prefix=".diag-", suffix=".zip")
        os.close(fd)
        tmp_path = Path(tmp_name)
        try:
            with ZipFile(tmp_path, "w", compression=ZIP_DEFLATED) as archive:
                for log_name, raw in self._log_service.read_log_snapshots():
                    archive.writestr(
                        log_name,
                        _sanitize_jsonl_log(raw, sensitive_roots=sensitive_roots),
                    )
                stdout_log = self._app_settings.paths.state_dir / "gateway-stdout.log"
                if stdout_log.exists():
                    try:
                        stdout_raw = stdout_log.read_text(encoding="utf-8", errors="replace")
                    except OSError:
                        stdout_raw = None
                    if stdout_raw is not None:
                        archive.writestr(
                            "gateway-stdout.log",
                            _sanitize_log_text(stdout_raw, sensitive_roots=sensitive_roots),
                        )
                archive.writestr(
                    "settings.json",
                    json.dumps(
                        self._sanitized_settings_payload(),
                        ensure_ascii=False,
                        indent=2,
                    ),
                )
                archive.writestr(
                    "system_info.txt",
                    self._system_info(started_at, migration_state),
                )
            os.replace(tmp_path, export_path)
        except BaseException:
            with contextlib.suppress(OSError):
                tmp_path.unlink(missing_ok=True)
            raise

        self._cleanup_old_exports()
        self._log_service.info(
            "gateway.diagnostics",
            f"Diagnostics bundle exported to {export_path}",
        )
        return DiagnosticsExportResponse(
            message=resolve_error_message("diagnostics_exported", language),
            file_path=str(export_path),
        )

    def _sanitized_settings_payload(self) -> dict[str, Any]:
        settings = self._settings_service.get_internal().model_copy(deep=True)
        settings.model.api_key = None
        settings.model.api_key_present = bool(self._settings_service.get_model().api_key)
        settings.model.base_url = redact_proxy_url(settings.model.base_url) or _sanitize_log_text(
            settings.model.base_url
        )
        if settings.model.error_message:
            settings.model.error_message = _sanitize_log_text(settings.model.error_message)
        return settings.model_dump(mode="json")

    def _system_info(self, started_at: datetime, migration_state: MigrationState) -> str:
        return "\n".join(
            [
                f"app_name={self._app_settings.app_name}",
                f"app_version={self._app_settings.version}",
                f"environment={self._app_settings.environment}",
                # Support bundles may be shared outside the local machine. The
                # exact state directory reveals user and machine path details but
                # adds no diagnostic value beyond identifying the managed store.
                "state_dir=local_state_directory",
                f"database_file={self._app_settings.paths.database_file.name}",
                f"schema_version={migration_state.version}",
                f"migration_status={migration_state.status}",
                f"runtime_started_at={started_at.isoformat()}",
                f"platform={platform.platform()}",
                f"python_version={platform.python_version()}",
            ]
        )

    def _cleanup_old_exports(self) -> None:
        export_dir = self._app_settings.paths.diagnostics_export_dir
        stamped: list[tuple[float, Path]] = []
        for path in export_dir.glob("diag_*.zip"):
            try:
                stamped.append((path.stat().st_mtime, path))
            except OSError:
                continue
        stamped.sort(key=lambda item: item[0], reverse=True)
        for _mtime, old_export in stamped[self._MAX_EXPORT_FILES :]:
            try:
                old_export.unlink(missing_ok=True)
            except OSError:
                self._log_service.warning(
                    "gateway.diagnostics",
                    f"Failed to remove old diagnostics export: {old_export}",
                )
