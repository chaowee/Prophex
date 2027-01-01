"""从本地行情读取窗口并执行确定性识别的工作台入口。"""

from __future__ import annotations

from typing import Protocol

from prophex_gateway.contracts.generated import IndicatorMode, PriceScale, RecognitionScale
from prophex_gateway.models.recognition import RecognitionScanResponse
from prophex_gateway.models.technical import IndicatorSpec
from prophex_gateway.services.market.market_service import MarketService
from prophex_gateway.services.recognition.recognition_service import RecognitionService


class _IndicatorResolver(Protocol):
    def __call__(self) -> tuple[IndicatorMode, list[IndicatorSpec]]: ...


def scan_local_market(
    *,
    market_service: MarketService,
    recognition_service: RecognitionService,
    indicator_resolver: _IndicatorResolver,
    symbol: str,
    timeframe: str,
    scale: RecognitionScale = "standard",
    price_scale: PriceScale = "linear",
    language: str = "zh-CN",
) -> RecognitionScanResponse:
    try:
        fact = market_service.build_fact_snapshot(symbol, timeframe)
        candles = list(fact.snapshot.candles)
    except ValueError:
        candles = []
    _, extra_specs = indicator_resolver()
    raw_live = market_service.live_symbol_ticker(symbol).get("price")
    live_price = float(raw_live) if raw_live else None
    return recognition_service.scan(
        symbol=symbol,
        timeframe=timeframe,
        candles=candles,
        scale=scale,
        price_scale=price_scale,
        language=language,
        extra_indicators=extra_specs,
        live_price=live_price,
    )
