from __future__ import annotations

import math
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime
from typing import Any, Final, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from prophex_gateway.contracts import SHARED_CONSTANTS

IndicatorId = Literal[
    "ma",
    "ema",
    "sma",
    "vwap",
    "boll",
    "kc",
    "dc",
    "ichimoku",
    "sar",
    "bbi",
    "superTrend",
    "atr",
    "dmi",
    "trix",
    "dma",
    "macd",
    "rsi",
    "stochRsi",
    "mfi",
    "kdj",
    "cci",
    "wr",
    "bias",
    "roc",
    "mtm",
    "psy",
    "cr",
    "brar",
    "emv",
    "ao",
    "volume",
    "cvd",
    "obv",
    "vr",
    "pvt",
]
IndicatorGroup = Literal["trend", "oscillator", "volume"]
IndicatorPane = Literal["main", "sub"]
IndicatorMode = Literal["preset", "custom"]
IndicatorPresetId = Literal["balanced", "trend_breakout", "range_reversion", "orderflow_pa"]
MAX_INDICATOR_PARAM: Final[int] = int(SHARED_CONSTANTS["indicators"]["max_param"])
MAX_ANALYSIS_CUSTOM_INDICATORS: Final[int] = 16

_CATALOG_BY_ID: Final[dict[str, Mapping[str, Any]]] = {
    entry["id"]: entry for entry in SHARED_CONSTANTS["indicators"]["catalog"]
}

IndicatorDirection = Literal["rising", "falling", "flat"]
# premium 指数的趋势。前三个取值与 `IndicatorDirection` 同词；`unavailable` 不是方向，是"取不到"。
PremiumIndexTrend = IndicatorDirection | Literal["unavailable"]
SentimentDirection = Literal["bullish", "bearish", "neutral"]
SentimentCollectionStatus = Literal["complete", "partial", "unavailable"]
LeverageRegime = Literal[
    "long_buildup", "short_buildup", "short_covering", "long_liquidation", "mixed", "unknown"
]
CrowdingState = Literal["crowded_longs", "crowded_shorts", "balanced", "unknown"]
# 按波动率分位调阈值时的档位（`_crowding_thresholds` 的第三项）。
CrowdingVolatilityRegime = Literal["low", "normal", "high"]
PercentileBasis = Literal["rolling_percentile", "fixed_threshold_fallback"]
PositioningState = Literal[
    "public_long",
    "public_short",
    "top_trader_long",
    "top_trader_short",
    "divergent",
    "balanced",
    "unknown",
]
FlowState = Literal["aggressive_buying", "aggressive_selling", "balanced", "unknown"]
SpotPerpFlowState = Literal[
    "spot_leading_buy",
    "spot_leading_sell",
    "perp_leverage_buy",
    "perp_leverage_sell",
    "aligned_buy",
    "aligned_sell",
    "balanced",
    "unavailable",
]
MacdZeroAxis = Literal["above_zero", "below_zero", "at_zero", "unknown"]
MacdCrossSignal = Literal["bullish_cross", "bearish_cross", "none", "unknown"]
MacdHistogramState = Literal["expanding", "contracting", "flat", "unknown"]
RsiZone = Literal[
    "overbought", "oversold", "upper_neutral", "mid_neutral", "lower_neutral", "unknown"
]
RsiRegime = Literal["bull_range", "bear_range", "neutral_range", "unknown"]
# ADX 分档。`_adx_strength` 的文案比这里细（25-40 与 40-60 分两句），**决策口径**只有这四档：
# 40 以上一律 `very_strong`。文案是展示、这里是契约，二者由 `indicators.py` 一处成对产出。
AdxStrength = Literal["range_like", "building", "strong", "very_strong", "unknown"]
IndicatorBias = Literal["bullish", "bearish", "neutral", "unknown"]
BollingerBandwidthState = Literal["squeeze", "contracting", "normal", "expanding", "unknown"]
# 价格—指标背离。只做**常规**两类（`services/technical/divergence.py` 写明判据）：隐藏背离要以
# "当前是趋势段"为前提，而那件事本层没有独立的口径，硬加就是自造定义。
DivergenceKind = Literal["bullish_regular", "bearish_regular"]
DivergencePairingMode = Literal["adjacent", "nearest_match"]
"""两端**怎么配上的**：`adjacent` 只比交替链上相邻的同类极值；`nearest_match` 向前找最近的
一个满足"价格与指标反向"的同类极值（可以跨过中间那些不满足的极值）。

两种口径并存而不是二选一：紧邻那条机械、可复现；就近匹配那条贴近主观读图、也更容易多报。
报告必须说得出是哪一种在说话，否则"有背离"这四个字在不同读者那里指的不是同一件事。
"""
StructureState = Literal[
    "breakout_attempt",
    "breakdown_attempt",
    "compression",
    "rising_structure",
    "falling_structure",
    "transition",
    "range",
    "unknown",
]
"""`StructureContext.state` 那句中文文案背后的**机器可读状态**。

`deterministic/assessments.py` 与 `signal_event_service.py` 一直是按这几个词在比对的；文案取代枚举
之后那些分支恒不成立（`breakout_validity` 因此永远是 `unclear`）。枚举回到唯一真源，文案由它派生。
"""
StructureRole = Literal["near", "mid", "major", "macro"]
"""多窗口结构的档位名；`technical_analysis_service` 的窗口→档位表也读这份词表。"""


