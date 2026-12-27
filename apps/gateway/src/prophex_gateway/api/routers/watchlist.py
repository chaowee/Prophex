from __future__ import annotations

from fastapi import APIRouter, Depends

from prophex_gateway.api.deps import (
    get_output_language,
    get_watchlist_service,
    require_local_token,
)
from prophex_gateway.api.routers._shared import (
    normalize_symbol,
    raise_api_error,
    raise_market_unavailable,
    raise_symbol_not_found,
)
from prophex_gateway.contracts.generated import (
    OutputLanguage,
)
from prophex_gateway.localization import resolve_error_message
from prophex_gateway.models.common import ListEnvelope
from prophex_gateway.models.market import MarketSymbolListItem
from prophex_gateway.models.watchlist import WatchlistAddRequest, WatchlistReorderRequest
from prophex_gateway.services.trading.watchlist_service import (
    WatchlistOrderStaleError,
    WatchlistService,
)

router = APIRouter(
    prefix="/api/v1/watchlist", tags=["watchlist"], dependencies=[Depends(require_local_token)]
)


@router.get("", response_model=ListEnvelope[MarketSymbolListItem])
def list_watchlist(
    watchlist_service: WatchlistService = Depends(get_watchlist_service),
    language: OutputLanguage = Depends(get_output_language),
) -> ListEnvelope[MarketSymbolListItem]:
    """自选列表是**本地事实**：行情源不可用时仍返回本地行，报价逐项标注 `unavailable`。

    只有新增（POST）仍要求上游目录能解析这个代码，所以它可能 503；列表不再因为
    "这一轮没有报价"而整张拒答。
    """
    try:
        items = watchlist_service.list_items()
    except ValueError as exc:
        raise_market_unavailable(exc, language)
    return ListEnvelope(items=items, total=len(items))


@router.post("", response_model=ListEnvelope[MarketSymbolListItem])
def add_watchlist_symbol(
    payload: WatchlistAddRequest,
    watchlist_service: WatchlistService = Depends(get_watchlist_service),
    language: OutputLanguage = Depends(get_output_language),
) -> ListEnvelope[MarketSymbolListItem]:
    symbol = normalize_symbol(payload.symbol, include_symbol_in_error=True, language=language)
    try:
        items = watchlist_service.add_symbol(symbol)
    except OverflowError as exc:
        raise_api_error(
            400,
            "watchlist_limit",
            resolve_error_message("watchlist_limit", language),
            cause=exc,
        )
    except KeyError:
        raise_symbol_not_found(symbol, language)
    except ValueError as exc:
        raise_market_unavailable(exc, language)
    return ListEnvelope(items=items, total=len(items))


@router.put("/order", response_model=ListEnvelope[MarketSymbolListItem])
def reorder_watchlist_symbols(
    payload: WatchlistReorderRequest,
    watchlist_service: WatchlistService = Depends(get_watchlist_service),
    language: OutputLanguage = Depends(get_output_language),
) -> ListEnvelope[MarketSymbolListItem]:
    """整表替换顺序。顺序是本地事实，所以这条既不解析上游、也不因行情源不可用而拒答。"""
    try:
        items = watchlist_service.reorder_symbols(payload.symbols)
    except WatchlistOrderStaleError as exc:
        raise_api_error(
            409,
            "watchlist_order_stale",
            resolve_error_message("watchlist_order_stale", language),
            cause=exc,
        )
    return ListEnvelope(items=items, total=len(items))


@router.delete("/{symbol}", response_model=ListEnvelope[MarketSymbolListItem])
def delete_watchlist_symbol(
    symbol: str,
    watchlist_service: WatchlistService = Depends(get_watchlist_service),
    language: OutputLanguage = Depends(get_output_language),
) -> ListEnvelope[MarketSymbolListItem]:
    symbol = normalize_symbol(symbol, include_symbol_in_error=True, language=language)
    try:
        items = watchlist_service.remove_symbol(symbol)
    except ValueError as exc:
        raise_market_unavailable(exc, language)
    return ListEnvelope(items=items, total=len(items))
