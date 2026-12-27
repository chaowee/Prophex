from __future__ import annotations

import contextlib
import json
import logging
import os
import sys
from contextvars import ContextVar
from pathlib import Path
from threading import RLock, local
from typing import TextIO

from pydantic import ValidationError

from prophex_gateway.models.system import SystemLogEntry
from prophex_gateway.services.infra.clock import SYSTEM_CLOCK, Clock

request_id_var: ContextVar[str | None] = ContextVar("request_id", default=None)

_LOG_LEVEL_ORDER = {"DEBUG": 10, "INFO": 20, "WARNING": 30, "ERROR": 40}
_DEFAULT_LOG_LEVEL = "INFO"
# 顶层结构化字段（界面按它们查询）；其余字符串上下文进 `context`，不再被丢弃。
_CORE_CONTEXT_KEYS = frozenset({"task_id", "persona", "symbol", "report_id", "request_id"})
_RESERVED_ENTRY_KEYS = _CORE_CONTEXT_KEYS | {"ts", "level", "source", "message", "context"}
# Windows 事件循环在连接收尾时打出的已知噪音：它不是应用错误，也不可行动。
_IGNORED_ASYNCIO_MESSAGES = ("_ProactorBasePipeTransport._call_connection_lost",)
# 尾部回读的块大小：64KB 足以把"最后几十行"一次装下，又不会让单次读放大到整份文件。
_TAIL_CHUNK_BYTES = 64 * 1024


