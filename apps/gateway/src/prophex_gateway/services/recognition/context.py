"""确定性图表识别上下文与几何原语。

所有检测器共享同一份已收盘 K 线切片、ATR(14) 序列、交替摆动极值链与价格格式化器，
确保不在盘中未收盘尾根上产生闪烁信号，且输出的画布草案全部满足正有限价格校验。
"""

from __future__ import annotations

import hashlib
import math
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from datetime import timezone
from decimal import Decimal, InvalidOperation
from typing import Final

from prophex_gateway._utils import safe_float
from prophex_gateway.contracts.generated import (
    ChartAssetKind,
    DirectionalBias,
    OutputLanguage,
    PriceScale,
    RecognitionCategory,
    RecognitionScale,
    RecognitionState,
)
from prophex_gateway.localization import localize_pair
from prophex_gateway.models.chart_objects import (
    ChartAnchor,
    ChartAssetPayload,
)
from prophex_gateway.models.recognition import RecognitionItem
from prophex_gateway.models.technical import IndicatorSpec, MarketSnapshotCandle
from prophex_gateway.services.infra.coverage import last_closed_epoch
from prophex_gateway.services.infra.number_format import format_adaptive_number
from prophex_gateway.services.infra.pivots import Pivot, alternating_chain
from prophex_gateway.services.infra.price_metrics import reference_range
from prophex_gateway.services.market.market_levels import (
    LevelReadout,
    VolumeProfileZones,
    volume_buckets,
    volume_profile_levels,
    volume_profile_zones,
)
from prophex_gateway.services.technical.indicator_semantics import evaluate_indicators
from prophex_gateway.services.technical.indicators import _atr
from prophex_gateway.services.technical.swing_window import (
    DEFAULT_WINDOW,
    window_for_timeframe,
)

MAX_SCAN_BARS: Final = 260
MIN_STANDARD_BARS: Final = 30
MIN_MACRO_BARS: Final = 45
MACRO_BASE_WINDOW: Final = 8


@dataclass(frozen=True)
class KeyLevelZone:
    """供关键位 K 线信号与跨维共振比对使用的客观价格带。"""

    price: float
    label_zh: str
    label_en: str
    category: RecognitionCategory
    family: str
    direction: DirectionalBias


@dataclass
class CandidateItem:
    """检测器内部候选结构（去重、共振合成与语言定稿前）。"""

    item_id: str
    category: RecognitionCategory
    family: str
    direction: DirectionalBias
    state: RecognitionState
    title_zh: str
    title_en: str
    freshness_zh: str
    freshness_en: str
    evidence_zh: str
    evidence_en: str
    bars_ago: int
    score: float
    start_idx: int
    end_idx: int
    reference_price: float | None
    preview_draft: ChartAssetPayload
    adopt_draft: ChartAssetPayload
    confluence_zh: str | None = None
    confluence_en: str | None = None

    def to_model(self, ctx: RecognitionContext) -> RecognitionItem:
        ref_str = ctx.fmt_price(self.reference_price) if self.reference_price is not None else None
        return RecognitionItem(
            item_id=self.item_id,
            category=self.category,
            family=self.family,
            direction=self.direction,
            state=self.state,
            title=localize_pair(self.title_zh, self.title_en, ctx.language) or self.title_zh,
            freshness_label=localize_pair(self.freshness_zh, self.freshness_en, ctx.language)
            or self.freshness_zh,
            evidence=localize_pair(self.evidence_zh, self.evidence_en, ctx.language)
            or self.evidence_zh,
            confluence_note=localize_pair(self.confluence_zh, self.confluence_en, ctx.language),
            bars_ago=self.bars_ago,
            score=round(self.score, 2),
            focus_start_time=ctx.candles[self.start_idx].ts,
            focus_end_time=ctx.candles[self.end_idx].ts,
            reference_price=ref_str,
            preview_draft=self.preview_draft,
            adopt_draft=self.adopt_draft,
        )


