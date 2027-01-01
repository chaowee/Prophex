"""确定性图表识别编排服务（纯本地已收盘 K 线，零网络副作用）。"""

from __future__ import annotations

from collections.abc import Callable, Sequence

from prophex_gateway.contracts.generated import (
    OutputLanguage,
    PriceScale,
    RecognitionScale,
)
from prophex_gateway.localization import normalize_output_language
from prophex_gateway.models.recognition import RecognitionScanResponse
from prophex_gateway.models.technical import IndicatorSpec, MarketSnapshotCandle
from prophex_gateway.services.infra.clock import SYSTEM_CLOCK, Clock
from prophex_gateway.services.recognition.confluence import deduplicate_and_annotate_confluence
from prophex_gateway.services.recognition.context import (
    MIN_MACRO_BARS,
    MIN_STANDARD_BARS,
    build_recognition_context,
    filter_closed_candles,
)
from prophex_gateway.services.recognition.detectors_harmonics_signals import (
    detect_harmonics_and_signals,
)
from prophex_gateway.services.recognition.detectors_market_regime import (
    detect_market_regime_structures,
)
from prophex_gateway.services.recognition.detectors_patterns import detect_classic_patterns
from prophex_gateway.services.recognition.detectors_sr_fib import detect_sr_and_fibonacci
from prophex_gateway.services.recognition.detectors_trend_channel import detect_trend_and_channels
from prophex_gateway.services.recognition.intrabar_overlay import annotate_intrabar_status


class RecognitionService:
    """扫描已收盘 K 线产出趋势线、通道、支阻、斐波那契、经典形态、谐波、背离与关键位 K 线信号。"""

    def __init__(
        self,
        *,
        now_ms: Callable[[], int] | None = None,
        clock: Clock = SYSTEM_CLOCK,
    ) -> None:
        self._now_ms: Callable[[], int] = now_ms or clock.now_ms

    def scan(
        self,
        *,
        symbol: str,
        timeframe: str,
        candles: Sequence[MarketSnapshotCandle],
        scale: RecognitionScale = "standard",
        price_scale: PriceScale = "linear",
        language: str = "zh-CN",
        extra_indicators: Sequence[IndicatorSpec] = (),
        now_ms: int | None = None,
        live_price: float | None = None,
    ) -> RecognitionScanResponse:
        resolved_lang: OutputLanguage = normalize_output_language(language)
        min_bars = MIN_STANDARD_BARS if scale == "standard" else MIN_MACRO_BARS
        effective_now = now_ms if now_ms is not None else self._now_ms()
        closed = filter_closed_candles(candles, timeframe=timeframe, now_ms=effective_now)

        if not closed:
            return RecognitionScanResponse(
                symbol=symbol,
                timeframe=timeframe,
                scale=scale,
                status="no_data",
                as_of=None,
                bars_scanned=0,
                min_bars_required=min_bars,
                items=[],
            )

        as_of = closed[-1].ts
        if len(closed) < min_bars:
            return RecognitionScanResponse(
                symbol=symbol,
                timeframe=timeframe,
                scale=scale,
                status="insufficient_bars",
                as_of=as_of,
                bars_scanned=len(closed),
                min_bars_required=min_bars,
                items=[],
            )

        ctx = build_recognition_context(
            symbol=symbol,
            timeframe=timeframe,
            scale=scale,
            language=resolved_lang,
            closed_candles=closed,
            price_scale=price_scale,
        )

        trend_items, trend_zones = detect_trend_and_channels(ctx)
        sr_items, sr_zones = detect_sr_and_fibonacci(ctx)
        pat_items, pat_zones = detect_classic_patterns(ctx)
        regime_items, regime_zones = detect_market_regime_structures(
            ctx, extra_indicators=extra_indicators
        )

        structural_zones = [*trend_zones, *sr_zones, *pat_zones, *regime_zones]
        sig_items = detect_harmonics_and_signals(
            ctx,
            key_zones=structural_zones,
            extra_indicators=extra_indicators,
        )

        merged = deduplicate_and_annotate_confluence(
            ctx,
            [*trend_items, *sr_items, *pat_items, *regime_items, *sig_items],
            structural_zones,
        )
        items = [cand.to_model(ctx) for cand in merged]
        annotated = annotate_intrabar_status(
            items,
            live_price=live_price,
            latest_atr=ctx.latest_atr,
            price_digits=ctx.price_digits,
            language=resolved_lang,
            as_of=as_of,
        )
        return RecognitionScanResponse(
            symbol=symbol,
            timeframe=timeframe,
            scale=scale,
            status="ok",
            as_of=as_of,
            bars_scanned=len(closed),
            min_bars_required=min_bars,
            items=annotated,
        )
