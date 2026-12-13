from __future__ import annotations

import argparse
import socket
import sys

import uvicorn

from prophex_gateway.app import create_app
from prophex_gateway.config import AppSettings
from prophex_gateway.local_runtime_core import GatewayLockError, _can_bind_port


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="prophex-gateway", description="Serve the Prophex Gateway runtime"
    )
    parser.add_argument("--host", default=None, help="Override PROPHEX_HOST for this process")
    parser.add_argument(
        "--port", type=int, default=None, help="Override PROPHEX_PORT for this process"
    )
    parser.add_argument(
        "--log-level",
        default="info",
        choices=["critical", "error", "warning", "info", "debug", "trace"],
    )
    return parser


_DEFAULT_UVICORN_SERVER = uvicorn.Server


class _ReadySignalingServer(uvicorn.Server):
    """在监听套接字绑定并完成 lifespan 启动后立即向 stdout 输出就绪标记，避免宿主盲等探测。"""

    async def startup(self, sockets: list[socket.socket] | None = None) -> None:
        await super().startup(sockets=sockets)
        if self.started and not self.should_exit:
            sys.stdout.write("\nPROPHEX_GATEWAY_READY\n")
            sys.stdout.flush()


def _create_server(config: uvicorn.Config) -> uvicorn.Server:
    if uvicorn.Server is _DEFAULT_UVICORN_SERVER:
        return _ReadySignalingServer(config)
    return uvicorn.Server(config)


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    settings = AppSettings.load()
    host = args.host or settings.host
    port = int(args.port or settings.port)
    if isinstance(settings, AppSettings):
        settings = settings.model_copy(update={"host": host, "port": port})
    else:
        settings.host = host
        settings.port = port

    # 传 app 对象而不是 import 字符串：冻结/打包后没有可被 uvicorn 重新导入的模块树。
    # 访问日志由 RequestLoggingMiddleware 统一记录（带 request_id）；uvicorn 自己那一份
    # 会把同一次请求再写一遍，并让一页上百个字体请求占满 gateway-stdout.log。
    if not _can_bind_port(host, port):
        print(f"Failed to bind {host}:{port}", file=sys.stderr)
        return 2

    try:
        app = create_app(settings)
    except GatewayLockError as exc:
        # 同一 state 目录已有网关在跑（gateway.lock 拒绝）：这不是崩溃，把原因说清楚就退出。
        print(exc, file=sys.stderr)
        return 2

    runtime = getattr(getattr(app, "state", None), "runtime", None)
    try:
        config = uvicorn.Config(
            app,
            host=host,
            port=port,
            log_level=args.log_level,
            access_log=False,
            timeout_graceful_shutdown=5,
            ws_ping_interval=20.0,
            ws_ping_timeout=20.0,
        )
        server = _create_server(config)
        if runtime is not None:
            runtime.set_server_exit_trigger(lambda: setattr(server, "should_exit", True))
        server.run()
    finally:
        shutdown = getattr(runtime, "shutdown", None)
        if callable(shutdown):
            shutdown()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
