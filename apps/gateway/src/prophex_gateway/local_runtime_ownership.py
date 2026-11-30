from __future__ import annotations

import logging

from prophex_gateway.config import AppSettings
from prophex_gateway.local_runtime_core import (
    CONTROL_FILE_NAME,
    _is_port_open,
    _process_exists,
    _process_start_marker,
    _read_json,
    _request_graceful_http_shutdown,
    _terminate_listening_pids,
    _terminate_process,
    _unlink_if_exists,
    _wait_for_port_release,
    _wait_for_process_exit,
)

logger = logging.getLogger(__name__)


class ProcessProbe:
    """Process and port operations. Override methods in tests to inject fake behavior."""

    def process_exists(self, pid: int | None) -> bool:
        return _process_exists(pid)

    def terminate_process(self, pid: int | None) -> bool:
        return _terminate_process(pid)

    def wait_for_process_exit(self, pid: int | None) -> bool:
        return _wait_for_process_exit(pid)

    def wait_for_port_release(self, host: str, port: int, timeout: float) -> bool:
        return _wait_for_port_release(host, port, timeout)

    def is_port_open(self, host: str, port: int) -> bool:
        return _is_port_open(host, port)

    def terminate_listening_pids(self, port: int, *, allowed_pids: set[int] | None = None) -> bool:
        return _terminate_listening_pids(port, allowed_pids=allowed_pids)

    def process_start_marker(self, pid: int | None) -> int | None:
        return _process_start_marker(pid)

    def recorded_process_matches(self, pid: int, marker: object) -> bool:
        if not self.process_exists(pid) or not isinstance(marker, int):
            return False
        return self.process_start_marker(pid) == marker

    def request_graceful_shutdown(self, base_url: str, token: str) -> bool:
        return _request_graceful_http_shutdown(base_url, token)


default_probe = ProcessProbe()


def cleanup_stale_runtime(settings: AppSettings, *, probe: ProcessProbe | None = None) -> None:
    p = probe or default_probe
    control = _read_json(settings.paths.state_dir / CONTROL_FILE_NAME) or {}
    discovery = _read_json(settings.paths.discovery_file) or {}
    gateway_pid = int(discovery.get("pid") or control.get("gateway_pid") or 0)
    launcher_pid = int(control.get("gateway_launcher_pid") or 0)
    gateway_owned = p.recorded_process_matches(gateway_pid, control.get("gateway_process_marker"))
    launcher_owned = launcher_pid != gateway_pid and p.recorded_process_matches(
        launcher_pid, control.get("gateway_launcher_process_marker")
    )
    for pid, owned in ((launcher_pid, launcher_owned), (gateway_pid, gateway_owned)):
        if owned:
            p.terminate_process(pid)
            p.wait_for_process_exit(pid)
    if not p.wait_for_port_release(settings.host, settings.port, settings.stop_wait_seconds):
        p.terminate_listening_pids(
            settings.port,
            allowed_pids={
                pid
                for pid, owned in ((gateway_pid, gateway_owned), (launcher_pid, launcher_owned))
                if owned
            },
        )
    if p.is_port_open(settings.host, settings.port):
        logger.warning(
            "Gateway port is owned by an unverified process; retaining stale control records."
        )
        return
    _unlink_if_exists(settings.paths.state_dir / CONTROL_FILE_NAME)
    _unlink_if_exists(settings.paths.discovery_file)
