from __future__ import annotations

import argparse
import contextlib
import logging
import os
import sys
import time
import urllib.error
import urllib.request
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from prophex_gateway.config import AppSettings
from prophex_gateway.local_control_arguments import build_parser as _build_parser
from prophex_gateway.local_control_doctor import doctor
from prophex_gateway.local_runtime_core import (
    _RUNTIME_CALL_ERRORS,
    CONTROL_FILE_NAME,
    LocalPaths,
    _base_url,
    _interpreter_has_module,
    _is_gateway_healthy,
    _is_port_available,
    _is_port_open,
    _local_paths,
    _port_candidates,
    _process_exists,
    _read_json,
    _read_lock_holder_pid,
    _terminate_process,
    _unlink_if_exists,
    _wait_for_process_exit,
    _write_lock_file,
    gateway_lock_path,
)
from prophex_gateway.local_runtime_core import (
    _load_settings as _load_settings,
)
from prophex_gateway.local_runtime_diagnostics import (
    diagnostics_summary,
    format_runtime_summary,
    print_readiness_summary,
    runtime_status,
)
from prophex_gateway.local_runtime_launch import launch_supervisor
from prophex_gateway.local_runtime_ownership import (
    ProcessProbe,
    default_probe,
)
from prophex_gateway.local_runtime_ownership import (
    cleanup_stale_runtime as _cleanup_stale_runtime,
)
from prophex_gateway.local_runtime_permissions import harden_state_dir
from prophex_gateway.local_runtime_web import WebBuildError, ensure_web_build

logger = logging.getLogger(__name__)


def _find_available_gateway_port(
    host: str, base_port: int, max_candidates: int | None = None
) -> int | None:
    for port in _port_candidates(base_port, max_candidates):
        if _is_port_available(host, port):
            return port
    return None


def _wait_for_gateway(settings: AppSettings, timeout_seconds: float) -> dict[str, Any]:
    base_url = _base_url(settings.host, settings.port)
    deadline = time.time() + timeout_seconds
    while time.time() < deadline:
        if _is_gateway_healthy(base_url, settings.token):
            discovery = _read_json(settings.paths.discovery_file)
            if discovery and discovery.get("base_url") == base_url:
                return discovery
        time.sleep(0.25)
    raise RuntimeError(
        f"Gateway did not become healthy at {base_url} within {timeout_seconds:.0f}s"
    )


def _start_lock_path(state_dir: Path) -> Path:
    return state_dir / "start.lock"


def _acquire_start_lock(state_dir: Path, *, probe: ProcessProbe | None = None) -> Path | None:
    """以 O_EXCL 语义创建 start.lock，防止并发 start 双启动。

    返回 lock 路径表示本次取得互斥；返回 None 表示已有存活的 start 在运行，
    或锁内容读不出来（拒绝假设 stale）。持有者 PID 已死（进程崩溃残留）的
    stale lock 会被清除后重试。
    """
    p = probe or default_probe
    lock_path = _start_lock_path(state_dir)
    for _ in range(2):
        with contextlib.suppress(FileExistsError):
            _write_lock_file(lock_path, f"{os.getpid()} {time.time()}\n")
            return lock_path
        holder_pid = _read_lock_holder_pid(lock_path)
        if holder_pid is None:
            # 读不出锁 ≠ 持有者已死。这时删锁等于让第二个网关和还活着的一起跑起来。
            logger.error(
                f"start.lock exists but cannot be read ({lock_path}); "
                "refusing to assume it is stale."
            )
            return None
        if holder_pid > 0 and p.process_exists(holder_pid):
            return None
        # stale lock：持有者已退出，清除后重试一次
        _unlink_if_exists(lock_path)
    return None


def _clear_stale_start_lock(state_dir: Path, *, probe: ProcessProbe | None = None) -> None:
    """stop 前清理崩溃残留的 start.lock；持有者仍存活（start 进行中）则保留。"""
    p = probe or default_probe
    lock_path = _start_lock_path(state_dir)
    if not lock_path.exists():
        return
    holder_pid = _read_lock_holder_pid(lock_path)
    if holder_pid is None:
        # 与 `_acquire_start_lock` 同一口径：读不出就是"不知道"，不是"持有者已死"——留着锁。
        logger.warning(
            f"start.lock could not be read while clearing stale locks ({lock_path}); "
            "leaving it in place."
        )
        return
    if holder_pid <= 0 or not p.process_exists(holder_pid):
        _unlink_if_exists(lock_path)


