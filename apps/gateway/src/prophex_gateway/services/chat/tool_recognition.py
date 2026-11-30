"""Chat `scan_chart_recognition` 只读工具实现。"""

from __future__ import annotations

import json
from collections.abc import Callable
from datetime import datetime
from typing import Any, cast

from prophex_gateway.models.chart_objects import normalize_chart_symbol
from prophex_gateway.models.chat import ChatToolOutcome
from prophex_gateway.models.recognition import RecognitionScale
from prophex_gateway.models.technical import IndicatorMode, IndicatorSpec
from prophex_gateway.services.chat.contracts import (
    ChatMarketReader,
    ChatRecognitionScanner,
)
from prophex_gateway.services.chat.tool_kline import require_str
from prophex_gateway.services.market_store.coverage import TIMEFRAME_MS

_VALID_SCALES = frozenset({"standard", "macro"})
_VALID_CATEGORIES = frozenset({"trend_channel", "sr_fib", "classic_pattern", "signal_divergence"})


def _json_default(value: object) -> object:
    if isinstance(value, datetime):
        return value.isoformat()
    return str(value)


def scan_chart_recognition_tool(
    args: dict[str, Any],
    *,
    market_service: ChatMarketReader,
    recognition_service: ChatRecognitionScanner | None,
    chart_indicators_resolver: Callable[[], tuple[IndicatorMode, list[IndicatorSpec]]]
    | None = None,
    language: str = "zh-CN",
) -> ChatToolOutcome:
    symbol = normalize_chart_symbol(require_str(args, "symbol"))
    timeframe = require_str(args, "timeframe")
    if timeframe not in TIMEFRAME_MS:
        raise ValueError(f"不支持的周期：{timeframe}")

    raw_scale = args.get("scale")
    scale_str = (
        raw_scale.strip() if isinstance(raw_scale, str) and raw_scale.strip() else "standard"
    )
    if scale_str not in _VALID_SCALES:
        raise ValueError(f"不支持的识别尺度：{scale_str}")
    scale = cast(RecognitionScale, scale_str)

    raw_category = args.get("category")
    category_filter = (
        raw_category.strip() if isinstance(raw_category, str) and raw_category.strip() else None
    )
    if category_filter is not None and category_filter not in _VALID_CATEGORIES:
        raise ValueError(f"不支持的识别类别：{category_filter}")

    if recognition_service is None:
        return ChatToolOutcome(
            content=json.dumps(
                {"code": "recognition_unavailable", "message": "图表识别服务未就绪"},
                ensure_ascii=False,
            ),
            is_error=True,
        )

    try:
        fact = market_service.build_fact_snapshot(symbol, timeframe)
        candles = list(fact.snapshot.candles)
        source = str(fact.data_source)
    except ValueError:
        candles = []
        source = "none"

    extra_specs: list[IndicatorSpec] = []
    if chart_indicators_resolver is not None:
        _, extra_specs = chart_indicators_resolver()

    scan_res = recognition_service.scan(
        symbol=symbol,
        timeframe=timeframe,
        candles=candles,
        scale=scale,
        language=language,
        extra_indicators=extra_specs,
    )
    items = (
        [item for item in scan_res.items if item.category == category_filter]
        if category_filter is not None
        else scan_res.items
    )
    payload = {
        "symbol": scan_res.symbol,
        "timeframe": scan_res.timeframe,
        "scale": scan_res.scale,
        "status": scan_res.status,
        "as_of": scan_res.as_of.isoformat() if scan_res.as_of else None,
        "bars_scanned": scan_res.bars_scanned,
        "min_bars_required": scan_res.min_bars_required,
        "items": [
            {
                "item_id": item.item_id,
                "category": item.category,
                "family": item.family,
                "direction": item.direction,
                "state": item.state,
                "title": item.title,
                "freshness_label": item.freshness_label,
                "evidence": item.evidence,
                "confluence_note": item.confluence_note,
                "bars_ago": item.bars_ago,
                "reference_price": item.reference_price,
                "adopt_kind": item.adopt_draft.kind,
            }
            for item in items
        ],
    }
    return ChatToolOutcome(
        content=json.dumps(payload, ensure_ascii=False, default=_json_default),
        meta={
            "as_of": scan_res.as_of.isoformat() if scan_res.as_of else None,
            "source": source,
            "status": scan_res.status,
        },
    )