class MarketSnapshotCandle(BaseModel):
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


FormingBarStructureBreach = Literal["above_resistance", "below_support", "none"]
FormingBarShockDirection = Literal["bullish", "bearish", "none"]


class FormingBarContext(BaseModel):
    """当前主周期未收盘形成中 K 线的只读盘中上下文（与已收盘主轨严格隔离）。"""

    model_config = ConfigDict(extra="forbid")

    open_time: datetime
    open: str
    high: str
    low: str
    live_price: str
    volume: str
    elapsed_pct: float | None = None
    intrabar_change_pct: str
    deviation_from_last_close_atr: str | None = None
    intrabar_range_atr: str | None = None
    breached_structure_edge: FormingBarStructureBreach = "none"
    shock_alert: bool = False
    shock_direction: FormingBarShockDirection = "none"
    shock_summary: str | None = None


class MarketAnalysisSnapshot(BaseModel):
    model_config = ConfigDict(extra="forbid")

    symbol: str
    timeframe: str
    candles: list[MarketSnapshotCandle]
    #: 主周期当前未收盘的形成中尾根（只读旁轨，绝不混入 `candles` 参与指标/结构计算）。
    forming_bar_candle: MarketSnapshotCandle | None = None
    #: 按下分析那一刻冻结的实时价（最新成交价）。取不到时是 None——不拿末根收盘价补位；
    #: 现价观察（方案现价复核、距现价读数）全部以它为基准，K 线计算保持已收盘基准。
    live_price: str | None = None
    #: `live_price` 的价格时刻（流事件或 REST 快照刷新那一刻），不是取数墙钟。
    live_price_at: datetime | None = None
    quote_volume_24h: str | None = None
    trade_count_24h: str | None = None
    price_change_pct_window: str | None = None
    volume_change_pct_window: str | None = None
    trade_count_change_pct_window: str | None = None


class SentimentStates(BaseModel):
    """四个衍生态的**判定值**：拥挤 / 持仓 / 杠杆 / 资金流。

    判定者是 Sentiment 角色的 LLM：网关只提供判定所需的原料（多空比、大户比、
    taker 比、与 OI 同窗口配对的价格变化），并在 `pop_normalizer` 做枚举校验与证据交叉核对。
    网关侧不持任何默认判定——原料不够时模型必须给 `"unknown"`，那是四态枚举里诚实的一档，
    不是网关硬编码的占位。
    """

    model_config = ConfigDict(extra="forbid")

    classified_by: Literal["Sentiment"] = "Sentiment"
    leverage_regime: LeverageRegime = "unknown"
    crowding_state: CrowdingState = "unknown"
    positioning_state: PositioningState = "unknown"
    flow_state: FlowState = "unknown"


