from __future__ import annotations

import logging
import math
import threading
import time
import uuid
from collections import OrderedDict
from collections.abc import AsyncIterator, Callable, Mapping
from contextlib import asynccontextmanager
from typing import Any

from fastapi import FastAPI, Request, status
from fastapi.exceptions import HTTPException, RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from starlette.middleware.base import BaseHTTPMiddleware, RequestResponseEndpoint
from starlette.responses import Response
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from prophex_gateway.api.deps import output_language_of_runtime
from prophex_gateway.api.routers import (
    alert_stream,
    alerts,
    chart_objects,
    chart_workspace,
    chat,
    debug,
    health,
    market,
    market_data,
    market_stream,
    network,
    recognition,
    reports,
    research,
    settings,
    system,
    tasks,
    ui_preferences,
    watchlist,
)
from prophex_gateway.config import AppSettings
from prophex_gateway.localization import (
    bind_output_language,
    current_output_language,
    localize,
    reset_output_language,
    resolve_error_message,
)
from prophex_gateway.models.common import ApiError
from prophex_gateway.runtime import GatewayRuntime
from prophex_gateway.services.infra.log_service import LogServiceHandler, request_id_var
from prophex_gateway.services.infra.loopback import LOOPBACK_HOSTS
from prophex_gateway.web_static import ensure_loopback_host_guard, install_web_ui

logger = logging.getLogger(__name__)

_SENSITIVE_VALIDATION_KEYS = frozenset(
    {"api_key", "authorization", "credential", "credentials", "password", "secret", "token"}
)


def _is_sensitive_validation_key(key: str) -> bool:
    normalized = key.lower().replace("-", "_")
    return normalized in _SENSITIVE_VALIDATION_KEYS or normalized.endswith(
        ("_api_key", "_token", "_secret", "_password", "_credential")
    )


def _sanitize_validation_input(value: Any, *, key: str | None = None) -> Any:
    """Keep validation feedback useful without reflecting credentials to the UI."""
    if key is not None and _is_sensitive_validation_key(key):
        return "[redacted]"
    if isinstance(value, Mapping):
        return {
            str(item_key): _sanitize_validation_input(item_value, key=str(item_key))
            for item_key, item_value in value.items()
        }
    if isinstance(value, list):
        return [_sanitize_validation_input(item) for item in value]
    if isinstance(value, tuple):
        return [_sanitize_validation_input(item) for item in value]
    if isinstance(value, str) and len(value) > 512:
        return f"{value[:512]}...[truncated]"
    return value


def _validation_display_message(errors: list[dict[str, Any]], language: str) -> str:
    """给人看的那一句：点名是哪几个字段没通过，不把结构整包倒出来（明细留在 `detail` 里）。

    句子按当前 `system.language` 取（`validation_failed`），否则**用户自己填错一个字段**
    会被兜底文案说成"网关当前不可用"——把送错请求这件事记到网关头上。字段名保持源码里的
    英文原样：那是用户自己在请求里写的那个键，翻成中文反而对不上。
    """
    names: list[str] = []
    for error in errors:
        loc = [str(part) for part in error.get("loc", ()) if part not in ("body", "query", "path")]
        names.append(".".join(loc) or resolve_error_message("validation_failed_request", language))
    separator = localize("format.list_separator", language)
    joined = separator.join(dict.fromkeys(names))
    return resolve_error_message("validation_failed", language, fields=joined)


class RequestLoggingMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next: RequestResponseEndpoint) -> Response:
        # correlation ID — 读取客户端 X-Request-ID，缺失则生成 UUID；
        # 写入 ContextVar 供 LogService 等下游读取，并在响应头回传。
        request_id = request.headers.get("x-request-id") or str(uuid.uuid4())
        token = request_id_var.set(request_id)
        started_at = time.perf_counter()
        path = request.url.path
        # 静态资源通常由更外层的 WebAssetsMiddleware 直接处理；这里再兜一层，
        # 避免根静态文件或未来新路径把 access log 写满。
        log_request = not (path.startswith("/assets/") or path == "/favicon.svg")
        try:
            response = await call_next(request)
            response.headers["X-Request-ID"] = request_id
            if log_request:
                duration_ms = round((time.perf_counter() - started_at) * 1000)
                logger.debug(
                    "%s %s %s %.0fms request_id=%s",
                    request.method,
                    path,
                    response.status_code,
                    duration_ms,
                    request_id,
                )
            return response
        finally:
            request_id_var.reset(token)


_MAX_BUCKETS = 10_000
# 回环来源限流阈值倍率：本地前端/工具的自扰流量不计入共享桶的同等限制。
_LOOPBACK_RATE_MULTIPLIER = 5


def _path_matches(path: str, prefixes: set[str]) -> bool:
    """前缀必须落在路径边界上。

    裸 ``startswith`` 会让 ``/api/v1/market`` 吞掉 ``/api/v1/market-data``（以及
    未来任何同前缀兄弟族），并使规则顺序成为沉默的正确性前提。
    """
    return any(path == prefix or path.startswith(f"{prefix}/") for prefix in prefixes)


