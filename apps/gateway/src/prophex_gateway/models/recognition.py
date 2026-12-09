from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from prophex_gateway.models.chart_objects import ChartAssetPayload

RecognitionCategory = Literal[
    "trend_channel",
    "sr_fib",
    "classic_pattern",
    "signal_divergence",
]
RecognitionScale = Literal["standard", "macro"]
RecognitionDirection = Literal["bullish", "bearish", "neutral"]
RecognitionState = Literal["testing", "active", "breakout", "retest", "forming_prz"]
RecognitionScanStatus = Literal["ok", "insufficient_bars", "no_data"]
RecognitionIntrabarStatus = Literal["intact", "breached", "unknown"]

HarmonicRatioKey = Literal["ab_xa", "bc_ab", "cd_bc", "ad_xa", "cd_xc"]
HarmonicFamily = Literal[
    "gartley",
    "bat",
    "butterfly",
    "crab",
    "deep_crab",
    "shark",
    "five_o",
    "cypher",
]


class RecognitionItem(BaseModel):
    """单条确定性图表识别结果及其画布预览/上图草案。"""

    model_config = ConfigDict(extra="forbid")

    item_id: str = Field(min_length=1, max_length=128)
    category: RecognitionCategory
    family: str = Field(min_length=1, max_length=64)
    direction: RecognitionDirection
    state: RecognitionState
    title: str = Field(min_length=1, max_length=200)
    freshness_label: str = Field(min_length=1, max_length=80)
    evidence: str = Field(min_length=1, max_length=400)
    confluence_note: str | None = Field(default=None, max_length=300)
    bars_ago: int = Field(ge=0)
    score: float
    focus_start_time: datetime
    focus_end_time: datetime
    reference_price: str | None = Field(default=None, max_length=64)
    intrabar_status: RecognitionIntrabarStatus = "unknown"
    intrabar_note: str | None = Field(default=None, max_length=240)
    preview_draft: ChartAssetPayload
    adopt_draft: ChartAssetPayload


class RecognitionScanResponse(BaseModel):
    """指定交易对与周期的已收盘 K 线结构扫描结果。"""

    model_config = ConfigDict(extra="forbid")

    symbol: str
    timeframe: str
    scale: RecognitionScale
    status: RecognitionScanStatus
    as_of: datetime | None = None
    bars_scanned: int = Field(ge=0)
    min_bars_required: int = Field(ge=1)
    items: list[RecognitionItem] = Field(default_factory=list)
