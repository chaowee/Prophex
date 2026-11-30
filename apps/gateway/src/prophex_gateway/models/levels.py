"""量分布位与客观事实的 HTTP 形状。

这里的位是**真值读数**，不是候选：它们没有 id、没有 keep/ignore 决定流。POC/VAH/VAL 与九条
末根 K 线信号只回答"这一档现在读到什么"，不回答"这算不算一个结构"。
"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

from prophex_gateway.models.tasks import AnalysisTimeframe
from prophex_gateway.models.technical import CandleSignalDirection, CandleSignalName

LevelKind = Literal["poc", "vah", "val"]
"""量分布位的读数名：POC/VAH/VAL。"""


class MarketLevelReadout(BaseModel):
    """一条位的读数。

    `time` 是读数依据的那根 K 线（量分布 = 统计窗口末根）；`window_start` / `window_end`
    只对量分布族有值（价值区 `rectangle` 的左右两锚）。`window_bars` 与 `value_area_pct`
    回答"这是那个窗口的价值区"：窗口多少根、价值区吃下了多少成交量。
    """

    kind: LevelKind
    price: str
    time: str
    window_start: str | None = None
    window_end: str | None = None
    window_bars: int | None = None
    value_area_pct: float | None = None
    state: str | None = None


class ObjectiveCandleSignal(BaseModel):
    """一档末根 K 线的九条信号之一：方向只来自词表，不在这里解释。"""

    name: CandleSignalName
    active: bool
    direction: CandleSignalDirection


class ObjectiveFactsLaneResponse(BaseModel):
    """一档客观背景：POC/VAH/VAL + 九条末根信号 + as-of/来源。"""

    timeframe: AnalysisTimeframe
    as_of: str | None
    data_source: Literal["live", "cached"]
    levels: list[MarketLevelReadout]
    unavailable_levels: list[LevelKind] = Field(default_factory=list)
    candle_signals: list[ObjectiveCandleSignal]


class ObjectiveFactsEnvelope(BaseModel):
    """按档事实读数；某一档取不到行情时记进 `unavailable`，其余档照出。"""

    items: list[ObjectiveFactsLaneResponse]
    unavailable: list[AnalysisTimeframe] = Field(default_factory=list)
