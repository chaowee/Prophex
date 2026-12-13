from __future__ import annotations

import hmac
from typing import Annotated, cast

from fastapi import Depends, Header, HTTPException, Request, status

from prophex_gateway.localization import OutputLanguage, normalize_output_language
from prophex_gateway.runtime import GatewayRuntime


def get_runtime(request: Request) -> GatewayRuntime:
    # FastAPI 的 app.state 是无类型的（Any），按组合根契约显式收窄。
    return cast(GatewayRuntime, request.app.state.runtime)


def output_language_of_runtime(runtime: GatewayRuntime) -> OutputLanguage:
    """从 runtime 读当前语言；settings_service 还没装配时按 zh-CN 兜底。"""
    service = runtime.settings_service
    if service is None:
        return "zh-CN"
    reader = getattr(service, "output_language", None)
    if callable(reader):
        return cast(OutputLanguage, reader())
    return normalize_output_language(service.get().system.language)


def get_output_language(runtime: GatewayRuntime = Depends(get_runtime)) -> OutputLanguage:
    """当前设置的语言（`system.language` 归一化），路由层据此取面向用户的文案。

    settings_service 由 startup 装配、恒非 None；取不到（理论上只在启动竞态里）
    时按 zh-CN 兜底——与归一化的缺省口径一致，不新造第三种语言。
    """
    return output_language_of_runtime(runtime)


def require_local_token(
    x_prophex_token: Annotated[str | None, Header(alias="X-Prophex-Token")] = None,
    runtime: GatewayRuntime = Depends(get_runtime),
) -> None:
    if not x_prophex_token or not hmac.compare_digest(x_prophex_token, runtime.settings.token):
        # 401 响应携带 WWW-Authenticate 头（RFC 7235），指明鉴权方案。
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="invalid_local_token",
            headers={"WWW-Authenticate": 'Bearer realm="prophex"'},
        )