class SpotPerpFlowContext(BaseModel):
    """同窗口公开现货 K 线与永续合约 K 线的主动成交与名义成交额对照。"""

    model_config = ConfigDict(extra="forbid")

    spot_available: bool = False
    timeframe: str | None = None
    window_bars: int | None = None
    spot_taker_buy_ratio: str | None = None
    perp_taker_buy_ratio: str | None = None
    taker_buy_spread: str | None = None
    spot_to_perp_volume_ratio: str | None = None
    flow_divergence_state: SpotPerpFlowState = "unavailable"


class DerivativeMarketContext(BaseModel):
    """One task-wide derivatives and sentiment context, not tied to a K-line timeframe."""

    model_config = ConfigDict(extra="forbid")

    symbol: str
    collected_at: datetime
    funding_observation_window: str = "recent_3_settlements"
    open_interest_observation_windows: dict[str, str] = Field(
        default_factory=lambda: {
            "5m": "latest_two_points",
            "1h": "latest_two_points",
            "4h": "latest_two_points",
        }
    )
    premium_observation_window: str = "1h_x_24"
    funding_rate: str | None = None
    funding_rate_previous: str | None = None
    funding_rate_24h_mean: str | None = None
    funding_rate_24h_change_bps: str | None = None
    funding_rate_change_bps: str | None = None
    open_interest: str | None = None
    open_interest_previous: str | None = None
    open_interest_change_pct: str | None = None
    open_interest_horizons: dict[str, str] = Field(default_factory=dict)
    #: 币本位合约张数（`sumOpenInterest`）及其窗口变化率：剥离价格涨跌对美元名义持仓的估值共线性，
    #: 供 `price_oi_interaction` 与 `leverage_regime` 四象限判定优先消费。
    coin_open_interest: str | None = None
    coin_open_interest_previous: str | None = None
    coin_open_interest_change_pct: str | None = None
    coin_open_interest_horizons: dict[str, str] = Field(default_factory=dict)
    #: 公开现货与永续同窗口订单流轻量对照；纯合约标的或网络不可达时 `spot_available=False`。
    spot_perp_context: SpotPerpFlowContext | None = None
    #: 与 `open_interest_horizons` 同窗口配对的价格变化（`price_change_5m` 那族）：
    #: 每个窗口取与 OI 统计同周期、同根数的两根价格 K 线算首尾变化。价格×持仓的四象限
    #: 判定（`LeverageRegime`）吃的就是这一对——没有配对价格，"OI 在涨"说明不了任何事。
    price_change_horizons: dict[str, str] = Field(default_factory=dict)
    global_long_short_ratio: str | None = None
    global_long_short_ratio_previous: str | None = None
    #: 全市场多空比的**自身秩分位**（0–100 整数字符串）：当前读数在该标的近 20 天 1h 分布
    #: 里的位置。四状态的拥挤/持仓判定吃它，绝对水位只作展示。
    global_long_short_ratio_window_percentile: str | None = None
    top_trader_long_short_account_ratio: str | None = None
    top_trader_long_short_position_ratio: str | None = None
    #: 大户仓位比的自身秩分位（同上口径）——持仓状态的定锚证据。
    top_trader_long_short_position_ratio_window_percentile: str | None = None
    #: taker 买卖比的 1h 周期读数与自身秩分位：资金流判定的证据（5m 那格只作当前读数）。
    taker_buy_sell_ratio_1h: str | None = None
    taker_buy_sell_ratio_1h_window_percentile: str | None = None
    taker_buy_sell_ratio: str | None = None
    mark_price: str | None = None
    index_price: str | None = None
    premium_index: str | None = None
    premium_index_24h_mean: str | None = None
    premium_index_24h_change_bps: str | None = None
    premium_index_trend: PremiumIndexTrend = "unavailable"
    global_long_short_ratio_change_pct: str | None = None
    taker_buy_sell_ratio_change_pct: str | None = None
    funding_window_mean: str | None = None
    open_interest_window_mean: str | None = None
    global_long_short_ratio_window_mean: str | None = None
    taker_buy_sell_ratio_window_mean: str | None = None
    sentiment_direction: SentimentDirection = "neutral"
    sentiment_direction_capped: bool = False
    #: 按该标的 1h 价格已实现波动率分位调整后的拥挤阈值；None = 没有价格窗口，未计算。
    crowding_high_pct: str | None = None
    crowding_low_pct: str | None = None
    realized_vol_percentile: str | None = None
    crowding_volatility_regime: CrowdingVolatilityRegime | None = None
    #: 确定性拥挤状态；报告装配时用它替换 LLM 的 `sentiment_states.crowding_state`。
    crowding_state: CrowdingState | None = None
    #: 拥挤与波动阈值判定口径（样本 ≥30 根走滚动自分位，短历史新币回退固定阈值）与样本量。
    crowding_basis: PercentileBasis | None = None
    crowding_sample_size: int | None = None
    sentiment_data_completeness: float | None = None
    sentiment_collection_status: SentimentCollectionStatus = "complete"
    sentiment_missing_sources: list[str] = Field(default_factory=list)
    sentiment_wait_ms: int | None = None
    sentiment_evidence: list[str] = Field(default_factory=list)
    sentiment_debug: dict[str, str] = Field(default_factory=dict)