# 限流器使用进程内 OrderedDict 计数器，仅适用于单 worker 部署。
# 多 worker（如 uvicorn --workers 4）会导致每个进程独立计数，限流失效。
# 生产环境请使用单 worker 或在反向代理层实施限流。
class RateLimitMiddleware(BaseHTTPMiddleware):
    def __init__(
        self,
        app: ASGIApp,
        *,
        window_seconds: int = 60,
        max_requests: int = 10,
        trust_forwarded_for: bool = False,
    ) -> None:
        super().__init__(app)
        self._trust_forwarded_for = trust_forwarded_for
        self._rules: list[dict[str, Any]] = [
            {
                "path_prefixes": {
                    "/api/v1/tasks",
                    "/api/v1/research/run",
                    "/api/v1/research/sync-jobs",
                    "/api/v1/chat/sessions",
                },
                "methods": {"POST"},
                "window_seconds": window_seconds,
                "max_requests": max_requests,
            },
            # 显式重连与起任务同形（都是用户按下才发生的后台重建动作），60s/10。
            # 它会重建全部上游 client，不该被连点放大成一串重建。
            {
                "path_prefixes": {"/api/v1/network/reconnect"},
                "methods": {"POST"},
                "window_seconds": window_seconds,
                "max_requests": max_requests,
            },
            {
                "path_prefixes": {"/api/v1/settings"},
                "methods": {"POST", "PUT", "DELETE"},
                "window_seconds": 2,
                "max_requests": 3,
            },
            {
                "path_prefixes": {"/api/v1/watchlist"},
                "methods": {"POST"},
                "window_seconds": 2,
                "max_requests": 3,
            },
            # 行情数据自成一族（不再被 `/api/v1/market` 前缀吞掉）：
            # 设置页每 2s 轮询一个下载任务，覆盖检查只在打开时与终态后读一次，
            # 所以 GET 给 1s/10 是相对 UI 自身节奏约 20× 的余量，仍能兜住跑飞的循环；
            # POST 与 `/api/v1/tasks` 同形（都是起后台任务的动作），60s/10——
            # 前端在同一时刻只让一个下载在跑（壳层 `use-market-data-runtime.ts` 单飞管控）。
            {
                "path_prefixes": {"/api/v1/market-data"},
                "methods": {"GET"},
                "window_seconds": 1,
                "max_requests": 10,
            },
            {
                "path_prefixes": {"/api/v1/market-data"},
                "methods": {"POST", "DELETE"},
                "window_seconds": 60,
                "max_requests": 10,
            },
            {
                "path_prefixes": {"/api/v1/market"},
                "methods": {"GET"},
                "window_seconds": 1,
                "max_requests": 5,
            },
        ]
        self._buckets: OrderedDict[tuple[int, str], list[float]] = OrderedDict()
        self._lock = threading.Lock()
        self._max_window = max(rule["window_seconds"] for rule in self._rules)

    def _clean_window(self, key: tuple[int, str], now: float, window_seconds: float) -> None:
        cutoff = now - window_seconds
        if key not in self._buckets:
            self._buckets[key] = []
        self._buckets[key] = [t for t in self._buckets[key] if t > cutoff]
        self._buckets.move_to_end(key)

    def _cleanup_expired(self, now: float) -> None:
        cutoff = now - self._max_window
        expired = [
            key
            for key, timestamps in self._buckets.items()
            if not timestamps or all(t <= cutoff for t in timestamps)
        ]
        for key in expired:
            del self._buckets[key]

    async def dispatch(self, request: Request, call_next: RequestResponseEndpoint) -> Response:
        path = request.url.path
        method = request.method
        # 取消/停止动作永远不得被启动限流桶拦截，防止用户连续操作时无法叫停后台任务。
        if method == "POST" and (path.endswith("/cancel") or path.endswith("/stop")):
            return await call_next(request)

        for rule_idx, rule in enumerate(self._rules):
            if not _path_matches(path, rule["path_prefixes"]):
                continue
            if method not in rule["methods"]:
                continue

            client_ip = request.client.host if request.client else "unknown"
            # 仅在显式配置可信反代（PROPHEX_TRUST_FORWARDED_FOR=true）时才信任
            # X-Forwarded-For；否则直连 peer 即为客户端 IP，避免伪造该头绕过限流。
            if self._trust_forwarded_for:
                forwarded_for = request.headers.get("x-forwarded-for")
                if forwarded_for:
                    client_ip = forwarded_for.split(",")[0].strip() or client_ip
            now = time.monotonic()
            key = (rule_idx, client_ip)
            # 回环来源（本地前端/开发工具）放宽阈值：hover 预热等本地自我干扰
            # 不应触发限流；非回环来源保持原策略。
            is_loopback = client_ip in {"127.0.0.1", "::1", "localhost"}
            max_requests = rule["max_requests"] * (_LOOPBACK_RATE_MULTIPLIER if is_loopback else 1)
            with self._lock:
                self._clean_window(key, now, rule["window_seconds"])
                if len(self._buckets[key]) >= max_requests:
                    logger.warning("Rate limit hit: ip=%s path=%s", client_ip, path)
                    # 滑动窗口：真实等待是"最老那条滑出窗口"的时间，不是整窗长度。
                    # 空桶在 `max_requests <= 0` 时确实可能走到这里（`len([]) >= 0` 为真），
                    # 而 `[0]` 会 IndexError——那会把一次干净的 429 变成 500。取不到最老那一条时
                    # 退化为"整窗之后再看"，不让一个边界配置把限流器本身变成故障源。
                    bucket = self._buckets[key]
                    retry_after = (
                        max(1, math.ceil(bucket[0] + rule["window_seconds"] - now))
                        if bucket
                        else rule["window_seconds"]
                    )
                    app_obj = request.scope.get("app")
                    state_obj = getattr(app_obj, "state", None)
                    runtime_ref = getattr(state_obj, "runtime", None)
                    language = (
                        output_language_of_runtime(runtime_ref)
                        if runtime_ref is not None
                        else current_output_language()
                    )
                    return JSONResponse(
                        status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                        content=ApiError(
                            error="rate_limit_exceeded",
                            message=resolve_error_message(
                                "rate_limit_exceeded", language, seconds=retry_after
                            ),
                        ).model_dump(),
                        headers={"Retry-After": str(retry_after)},
                    )
                self._buckets[key].append(now)
                # 先清理已过期的 bucket，再做 LRU eviction——顺序反过来会删掉
                # 仍活跃的 bucket（其时间戳还在窗口内）。
                self._cleanup_expired(now)
                if len(self._buckets) > _MAX_BUCKETS:
                    self._buckets.popitem(last=False)
            return await call_next(request)

        return await call_next(request)


