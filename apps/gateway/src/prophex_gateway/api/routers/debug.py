"""指标检查端点：一个总是可用的本地核对面（`app.py` 无条件 include）。

比对的 K 线来自本地行情库，不请求实时行情源；核对指标数学与上游此刻是否可达无关。
响应随附 `last_bar_ts`，如实标明本地数据的基准时刻。
"""

from __future__ import annotations

from fastapi import APIRouter, Depends, Query

from prophex_gateway.api.deps import (
    get_market_data_store,
    get_output_language,
    require_local_token,
)
from prophex_gateway.api.routers._shared import raise_api_error, raise_symbol_not_found
from prophex_gateway.contracts.generated import (
    IndicatorMode,
    IndicatorPresetId,
    OutputLanguage,
)
from prophex_gateway.localization import resolve_error_message
from prophex_gateway.models.common import DataEnvelope
from prophex_gateway.models.debug import DebugIndicatorsResponse
from prophex_gateway.models.tasks import ANALYSIS_TIMEFRAME_PATTERN
from prophex_gateway.models.technical import REQUIRED_ANALYSIS_BARS
from prophex_gateway.services.infra.protocols import IndicatorDebugStoreReader
from prophex_gateway.services.technical.indicator_debug_service import (
    MIN_DEBUG_BARS,
    DebugDataUnavailableError,
    DebugInvalidSpecsError,
    DebugSymbolInvalidError,
    inspect_symbol_indicators,
    parse_debug_specs,
)

router = APIRouter(
    prefix="/api/v1/debug",
    tags=["debug"],
    dependencies=[Depends(require_local_token)],
)


@router.get("/indicators/{symbol}", response_model=DataEnvelope[DebugIndicatorsResponse])
def debug_indicators(
    symbol: str,
    timeframe: str = Query(default="1h", pattern=ANALYSIS_TIMEFRAME_PATTERN),
    limit: int = Query(default=REQUIRED_ANALYSIS_BARS, ge=MIN_DEBUG_BARS, le=2000),
    mode: IndicatorMode = Query(default="preset"),
    preset: IndicatorPresetId = Query(default="balanced"),
    specs: str | None = Query(default=None, max_length=4096),
    market_data_store: IndicatorDebugStoreReader = Depends(get_market_data_store),
    language: OutputLanguage = Depends(get_output_language),
) -> DataEnvelope[DebugIndicatorsResponse]:
    """拿本地行情库最新一段 K 线逐项计算并核对技术指标读数与预热状态。"""
    try:
        parsed_specs = parse_debug_specs(mode=mode, preset=preset, raw_specs=specs)
        payload = inspect_symbol_indicators(
            market_data_store,
            symbol=symbol,
            timeframe=timeframe,
            limit=limit,
            language=language,
            mode=mode,
            preset=preset,
            specs=parsed_specs,
        )
    except DebugInvalidSpecsError as exc:
        raise_api_error(
            422,
            "validation_failed",
            resolve_error_message("debug_invalid_specs", language, detail=str(exc)),
            cause=exc,
        )
    except DebugSymbolInvalidError:
        raise_symbol_not_found(symbol, language)
    except DebugDataUnavailableError as exc:
        raise_api_error(
            503,
            "debug_data_unavailable",
            resolve_error_message(exc.message_key, language, **exc.params),
            cause=exc,
        )
    return DataEnvelope(data=DebugIndicatorsResponse.model_validate(payload))