class LogService:
    def __init__(
        self,
        log_file: Path,
        *,
        max_bytes: int = 2 * 1024 * 1024,
        max_backup_count: int = 2,
        clock: Clock = SYSTEM_CLOCK,
    ) -> None:
        self._log_file = log_file
        self._max_bytes = max_bytes
        self._max_backup_count = max_backup_count
        self._clock = clock
        self._lock = RLock()
        self._append_state = local()
        self._stream: TextIO | None = None
        self._bytes_written = 0
        self._min_level = _LOG_LEVEL_ORDER.get(
            os.environ.get("PROPHEX_LOG_LEVEL", _DEFAULT_LOG_LEVEL).upper(),
            _LOG_LEVEL_ORDER[_DEFAULT_LOG_LEVEL],
        )

    @property
    def log_file(self) -> Path:
        return self._log_file

    def initialize(self) -> None:
        with self._lock:
            self._log_file.parent.mkdir(parents=True, exist_ok=True)
            self._log_file.touch(exist_ok=True)
            self._ensure_stream_locked()

    def close(self) -> None:
        with self._lock:
            self._close_stream_locked()

    def _close_stream_locked(self) -> None:
        if self._stream is not None:
            with contextlib.suppress(OSError):
                self._stream.close()
            self._stream = None

    def _ensure_stream_locked(self) -> TextIO:
        if self._stream is not None and not self._stream.closed and self._log_file.exists():
            return self._stream
        self._close_stream_locked()
        self._log_file.parent.mkdir(parents=True, exist_ok=True)
        self._bytes_written = self._log_file.stat().st_size if self._log_file.exists() else 0
        self._stream = self._log_file.open("a", encoding="utf-8")
        return self._stream

    def debug(self, source: str, message: str, **context: object) -> None:
        self._append("DEBUG", source, message, context)

    def info(self, source: str, message: str, **context: object) -> None:
        self._append("INFO", source, message, context)

    def warning(self, source: str, message: str, **context: object) -> None:
        self._append("WARNING", source, message, context)

    def error(self, source: str, message: str, **context: object) -> None:
        self._append("ERROR", source, message, context)

    def list_recent(self, limit: int = 50) -> list[SystemLogEntry]:
        if limit <= 0:
            return []
        try:
            with self._lock:
                lines = self._read_tail_lines(limit)
        except OSError as exc:
            # 空列表在界面上读起来是"没有日志"，而这里是"没读到"。响应形状里没有第三态，
            # 所以这一格至少留下痕迹（界面上仍会说"暂无日志"——那是形状问题，另计）。
            self._self_warning(
                "Could not read the log file for listing; reporting no entries",
                error=str(exc),
            )
            return []

        entries: list[SystemLogEntry] = []
        for line in lines:
            if not line.strip():
                continue
            try:
                entries.append(SystemLogEntry.model_validate_json(line))
            except (ValidationError, json.JSONDecodeError):
                self._self_warning("Skipping malformed log entry")
        return entries

    def read_log_snapshots(self) -> list[tuple[str, str]]:
        """在轮转锁保护下读取当前日志与备份文件，避免 Windows 上导出与 rename 轮转并发触发 WinError 32。"""
        snapshots: list[tuple[str, str]] = []
        failures: list[tuple[Path, OSError]] = []
        with self._lock:
            if self._stream is not None and not self._stream.closed:
                with contextlib.suppress(OSError):
                    self._stream.flush()
            candidates = [self._log_file] + [
                self._backup_path(index) for index in range(1, self._max_backup_count + 1)
            ]
            for path in candidates:
                if not path.exists():
                    continue
                try:
                    snapshots.append(
                        (path.name, path.read_text(encoding="utf-8", errors="replace"))
                    )
                except OSError as exc:
                    failures.append((path, exc))
        for path, error in failures:
            self._self_warning(
                f"Could not read log file {path.name} for diagnostics snapshot",
                error=str(error),
            )
        return snapshots

    def _read_tail_lines(self, limit: int) -> list[str]:
        """从文件尾部按块回读，只解码最后 `limit` 行。

        设置页每打开一次就读一次，而日志是"单份 10MB × 4 份"：整份 `read_text` 的代价
        不随"要看多少条"变化，只随"这个会话写了多少"增长。尾部回读把单次读取钉在
        O(limit + 一块) 上，并且只碰当前文件，不会把备份也读进来。
        """
        with self._log_file.open("rb") as handle:
            handle.seek(0, os.SEEK_END)
            position = handle.tell()
            buffer = b""
            newline_count = 0
            while position > 0 and newline_count <= limit:
                chunk_size = min(_TAIL_CHUNK_BYTES, position)
                position -= chunk_size
                handle.seek(position)
                chunk = handle.read(chunk_size)
                buffer = chunk + buffer
                newline_count += chunk.count(b"\n")
        # 多字节字符可能被块边界切开：先拼回完整字节再解码；最老那一行若仍是残片，
        # 它不在最后 `limit` 行里（循环在拿到 limit+1 个换行后才停），会被切片丢掉。
        return buffer.decode("utf-8", errors="replace").splitlines()[-limit:]

    def _self_warning(self, message: str, **context: object) -> None:
        """本模块的告警直接写结构化日志；写日志自身失败时不能反过来再抛出。"""
        try:
            self._append(
                "WARNING",
                __name__,
                message,
                context,
                skip_rotation=True,
                reentrant=True,
            )
        except OSError as exc:
            sys.stderr.write(f"[log_service] could not persist own warning: {exc}\n")

    def _append(
        self,
        level: str,
        source: str,
        message: str,
        context: dict[str, object],
        *,
        skip_rotation: bool = False,
        reentrant: bool = False,
    ) -> None:
        if _LOG_LEVEL_ORDER[level] < self._min_level:
            return
        depth = int(getattr(self._append_state, "depth", 0))
        if depth > 0 and not reentrant:
            return
        payload = {"request_id": request_id_var.get(), **context}
        entry_context: dict[str, str] = {}
        extra_context: dict[str, str] = {}
        for key, value in payload.items():
            if value is None:
                continue
            if isinstance(value, str):
                normalized = value
            elif isinstance(value, (int, float, bool)):
                normalized = str(value)
            else:
                continue
            if key in _CORE_CONTEXT_KEYS:
                entry_context[key] = normalized
            elif key not in _RESERVED_ENTRY_KEYS:
                extra_context[key] = normalized
        record: dict[str, object] = {
            "ts": self._clock.now_iso().replace("+00:00", "Z"),
            "level": level,
            "source": source,
            "message": message,
            "task_id": entry_context.get("task_id"),
            "persona": entry_context.get("persona"),
            "symbol": entry_context.get("symbol"),
            "report_id": entry_context.get("report_id"),
            "request_id": entry_context.get("request_id"),
            "context": extra_context,
        }
        line = json.dumps(record, ensure_ascii=True) + "\n"
        encoded_len = len(line.encode("utf-8"))
        with self._lock:
            self._append_state.depth = depth + 1
            try:
                if not skip_rotation:
                    self._rotate_if_needed()
                handle = self._ensure_stream_locked()
                handle.write(line)
                handle.flush()
                self._bytes_written += encoded_len
            finally:
                self._append_state.depth = depth

    def _backup_path(self, index: int) -> Path:
        return self._log_file.parent / f"{self._log_file.name}.{index}"

    def _rotate_if_needed(self) -> None:
        try:
            if self._stream is not None and not self._stream.closed:
                if self._bytes_written < self._max_bytes:
                    return
                size = self._bytes_written
            else:
                size = self._log_file.stat().st_size if self._log_file.exists() else 0
            if size < self._max_bytes or not self._log_file.exists():
                return
            self._close_stream_locked()
            self._backup_path(self._max_backup_count).unlink(missing_ok=True)
            for index in range(self._max_backup_count, 0, -1):
                source = self._log_file if index == 1 else self._backup_path(index - 1)
                if source.exists():
                    source.replace(self._backup_path(index))
            self._bytes_written = 0
        except OSError as exc:
            self._self_warning("Log rotation failed", error=str(exc))


class LogServiceHandler(logging.Handler):
    def __init__(self, log_service: LogService) -> None:
        super().__init__()
        self._log_service = log_service
        self._emit_state = local()

    def emit(self, record: logging.LogRecord) -> None:
        if getattr(self._emit_state, "active", False):
            return
        if record.name == "asyncio" and any(
            marker in record.getMessage() for marker in _IGNORED_ASYNCIO_MESSAGES
        ):
            return
        self._emit_state.active = True
        try:
            message = self.format(record)
            if record.levelno >= logging.ERROR:
                self._log_service.error(record.name, message)
            elif record.levelno >= logging.WARNING:
                self._log_service.warning(record.name, message)
            elif record.levelno >= logging.INFO:
                self._log_service.info(record.name, message)
            else:
                self._log_service.debug(record.name, message)
        except (OSError, RuntimeError):
            self.handleError(record)
        finally:
            self._emit_state.active = False
