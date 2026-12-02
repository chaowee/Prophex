"""成交量分布（POC 筹码峰、70% 价值区带 VAH–VAL、高量带 HVN）与波段极值锚定 VWAP 检测器。"""

from __future__ import annotations

import math
import re

from prophex_gateway.models.chart_objects import ChartAnchor
from prophex_gateway.models.recognition import RecognitionDirection, RecognitionState
from prophex_gateway.services.infra.price_metrics import reference_range
from prophex_gateway.services.market.market_levels import (
    volume_profile_levels,
    volume_profile_zones,
)
from prophex_gateway.services.recognition.context import (
    CandidateItem,
    KeyLevelZone,
    RecognitionContext,
    freshness_labels,
    pct_distance_str,
    stable_item_id,
)

_RANGE_SPLIT_RE = re.compile(r"\s*(?:–|—|-(?=\s*\d)|\.\.|~)\s*")
_POS_NUM_RE = re.compile(r"(\d+(?:\.\d+)?|\.\d+)")


def detect_volume_and_vwap_structures(
    ctx: RecognitionContext,
) -> tuple[list[CandidateItem], list[KeyLevelZone]]:
    """统一扫描筹码峰 POC、CME 70% 价值区带（VAH–VAL）、高量带 HVN 与波段极值锚定 VWAP。"""
    items: list[CandidateItem] = []
    zones: list[KeyLevelZone] = []

    vp_items, vp_zones = _detect_volume_profile_nodes(ctx)
    items.extend(vp_items)
    zones.extend(vp_zones)

    vwap_items, vwap_zones = _detect_swing_anchored_vwap(ctx)
    items.extend(vwap_items)
    zones.extend(vwap_zones)
    return items, zones


def _parse_price_pair(raw: str) -> tuple[float, float] | None:
    """解析 `low-high` 或 `low–high` 区间；避免把无空格连字符误读成负号。"""
    parts = [part for part in _RANGE_SPLIT_RE.split(raw.strip()) if part]
    if len(parts) >= 2:
        first = _POS_NUM_RE.search(parts[0])
        second = _POS_NUM_RE.search(parts[1])
        if first is not None and second is not None:
            v1, v2 = float(first.group(1)), float(second.group(1))
            if math.isfinite(v1) and math.isfinite(v2) and v1 > 0 and v2 > 0:
                low, high = min(v1, v2), max(v1, v2)
                return (low, high) if high > low else None
    nums = [float(m) for m in _POS_NUM_RE.findall(raw)]
    valid = [n for n in nums if math.isfinite(n) and n > 0]
    if len(valid) < 2:
        return None
    low, high = min(valid[0], valid[1]), max(valid[0], valid[1])
    return (low, high) if high > low else None


