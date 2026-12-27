"""网关同源托管前端产物。

`dist` 是发布/源码构建的产物，不再由 Vite preview 或第二个进程提供。这样：
- 界面与 API 同源，REST/WebSocket 都不需要跨源配置；
- token 在返回 index.html 时注入，同一个 dist 可用于任意安装与 token；
- 封装时只需要把 dist 放进安装包，Gateway 仍走同一条路径。
"""

from __future__ import annotations

import json
import mimetypes
import secrets
import sys
from pathlib import Path
from typing import Callable, Final
from urllib.parse import urlsplit

from fastapi import FastAPI
from starlette.exceptions import HTTPException as StarletteHTTPException
from starlette.responses import FileResponse, HTMLResponse, JSONResponse, Response
from starlette.staticfiles import StaticFiles
from starlette.types import ASGIApp, Receive, Scope, Send

from prophex_gateway.config import AppSettings
from prophex_gateway.localization import (
    current_output_language,
    normalize_output_language,
    resolve_error_message,
)
from prophex_gateway.models.common import ApiError
from prophex_gateway.services.infra.loopback import LOOPBACK_HOSTS

_INDEX_FILE: Final = "index.html"
_ASSET_PREFIX: Final = "/assets/"
_ROOT_STATIC_FILES: Final = frozenset({"/favicon.svg"})
_RESERVED_SEGMENTS: Final = frozenset({"api", "health", "docs", "redoc", "openapi.json", "assets"})
_RUNTIME_CONFIG_MARKER: Final = "data-prophex-runtime-config"


def is_trusted_host_header(
    host_header: str | None,
    *,
    configured_host: str,
    allowed_hosts: frozenset[str] = frozenset(),
) -> bool:
    """回环监听下拒绝非回环 Host 头，阻断 DNS Rebinding 窃取 index.html 内嵌令牌或越权访问 API。"""
    if not host_header:
        return False
    try:
        parsed = urlsplit(f"//{host_header}")
        hostname = (parsed.hostname or "").lower()
    except ValueError:
        return False
    if not hostname:
        return False
    if hostname in allowed_hosts:
        return True
    normalized_configured = configured_host.lower()
    if normalized_configured in LOOPBACK_HOSTS:
        return hostname in LOOPBACK_HOSTS
    if normalized_configured in {"0.0.0.0", "::"}:
        return True
    if hostname == configured_host.lower() or hostname in LOOPBACK_HOSTS:
        return True
    return False


class LoopbackHostMiddleware:
    """最外层 ASGI Host 守门中间件：对回环绑定的网关强制校验 Host 头，拒绝 DNS Rebinding 请求。"""

    def __init__(
        self,
        app: ASGIApp,
        *,
        configured_host: str,
        allowed_hosts: frozenset[str] = frozenset(),
        language_provider: Callable[[], str] | None = None,
    ) -> None:
        self.app = app
        self._configured_host = configured_host
        self._allowed_hosts = allowed_hosts
        self._language_provider = language_provider or current_output_language

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        scope_type = scope.get("type")
        if scope_type in {"http", "websocket"}:
            host_header: str | None = None
            for name, value in scope.get("headers") or []:
                if name == b"host":
                    host_header = value.decode("latin-1")
                    break
            if not is_trusted_host_header(
                host_header,
                configured_host=self._configured_host,
                allowed_hosts=self._allowed_hosts,
            ):
                if scope_type == "http":
                    response = JSONResponse(
                        status_code=421,
                        content=ApiError(
                            error="invalid_host",
                            message=resolve_error_message(
                                "invalid_host", self._language_provider()
                            ),
                        ).model_dump(),
                    )
                    await response(scope, receive, send)
                else:
                    await send({"type": "websocket.close", "code": 1008})
                return
        await self.app(scope, receive, send)


_LOOPBACK_WS_SOURCES: Final = "ws://127.0.0.1:* ws://localhost:* ws://[::1]:*"


def _websocket_connect_sources(configured_host: str) -> str:
    normalized = configured_host.strip().lower()
    if not normalized or normalized in LOOPBACK_HOSTS or normalized in {"0.0.0.0", "::"}:
        return _LOOPBACK_WS_SOURCES
    host_literal = (
        f"[{normalized}]" if ":" in normalized and not normalized.startswith("[") else normalized
    )
    return f"{_LOOPBACK_WS_SOURCES} ws://{host_literal}:* wss://{host_literal}:*"