@dataclass(frozen=True)
class RecognitionContext:
    symbol: str
    timeframe: str
    scale: RecognitionScale
    language: OutputLanguage
    candles: tuple[MarketSnapshotCandle, ...]
    opens: tuple[float, ...]
    highs: tuple[float, ...]
    lows: tuple[float, ...]
    closes: tuple[float, ...]
    volumes: tuple[float, ...]
    taker_buys: tuple[float | None, ...]
    atr_series: tuple[float | None, ...]
    latest_atr: float
    swing_window: int
    chain: tuple[Pivot, ...]
    price_digits: int
    price_scale: PriceScale = "linear"
    _div_cache: dict[str, Mapping[str, Sequence[float | None]]] = field(
        default_factory=dict, repr=False, compare=False, hash=False
    )
    _vpvr_cache: list[tuple[float, VolumeProfileZones, list[LevelReadout]]] = field(
        default_factory=list, repr=False, compare=False, hash=False
    )

    def divergence_series(
        self, specs: Sequence[IndicatorSpec]
    ) -> Mapping[str, Sequence[float | None]]:
        """同一次扫描内共享指标背离序列计算结果，避免常规与隐性背离重复跑 `evaluate_indicators`。"""
        key = "|".join(f"{s.type}:{','.join(str(p) for p in s.params)}" for s in specs)
        cached = self._div_cache.get(key)
        if cached is not None:
            return cached
        _, div_series = evaluate_indicators(
            specs,
            opens=list(self.opens),
            highs=list(self.highs),
            lows=list(self.lows),
            closes=list(self.closes),
            volumes=list(self.volumes),
            taker_buy_volumes=list(self.taker_buys),
            atr_series=list(self.atr_series),
        )
        self._div_cache[key] = div_series
        return div_series

    def volume_profile_snapshot(
        self,
    ) -> tuple[float, VolumeProfileZones, list[LevelReadout]]:
        """同一次扫描内共享单次分桶的 VPVR 区域与价值区读数。"""
        if self._vpvr_cache:
            return self._vpvr_cache[0]
        ref_rng = reference_range(self.candles)
        buckets = volume_buckets(self.candles, ref_rng)
        vp_zones = volume_profile_zones(self.candles, ref_rng, precomputed_buckets=buckets)
        vp_levels = volume_profile_levels(self.candles, ref_rng, precomputed_buckets=buckets)
        result = (ref_rng, vp_zones, vp_levels)
        self._vpvr_cache.append(result)
        return result

    @property
    def last_idx(self) -> int:
        return len(self.candles) - 1

    @property
    def last_close(self) -> float:
        return self.closes[-1]

    def atr_at(self, index: int) -> float:
        if 0 <= index < len(self.atr_series):
            val = self.atr_series[index]
            if val is not None and math.isfinite(val) and val > 0:
                return val
        return self.latest_atr

    def fmt_price(self, value: float) -> str:
        safe = max(value, 1e-8)
        formatted = format_adaptive_number(safe, min_digits=self.price_digits)
        if formatted is None:
            return "0.0001"
        try:
            dec = Decimal(formatted)
            if dec <= 0:
                return "0.0001"
        except InvalidOperation:
            return f"{safe:.4f}"
        return formatted

    def anchor(self, index: int, price: float) -> ChartAnchor:
        clamped = max(0, min(self.last_idx, index))
        return ChartAnchor(
            time=self.candles[clamped].ts,
            price=self.fmt_price(price),
        )

    def draft(
        self,
        kind: ChartAssetKind,
        anchors: list[ChartAnchor],
        note_zh: str,
        note_en: str,
    ) -> ChartAssetPayload:
        note = localize_pair(note_zh, note_en, self.language) or note_zh
        return ChartAssetPayload(
            kind=kind,
            anchors=anchors,
            style={},
            note=note[:2000],
            visibility_mode="all",
            visibility_timeframes=[],
        )


def _infer_price_digits(candles: Sequence[MarketSnapshotCandle]) -> int:
    sample = candles[-min(len(candles), 40) :]
    max_decimals = 2
    for candle in sample:
        for raw in (candle.close, candle.high, candle.low):
            if "." in raw:
                decimals = len(raw.rstrip("0").split(".", 1)[1])
                max_decimals = max(max_decimals, min(8, decimals))
    return max_decimals