def start(args: argparse.Namespace) -> int:
    paths = _local_paths()
    # 目录级收权只在"这个目录刚由我们建出来"时做：写 DACL 要属主身份，而别处建好的目录不一定是
    # 本账户的（实测仓库树下这份属主是管理员账户，非提权进程写 ACL 直接拒绝访问）。它要在
    # `_load_settings` 之前——`.token` 就是在那一步落进这个目录的，顺序反了就落在收权之前。
    created_here = not paths.state_dir.exists()
    paths.state_dir.mkdir(parents=True, exist_ok=True)
    if created_here:
        harden_state_dir(paths.state_dir)
    settings = _load_settings(args)
    lock_path = _acquire_start_lock(paths.state_dir)
    if lock_path is None:
        # 取不到锁的原因有三种（持有者存活 / 锁读不出 / 竞态输了），后两种上面已经各自印过；
        # 这里只声明能确定的那件：本次 start 中止。
        logger.error("Another 'start' holds start.lock (or the lock could not be read); aborted.")
        return 2
    try:
        return _start_unlocked(args, settings, paths)
    finally:
        _unlink_if_exists(lock_path)


@dataclass
class GatewayInfo:
    discovery: dict[str, Any]
    gateway_pid: int
    gateway_launcher_pid: int | None
    started_gateway_this_run: bool
    settings: AppSettings


@dataclass
class WebInfo:
    web_mode: str
    ui_url: str | None


def _is_ui_ready(base_url: str) -> bool:
    try:
        with urllib.request.urlopen(f"{base_url}/", timeout=2.0) as response:
            content_type = response.headers.get("content-type", "")
            body = response.read(4096).decode("utf-8", "replace")
            return (
                response.status == 200
                and "text/html" in content_type
                and "data-prophex-runtime-config" in body
            )
    except (OSError, urllib.error.URLError, TimeoutError):
        return False


def _wait_for_ui(base_url: str, timeout_seconds: float = 5.0) -> bool:
    deadline = time.time() + timeout_seconds
    while time.time() < deadline:
        if _is_ui_ready(base_url):
            return True
        time.sleep(0.1)
    return _is_ui_ready(base_url)


def _stop_started_gateway(gateway: GatewayInfo) -> None:
    # launcher（supervisor）**先**死：它若还活着，看到 gateway 退出会立刻拉起新的。
    for pid in (gateway.gateway_launcher_pid, gateway.gateway_pid):
        if pid and _process_exists(pid):
            _terminate_process(pid)
            _wait_for_process_exit(pid)


def _start_unlocked(args: argparse.Namespace, settings: AppSettings, paths: LocalPaths) -> int:
    if not _interpreter_has_module("uvicorn"):
        logger.error("Gateway start requires 'uvicorn' in %s", sys.executable)
        return 2
    if not args.no_web:
        try:
            ensure_web_build(paths)
        except (WebBuildError, OSError) as exc:
            logger.error("Web build failed: %s", exc)
            return 2
    gateway = _resolve_gateway(args, settings, paths)
    if isinstance(gateway, int):
        return gateway
    web = _resolve_web(args, gateway)
    if web.ui_url and not _wait_for_ui(web.ui_url):
        logger.error(
            "Gateway is running but did not serve the Web UI at %s. "
            "Check the build output and PROPHEX_WEB_DIST.",
            web.ui_url,
        )
        if gateway.started_gateway_this_run:
            _stop_started_gateway(gateway)
        return 2
    # control 文件由 supervisor 写（spawn 即写、每次重启刷新）：它才是网关生命周期的
    # 持有者；start 这里只等健康、报告就绪，不再代写归属。
    if web.ui_url:
        logger.info("Web UI: %s", web.ui_url)
    _probe_readiness(gateway.discovery, gateway.settings)
    return 0