class NumericIndicator(BaseModel):
    value: str | None
    previous: str | None
    direction: IndicatorDirection
    available: bool = True


def _missing_numeric_indicator() -> NumericIndicator:
    return NumericIndicator(value=None, previous=None, direction="flat", available=False)


class RangeZone(BaseModel):
    model_config = ConfigDict(extra="forbid")

    lower: str
    upper: str


PriceVsAverage = Literal["above", "below", "at", "unknown"]
"""价格在某条均线的哪一侧。**四值**：`unknown` 是"这条均线还没算出来"
（序列不足那一档的根数），而它与 `at`（贴着均线）是两件事——同一个仓里的 `RsiZone` /
`AdxStrength` / `StructureState` 都有这一档，这里缺它只是因为那时"算不出来"会伪造一个数。

EMA 与 SMA 共用这一份四值词表：说的是"价格在某条均线的哪一侧"，与均线内核无关。前端不镜像
这个字面量（`market-client.ts` 没有对应类型），它只出网关载荷里。"""


MaFanOrder = Literal["stacked_up", "stacked_down", "mixed", "unknown"]


class MaFan(BaseModel):
    """多周期均线簇排列与间距行为。

    `spread_atr` 是簇内均线（最高−最低）除以当期 ATR；`spread_change_atr` 是它与 20 根前的差，
    两个数都已按各自当下的 ATR 归一，所以差值是"ATR 倍数"的变化：正 = 发散，负 = 收敛。
    """

    model_config = ConfigDict(extra="forbid")

    order: MaFanOrder = "unknown"
    spread_atr: str | None = None
    spread_change_atr: str | None = None
    bars_since_cross: int | None = None
    available: bool = False


class IndicatorSpec(BaseModel):
    """单项指标的类型与参数快照（由「默认方案」预设或「跟随图表」画布实例同源产出）。"""

    model_config = ConfigDict(extra="forbid")

    type: IndicatorId
    params: list[int | float] = Field(default_factory=list)

    @model_validator(mode="after")
    def _validate_catalog_bounds(self) -> "IndicatorSpec":
        meta = _CATALOG_BY_ID.get(self.type)
        if meta is None:
            raise ValueError(f"Unknown indicator type: {self.type}")
        min_count = int(meta["min_params"])
        max_count = int(meta["max_params"])
        if len(self.params) < min_count or len(self.params) > max_count:
            raise ValueError(
                f"{self.type} expects {min_count}..{max_count} params, got {len(self.params)}"
            )
        float_slots = set(meta["float_slots"])
        max_float = (
            float(meta["max_float"])
            if meta["max_float"] is not None
            else float(MAX_INDICATOR_PARAM)
        )
        normalized: list[int | float] = []
        for idx, raw in enumerate(self.params):
            if (
                isinstance(raw, bool)
                or not isinstance(raw, (int, float))
                or not math.isfinite(float(raw))
            ):
                raise ValueError(f"{self.type} param[{idx}] must be a finite number")
            val = float(raw)
            if idx in float_slots:
                if val <= 0 or val > max_float:
                    raise ValueError(f"{self.type} param[{idx}] must be within (0, {max_float}]")
                normalized.append(int(val) if val.is_integer() else val)
            else:
                if val < 1 or val > MAX_INDICATOR_PARAM or not val.is_integer():
                    raise ValueError(
                        f"{self.type} param[{idx}] must be an integer within [1, {MAX_INDICATOR_PARAM}]"
                    )
                normalized.append(int(val))
        self.params = normalized
        return self