def _detect_volume_profile_nodes(
    ctx: RecognitionContext,
) -> tuple[list[CandidateItem], list[KeyLevelZone]]:
    atr = ctx.latest_atr
    last_idx = ctx.last_idx
    if atr <= 0 or len(ctx.candles) < 24:
        return [], []

    ref_rng = reference_range(ctx.candles)
    vp = volume_profile_zones(ctx.candles, ref_rng)
    items: list[CandidateItem] = []
    zones: list[KeyLevelZone] = []

    if vp.poc_wall_price:
        try:
            poc_val = float(vp.poc_wall_price)
        except ValueError:
            poc_val = 0.0
        if poc_val > 0 and abs(ctx.last_close - poc_val) <= 4.5 * atr:
            above_now = ctx.last_close >= poc_val
            dist_atr = abs(ctx.last_close - poc_val) / atr
            state: RecognitionState = "testing" if dist_atr <= 0.55 else "active"
            direction: RecognitionDirection = "bullish" if above_now else "bearish"
            fresh_zh, fresh_en = freshness_labels(state, 0)
            poc_str = ctx.fmt_price(poc_val)
            dist_str = pct_distance_str(poc_val, ctx.last_close)

            title_zh = "突出筹码峰（POC 承接位）" if above_now else "突出筹码峰（POC 压制位）"
            title_en = (
                "Prominent Volume POC (Support)"
                if above_now
                else "Prominent Volume POC (Resistance)"
            )
            evidence_zh = f"全窗最大成交密集轴心 {poc_str} · 距现价 {dist_str}"
            evidence_en = f"Peak volume node {poc_str} ({dist_str} from close)"

            anchors = [ctx.anchor(max(0, last_idx - 80), poc_val)]
            id_anchors = [ChartAnchor(price=poc_str)]
            draft = ctx.draft(
                "horizontal_line",
                anchors,
                f"[{ctx.timeframe} 识别] {title_zh} {poc_str}",
                f"[{ctx.timeframe}] {title_en} {poc_str}",
            )
            items.append(
                CandidateItem(
                    item_id=stable_item_id("volume_poc", direction, id_anchors),
                    category="sr_fib",
                    family="volume_poc",
                    direction=direction,
                    state=state,
                    title_zh=title_zh,
                    title_en=title_en,
                    freshness_zh=fresh_zh,
                    freshness_en=fresh_en,
                    evidence_zh=evidence_zh,
                    evidence_en=evidence_en,
                    bars_ago=0,
                    score=60.0 + (14.0 if state == "testing" else max(0.0, 8.0 - dist_atr * 2.0)),
                    start_idx=0,
                    end_idx=last_idx,
                    reference_price=poc_val,
                    preview_draft=draft,
                    adopt_draft=draft,
                )
            )
            zones.append(
                KeyLevelZone(
                    price=poc_val,
                    label_zh=f"POC 筹码峰 {poc_str}",
                    label_en=f"Volume POC {poc_str}",
                    category="sr_fib",
                    family="volume_poc",
                    direction=direction,
                )
            )

    va_item, va_zones = _detect_value_area_band(ctx, ref_rng)
    if va_item is not None:
        items.append(va_item)
        zones.extend(va_zones)

    for cluster in vp.high_volume_clusters[:1]:
        raw_range = str(cluster.get("range") or "")
        share_raw = cluster.get("share_pct")
        share_pct = (
            float(share_raw)
            if isinstance(share_raw, (int, float)) and not isinstance(share_raw, bool)
            else 0.0
        )
        bounds = _parse_price_pair(raw_range)
        if bounds is None or share_pct < 14.0:
            continue
        low_b, high_b = bounds
        mid_b = (low_b + high_b) / 2.0
        if abs(ctx.last_close - mid_b) > 4.5 * atr:
            continue
        if ctx.last_close > high_b:
            hvn_dir: RecognitionDirection = "bullish"
            hvn_state: RecognitionState = (
                "testing" if (ctx.last_close - high_b) <= 0.45 * atr else "active"
            )
            hvn_zh = "高量筹码承接带（HVN）"
            hvn_en = "High-Volume Support Band (HVN)"
        elif ctx.last_close < low_b:
            hvn_dir = "bearish"
            hvn_state = "testing" if (low_b - ctx.last_close) <= 0.45 * atr else "active"
            hvn_zh = "高量筹码压制带（HVN）"
            hvn_en = "High-Volume Resistance Band (HVN)"
        else:
            hvn_dir = "neutral"
            hvn_state = "testing"
            hvn_zh = "高量筹码换手密集带（HVN）"
            hvn_en = "Active High-Volume Node Band (HVN)"

        lo_str, hi_str = ctx.fmt_price(low_b), ctx.fmt_price(high_b)
        fresh_zh, fresh_en = freshness_labels(hvn_state, 0)
        evidence_zh = f"区间 {lo_str}–{hi_str} · 汇集全窗 {share_pct:.1f}% 成交量"
        evidence_en = f"Band {lo_str}–{hi_str} · {share_pct:.1f}% of window volume"
        anchors = [ctx.anchor(max(0, last_idx - 60), high_b), ctx.anchor(last_idx, low_b)]
        id_anchors = [ChartAnchor(price=hi_str), ChartAnchor(price=lo_str)]
        draft = ctx.draft(
            "rectangle",
            anchors,
            f"[{ctx.timeframe} 识别] {hvn_zh} {lo_str}–{hi_str}",
            f"[{ctx.timeframe}] {hvn_en} {lo_str}–{hi_str}",
        )
        items.append(
            CandidateItem(
                item_id=stable_item_id("volume_hvn", hvn_dir, id_anchors),
                category="sr_fib",
                family="volume_hvn",
                direction=hvn_dir,
                state=hvn_state,
                title_zh=hvn_zh,
                title_en=hvn_en,
                freshness_zh=fresh_zh,
                freshness_en=fresh_en,
                evidence_zh=evidence_zh,
                evidence_en=evidence_en,
                bars_ago=0,
                score=53.0
                + min(share_pct, 35.0) * 0.35
                + (10.0 if hvn_state == "testing" else 0.0),
                start_idx=max(0, last_idx - 60),
                end_idx=last_idx,
                reference_price=mid_b,
                preview_draft=draft,
                adopt_draft=draft,
            )
        )
        zones.append(
            KeyLevelZone(
                price=mid_b,
                label_zh=f"高量筹码带 {lo_str}–{hi_str}",
                label_en=f"HVN band {lo_str}–{hi_str}",
                category="sr_fib",
                family="volume_hvn",
                direction=hvn_dir,
            )
        )

    return items, zones