def _resolve_gateway(
    args: argparse.Namespace,
    settings: AppSettings,
    paths: LocalPaths,
) -> GatewayInfo | int:
    """发现已有 Gateway 或处理端口冲突后启动新 Gateway。"""
    requested_port = settings.port
    base_url = _base_url(settings.host, settings.port)
    existing = _read_json(settings.paths.discovery_file)
    existing_token = str(existing.get("token")) if existing else settings.token
    if existing and _is_gateway_healthy(str(existing.get("base_url", base_url)), existing_token):
        discovery = existing
        gateway_pid = int(discovery.get("pid") or 0)
        gateway_launcher_pid: int | None = None
        started_gateway_this_run = False
        logger.info("Gateway already running: %s", discovery["base_url"])
        # health 探针把 401/403 也当"网关在运行"。复用前用本机 CLI 令牌真验一次——
        # 被拒绝说明记录在案的 token 与运行中的网关已经对不上（多半是另一份
        # PROPHEX_STATE_DIR 的网关占了该端口）。照旧复用（启动流不变），但把
        # "control 里的 token 未经验证"这件事说出来，别让它冒充已验证。
        try:
            runtime_status(str(discovery["base_url"]), settings.token)
        except urllib.error.HTTPError as exc:
            if exc.code in (401, 403):
                logger.warning(
                    "Warning: the running gateway rejected this state directory's token; "
                    "the token recorded in %s is unverified and authenticated calls may fail.",
                    CONTROL_FILE_NAME,
                )
        except _RUNTIME_CALL_ERRORS:
            # 探针没能跑完（URLError/超时、响应不可解析等）：没有任何“token 对不上”
            # 的证据，不当作验证失败，照旧复用；后续真实调用会如实把失败说出来。
            pass
    else:
        if not _is_port_available(settings.host, settings.port):
            if _is_port_open(settings.host, settings.port):
                _cleanup_stale_runtime(settings)
            if not _is_port_available(settings.host, settings.port):
                fallback_port = _find_available_gateway_port(
                    settings.host, requested_port + 1, settings.max_gateway_port_candidates
                )
                if fallback_port is None:
                    logger.error(
                        "Port %s is already in use or excluded by OS and no fallback port is available.",
                        settings.port,
                    )
                    return 2
                settings = settings.model_copy(update={"port": fallback_port})
                os.environ["PROPHEX_PORT"] = str(fallback_port)
        gateway_launcher_pid = launch_supervisor(settings, paths, serve_web=not args.no_web)
        try:
            discovery = _wait_for_gateway(settings, args.timeout)
        except RuntimeError:
            # 等健康超时不留孤儿：从 control / discovery 读出已拉起的网关或进程组 PID，
            # supervisor 先死，子网关进程组随后一并回收。
            logger.error(
                "Gateway did not become healthy within %ss; stopping the processes this start launched.",
                args.timeout,
            )
            recorded_control = _read_json(settings.paths.state_dir / CONTROL_FILE_NAME) or {}
            recorded_discovery = _read_json(settings.paths.discovery_file) or {}
            spawned_gateway_pid = int(
                recorded_discovery.get("pid")
                or recorded_control.get("gateway_pid")
                or recorded_control.get("gateway_process_group_pid")
                or 0
            )
            _stop_started_gateway(
                GatewayInfo(
                    discovery=recorded_discovery,
                    gateway_pid=spawned_gateway_pid,
                    gateway_launcher_pid=gateway_launcher_pid,
                    started_gateway_this_run=True,
                    settings=settings,
                )
            )
            return 2
        gateway_pid = int(discovery.get("pid") or gateway_launcher_pid or 0)
        started_gateway_this_run = True
        launcher_suffix = ""
        if gateway_launcher_pid and gateway_launcher_pid != gateway_pid:
            launcher_suffix = f" launcher_pid={gateway_launcher_pid}"
        logger.info(
            "Gateway started: %s pid=%s%s", discovery["base_url"], gateway_pid, launcher_suffix
        )
    discovery["token"] = settings.token
    return GatewayInfo(
        discovery=discovery,
        gateway_pid=gateway_pid,
        gateway_launcher_pid=gateway_launcher_pid,
        started_gateway_this_run=started_gateway_this_run,
        settings=settings,
    )


def _resolve_web(args: argparse.Namespace, gateway: GatewayInfo) -> WebInfo:
    """Web UI 由 Gateway 同源托管；记录的是运行中的 Gateway 实际状态。"""
    ui_url = str(gateway.discovery["base_url"])
    if _is_ui_ready(ui_url) or not args.no_web:
        return WebInfo(web_mode="gateway", ui_url=ui_url)
    return WebInfo(web_mode="disabled", ui_url=None)