class MaxBodySizeMiddleware:
    """ASGI 中间件：限制请求体大小。

    使用纯 ASGI 实现（而非 BaseHTTPMiddleware），以便拦截 ``receive``
    可调用对象并将缓存的 body 回放给下游——避免依赖 Starlette Request
    的私有属性 ``_body``/``_receive``（版本升级时可能被改名或移除）。
    """

    def __init__(
        self,
        app: ASGIApp,
        *,
        max_bytes: int = 10 * 1024 * 1024,
        language_provider: Callable[[], str] | None = None,
    ) -> None:
        self.app = app
        self._max_bytes = max_bytes
        self._language_provider = language_provider or current_output_language

    def _content_length_rejection(self, scope: Scope) -> tuple[int, str, str] | None:
        """Content-Length 的三种拒绝：非法整数、负数、超上限。

        非法头**不静默放行**：那会让恶意客户端绕过大小检查，400 与 HTTP 语义一致。
        """
        content_length_str: str | None = None
        for name, value in scope.get("headers") or []:
            if name == b"content-length":
                content_length_str = value.decode("latin-1")
                break
        if content_length_str is None:
            return None
        try:
            content_length = int(content_length_str)
        except ValueError:
            return (
                status.HTTP_400_BAD_REQUEST,
                "invalid_content_length",
                resolve_error_message(
                    "invalid_content_length_not_integer", self._language_provider()
                ),
            )
        if content_length < 0:
            return (
                status.HTTP_400_BAD_REQUEST,
                "invalid_content_length",
                resolve_error_message("invalid_content_length_negative", self._language_provider()),
            )
        if content_length > self._max_bytes:
            return (
                status.HTTP_413_CONTENT_TOO_LARGE,
                "payload_too_large",
                resolve_error_message("payload_too_large", self._language_provider()),
            )
        return None

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        rejection = self._content_length_rejection(scope)
        if rejection is not None:
            await self._reject(scope, receive, send, *rejection)
            return

        method = scope.get("method", "")
        # Content-Length 头可被伪造或省略，仅检查头不够。
        # 所有可写请求均流式读取并累计实际字节，超限立即终止并返回 413。
        if method in {"POST", "PUT", "PATCH"}:
            chunks = bytearray()
            more_body = True
            while more_body:
                message = await receive()
                if message["type"] != "http.request":
                    # http.disconnect 等：直接透传给下游处理
                    await self.app(scope, receive, send)
                    return
                chunks.extend(message.get("body", b""))
                if len(chunks) > self._max_bytes:
                    await self._reject(
                        scope,
                        receive,
                        send,
                        status.HTTP_413_CONTENT_TOO_LARGE,
                        "payload_too_large",
                        resolve_error_message("payload_too_large", self._language_provider()),
                    )
                    return
                more_body = message.get("more_body", False)
            body = bytes(chunks)

            # 将缓存的 body 通过新的 receive 回放给下游，避免写入 request._body 私有属性。
            # 回放完之后必须把 receive 交还给真实连接：StreamingResponse 会并发监听
            # http.disconnect；若在这里合成一个断连，POST 的 SSE 会在发出第一块前被取消。
            sent = False

            async def cached_receive() -> Message:
                nonlocal sent
                if not sent:
                    sent = True
                    return {"type": "http.request", "body": body, "more_body": False}
                return await receive()

            await self.app(scope, cached_receive, send)
        else:
            await self.app(scope, receive, send)

    async def _reject(
        self, scope: Scope, receive: Receive, send: Send, status_code: int, error: str, message: str
    ) -> None:
        response = JSONResponse(
            status_code=status_code,
            content=ApiError(error=error, message=message).model_dump(),
        )
        await response(scope, receive, send)


