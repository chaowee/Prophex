from __future__ import annotations

from fastapi import APIRouter, Depends, Query

from prophex_gateway.api.deps import get_output_language, get_runtime, require_local_token
from prophex_gateway.api.routers._shared import raise_api_error
from prophex_gateway.localization import OutputLanguage
from prophex_gateway.models.chart_objects import (
    VALID_VISIBILITY_TIMEFRAMES,
    normalize_chart_symbol,
)
from prophex_gateway.models.common import DataEnvelope
from prophex_gateway.models.recognition import RecognitionScale, RecognitionScanResponse
from prophex_gateway.runtime import GatewayRuntime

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
    runtime: GatewayRuntime = Depends(get_runtime),
    language: OutputLanguage = Depends(get_output_language),
) -> DataEnvelope[RecognitionScanResponse]:
    try:
        normalized_symbol = normalize_chart_symbol(symbol)
    except ValueError as exc:
        raise_api_error(
            422,
            "invalid_symbol",
            "Invalid symbol." if language == "en-US" else "交易对代码无效。",
            cause=exc,
        )
    normalized_tf = timeframe.strip()
    if normalized_tf not in VALID_VISIBILITY_TIMEFRAMES:
        raise_api_error(
            422,
            "invalid_timeframe",
            "Unsupported timeframe." if language == "en-US" else "不支持的 K 线周期。",
        )
    result = runtime.scan_recognition(
        symbol=normalized_symbol,
        timeframe=normalized_tf,
        scale=scale,
        language=language,
    )
    return DataEnvelope(data=result)