def ensure_loopback_host_guard(
    app: FastAPI,
    *,
    configured_host: str,
    allowed_hosts: frozenset[str] = frozenset(),
    language_provider: Callable[[], str] | None = None,
) -> None:
    if getattr(app.state, "loopback_host_guard_installed", False):
        return
    app.add_middleware(
        LoopbackHostMiddleware,
        configured_host=configured_host,
        allowed_hosts=allowed_hosts,
        language_provider=language_provider,
    )
    app.state.loopback_host_guard_installed = True


def _source_web_dist() -> Path:
    """源码树里的构建产物；冻结包不会走到这里。"""
    return Path(__file__).resolve().parents[4] / "apps" / "web" / "dist"


def resolve_web_dist(settings: AppSettings) -> Path:
    """定位含 index.html 的 dist 目录；显式配置错误不静默回退。"""
    if settings.web_dist_dir is not None:
        return _require_dist(settings.web_dist_dir, source="PROPHEX_WEB_DIST")

    candidates = [_source_web_dist()]
    if getattr(sys, "frozen", False):
        candidates.append(Path(sys.executable).resolve().parent / "web")
    for candidate in candidates:
        if (candidate / _INDEX_FILE).is_file():
            return _require_dist(candidate, source="web dist")
    raise RuntimeError(
        "Web UI assets are missing. Build the frontend or set PROPHEX_WEB_DIST to a dist directory."
    )


def _require_dist(directory: Path, *, source: str) -> Path:
    resolved = directory.expanduser().resolve()
    if not (resolved / _INDEX_FILE).is_file():
        raise RuntimeError(f"{source} does not contain {_INDEX_FILE}: {resolved}")
    if not (resolved / "assets").is_dir():
        raise RuntimeError(f"{source} does not contain an assets directory: {resolved}")
    return resolved


class CacheControlledStaticFiles(StaticFiles):
    """给 Vite 产物加上明确的缓存/嗅探头；其余行为交给 Starlette。"""

    async def get_response(self, path: str, scope: Scope) -> Response:
        response = await super().get_response(path, scope)
        if response.status_code == 200:
            # 带内容哈希的 /assets/* 可以永久缓存；根文件没有哈希，只给短缓存。
            is_immutable = str(scope.get("path", "")).startswith(_ASSET_PREFIX)
            response.headers["Cache-Control"] = (
                "public, max-age=31536000, immutable" if is_immutable else "public, max-age=3600"
            )
            response.headers["X-Content-Type-Options"] = "nosniff"
        return response


class WebAssetsMiddleware:
    """在其余中间件之外直接提供 `/assets/*` 与根静态文件。

    Vite 一页会拉取大量字体分片；让它们穿过日志、限流、CORS 的 BaseHTTPMiddleware
    只会增加每次请求的包装开销，并让 gateway.log 被静态资源淹没。
    """

    def __init__(self, app: ASGIApp, *, assets_app: ASGIApp) -> None:
        self.app = app
        self.assets_app = assets_app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] == "http":
            path = str(scope.get("path", ""))
            if path.startswith(_ASSET_PREFIX) or path in _ROOT_STATIC_FILES:
                await self.assets_app(scope, receive, send)
                return
        await self.app(scope, receive, send)


def _injected_index(index_html: str, settings: AppSettings, language: str, nonce: str) -> str:
    payload: dict[str, object] = {
        "localToken": settings.token,
        "gatewayOrigin": "",
        "logLevel": settings.web_log_level,
        "language": normalize_output_language(language),
    }
    config = json.dumps(
        payload,
        ensure_ascii=True,
        separators=(",", ":"),
    )
    # `json.dumps` 不处理 HTML 的脚本终止序列；把三个字符转成 JSON 的 \u 转义，
    # 既保持 JSON 合法，也不会让 token 里的 "</script>" 提前结束脚本。
    config = config.replace("&", "\\u0026").replace("<", "\\u003c").replace(">", "\\u003e")
    script = (
        f'<script nonce="{nonce}" {_RUNTIME_CONFIG_MARKER}="1">'
        f"window.__PROPHEX_CONFIG__={config};</script>"
    )
    if "</head>" in index_html:
        return index_html.replace("</head>", f"{script}</head>", 1)
    return f"{script}\n{index_html}"