def format_indicator_spec(spec: IndicatorSpec) -> str:
    """将指标规格渲染为跨端统一短名（如 `EMA(20,50,144,169,200)`、`PVT`）。"""
    meta = _CATALOG_BY_ID[spec.type]
    base = str(meta["label"])
    if not spec.params:
        return base
    joined = ",".join(
        str(int(param)) if isinstance(param, float) and param.is_integer() else str(param)
        for param in spec.params
    )
    return f"{base}({joined})"


PRESET_INDICATOR_SPECS: Final[tuple[IndicatorSpec, ...]] = tuple(
    IndicatorSpec.model_validate(entry) for entry in SHARED_CONSTANTS["indicators"]["preset"]
)

_PRESET_IDS: Final[tuple[IndicatorPresetId, ...]] = (
    "balanced",
    "trend_breakout",
    "range_reversion",
    "orderflow_pa",
)

PRESET_SPECS_BY_ID: Final[dict[IndicatorPresetId, tuple[IndicatorSpec, ...]]] = {
    preset_id: tuple(
        IndicatorSpec.model_validate(entry)
        for entry in SHARED_CONSTANTS["indicators"]["presets"][preset_id]
    )
    for preset_id in _PRESET_IDS
}


def resolve_preset_indicator_specs(
    preset_id: IndicatorPresetId = "balanced",
) -> tuple[IndicatorSpec, ...]:
    """按流派预设 ID 返回正交指标规格元组（未命中时回落 `balanced`）。"""
    return PRESET_SPECS_BY_ID.get(preset_id, PRESET_INDICATOR_SPECS)


class IndicatorLineReading(BaseModel):
    """单个指标内部的一条输出序列读数（带前值、近 5 根斜率、20 根自分位与相对现价位置）。"""

    model_config = ConfigDict(extra="forbid")

    name: str
    value: str | None = None
    previous: str | None = None
    direction: IndicatorDirection = "flat"
    slope_5b: str | None = None
    percentile_20b: int | None = None
    price_vs_line: PriceVsAverage | None = None
    distance_pct: str | None = None
    available: bool = True


class IndicatorReading(BaseModel):
    """一项激活指标的完整结构化读数。"""

    model_config = ConfigDict(extra="forbid")

    type: IndicatorId
    params: list[int | float] = Field(default_factory=list)
    label: str
    group: IndicatorGroup
    pane: IndicatorPane
    available: bool = True
    warmup_bars: int = 0
    bias: IndicatorBias = "unknown"
    state: str = "unknown"
    summary: str = ""
    bars_since_event: int | None = None
    lines: list[IndicatorLineReading] = Field(default_factory=list)
    fan: MaFan | None = None
    bandwidth_state: BollingerBandwidthState | None = None
    squeeze_on: bool | None = None
    adx_strength_state: AdxStrength | None = None
    rsi_zone_state: RsiZone | None = None
    rsi_regime: RsiRegime | None = None
    macd_zero_axis: MacdZeroAxis | None = None
    macd_cross_signal: MacdCrossSignal | None = None
    macd_histogram_state: MacdHistogramState | None = None
    extra: dict[str, str | int | float | bool | None] = Field(default_factory=dict)

    def line(self, name: str) -> IndicatorLineReading | None:
        return next((item for item in self.lines if item.name == name), None)