def _detect_value_area_band(
    ctx: RecognitionContext,
    ref_rng: float,
) -> tuple[CandidateItem | None, list[KeyLevelZone]]:
    levels = volume_profile_levels(ctx.candles, ref_rng)
    vah_entry = next((item for item in levels if item.kind == "vah"), None)
    val_entry = next((item for item in levels if item.kind == "val"), None)
    if vah_entry is None or val_entry is None:
        return None, []
    try:
        vah = float(vah_entry.price)
        val = float(val_entry.price)
    except ValueError:
        return None, []
    atr = ctx.latest_atr
    if not (math.isfinite(vah) and math.isfinite(val)) or vah <= val or val <= 0 or atr <= 0:
        return None, []

    nearest_edge = vah if abs(ctx.last_close - vah) <= abs(ctx.last_close - val) else val
    if abs(ctx.last_close - nearest_edge) > 4.5 * atr and not (val <= ctx.last_close <= vah):
        return None, []

    pct_val = round((vah_entry.value_area_pct or 0.70) * 100)
    vah_str, val_str = ctx.fmt_price(vah), ctx.fmt_price(val)
    edge_dist_atr = min(abs(ctx.last_close - vah), abs(ctx.last_close - val)) / atr

    if ctx.last_close > vah:
        va_dir: RecognitionDirection = "bullish"
        va_state: RecognitionState = "testing" if (ctx.last_close - vah) <= 0.45 * atr else "active"
        title_zh = "筹码价值区上沿承接带（VAH–VAL）"
        title_en = "Volume Value Area Band (Above VAH)"
        ref_price = vah
    elif ctx.last_close < val:
        va_dir = "bearish"
        va_state = "testing" if (val - ctx.last_close) <= 0.45 * atr else "active"
        title_zh = "筹码价值区下沿压制带（VAH–VAL）"
        title_en = "Volume Value Area Band (Below VAL)"
        ref_price = val
    else:
        va_dir = "neutral"
        va_state = "testing" if edge_dist_atr <= 0.45 else "active"
        title_zh = "筹码 70% 价值区平衡带（VAH–VAL）"
        title_en = "70% Volume Value Area Band (VAH–VAL)"
        ref_price = nearest_edge

    last_idx = ctx.last_idx
    fresh_zh, fresh_en = freshness_labels(va_state, 0)
    evidence_zh = f"VAL {val_str} – VAH {vah_str} · 覆盖窗口 {pct_val}% 成交量"
    evidence_en = f"VAL {val_str} – VAH {vah_str} · {pct_val}% of window volume"
    anchors = [ctx.anchor(max(0, last_idx - 80), vah), ctx.anchor(last_idx, val)]
    id_anchors = [ChartAnchor(price=vah_str), ChartAnchor(price=val_str)]
    draft = ctx.draft(
        "rectangle",
        anchors,
        f"[{ctx.timeframe} 识别] {title_zh} {val_str}–{vah_str}",
        f"[{ctx.timeframe}] {title_en} {val_str}–{vah_str}",
    )
    cand = CandidateItem(
        item_id=stable_item_id("volume_value_area", va_dir, id_anchors),
        category="sr_fib",
        family="volume_value_area",
        direction=va_dir,
        state=va_state,
        title_zh=title_zh,
        title_en=title_en,
        freshness_zh=fresh_zh,
        freshness_en=fresh_en,
        evidence_zh=evidence_zh,
        evidence_en=evidence_en,
        bars_ago=0,
        score=55.0 + (10.0 if va_state == "testing" else max(0.0, 6.0 - edge_dist_atr * 1.5)),
        start_idx=max(0, last_idx - 80),
        end_idx=last_idx,
        reference_price=ref_price,
        preview_draft=draft,
        adopt_draft=draft,
    )
    zones = [
        KeyLevelZone(
            price=vah,
            label_zh=f"价值区上沿 VAH {vah_str}",
            label_en=f"Value Area High {vah_str}",
            category="sr_fib",
            family="volume_value_area",
            direction="bearish" if ctx.last_close <= vah else "bullish",
        ),
        KeyLevelZone(
            price=val,
            label_zh=f"价值区下沿 VAL {val_str}",
            label_en=f"Value Area Low {val_str}",
            category="sr_fib",
            family="volume_value_area",
            direction="bullish" if ctx.last_close >= val else "bearish",
        ),
    ]
    return cand, zones


