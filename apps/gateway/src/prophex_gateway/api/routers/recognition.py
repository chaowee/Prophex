from __future__ import annotations

from fastapi import APIRouter, Depends, Query

from prophex_gateway.api.deps import (
    get_chat_indicator_resolver,
    get_market_service,
    get_output_language,
    get_recognition_service,
    require_local_token,
)
from prophex_gateway.api.routers._shared import raise_api_error
from prophex_gateway.contracts.generated import (
    OutputLanguage,
    PriceScale,
    RecognitionScale,
)
from prophex_gateway.localization import localize
from prophex_gateway.models.chart_objects import (
    VALID_VISIBILITY_TIMEFRAMES,
    normalize_chart_symbol,
)
from prophex_gateway.models.common import DataEnvelope
from prophex_gateway.models.recognition import RecognitionScanResponse
from prophex_gateway.services.chat.indicator_preferences import ChatIndicatorResolver
from prophex_gateway.services.market.market_service import MarketService
from prophex_gateway.services.recognition.market_scan import scan_local_market
from prophex_gateway.services.recognition.recognition_service import RecognitionService

router = APIRouter(
    prefix="/api/v1/recognition",
    tags=["recognition"],
    dependencies=[Depends(require_local_token)],
)


@router.get("", response_model=DataEnvelope[RecognitionScanResponse])
def scan_recognition(
    symbol: str = Query(..., min_length=2, max_length=20),
    timeframe: str = Query(default="4h", min_length=2, max_length=8),
    scale: RecognitionScale = Query(default="standard"),
    price_scale: PriceScale = Query(default="linear"),
    market_service: MarketService = Depends(get_market_service),
    recognition_service: RecognitionService = Depends(get_recognition_service),
    indicator_resolver: ChatIndicatorResolver = Depends(get_chat_indicator_resolver),
    language: OutputLanguage = Depends(get_output_language),
) -> DataEnvelope[RecognitionScanResponse]:
    try:
        normalized_symbol = normalize_chart_symbol(symbol)
    except ValueError as exc:
        raise_api_error(
            422,
            "invalid_symbol",
            localize("recognition.invalid_symbol", language),
            cause=exc,
        )
    normalized_tf = timeframe.strip()
    if normalized_tf not in VALID_VISIBILITY_TIMEFRAMES:
        raise_api_error(
            422,
            "invalid_timeframe",
            localize("recognition.invalid_timeframe", language),
        )
    result = scan_local_market(
        market_service=market_service,
        recognition_service=recognition_service,
        indicator_resolver=indicator_resolver,
        symbol=normalized_symbol,
        timeframe=normalized_tf,
        scale=scale,
        price_scale=price_scale,
        language=language,
    )
    return DataEnvelope(data=result)