class StructureContext(BaseModel):
    state: str
    state_code: StructureState = "unknown"
    """`state` 那句文案背后的状态；`breakout_validity` 与压缩判据读的是这个，不是文案。"""

    swing_window: int | None = None
    """这条结构判定实际使用的摆动半宽；旧载荷没有这一格。"""

    poc_wall_price: str | None = None
    """全窗量分布存在显著集中筹码峰（≥ 2.2 倍非零桶均量）时的 POC 摩擦位；分布平坦或旧载荷为 None。"""

    support_zone: RangeZone
    resistance_zone: RangeZone


SwingLabel = Literal["HH", "HL", "LH", "LL"]
"""摆动点相对**同向前一个**极值的标签：HH 更高的高点 / LH 更低的高点 /
HL 更高的低点 / LL 更低的低点。

两个 `None` 的含义在注解里分开说：该方向第一个点（没有前值）与相邻等高（平台既不是更高也不是
更低）都给 `None`；非 near 窗口的摆动点本来就不标注，也给 `None`。"""


class SwingPoint(BaseModel):
    model_config = ConfigDict(extra="forbid")

    price: str
    index_offset: int
    label: SwingLabel | None = None


class MultiWindowStructure(BaseModel):
    model_config = ConfigDict(extra="forbid")

    window: int
    role: StructureRole
    support_zone: RangeZone
    resistance_zone: RangeZone
    range_position_pct: str
    atr: str | None = None
    #: ATR 缺席时**不给**：它是止损距离的基准，编一个数会让 buffer→止损→盈亏比→
    #: 评级一路建立在假数上；缺席 = 该档给不出"刚破就要认错"的距离，方案据此退 watch。
    volatility_buffer: str | None = None
    breakout_state: str
    swing_highs: list[SwingPoint] = Field(default_factory=list)
    swing_lows: list[SwingPoint] = Field(default_factory=list)


@dataclass(frozen=True)
class TechnicalInput:
    """一项技术输入**装在哪**。

    `section` 对应提示词层名：`technical_appendix` 为技术附录层，`market_facts` 为市场事实层。
    """

    key: str
    section: str


TECHNICAL_INPUTS: Final[tuple[TechnicalInput, ...]] = tuple(
    TechnicalInput(entry["key"], entry["section"]) for entry in SHARED_CONSTANTS["technical_inputs"]
)
"""技术输入的清单与装载位置（来自 `contracts/shared_constants.json`）。"""

TECHNICAL_APPENDIX_KEYS: Final[tuple[str, ...]] = tuple(
    item.key for item in TECHNICAL_INPUTS if item.section == "technical_appendix"
)
"""技术附录层的子块键，**顺序即渲染顺序**（由 `TECHNICAL_INPUTS` 派生）。"""


CandleSignalName = Literal[
    "inside_bar",
    "outside_bar",
    "long_upper_wick",
    "long_lower_wick",
    "close_near_high",
    "close_near_low",
    "bullish_engulfing",
    "bearish_engulfing",
    "doji",
]
"""末根形态的名字。清单住在这儿：网关产出、前端镜像、门禁逐值比对的都必须是**同一份**词表，
而 `TechnicalAnalysisService._candle_signals` 是它唯一的生产者。"""


class CandleSignal(BaseModel):
    name: CandleSignalName
    active: bool


CandleSignalDirection = Literal["up", "down", "none"]

CANDLE_SIGNAL_DIRECTIONS: Final[dict[CandleSignalName, CandleSignalDirection]] = {
    "inside_bar": "none",
    "outside_bar": "none",
    "long_upper_wick": "none",
    "long_lower_wick": "none",
    "close_near_high": "none",
    "close_near_low": "none",
    "bullish_engulfing": "up",
    "bearish_engulfing": "down",
    "doji": "none",
}
"""形态名字里**唯一自带的**方向：只有两个吞没（名字里就写着 bullish / bearish）。

其余一律 `none`，这是刻意的：`long_upper_wick` 读作"偏空"、`close_near_low` 读作"偏弱"都是
**解释**，不是这条判据说过的事——本项目不给自己没写过的结论再立一份真源（同一条线）。
需要方向的场合，去看客观背景里那条结构自己的位置与状态，而不是把解释塞进词表。

整表按键穷举：加一个名字而不写它的方向，`mypy` 就直接红，不会等到报告里少一格。
"""


