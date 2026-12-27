from __future__ import annotations

from datetime import datetime
from typing import Literal, NoReturn, cast

from fastapi import APIRouter, Depends, Query

from prophex_gateway.api.deps import (
    get_market_service,
    get_objective_facts_service,
    get_output_language,
    require_local_token,
)
from prophex_gateway.api.routers._shared import (
    normalize_symbol,
    raise_api_error,
    raise_market_unavailable,
    raise_symbol_not_found,
)
from prophex_gateway.contracts.generated import (
    AnalysisTimeframe,
    OutputLanguage,
)
from prophex_gateway.localization import resolve_error_message
from prophex_gateway.models.common import DataEnvelope, ListEnvelope
from prophex_gateway.models.levels import (
    MarketLevelReadout,
    ObjectiveCandleSignal,
    ObjectiveFactsEnvelope,
    ObjectiveFactsLaneResponse,
)
from prophex_gateway.models.market import (
    MarketChartResponse,
    MarketSymbolDetail,
    MarketSymbolListItem,
)
from prophex_gateway.models.tasks import (
    ANALYSIS_TIMEFRAME_PATTERN,
    OBJECTIVE_TIMEFRAMES,
)
from prophex_gateway.services.infra.store_errors import (
    InvalidSymbolError,
    UnsupportedTimeframeError,
)
from prophex_gateway.services.market.market_service import MarketService
from prophex_gateway.services.technical.objective_facts_service import ObjectiveFactsService

router = APIRouter(
    prefix="/api/v1/market", tags=["market"], dependencies=[Depends(require_local_token)]
)


def _raise_for_market_read_error(exc: ValueError, language: OutputLanguage) -> NoReturn:
    """把"调用方写错了"与"行情够不着"分开。

    周期拼错、标的格式不对走 422；其余 `ValueError` 仍落到 503「实时市场数据不可用」。
    四条读路径共用这一处判据，新增异常类型只改这里。
    """
    if isinstance(exc, UnsupportedTimeframeError):
        raise_api_error(
            422,
            "unsupported_timeframe",
            resolve_error_message("unsupported_timeframe", language),
            cause=exc,
        )
    if isinstance(exc, InvalidSymbolError):
        raise_api_error(
            422,
            "invalid_symbol",
            resolve_error_message("invalid_symbol", language),
            cause=exc,
        )
    raise_market_unavailable(exc, language)


@router.get("/symbols", response_model=ListEnvelope[MarketSymbolListItem])
def list_symbols(
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    q: str | None = Query(
        default=None, max_length=32, description="按代码片段筛选（大小写不敏感，前缀优先）"
    ),
    market_service: MarketService = Depends(get_market_service),
    language: OutputLanguage = Depends(get_output_language),
) -> ListEnvelope[MarketSymbolListItem]:
    try:
        items, total = market_service.list_symbols(limit=limit, offset=offset, query=q)
    except ValueError as exc:
        _raise_for_market_read_error(exc, language)
    return ListEnvelope(items=items, total=total)


@router.get("/symbol/{symbol}", response_model=DataEnvelope[MarketSymbolDetail])
def get_symbol(
    symbol: str,
    market_service: MarketService = Depends(get_market_service),
    language: OutputLanguage = Depends(get_output_language),
) -> DataEnvelope[MarketSymbolDetail]:
    symbol = normalize_symbol(symbol, include_symbol_in_error=False, language=language)
    try:
        return DataEnvelope(data=market_service.get_symbol_detail(symbol))
    except KeyError:
        raise_symbol_not_found(symbol, language)
    except ValueError as exc:
        _raise_for_market_read_error(exc, language)


@router.get("/symbol/{symbol}/chart", response_model=DataEnvelope[MarketChartResponse])
def get_symbol_chart(
    symbol: str,
    timeframe: str = Query(default="1h", pattern=ANALYSIS_TIMEFRAME_PATTERN),
    limit: int = Query(default=400, ge=100, le=1000),
    end_time: datetime | None = Query(default=None),
    fill: bool = Query(default=True, description="false = 只读本地首帧，不触发自动补数"),
    market_service: MarketService = Depends(get_market_service),
    language: OutputLanguage = Depends(get_output_language),
) -> DataEnvelope[MarketChartResponse]:
    symbol = normalize_symbol(symbol, include_symbol_in_error=False, language=language)
    try:
        return DataEnvelope(
            data=market_service.get_chart_window(
                symbol,
                timeframe=timeframe,
                limit=limit,
                end_time=end_time,
                fill=fill,
                output_language=language,
            )
        )
    except KeyError:
        raise_symbol_not_found(symbol, language)
    except ValueError as exc:
        _raise_for_market_read_error(exc, language)


@router.get("/symbol/{symbol}/facts", response_model=ObjectiveFactsEnvelope)
def get_symbol_facts(
    symbol: str,
    timeframes: list[AnalysisTimeframe] = Query(default=list(OBJECTIVE_TIMEFRAMES)),
    objective_facts_service: ObjectiveFactsService = Depends(get_objective_facts_service),
    language: OutputLanguage = Depends(get_output_language),
) -> ObjectiveFactsEnvelope:
    """按周期的客观背景：POC/VAH/VAL + 九条末根信号 + as-of/来源。

    默认问 1h/4h/1d；某一档取不到行情时只把那档记进 `unavailable`，不让整页 503。
    """
    symbol = normalize_symbol(symbol, include_symbol_in_error=False, language=language)
    unique = list(dict.fromkeys(timeframes))
    if not unique:
        raise_api_error(
            422,
            "facts_timeframes_required",
            resolve_error_message("facts_timeframes_required", language),
        )
    if len(unique) > 4:
        raise_api_error(
            422,
            "facts_timeframes_too_many",
            resolve_error_message("facts_timeframes_too_many", language),
        )
    facts, unavailable = objective_facts_service.read_many(symbol, unique)
    items: list[ObjectiveFactsLaneResponse] = []
    for fact in facts:
        levels = [MarketLevelReadout(**vars(level)) for level in fact.levels]
        items.append(
            ObjectiveFactsLaneResponse(
                timeframe=cast(AnalysisTimeframe, fact.timeframe),
                as_of=fact.as_of,
                data_source=cast(Literal["live", "cached"], fact.data_source),
                levels=levels,
                unavailable_levels=[] if levels else ["poc", "vah", "val"],
                candle_signals=[ObjectiveCandleSignal(**signal) for signal in fact.candle_signals],
            )
        )
    return ObjectiveFactsEnvelope(
        items=items, unavailable=cast(list[AnalysisTimeframe], unavailable)
    )
