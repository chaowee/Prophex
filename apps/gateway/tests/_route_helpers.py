from __future__ import annotations

from collections.abc import Iterator

from fastapi import FastAPI
from fastapi.routing import APIRoute, APIWebSocketRoute


def iter_effective_routes(app: FastAPI) -> Iterator[tuple[APIRoute | APIWebSocketRoute, str]]:
    """展开 FastAPI 0.168 的嵌套 include 路由，返回原始路由对象与带前缀的最终路径。"""
    for route in app.routes:
        contexts = getattr(route, "effective_route_contexts", None)
        if callable(contexts):
            for context in contexts():
                original = context.original_route
                if isinstance(original, (APIRoute, APIWebSocketRoute)):
                    yield original, str(context.path or original.path)
            continue
        if isinstance(route, (APIRoute, APIWebSocketRoute)):
            yield route, str(route.path)