def _probe_readiness(discovery: dict[str, Any], settings: AppSettings) -> None:
    """探针 Gateway 就绪状态并打印诊断摘要。"""
    try:
        runtime = runtime_status(str(discovery["base_url"]), str(discovery["token"]))
        diagnostics = diagnostics_summary(str(discovery["base_url"]), str(discovery["token"]))
        logger.info(format_runtime_summary(runtime, settings, diagnostics=diagnostics))
        if diagnostics.get("overall_status") != "ok":
            print_readiness_summary(diagnostics)
    except _RUNTIME_CALL_ERRORS as exc:
        logger.warning("Warning: readiness summary unavailable: %s", exc)


@dataclass(frozen=True)
class _StopTargets:
    gateway_pid: int
    gateway_launcher_pid: int
    gateway_owned: bool
    launcher_owned: bool


def _resolve_stop_targets(
    control: dict[str, Any],
    discovery: dict[str, Any],
    probe: ProcessProbe,
) -> _StopTargets:
    """解析要停哪些 PID；只有**归属已核验**的进程才允许终止。"""
    gateway_pid = int(discovery.get("pid") or control.get("gateway_pid") or 0)
    gateway_launcher_pid = int(control.get("gateway_launcher_pid") or 0)
    gateway_marker = (
        discovery.get("process_marker")
        if discovery.get("process_marker") is not None
        else control.get("gateway_process_marker")
    )
    gateway_owned = probe.recorded_process_matches(gateway_pid, gateway_marker)
    launcher_owned = gateway_launcher_pid != gateway_pid and probe.recorded_process_matches(
        gateway_launcher_pid, control.get("gateway_launcher_process_marker")
    )
    if probe.process_exists(gateway_pid) and not gateway_owned:
        logger.warning(
            "Gateway PID ownership could not be verified; it will not be terminated: pid=%s",
            gateway_pid,
        )
    if (
        probe.process_exists(gateway_launcher_pid)
        and gateway_launcher_pid != gateway_pid
        and not launcher_owned
    ):
        logger.warning(
            "Gateway launcher PID ownership could not be verified; it will not be terminated: pid=%s",
            gateway_launcher_pid,
        )
    return _StopTargets(
        gateway_pid=gateway_pid,
        gateway_launcher_pid=gateway_launcher_pid,
        gateway_owned=gateway_owned,
        launcher_owned=launcher_owned,
    )


def stop(args: argparse.Namespace, *, probe: ProcessProbe | None = None) -> int:
    p = probe or default_probe
    settings = _load_settings(args)
    _clear_stale_start_lock(settings.paths.state_dir, probe=p)
    control = _read_json(settings.paths.state_dir / CONTROL_FILE_NAME) or {}
    discovery = _read_json(settings.paths.discovery_file) or {}
    targets = _resolve_stop_targets(control, discovery, p)
    gateway_pid = targets.gateway_pid
    gateway_launcher_pid = targets.gateway_launcher_pid
    # launcher（supervisor）必须先终止并退出：否则网关停机期间一旦以非零码退出，
    # 仍存活的 supervisor 会立即拉起新一代孤儿网关。
    launcher_exited = True
    if targets.launcher_owned and p.process_exists(gateway_launcher_pid):
        p.terminate_process(gateway_launcher_pid)
        launcher_exited = p.wait_for_process_exit(gateway_launcher_pid)
    # supervisor 已退出后，再对网关发起带令牌的 HTTP 优雅停机（触发 lifespan 收尾与 WAL 落盘），
    # 超时或不可达时回退到进程终止。
    gracefully_stopped = False
    if targets.gateway_owned:
        target_base_url = str(
            discovery.get("base_url")
            or control.get("base_url")
            or _base_url(settings.host, settings.port)
        )
        if p.request_graceful_shutdown(target_base_url, settings.token):
            gracefully_stopped = p.wait_for_process_exit(gateway_pid)
    if targets.gateway_owned:
        if gracefully_stopped:
            stopped_gateway = True
            gateway_exited = True
        else:
            stopped_gateway = p.terminate_process(gateway_pid)
            gateway_exited = p.wait_for_process_exit(gateway_pid)
    else:
        stopped_gateway = False
        gateway_exited = True
    if stopped_gateway:
        logger.info(
            "Gateway stopped: pid=%s" if gateway_exited else "Gateway stop timed out: pid=%s",
            gateway_pid,
        )
    if not any((targets.gateway_owned, targets.launcher_owned)):
        logger.info("No managed Prophex runtime process was running.")
    active_port = int(discovery.get("port") or control.get("gateway_port") or settings.port)
    gateway_port_released = p.wait_for_port_release(
        settings.host, active_port, settings.stop_wait_seconds
    )
    if not gateway_port_released:
        # 仅强制终止已验证归属的受管 PID，避免误杀复用 PID 或同端口的其他进程。
        p.terminate_listening_pids(
            active_port,
            allowed_pids={
                pid
                for pid, owned in (
                    (gateway_pid, targets.gateway_owned),
                    (gateway_launcher_pid, targets.launcher_owned),
                )
                if owned
            },
        )
        gateway_port_released = p.wait_for_port_release(
            settings.host, active_port, settings.stop_wait_seconds
        )
    if stopped_gateway and not gateway_port_released:
        logger.warning("Gateway port still listening: %s", active_port)
    runtime_stopped = gateway_exited and launcher_exited
    ports_released = gateway_port_released
    cleanup_ok = False
    if runtime_stopped and ports_released:
        cleanup_ok = True
        for path in [
            settings.paths.state_dir / CONTROL_FILE_NAME,
            settings.paths.discovery_file,
            # gateway.lock 属于已确认死亡的网关：此刻清掉，下次 start 不必走接管路径。
            gateway_lock_path(settings.paths.state_dir),
        ]:
            cleanup_ok = _unlink_if_exists(path) and cleanup_ok
        if not cleanup_ok:
            logger.warning("Failed to clean local runtime control files.")
    else:
        logger.warning(
            "Managed runtime is still stopping; retaining local control files for a safe retry."
        )
    return 0 if runtime_stopped and ports_released and cleanup_ok else 1


