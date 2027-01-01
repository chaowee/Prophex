from __future__ import annotations

import contextlib
import os
import sqlite3
import tempfile
import threading
from collections.abc import Callable
from contextlib import closing
from datetime import datetime
from pathlib import Path
from urllib.parse import quote

from prophex_gateway.localization import normalize_output_language, resolve_error_message
from prophex_gateway.models.settings import SettingsData
from prophex_gateway.models.system import (
    CheckStatus,
    DiagnosticCheck,
    DiagnosticsSummary,
    MarketEgressSnapshot,
    MigrationState,
)
from prophex_gateway.services.infra.clock import SYSTEM_CLOCK, Clock
from prophex_gateway.services.infra.protocols import StreamDeliveryProvider
from prophex_gateway.services.infra.proxy import ProxyRuntime
from prophex_gateway.services.infra.upstream_errors import classify_upstream_error_text
from prophex_gateway.services.settings.settings_service import SettingsService
from prophex_gateway.services.system.readiness_service import ReadinessService


class DiagnosticsService:
    _LOCAL_CHECK_CACHE_TTL_SECONDS = 60.0

    def __init__(
        self,
        settings_service: SettingsService,
        readiness_service: ReadinessService,
        state_dir: str,
        migration_state: MigrationState,
        database_file: str,
        log_file: str,
        stream_delivery: StreamDeliveryProvider,
        proxy_runtime: ProxyRuntime,
        market_error_source: Callable[[], str | None] | None = None,
        macro_database_file: str | None = None,
        clock: Clock = SYSTEM_CLOCK,
    ) -> None:
        self._settings_service = settings_service
        self._readiness_service = readiness_service
        self._clock = clock
        self._state_dir = state_dir
        self._migration_state = migration_state
        self._database_file = database_file
        self._macro_database_file = macro_database_file
        self._log_file = log_file
        self._stream_delivery = stream_delivery
        self._proxy_runtime = proxy_runtime
        self._market_error_source = market_error_source
        self._local_check_lock = threading.Lock()
        self._db_check_cache: tuple[float, tuple[tuple[int, int], ...], str] | None = None
        self._state_dir_ok_at: float | None = None

    @property
    def migration_state(self) -> MigrationState:
        return self._migration_state

    def _language(self) -> str:
        """诊断 detail 的语言面：读当前 `system.language`（归一化，缺省 zh-CN）。"""
        return normalize_output_language(self._settings_service.get_internal().system.language)

    def build_summary(self, *, force_local_checks: bool = False) -> DiagnosticsSummary:
        settings = self._settings_service.get_internal()
        language = self._language()
        plan = self._proxy_runtime.current()
        checks = [
            self._check_gateway_runtime(language),
            self._check_settings_integrity(settings, language),
            self._check_state_directory(language, force=force_local_checks),
            self._check_database_storage(language, force=force_local_checks),
            self._check_log_file(language),
            DiagnosticCheck(
                check_id="migration_state",
                status="ok" if self._migration_state.status == "applied" else "fail",
                detail=resolve_error_message(
                    "migration_state_detail", language, status=self._migration_state.status
                ),
            ),
            self._check_market_network(language),
            self._check_upstream_stream(language),
            *self._readiness_service.build_checks(language),
        ]
        return DiagnosticsSummary(
            overall_status=self._aggregate_status(checks),
            # updated_at = 整份摘要里最旧的证据时刻，而不是"生成时刻"。
            # 按需现算的检查没有 checked_at（等于现在），不约束最小值；
            # 由记忆快照/上次探测/上游最后一帧支撑的检查
            # （market_live / deepseek_model / upstream_stream）决定时效。
            updated_at=self._oldest_evidence_at(checks),
            checks=checks,
            market_egress=MarketEgressSnapshot(
                mode="direct" if plan.is_direct else "proxy",
                proxy_url=None if plan.is_direct else plan.display,
            ),
        )

    @staticmethod
    def _oldest_evidence_at(checks: list[DiagnosticCheck]) -> datetime | None:
        stamped = [check.checked_at for check in checks if check.checked_at is not None]
        return min(stamped) if stamped else None

    def _check_gateway_runtime(self, language: str = "zh-CN") -> DiagnosticCheck:
        """检查 runtime 是否已启动（readiness_service 有 updated_at 说明已探测过）。"""
        if self._readiness_service.updated_at is not None:
            return DiagnosticCheck(
                check_id="gateway_runtime",
                status="ok",
                detail=resolve_error_message("gateway_runtime_ok", language),
            )
        return DiagnosticCheck(
            check_id="gateway_runtime",
            status="attention",
            detail=resolve_error_message("gateway_runtime_unprobed", language),
        )

    def _check_settings_integrity(
        self, settings: SettingsData, language: str = "zh-CN"
    ) -> DiagnosticCheck:
        """检查 settings 是否有实际的 provider 配置。"""
        template_count = len(settings.prompt_templates)
        if template_count == 0:
            return DiagnosticCheck(
                check_id="settings_integrity",
                status="attention",
                detail=resolve_error_message("settings_integrity_no_personas", language),
            )
        return DiagnosticCheck(
            check_id="settings_integrity",
            status="ok",
            detail=resolve_error_message("settings_integrity_ok", language, count=template_count),
        )

    def _check_state_directory(
        self, language: str = "zh-CN", *, force: bool = False
    ) -> DiagnosticCheck:
        """实际测试 state_dir 是否可写；高频心跳下 60s 内复用最近一次成功探测，避免反复写删探针文件。"""
        state_path = Path(self._state_dir)
        now_mono = self._clock.monotonic()
        if not force and state_path.is_dir():
            with self._local_check_lock:
                ok_at = self._state_dir_ok_at
            if ok_at is not None and (now_mono - ok_at) < self._LOCAL_CHECK_CACHE_TTL_SECONDS:
                return DiagnosticCheck(
                    check_id="state_directory",
                    status="ok",
                    detail=resolve_error_message("state_directory_ok", language),
                )
        tmp_path: str | None = None
        try:
            state_path.mkdir(parents=True, exist_ok=True)
            fd, tmp_path = tempfile.mkstemp(dir=state_path, prefix=".diag-")
            os.close(fd)
            Path(tmp_path).unlink(missing_ok=True)
            with self._local_check_lock:
                self._state_dir_ok_at = now_mono
            return DiagnosticCheck(
                check_id="state_directory",
                status="ok",
                detail=resolve_error_message("state_directory_ok", language),
            )
        except OSError as exc:
            with self._local_check_lock:
                self._state_dir_ok_at = None
            if tmp_path is not None:
                with contextlib.suppress(OSError):
                    Path(tmp_path).unlink(missing_ok=True)
            errno_text = str(exc).split(":")[0] if ":" in str(exc) else "OSError"
            return DiagnosticCheck(
                check_id="state_directory",
                status="fail",
                detail=resolve_error_message(
                    "state_directory_unwritable", language, errno=errno_text
                ),
            )

    def _check_database_storage(
        self, language: str = "zh-CN", *, force: bool = False
    ) -> DiagnosticCheck:
        """检查 SQLite 数据库文件是否存在、可读写且通过快速完整性校验；文件未变时 60s 内复用校验结论。"""
        db_path = Path(self._database_file)
        if not db_path.exists() or not os.access(str(db_path), os.R_OK | os.W_OK):
            with self._local_check_lock:
                self._db_check_cache = None
            return DiagnosticCheck(
                check_id="database_storage",
                status="fail",
                reason="unaccessible",
                detail=resolve_error_message("database_storage_fail", language),
            )
        check_paths = [db_path]
        if self._macro_database_file:
            macro_path = Path(self._macro_database_file)
            if macro_path.exists():
                check_paths.append(macro_path)
        sigs: list[tuple[int, int]] = []
        for path in check_paths:
            try:
                stat = path.stat()
                sigs.append((stat.st_mtime_ns, stat.st_size))
            except OSError:
                sigs.append((-1, -1))
        file_sig = tuple(sigs)
        now_mono = self._clock.monotonic()
        verdict: str | None = None
        if not force and all(sig != (-1, -1) for sig in file_sig):
            with self._local_check_lock:
                cached = self._db_check_cache
            if (
                cached is not None
                and cached[1] == file_sig
                and (now_mono - cached[0]) < self._LOCAL_CHECK_CACHE_TTL_SECONDS
            ):
                verdict = cached[2]
        if verdict is None:
            verdict = "ok"
            for path in check_paths:
                try:
                    encoded = quote(path.resolve().as_posix(), safe="/:")
                    uri = f"file:{encoded}?mode=ro"
                    with closing(sqlite3.connect(uri, uri=True, timeout=2.0)) as conn:
                        row = conn.execute("PRAGMA quick_check(1)").fetchone()
                        single = str(row[0]).strip().lower() if row else "unknown"
                except sqlite3.DatabaseError:
                    single = "corrupt"
                if single != "ok":
                    verdict = single
                    break
            with self._local_check_lock:
                self._db_check_cache = (now_mono, file_sig, verdict)
        if verdict != "ok":
            return DiagnosticCheck(
                check_id="database_storage",
                status="fail",
                reason="corrupt",
                detail=resolve_error_message("database_storage_corrupt", language),
            )
        return DiagnosticCheck(
            check_id="database_storage",
            status="ok",
            reason="ok",
            detail=resolve_error_message(
                "database_storage_ok", language, version=self._migration_state.version
            ),
        )

    def _check_log_file(self, language: str = "zh-CN") -> DiagnosticCheck:
        """检查日志文件是否存在。"""
        log_path = Path(self._log_file)
        if log_path.exists():
            return DiagnosticCheck(
                check_id="log_file",
                status="ok",
                detail=resolve_error_message("log_file_ok", language),
            )
        return DiagnosticCheck(
            check_id="log_file",
            status="attention",
            detail=resolve_error_message("log_file_missing", language),
        )

    def _check_market_network(self, language: str) -> DiagnosticCheck:
        """行情上游此刻用的出口：直连还是系统代理，以及该出口是否已知受阻。"""
        plan = self._proxy_runtime.current()
        if plan.unsupported_scheme:
            return DiagnosticCheck(
                check_id="market_network",
                status="attention",
                reason="unsupported_proxy_scheme",
                detail=resolve_error_message(
                    "proxy_unsupported_scheme", language, scheme=plan.unsupported_scheme
                ),
            )
        egress_label = (
            resolve_error_message("market_network_direct", language)
            if plan.is_direct
            else resolve_error_message(
                "market_network_proxy", language, proxy=plan.display or "direct"
            )
        )
        raw_error = self._market_error_source() if self._market_error_source is not None else None
        kind = classify_upstream_error_text(raw_error)
        if raw_error and raw_error.strip():
            if kind == "proxy_error":
                detail = raw_error.partition(":")[2].strip() or raw_error
                return DiagnosticCheck(
                    check_id="market_network",
                    status="fail",
                    detail=resolve_error_message("proxy_error", language, detail=detail),
                )
            if kind == "region_restricted_451":
                return DiagnosticCheck(
                    check_id="market_network",
                    status="attention",
                    detail=resolve_error_message(
                        "market_network_blocked_451", language, egress=egress_label
                    ),
                )
            if kind == "region_restricted_403":
                return DiagnosticCheck(
                    check_id="market_network",
                    status="attention",
                    detail=resolve_error_message(
                        "market_network_blocked", language, egress=egress_label, reason="HTTP 403"
                    ),
                )
            if kind in {"request_timeout", "network_error"}:
                key = (
                    "market_network_direct_unreachable"
                    if plan.is_direct
                    else "market_network_proxy_unreachable"
                )
                return DiagnosticCheck(
                    check_id="market_network",
                    status="attention",
                    detail=resolve_error_message(key, language, egress=egress_label),
                )
        return DiagnosticCheck(
            check_id="market_network",
            status="ok",
            detail=egress_label,
        )

    def _check_upstream_stream(self, language: str) -> DiagnosticCheck:
        """上游推送还在不在来。

        它与 `market_live` 是**两个问题**：后者探的是 REST 那张快照（流被冻时它可以一直是
        `ok`），这一格问的是"行情流还送不送帧"——两个信号可以一正一反：只有前者时，
        诊断全绿、图上却冻着。判据、阈值与那句话都产在服务那一侧（`delivery_report`），
        这里只把它的结论翻成诊断的三态，**不自己另判一遍**（两份判据就是两份账）。
        detail 的语言面由调用方传入（`system.language`）。
        """
        report = self._stream_delivery.delivery_report(language=language)
        return DiagnosticCheck(
            check_id="upstream_stream",
            status="ok" if report.ok else "fail",
            detail=report.detail,
            checked_at=report.last_frame_at,
        )

    @staticmethod
    def _aggregate_status(checks: list[DiagnosticCheck]) -> CheckStatus:
        statuses = {check.status for check in checks}
        if "fail" in statuses:
            return "fail"
        if "attention" in statuses:
            return "attention"
        return "ok"