def _anchored_vwap_from(ctx: RecognitionContext, start_idx: int) -> float | None:
    pv_sum = 0.0
    vol_sum = 0.0
    for k in range(start_idx, ctx.last_idx + 1):
        tp = (ctx.highs[k] + ctx.lows[k] + ctx.closes[k]) / 3.0
        vol = ctx.volumes[k]
        pv_sum += tp * vol
        vol_sum += vol
    if vol_sum <= 0:
        return None
    val = pv_sum / vol_sum
    return val if math.isfinite(val) and val > 0 else None


def _detect_swing_anchored_vwap(
    ctx: RecognitionContext,
) -> tuple[list[CandidateItem], list[KeyLevelZone]]:
    atr = ctx.latest_atr
    last_idx = ctx.last_idx
    if atr <= 0 or len(ctx.chain) < 2 or last_idx < 14:
        return [], []

    recent = [p for p in ctx.chain if 8 <= last_idx - p.index <= 160]
    low_pivots = [(p.index, ctx.lows[p.index]) for p in recent if p.direction == "low"]
    high_pivots = [(p.index, ctx.highs[p.index]) for p in recent if p.direction == "high"]

    items: list[CandidateItem] = []
    zones: list[KeyLevelZone] = []

    if low_pivots:
        low_idx, low_price = min(low_pivots, key=lambda pair: pair[1])
        avwap_low = _anchored_vwap_from(ctx, low_idx)
        if (
            avwap_low is not None
            and ctx.last_close - low_price >= 1.5 * atr
            and ctx.last_close >= avwap_low - 0.15 * atr
            and abs(ctx.last_close - avwap_low) <= 1.35 * atr
        ):
            dist_atr = abs(ctx.last_close - avwap_low) / atr
            state: RecognitionState = "testing" if dist_atr <= 0.55 else "active"
            span = last_idx - low_idx
            vwap_str = ctx.fmt_price(avwap_low)
            orig_str = ctx.fmt_price(low_price)
            dist_str = pct_distance_str(avwap_low, ctx.last_close)
            fresh_zh, fresh_en = freshness_labels(state, 0)
            title_zh = (
                "前低锚定 VWAP 支撑回测" if state == "testing" else "前低锚定 VWAP 多头成本线"
            )
            title_en = (
                "Swing-Low Anchored VWAP Retest"
                if state == "testing"
                else "Swing-Low Anchored VWAP Support"
            )
            evidence_zh = f"自波段低点 {orig_str}（{span} 根前）锚定 · 当前成本 {vwap_str}（距现价 {dist_str}）"
            evidence_en = (
                f"Anchored at low {orig_str} ({span}b ago) · AVWAP {vwap_str} ({dist_str})"
            )
            anchors = [ctx.anchor(low_idx, low_price)]
            draft = ctx.draft(
                "anchored_vwap",
                anchors,
                f"[{ctx.timeframe} 识别] {title_zh} {vwap_str}",
                f"[{ctx.timeframe}] {title_en} {vwap_str}",
            )
            items.append(
                CandidateItem(
                    item_id=stable_item_id("swing_avwap_low", "bullish", anchors),
                    category="trend_channel",
                    family="swing_anchored_vwap",
                    direction="bullish",
                    state=state,
                    title_zh=title_zh,
                    title_en=title_en,
                    freshness_zh=fresh_zh,
                    freshness_en=fresh_en,
                    evidence_zh=evidence_zh,
                    evidence_en=evidence_en,
                    bars_ago=0,
                    score=59.0 + (14.0 if state == "testing" else max(0.0, 9.0 - dist_atr * 4.0)),
                    start_idx=low_idx,
                    end_idx=last_idx,
                    reference_price=avwap_low,
                    preview_draft=draft,
                    adopt_draft=draft,
                )
            )
            zones.append(
                KeyLevelZone(
                    price=avwap_low,
                    label_zh=f"前低锚定 VWAP {vwap_str}",
                    label_en=f"Swing-low AVWAP {vwap_str}",
                    category="trend_channel",
                    family="swing_anchored_vwap",
                    direction="bullish",
                )
            )

    if high_pivots:
        high_idx, high_price = max(high_pivots, key=lambda pair: pair[1])
        avwap_high = _anchored_vwap_from(ctx, high_idx)
        if (
            avwap_high is not None
            and high_price - ctx.last_close >= 1.5 * atr
            and ctx.last_close <= avwap_high + 0.15 * atr
            and abs(ctx.last_close - avwap_high) <= 1.35 * atr
        ):
            dist_atr = abs(ctx.last_close - avwap_high) / atr
            state = "testing" if dist_atr <= 0.55 else "active"
            span = last_idx - high_idx
            vwap_str = ctx.fmt_price(avwap_high)
            orig_str = ctx.fmt_price(high_price)
            dist_str = pct_distance_str(avwap_high, ctx.last_close)
            fresh_zh, fresh_en = freshness_labels(state, 0)
            title_zh = (
                "前高锚定 VWAP 压制回测" if state == "testing" else "前高锚定 VWAP 空头成本线"
            )
            title_en = (
                "Swing-High Anchored VWAP Retest"
                if state == "testing"
                else "Swing-High Anchored VWAP Resistance"
            )
            evidence_zh = f"自波段高点 {orig_str}（{span} 根前）锚定 · 当前成本 {vwap_str}（距现价 {dist_str}）"
            evidence_en = (
                f"Anchored at high {orig_str} ({span}b ago) · AVWAP {vwap_str} ({dist_str})"
            )
            anchors = [ctx.anchor(high_idx, high_price)]
            draft = ctx.draft(
                "anchored_vwap",
                anchors,
                f"[{ctx.timeframe} 识别] {title_zh} {vwap_str}",
                f"[{ctx.timeframe}] {title_en} {vwap_str}",
            )
            items.append(
                CandidateItem(
                    item_id=stable_item_id("swing_avwap_high", "bearish", anchors),
                    category="trend_channel",
                    family="swing_anchored_vwap",
                    direction="bearish",
                    state=state,
                    title_zh=title_zh,
                    title_en=title_en,
                    freshness_zh=fresh_zh,
                    freshness_en=fresh_en,
                    evidence_zh=evidence_zh,
                    evidence_en=evidence_en,
                    bars_ago=0,
                    score=59.0 + (14.0 if state == "testing" else max(0.0, 9.0 - dist_atr * 4.0)),
                    start_idx=high_idx,
                    end_idx=last_idx,
                    reference_price=avwap_high,
                    preview_draft=draft,
                    adopt_draft=draft,
                )
            )
            zones.append(
                KeyLevelZone(
                    price=avwap_high,
                    label_zh=f"前高锚定 VWAP {vwap_str}",
                    label_en=f"Swing-high AVWAP {vwap_str}",
                    category="trend_channel",
                    family="swing_anchored_vwap",
                    direction="bearish",
                )
            )

    return items, zones