class DivergenceReading(BaseModel):
    """一条价格—指标背离读数：两个同类摆动极值之间的相对关系。

    两端是**怎么配上的**写在 `pairing_mode` 里，因为两种口径能给出不同的结论：
    `adjacent`（紧邻）只比交替链上相邻的同类极值，`nearest_match`（就近匹配）向前找最近的
    一个满足反向的同类极值——后者更贴近主观读图（"这一波高点比上一波高、动能却更低"），
    也更容易在震荡里多报。报告要说得清是哪一种在说话。
    """

    model_config = ConfigDict(extra="forbid")

    kind: DivergenceKind
    indicator: str
    pairing_mode: "DivergencePairingMode" = "adjacent"

    @field_validator("indicator")
    @classmethod
    def _validate_indicator_name(cls, value: str) -> str:
        stripped = value.strip()
        if not stripped:
            raise ValueError("divergence indicator must not be empty")
        return stripped

    swing_window: int
    """这两端是按哪个摆动窗口被认出来的。它写在读数里而不是靠读者记住：分析层的宽度与
    检测层被用户调过的窗口可以不是同一个，不写出来就会有人以为它们同源。"""

    left_index: int
    right_index: int
    left_time: datetime
    right_time: datetime
    left_price: str
    right_price: str
    left_indicator: str
    right_indicator: str
    bars_since_right: int = 0
    """右端距最后一根多少根。**它与读数本身同等重要**：一条结束在 35 根之前的顶背离与
    一条结束在上一根的顶背离会被读成同一件事，而它们对"当下该怎么做"的含义完全不同。
    实测里 17 条读数按旧顺序（从旧到新）铺开，最近一条就在末尾——读者很难注意到时间。"""

    span_bars: int = 0
    """两端相隔多少根。`bars_since_right` 只量右端：一条右端在上一根、左端在 500 根前的
    读数，右端很新但比较基准很老；不把跨度说出来，读者容易把它当成"刚发生的背离"。
    由 `left_index`/`right_index` 在构造时派生，调用方给的数一律被覆盖，不存两份真源。"""

    @model_validator(mode="after")
    def _derive_span_bars(self) -> "DivergenceReading":
        self.span_bars = self.right_index - self.left_index
        return self


class TechnicalFacts(BaseModel):
    model_config = ConfigDict(extra="forbid")

    symbol: str
    timeframe: str
    generated_at: datetime
    indicator_mode: IndicatorMode = "preset"
    price: str
    atr: NumericIndicator
    atr_pct: NumericIndicator = Field(default_factory=_missing_numeric_indicator)
    structure_context: StructureContext
    multi_window_structure: list[MultiWindowStructure] = Field(default_factory=list)
    indicator_readings: list[IndicatorReading] = Field(default_factory=list)
    divergence_readings: list[DivergenceReading] = Field(default_factory=list)
    """价格—指标背离读数。**空列表 = 算了但没测到**——与 `unknown` 不是一回事：
    后者是数据不足，这里两端都有值、只是不构成背离。"""
    candle_signals: list[CandleSignal] = Field(default_factory=list)

    def find_reading(self, indicator_type: IndicatorId) -> IndicatorReading | None:
        return next((item for item in self.indicator_readings if item.type == indicator_type), None)


#: 默认方案 EMA 最长周期（`EMA(20, 50, 144, 169, 200)`）。
LONGEST_EMA_LOOKBACK_BARS: Final = 200

#: EMA 首值由前 period 根均值播种，乘 3 让播种期偏差衰减到可忽略；前后端预热同源。
WARMUP_CONVERGENCE_MULTIPLIER: Final = 3

#: 默认分析窗口根数（200 × 3 = 600）；当跟随图表携带更长周期均线时由取数层按规格动态扩容。
REQUIRED_ANALYSIS_BARS: Final = LONGEST_EMA_LOOKBACK_BARS * WARMUP_CONVERGENCE_MULTIPLIER