def _read_index(dist_dir: Path, settings: AppSettings, language: str, nonce: str) -> str:
    try:
        index_html = (dist_dir / _INDEX_FILE).read_text(encoding="utf-8")
    except OSError as exc:
        raise StarletteHTTPException(
            status_code=503, detail="Web UI assets are unavailable"
        ) from exc
    return _injected_index(index_html, settings, language, nonce)


def _static_file(dist_dir: Path, full_path: str) -> Path | None:
    if not full_path or any(part.startswith(".") for part in Path(full_path).parts):
        return None
    candidate = (dist_dir / full_path).resolve()
    try:
        candidate.relative_to(dist_dir)
    except ValueError:
        return None
    return candidate if candidate.is_file() else None


def install_web_ui(
    app: FastAPI,
    settings: AppSettings,
    *,
    language_provider: Callable[[], str] | None = None,
    allowed_hosts: frozenset[str] = frozenset(),
) -> None:
    """在 API 路由之后挂载前端；`serve_web` 为假时什么都不做。

    `language_provider` 让 index.html 注入当前 `system.language`：英文用户的首帧就是英文，
    不必等设置 GET 回来再整页切换。没注入时按 zh-CN（源码测试与独立 dist 的默认面）。
    `allowed_hosts` 只供测试或受控部署显式扩展 Host 白名单；生产默认只信任回环 Host。
    """
    if not settings.serve_web:
        return

    dist_dir = resolve_web_dist(settings)
    mimetypes.add_type("font/woff2", ".woff2")
    mimetypes.add_type("font/woff", ".woff")
    app.add_middleware(
        WebAssetsMiddleware,
        assets_app=CacheControlledStaticFiles(directory=dist_dir, check_dir=True),
    )
    ensure_loopback_host_guard(
        app,
        configured_host=settings.host,
        allowed_hosts=allowed_hosts,
        language_provider=language_provider,
    )

    @app.get("/", include_in_schema=False)
    def web_index() -> HTMLResponse:
        nonce = secrets.token_urlsafe(16)
        ws_sources = _websocket_connect_sources(settings.host)
        connect_src = (
            f"connect-src 'self' {ws_sources} ipc: http://ipc.localhost; "
            if settings.desktop_host
            else f"connect-src 'self' {ws_sources}; "
        )
        csp = (
            "default-src 'self'; "
            f"script-src 'self' 'nonce-{nonce}'; "
            "style-src 'self' 'unsafe-inline'; "
            "img-src 'self' data: blob:; "
            "font-src 'self' data:; "
            f"{connect_src}"
            "object-src 'none'; "
            "base-uri 'self'; "
            "frame-ancestors 'none'"
        )
        return HTMLResponse(
            _read_index(
                dist_dir,
                settings,
                language_provider() if language_provider is not None else current_output_language(),
                nonce,
            ),
            headers={
                "Cache-Control": "no-store",
                "X-Content-Type-Options": "nosniff",
                "X-Frame-Options": "DENY",
                "Content-Security-Policy": csp,
            },
        )

    @app.get("/{full_path:path}", include_in_schema=False)
    def web_file(full_path: str) -> Response:
        first_segment = full_path.split("/", 1)[0]
        if first_segment in _RESERVED_SEGMENTS:
            # 未知 API 继续走 Starlette 的 {"detail": "Not Found"}，不要被静态回退吞成 HTML。
            raise StarletteHTTPException(status_code=404)
        parts = Path(full_path).parts
        if any(part in {"", ".", ".."} or part.startswith(".") for part in parts):
            raise StarletteHTTPException(status_code=404)
        if full_path == _INDEX_FILE:
            return web_index()
        static_file = _static_file(dist_dir, full_path)
        if static_file is not None:
            return FileResponse(
                static_file,
                headers={
                    "Cache-Control": "public, max-age=3600",
                    "X-Content-Type-Options": "nosniff",
                },
            )
        if Path(full_path).suffix:
            raise StarletteHTTPException(status_code=404)
        # 没有客户端路由的页面仍返回应用壳；将来加路由时深链接刷新也能用。
        return web_index()
