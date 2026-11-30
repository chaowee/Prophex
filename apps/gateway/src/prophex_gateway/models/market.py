from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from prophex_gateway.models.common import StatusCode
from prophex_gateway.models.market_store import WindowGapReason

AnalysisStatus = Literal["idle", "running", "ready"]
Direction = Literal["long", "short", "watch"]
MarketDataSource = Literal["live", "cached", "unavailable"]
#: 一段缺口的理由（与 `models.market_store.WindowGapReason` 同源）：
#: 再问能补回来 / 上游最早一根之前 / 比自动补数追溯上限更早 / 上游已核实无数据。
MarketChartGapReason = WindowGapReason


class MarketSymbolListItem(BaseModel):
    model_config = ConfigDict(extra="forbid")

    symbol: str
    price: str
    change_24h: str
    analysis_status: AnalysisStatus
    direction: Direction | None
    last_conclusion_at: datetime | None
    data_source: MarketDataSource = "unavailable"
    # 语义是「live 行情源可用」：cached 快照与 unavailable 都是 False。默认 False 是
    # 有意的——生产者忘记赋值时会显式表现为不可用，而不是默默继承一个"可用"的假结论。
    market_available: bool = False
    status_message: str | None = None
    status_code: StatusCode | None = None


class MarketBadge(BaseModel):
    model_config = ConfigDict(extra="forbid")

    label: str
    value: str


class MarketLevel(BaseModel):
    model_config = ConfigDict(extra="forbid")

    label: str
    value: str


class MarketSymbolHeader(BaseModel):
    model_config = ConfigDict(extra="forbid")

    title: str
    meta: str


class MarketSnapshot(BaseModel):
    model_config = ConfigDict(extra="forbid")

    price: str
    badges: list[MarketBadge]
    levels: list[MarketLevel]


class MarketSymbolDetail(BaseModel):
    model_config = ConfigDict(extra="forbid")

    symbol: str
    header: MarketSymbolHeader
    market: MarketSnapshot
    data_source: MarketDataSource = "unavailable"
    # 语义是「live 行情源可用」：cached 快照与 unavailable 都是 False。默认 False 是
    # 有意的——生产者忘记赋值时会显式表现为不可用，而不是默默继承一个"可用"的假结论。
    market_available: bool = False
    status_message: str | None = None
    status_code: StatusCode | None = None
    #: 「最近一次**行情事件**」的时刻（实时 kline / 快照推送）。非 live 时为 None——没有发生过事件，
    #: 就不许拿"我们读了库"当事件（见 `chart_windows` 那句 docstring）。
    snapshot_at: datetime | None = None
    #: 「这一份数据是**何时读到的**」。它与 `snapshot_at` 是两个意思：前者回答"图上的行情到哪一刻了"，
    #: 这一格回答"界面上那个钟点该写什么"。两者在 live 时恰好相等，在 cached 时只有它有值。
    refreshed_at: datetime | None = None


class MarketChartPoint(BaseModel):
    model_config = ConfigDict(extra="forbid")

    ts: datetime
    open: str
    high: str
    low: str
    close: str
    volume: str
    quote_volume: str | None = None
    trade_count: int | None = None
    taker_buy_base_volume: str | None = None
    taker_buy_quote_volume: str | None = None


class MarketChartGap(BaseModel):
    """读窗口里缺的一段**游程**：首根缺失 K 线的开盘时间 + 根数 + 理由。

    理由与 `market_store.coverage.WindowGapReason` 同一套词汇（网关侧那份是唯一来源）：
    `pending_fill` = 再问一次能补回来；`beyond_upstream` = 上游最早一根之前；
    `outside_auto_fill` = 比自动补数追溯上限更早（图表这条自动路不会去补，要用设置页的下载）；
    `upstream_empty` = 上游已核实该区间没有 K 线。

    末根缺失 K 线的开盘时间是派生值（`start + (missing - 1) * 周期`），不在线上重复声明；
    单根缺口因此天然没有"区间"可画。
    """

    model_config = ConfigDict(extra="forbid")

    start: datetime
    missing: int = Field(ge=1)
    reason: MarketChartGapReason


class MarketChartCoverage(BaseModel):
    """这一屏的**完整性声明**：缺在哪、为什么缺。

    声明必须与它描述的那份 points **同一刻**产生，所以它跟着响应一起走、也被缓存一起缓存。
    它只由网关在**读窗口时从实际 K 线派生**，不从覆盖台账的洞直接抄——台账是缓存，数据是事实。

    上游物理上给不出的（`beyond_upstream`）与已核实无数据的（`upstream_empty`）不算欠账；
    自动路够不着的（`outside_auto_fill`）也不是这一条自动路的欠账，但它们在 `missing` 里如实列着。
    """

    model_config = ConfigDict(extra="forbid")

    missing: list[MarketChartGap] = Field(default_factory=list)


class MarketChartResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    symbol: str
    timeframe: str
    points: list[MarketChartPoint]
    data_source: MarketDataSource = "unavailable"
    # 语义是「live 行情源可用」：cached 快照与 unavailable 都是 False。默认 False 是
    # 有意的——生产者忘记赋值时会显式表现为不可用，而不是默默继承一个"可用"的假结论。
    market_available: bool = False
    status_message: str | None = None
    status_code: StatusCode | None = None
    snapshot_at: datetime | None = None
    #: 见 `MarketSymbolDetail.snapshot_at` 上面那段：这一格装"这份数据是何时读到的"。
    refreshed_at: datetime | None = None
    #: 完整性声明。`None` = **没有声明可判**（直连上游那条路没有台账），前端据此把实测缺口
    #: 标成"未核实"，而不是伪造一个空声明或一个原因。
    coverage: MarketChartCoverage | None = None