class RequestLanguageMiddleware:
    """把当前保存的界面语言绑定到请求 ContextVar，请求结束即重置。"""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] not in {"http", "websocket"}:
            await self.app(scope, receive, send)
            return
        app_obj = scope.get("app")
        state = getattr(app_obj, "state", None)
        runtime = getattr(state, "runtime", None)
        language = (
            output_language_of_runtime(runtime)
            if runtime is not None
            else current_output_language()
        )
        token = bind_output_language(language)
        try:
            await self.app(scope, receive, send)
        finally:
            reset_output_language(token)


def build_runtime(app_settings: AppSettings | None = None) -> GatewayRuntime:
    resolved_settings = app_settings if app_settings is not None else AppSettings.load()
    runtime = GatewayRuntime(resolved_settings)
    runtime.startup()
    return runtime


def _attach_runtime(app: FastAPI, runtime: GatewayRuntime) -> None:
    app.state.runtime = runtime


def _request_output_language(request: Request) -> str:
    runtime = getattr(request.app.state, "runtime", None)
    if runtime is None:
        return current_output_language()
    return output_language_of_runtime(runtime)


def create_app(app_settings: AppSettings | None = None) -> FastAPI:
    runtime = build_runtime(app_settings)
    # 桥接 stdlib logging → LogService 结构化流，使 routers/app 等通过
    # logging.getLogger(__name__) 发出的日志也进入 gateway.log 与
    # /api/v1/system/logs，避免日志双轨。幂等注册：先移除旧 handler 再添加，
    # 防止测试或热重载时 handler 累积或残留指向已关闭 LogService 的实例。
    root_logger = logging.getLogger()
    for existing in list(root_logger.handlers):
        if isinstance(existing, LogServiceHandler):
            root_logger.removeHandler(existing)
    root_logger.addHandler(LogServiceHandler(runtime.log_service))

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        runtime.startup()
        try:
            yield
        finally:
            runtime.shutdown()

    app = FastAPI(title="Prophex Gateway", version=runtime.settings.version, lifespan=lifespan)
    _attach_runtime(app, runtime)
    app.add_middleware(RequestLoggingMiddleware)
    app.add_middleware(
        RateLimitMiddleware,
        window_seconds=60,
        max_requests=10,
        trust_forwarded_for=runtime.settings.trust_forwarded_for,
    )
    app.add_middleware(
        MaxBodySizeMiddleware,
        max_bytes=10 * 1024 * 1024,
        language_provider=lambda: output_language_of_runtime(runtime),
    )
    if runtime.settings.web_allowed_origins:
        app.add_middleware(
            CORSMiddleware,
            allow_origins=runtime.settings.web_allowed_origins,
            allow_credentials=False,
            allow_methods=["GET", "POST", "PUT", "DELETE", "PATCH"],
            allow_headers=[
                "Authorization",
                "Content-Type",
                "X-Requested-With",
                "X-Prophex-Token",
                chat.CHAT_ATTACHMENT_FILENAME_HEADER,
                "Last-Event-ID",
            ],
        )
    app.include_router(health.router)
    # 指标检查**总是挂载、且没有启用开关**：它读本地行情库、不碰上游，离线时正是它该可用的时候。
    app.include_router(debug.router)
    app.include_router(system.router)
    app.include_router(market.router)
    app.include_router(market_data.router)
    app.include_router(market_stream.router)
    app.include_router(network.router)
    app.include_router(chart_objects.router)
    app.include_router(chart_workspace.router)
    app.include_router(alerts.router)
    app.include_router(alert_stream.router)
    app.include_router(recognition.router)
    app.include_router(watchlist.router)
    app.include_router(reports.router)
    app.include_router(research.router)
    app.include_router(chat.router)
    app.include_router(settings.router)
    app.include_router(ui_preferences.router)
    app.include_router(tasks.router)
    # 路由之后挂载前端：API/health/docs/WebSocket 必须保持优先；未知 API 的 404
    # 仍由 Starlette 的 JSON 处理，不被静态回退吞掉。
    install_web_ui(
        app,
        runtime.settings,
        language_provider=lambda: output_language_of_runtime(runtime),
    )
    ensure_loopback_host_guard(
        app,
        configured_host=runtime.settings.host,
        language_provider=lambda: output_language_of_runtime(runtime),
    )
    app.add_middleware(RequestLanguageMiddleware)

    @app.exception_handler(RequestValidationError)
    async def validation_exception_handler(
        request: Request, exc: RequestValidationError
    ) -> JSONResponse:
        errors = []
        for error in exc.errors():
            # loc/msg/type 之外保留 pydantic 的 ctx（校验上下文）与 input（原始输入值）：
            # 客户端调试要用这两个字段。
            entry = {
                "loc": list(error.get("loc", [])),
                "msg": error.get("msg", ""),
                "type": error.get("type", ""),
            }
            if "ctx" in error:
                # ctx 可能含不可 JSON 序列化的对象（如 field_validator 抛出的 ValueError），
                # 转为字符串表示以避免序列化失败导致 500。
                entry["ctx"] = {
                    key: str(value) if isinstance(value, BaseException) else value
                    for key, value in error["ctx"].items()
                }
            if "input" in error:
                entry["input"] = _sanitize_validation_input(error["input"])
            errors.append(entry)
        # 统一错误信封为 ApiError.model_dump，detail 字段携带校验错误列表
        return JSONResponse(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            content=ApiError(
                error="validation_error",
                message=_validation_display_message(errors, _request_output_language(request)),
                detail=errors,
            ).model_dump(),
        )

    @app.exception_handler(HTTPException)
    async def handle_http_exception(request: Request, exc: HTTPException) -> JSONResponse:
        # 统一错误信封为 ApiError.model_dump
        # - detail 已是 dict（来自 ApiError.model_dump）：直接返回
        # - detail 为字符串：包装为 ApiError，error code 形如 "http_404"
        # `exc.headers` 必须透传：`deps.require_local_token` 给 401 设了 `WWW-Authenticate`
        # （RFC 7235 指明鉴权方案的那一行）。不透传，那行声明就成了一件从不发生的事。
        if isinstance(exc.detail, dict):
            return JSONResponse(
                status_code=exc.status_code, content=exc.detail, headers=exc.headers
            )
        return JSONResponse(
            status_code=exc.status_code,
            content=ApiError(
                error=f"http_{exc.status_code}",
                message=resolve_error_message(str(exc.detail), _request_output_language(request)),
            ).model_dump(),
            headers=exc.headers,
        )

    @app.exception_handler(Exception)
    async def unhandled_exception_handler(request: Request, exc: Exception) -> JSONResponse:
        logger.exception("Unhandled exception: %s %s", request.method, request.url.path)
        return JSONResponse(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            content=ApiError(
                error="internal_error",
                message=resolve_error_message("internal_error", _request_output_language(request)),
            ).model_dump(),
        )

    _warn_non_loopback_tls(runtime.settings)

    return app


def _warn_non_loopback_tls(settings: AppSettings) -> None:
    """Warn when the gateway listens on a non-loopback host without TLS enforcement."""
    if settings.serve_web and settings.host not in LOOPBACK_HOSTS:
        logger.warning(
            "Web UI is served with a local token on non-loopback host=%s. "
            "Restrict access or terminate TLS at a trusted reverse proxy.",
            settings.host,
        )
    if settings.environment == "production" and settings.host not in LOOPBACK_HOSTS:
        logger.warning(
            "host=%s is non-loopback but TLS is not enforced. "
            "Use a TLS-terminating reverse proxy to protect token transmission.",
            settings.host,
        )
