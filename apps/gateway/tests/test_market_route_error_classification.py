"""路由那一层要把"调用方写错了"与"行情够不着"分开。

这一条单独成文件：它问的是一个纯映射（异常 → 状态码 + 码名），不需要起 app、也不需要造运行时。
两条都落到 503「实时市场数据不可用」——周期拼错会被界面读成"行情故障"。
"""

from __future__ import annotations

from typing import cast

import pytest
from fastapi import HTTPException

from prophex_gateway.api.routers.market import _raise_for_market_read_error
from prophex_gateway.error_codes import MARKET_LIVE_UNAVAILABLE
from prophex_gateway.services.market.refresh_backoff import localized_refresh_reason
from prophex_gateway.services.market_store.store import (
    InvalidSymbolError,
    UnsupportedTimeframeError,
)


def test_a_bad_timeframe_is_a_caller_error_not_a_market_outage() -> None:
    with pytest.raises(HTTPException) as raised:
        _raise_for_market_read_error(
            UnsupportedTimeframeError("unsupported timeframe: 3h"), "zh-CN"
        )

    assert raised.value.status_code == 422
    assert cast("dict[str, str]", raised.value.detail)["error"] == "unsupported_timeframe"


def test_a_bad_symbol_is_a_caller_error_too() -> None:
    with pytest.raises(HTTPException) as raised:
        _raise_for_market_read_error(
            InvalidSymbolError("invalid symbol for market store: 'x'"), "zh-CN"
        )

    assert raised.value.status_code == 422
    assert cast("dict[str, str]", raised.value.detail)["error"] == "invalid_symbol"


def test_any_other_value_error_still_falls_through_to_the_503_path() -> None:
    """**兜底不许被这两条分支吃掉**：别的 `ValueError` 仍是 503「实时市场数据不可用」。"""
    with pytest.raises(HTTPException) as raised:
        _raise_for_market_read_error(ValueError("market live data is unavailable"), "zh-CN")

    assert raised.value.status_code == 503
    assert cast("dict[str, str]", raised.value.detail)["error"] == MARKET_LIVE_UNAVAILABLE


def test_localized_refresh_reason_names_region_restriction_and_upstream_blocks() -> None:
    assert localized_refresh_reason("http_451") == "Binance region restricted (HTTP 451)"
    assert localized_refresh_reason("http_403") == "Binance access forbidden (HTTP 403)"
    assert localized_refresh_reason("http_502") == "Binance upstream error (HTTP 502)"
    assert localized_refresh_reason("http_404") == "http_404"
