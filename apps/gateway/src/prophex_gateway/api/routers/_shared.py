"""Private helpers shared across API router modules.

The leading underscore says what the module is: a helper, not a router. Routers are each
registered explicitly in the app assembly (there is no package scan that turns modules into
routes), so the name is the only place that distinction is written down.
"""

from __future__ import annotations

import re
from typing import Any, NoReturn

from fastapi import HTTPException

from prophex_gateway.contracts.generated import (
    OutputLanguage,
)
from prophex_gateway.error_codes import MARKET_LIVE_UNAVAILABLE
from prophex_gateway.localization import resolve_error_message
from prophex_gateway.models.common import ApiError
from prophex_gateway.models.symbols import normalize_symbol_code, parse_symbol
from prophex_gateway.services.infra.upstream_errors import classify_upstream_error_text

_RATE_LIMIT_RETRY_PATTERN = re.compile(r"binance_rate_limited_retry_after_(\d+)s", re.IGNORECASE)


def _market_unavailable_message(cause: BaseException | None, language: OutputLanguage) -> str:
    detail = str(cause or "").strip()
    kind = classify_upstream_error_text(detail)
    if kind == "region_restricted_451":
        return resolve_error_message("market_region_restricted_451", language)
    if kind == "region_restricted_403":
        return resolve_error_message("market_access_forbidden_403", language)
    matched = _RATE_LIMIT_RETRY_PATTERN.search(detail)
    if matched is not None:
        return resolve_error_message(
            "market_rate_limited_retry", language, seconds=matched.group(1)
        )
    if kind == "rate_limited":
        return resolve_error_message("market_rate_limited", language)
    return resolve_error_message("market_live_unavailable", language)


def raise_api_error(
    status: int,
    code: str,
    message: str,
    *,
    cause: BaseException | None = None,
    **extra: Any,
) -> NoReturn:
    """Raise an HTTPException with a standardized ApiError detail envelope."""
    raise HTTPException(
        status_code=status,
        detail=ApiError(error=code, message=message, **extra).model_dump(),
    ) from cause


def normalize_symbol(
    symbol: str, *, include_symbol_in_error: bool, language: OutputLanguage
) -> str:
    """路由层共用的交易对口径：strip + 大写 + 格式校验。

    422 文案两族保持原样：市场读路径只说"交易对格式无效"，自选写路径带上归一后的代码。
    """
    normalized = normalize_symbol_code(symbol)
    try:
        parse_symbol(normalized)
    except ValueError:
        key = "invalid_symbol_named" if include_symbol_in_error else "invalid_symbol"
        params = {"symbol": normalized} if include_symbol_in_error else {}
        raise_api_error(422, "invalid_symbol", resolve_error_message(key, language, **params))
    return normalized


def raise_market_unavailable(
    cause: BaseException | None = None, language: OutputLanguage = "zh-CN"
) -> NoReturn:
    """行情读不到时的 503 信封：code、文案与 cause 一处生成，各路由不再各拼一遍。"""
    raise_api_error(
        503,
        MARKET_LIVE_UNAVAILABLE,
        _market_unavailable_message(cause, language),
        cause=cause,
    )


def raise_symbol_not_found(symbol: str, language: OutputLanguage = "zh-CN") -> NoReturn:
    raise HTTPException(
        status_code=404,
        detail=ApiError(
            error="symbol_not_found",
            message=resolve_error_message("symbol_not_found", language, symbol=symbol),
        ).model_dump(),
    )