def filter_closed_candles(
    candles: Sequence[MarketSnapshotCandle],
    *,
    timeframe: str,
    now_ms: int | None,
) -> list[MarketSnapshotCandle]:
    """剥离盘中尚未收盘的尾根 K 线，并限制最大扫描窗口长度。"""
    if not candles:
        return []
    if now_ms is None:
        closed = list(candles)
    else:
        cutoff_ms = last_closed_epoch(now_ms, timeframe)
        closed = []
        for candle in candles:
            ts = candle.ts if candle.ts.tzinfo else candle.ts.replace(tzinfo=timezone.utc)
            epoch_ms = int(ts.timestamp() * 1000)
            if epoch_ms <= cutoff_ms:
                closed.append(candle)
    valid: list[MarketSnapshotCandle] = []
    for candle in closed[-MAX_SCAN_BARS:]:
        o_val = safe_float(candle.open)
        h_val = safe_float(candle.high)
        l_val = safe_float(candle.low)
        c_val = safe_float(candle.close)
        v_val = safe_float(candle.volume)
        if (
            o_val is None
            or h_val is None
            or l_val is None
            or c_val is None
            or v_val is None
            or not (
                math.isfinite(o_val)
                and math.isfinite(h_val)
                and math.isfinite(l_val)
                and math.isfinite(c_val)
                and math.isfinite(v_val)
            )
            or o_val <= 0
            or h_val <= 0
            or l_val <= 0
            or c_val <= 0
        ):
            continue
        valid.append(candle)
    return valid


def build_recognition_context(
    *,
    symbol: str,
    timeframe: str,
    scale: RecognitionScale,
    language: OutputLanguage,
    closed_candles: Sequence[MarketSnapshotCandle],
    price_scale: PriceScale = "linear",
) -> RecognitionContext:
    opens = [float(c.open) for c in closed_candles]
    highs = [float(c.high) for c in closed_candles]
    lows = [float(c.low) for c in closed_candles]
    closes = [float(c.close) for c in closed_candles]
    volumes = [float(c.volume) for c in closed_candles]
    taker_buys = [safe_float(c.taker_buy_base_volume) for c in closed_candles]

    atr_list = _atr(highs, lows, closes, 14)
    non_null_atrs = [val for val in atr_list if val is not None and math.isfinite(val) and val > 0]
    fallback_atr = sum(h - low_v for h, low_v in zip(highs[-14:], lows[-14:], strict=True)) / max(
        1, len(highs[-14:])
    )
    latest_atr = non_null_atrs[-1] if non_null_atrs else fallback_atr

    base_win = DEFAULT_WINDOW if scale == "standard" else MACRO_BASE_WINDOW
    swing_win = window_for_timeframe(base_win, timeframe)
    chain = alternating_chain(
        highs,
        lows,
        window=swing_win,
        valid_indices=range(len(closed_candles)),
    )
    digits = _infer_price_digits(closed_candles)

    return RecognitionContext(
        symbol=symbol,
        timeframe=timeframe,
        scale=scale,
        language=language,
        candles=tuple(closed_candles),
        opens=tuple(opens),
        highs=tuple(highs),
        lows=tuple(lows),
        closes=tuple(closes),
        volumes=tuple(volumes),
        taker_buys=tuple(taker_buys),
        atr_series=tuple(atr_list),
        latest_atr=latest_atr,
        swing_window=swing_win,
        chain=chain,
        price_digits=digits,
        price_scale=price_scale,
    )


def stable_item_id(family: str, direction: str, anchors: Sequence[ChartAnchor]) -> str:
    parts = [family, direction]
    for anchor in anchors:
        t_part = anchor.time.isoformat() if anchor.time else ""
        parts.append(f"{t_part}@{anchor.price or ''}")
    digest = hashlib.sha1("|".join(parts).encode("utf-8")).hexdigest()[:12]
    return f"rec_{family}_{digest}"


def pct_distance_str(target: float, current: float) -> str:
    if current <= 0:
        return "0.00%"
    pct = (target - current) / current * 100.0
    return f"{pct:+.2f}%"


def freshness_labels(state: RecognitionState, bars_ago: int) -> tuple[str, str]:
    if state == "testing":
        return "逼近测试", "Testing level"
    if state == "forming_prz":
        return "投影 · 逼近反转区", "Projected PRZ"
    if state == "retest":
        return (
            "突破回踩中" if bars_ago == 0 else f"突破回踩 · {bars_ago} 根前",
            "Breakout retest" if bars_ago == 0 else f"Retest · {bars_ago}b ago",
        )
    if state == "breakout":
        if bars_ago == 0:
            return "最新收盘突破", "Fresh breakout"
        return f"刚突破 · {bars_ago} 根前", f"Breakout · {bars_ago}b ago"
    if bars_ago == 0:
        return "当前生效", "Active"
    return f"{bars_ago} 根前确认", f"{bars_ago}b ago"