def status(args: argparse.Namespace) -> int:
    settings = _load_settings(args)
    control = _read_json(settings.paths.state_dir / CONTROL_FILE_NAME) or {}
    discovery = _read_json(settings.paths.discovery_file)
    if not discovery:
        logger.info("Gateway discovery missing: %s", settings.paths.discovery_file)
        return 1
    base_url = str(
        discovery.get("base_url")
        or _base_url(str(discovery.get("host")), int(str(discovery.get("port") or 0)))
    )
    token = str(discovery.get("token") or control.get("token") or settings.token)
    logger.info("Gateway: %s", base_url)
    logger.info("Discovery: %s", settings.paths.discovery_file)
    logger.info(
        "Gateway PID: %s %s",
        discovery.get("pid"),
        "running" if _process_exists(int(discovery.get("pid") or 0)) else "not found",
    )
    ui_url = control.get("ui_url")
    if ui_url:
        logger.info("Web UI: %s", ui_url)
    else:
        logger.info("Web UI: disabled in this control record")
    if _is_gateway_healthy(base_url, token):
        # _runtime_status 在 healthy 检查后仍可能因 gateway 不可达抛异常：这里的 try/except 兜住它。
        try:
            data = runtime_status(base_url, token)
        except _RUNTIME_CALL_ERRORS as exc:
            logger.warning("Warning: runtime status unavailable: %s", exc)
            if _is_port_open(settings.host, settings.port):
                logger.info(
                    "Runtime: the health endpoint is reachable but this state directory cannot authenticate; "
                    "it may belong to another PROPHEX_STATE_DIR."
                )
            return 1
        diagnostics: dict[str, Any] | None = None
        try:
            diagnostics = diagnostics_summary(base_url, token)
        except _RUNTIME_CALL_ERRORS:
            diagnostics = None
        logger.info(format_runtime_summary(data, settings, diagnostics=diagnostics))
        if diagnostics:
            print_readiness_summary(diagnostics)
        else:
            logger.info("Readiness: unavailable")
        return 0
    if _is_port_open(settings.host, settings.port):
        logger.info(
            "Runtime: a service is listening on this port but does not accept this state directory's token; "
            "it may belong to another PROPHEX_STATE_DIR."
        )
        return 1
    logger.info("Runtime: unreachable or auth failed")
    return 1


def build_parser() -> argparse.ArgumentParser:
    return _build_parser(start=start, stop=stop, status=status, doctor=doctor)


def main(argv: list[str] | None = None) -> int:
    logging.basicConfig(level=logging.INFO, format="%(message)s", stream=sys.stderr)
    parser = build_parser()
    args = parser.parse_args(argv)
    return int(args.func(args))


if __name__ == "__main__":
    raise SystemExit(main())
