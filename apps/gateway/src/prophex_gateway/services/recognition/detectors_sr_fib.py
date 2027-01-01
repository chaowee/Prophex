"""水平支撑阻力（含支阻互换）、横盘震荡箱体与主波段斐波那契黄金回调检测器。"""

from __future__ import annotations

import math
from collections.abc import Sequence

from prophex_gateway.contracts.generated import (
    DirectionalBias,
    RecognitionState,
)
from prophex_gateway.models.chart_objects import ChartAnchor
from prophex_gateway.services.recognition.context import (
    CandidateItem,
    KeyLevelZone,
    RecognitionContext,
    freshness_labels,
    pct_distance_str,
    stable_item_id,
)

CLUSTER_BAND_ATR = 0.35
MAX_SR_DIST_ATR = 4.8
#: 回调耗时超过推动段两倍时，这段推动已被时间消化，不再算“当前主波段”。
MAX_RETRACEMENT_DURATION_RATIO = 2.0


def detect_sr_and_fibonacci(
    ctx: RecognitionContext,
) -> tuple[list[CandidateItem], list[KeyLevelZone]]:
    items: list[CandidateItem] = []
    zones: list[KeyLevelZone] = []

    sr_items, sr_zones = _detect_horizontal_sr(ctx)
    items.extend(sr_items)
    zones.extend(sr_zones)

    box_item, box_zones = _detect_range_box(ctx)
    if box_item is not None:
        items.append(box_item)
        zones.extend(box_zones)

    fib_item, fib_zones = _detect_major_fibonacci(ctx)
    if fib_item is not None:
        items.append(fib_item)
        zones.extend(fib_zones)

    return items, zones


def _ordered_role_flip(
    ctx: RecognitionContext,
    members: Sequence[tuple[int, float, str]],
    mean_price: float,
    atr: float,
) -> bool:
    """支阻互换必须有顺序：先作为阻力/支撑被多次触碰，再有效突破，最后回踩确认。

    只有高点和低点同时落在同一价格带，不足以证明角色转换：横盘里两者本来就会共存。
    """
    high_indices = [idx for idx, _, kind in members if kind == "high"]
    low_indices = [idx for idx, _, kind in members if kind == "low"]
    if not high_indices or not low_indices:
        return False
    first_high, last_high = high_indices[0], high_indices[-1]
    first_low, last_low = low_indices[0], low_indices[-1]
    recent_start = max(0, ctx.last_idx - 8)

    # 阻力转支撑：高点在前、低点在后，中间收盘有效站上阻力，当前回踩不破。
    if first_high < first_low and last_low > last_high:
        breakout = ctx.closes[first_high + 1 : last_low + 1]
        if not breakout or max(breakout) <= mean_price + 1.2 * atr:
            return False
        if ctx.last_close < mean_price - 0.15 * atr:
            return False
        recent_lows = ctx.lows[recent_start : ctx.last_idx + 1]
        return bool(recent_lows) and min(recent_lows) <= mean_price + 0.65 * atr

    # 支撑转阻力：低点在前、高点在后，中间收盘有效跌破支撑，当前反抽不过。
    if first_low < first_high and last_high > last_low:
        breakout = ctx.closes[first_low + 1 : last_high + 1]
        if not breakout or min(breakout) >= mean_price - 1.2 * atr:
            return False
        if ctx.last_close > mean_price + 0.15 * atr:
            return False
        recent_highs = ctx.highs[recent_start : ctx.last_idx + 1]
        return bool(recent_highs) and max(recent_highs) >= mean_price - 0.65 * atr

    return False


def _build_sr_clusters(
    ctx: RecognitionContext, atr: float, band: float
) -> list[tuple[float, list[tuple[int, float, str]], bool]]:
    pivots_with_price = [
        (p.index, ctx.highs[p.index] if p.direction == "high" else ctx.lows[p.index], p.direction)
        for p in ctx.chain
    ]

    raw_clusters: list[tuple[float, list[tuple[int, float, str]]]] = []
    for _, center_price, _ in pivots_with_price:
        members: list[tuple[int, float, str]] = []
        last_idx_in_cluster = -999
        for idx, price, kind in pivots_with_price:
            if abs(price - center_price) <= band and idx - last_idx_in_cluster >= 4:
                members.append((idx, price, kind))
                last_idx_in_cluster = idx
        if len(members) >= 2:
            mean_price = sum(m[1] for m in members) / len(members)
            raw_clusters.append((mean_price, members))

    # 按独立触点数与近期性排序并合并重叠水平位
    raw_clusters.sort(key=lambda c: (len(c[1]), c[1][-1][0]), reverse=True)
    merged: list[tuple[float, list[tuple[int, float, str]], bool]] = []
    for mean_price, members in raw_clusters:
        if any(abs(mean_price - kept[0]) <= band * 1.4 for kept in merged):
            continue
        is_flip = _ordered_role_flip(ctx, members, mean_price, atr)
        # 纯单向水平位要求 ≥3 次触碰；支阻互换位允许 ≥2 次先验极值 + 角色转换验证
        if len(members) < 3 and not (is_flip and len(members) >= 2):
            continue
        if abs(ctx.last_close - mean_price) / atr > MAX_SR_DIST_ATR:
            continue
        merged.append((mean_price, members, is_flip))
        if len(merged) >= 3:
            break
    return merged


def _build_horizontal_sr_item(
    ctx: RecognitionContext,
    *,
    level_price: float,
    members: Sequence[tuple[int, float, str]],
    is_flip: bool,
    atr: float,
    last_idx: int,
) -> tuple[CandidateItem, KeyLevelZone]:
    touches = len(members)
    first_idx = members[0][0]

    # 检查最近 3 根是否刚放量/有效收盘突破该水平位
    state: RecognitionState = "active"
    bars_ago = 0
    above_now = ctx.last_close >= level_price
    dist_atr = abs(ctx.last_close - level_price) / atr

    broke_idx: int | None = None
    for k in range(max(4, last_idx - 3), last_idx + 1):
        prev_closes = ctx.closes[k - 4 : k]
        if all(c < level_price - 0.05 * atr for c in prev_closes) and (
            ctx.closes[k] > level_price + 0.18 * atr and above_now
        ):
            broke_idx = k
            break
        if all(c > level_price + 0.05 * atr for c in prev_closes) and (
            ctx.closes[k] < level_price - 0.18 * atr and not above_now
        ):
            broke_idx = k
            break

    if broke_idx is not None:
        state = "breakout"
        bars_ago = last_idx - broke_idx
    elif dist_atr <= 0.65:
        state = "retest" if is_flip else "testing"

    direction: DirectionalBias = "bullish" if above_now else "bearish"
    family = "sr_flip" if is_flip else "horizontal_sr"

    if is_flip:
        role_zh = "支撑" if above_now else "阻力"
        role_en = "Support" if above_now else "Resistance"
        title_zh = f"水平支阻互换位（转{role_zh}）"
        title_en = f"Horizontal S/R Flip (Now {role_en})"
    elif state == "breakout":
        title_zh = "关键水平阻力突破" if above_now else "关键水平支撑跌破"
        title_en = (
            "Key Horizontal Resistance Breakout"
            if above_now
            else "Key Horizontal Support Breakdown"
        )
    else:
        title_zh = "关键水平支撑位" if above_now else "关键水平阻力位"
        title_en = "Key Horizontal Support" if above_now else "Key Horizontal Resistance"

    fresh_zh, fresh_en = freshness_labels(state, bars_ago)
    lvl_str = ctx.fmt_price(level_price)
    dist_str = pct_distance_str(level_price, ctx.last_close)
    flip_tag_zh = "高低点互换确认 · " if is_flip else ""
    flip_tag_en = "prior S/R role flip · " if is_flip else ""
    evidence_zh = f"{flip_tag_zh}{touches} 次摆动验证 · 关键位 {lvl_str}（距现价 {dist_str}）"
    evidence_en = f"{flip_tag_en}{touches} swing touches · level {lvl_str} ({dist_str})"

    anchors = [ctx.anchor(first_idx, level_price)]
    draft = ctx.draft(
        "horizontal_line",
        anchors,
        f"[{ctx.timeframe} 识别] {title_zh} {lvl_str}",
        f"[{ctx.timeframe}] {title_en} {lvl_str}",
    )
    score = (
        touches * 13.0
        + (12.0 if is_flip else 0.0)
        + (18.0 if state in {"testing", "retest", "breakout"} else max(0.0, 10.0 - dist_atr * 2.5))
    )
    cand = CandidateItem(
        item_id=stable_item_id(family, direction, anchors),
        category="sr_fib",
        family=family,
        direction=direction,
        state=state,
        title_zh=title_zh,
        title_en=title_en,
        freshness_zh=fresh_zh,
        freshness_en=fresh_en,
        evidence_zh=evidence_zh,
        evidence_en=evidence_en,
        bars_ago=bars_ago,
        score=score,
        start_idx=first_idx,
        end_idx=last_idx,
        reference_price=level_price,
        preview_draft=draft,
        adopt_draft=draft,
    )
    zone = KeyLevelZone(
        price=level_price,
        label_zh=f"{title_zh} {lvl_str}",
        label_en=f"{title_en} {lvl_str}",
        category="sr_fib",
        family=family,
        direction=direction,
    )
    return cand, zone


def _detect_horizontal_sr(
    ctx: RecognitionContext,
) -> tuple[list[CandidateItem], list[KeyLevelZone]]:
    atr = ctx.latest_atr
    if atr <= 0 or len(ctx.chain) < 3:
        return [], []

    band = CLUSTER_BAND_ATR * atr
    merged = _build_sr_clusters(ctx, atr, band)
    last_idx = ctx.last_idx
    items: list[CandidateItem] = []
    zones: list[KeyLevelZone] = []
    for level_price, members, is_flip in merged:
        cand, zone = _build_horizontal_sr_item(
            ctx,
            level_price=level_price,
            members=members,
            is_flip=is_flip,
            atr=atr,
            last_idx=last_idx,
        )
        items.append(cand)
        zones.append(zone)
    return items, zones


def _detect_range_box(
    ctx: RecognitionContext,
) -> tuple[CandidateItem | None, list[KeyLevelZone]]:
    atr = ctx.latest_atr
    last_idx = ctx.last_idx
    if atr <= 0 or len(ctx.candles) < 22:
        return None, []

    best: tuple[CandidateItem, list[KeyLevelZone]] | None = None
    for window in (24, 36, 52):
        if len(ctx.candles) < window + 4:
            continue
        # 若末 1~2 根刚突破箱体，箱体先验边界在突破根之前提取
        for tail_offset in (0, 2):
            box_end = last_idx - tail_offset
            box_start = box_end - window + 1
            if box_start < 0:
                continue
            seg_highs = sorted(ctx.highs[box_start : box_end + 1])
            seg_lows = sorted(ctx.lows[box_start : box_end + 1])
            # 取次极值与极值均值防单根插针拉宽箱体
            upper = (seg_highs[-1] + seg_highs[-2]) / 2.0
            lower = (seg_lows[0] + seg_lows[1]) / 2.0
            height = upper - lower
            if not (1.4 * atr <= height <= 6.2 * atr):
                continue

            # 统计上沿与下沿独立触碰（间隔 ≥3 根）
            high_touches = _count_edge_touches(ctx.highs, box_start, box_end, upper, 0.30 * atr)
            low_touches = _count_edge_touches(ctx.lows, box_start, box_end, lower, 0.30 * atr)
            if high_touches < 2 or low_touches < 2:
                continue

            inside_closes = sum(
                1
                for c in ctx.closes[box_start : box_end + 1]
                if lower - 0.12 * atr <= c <= upper + 0.12 * atr
            )
            if inside_closes / window < 0.84:
                continue

            # 排除明显单边趋势段：首尾均值漂移不得超过箱高 45%
            q = max(4, window // 4)
            start_mean = sum(ctx.closes[box_start : box_start + q]) / q
            end_mean = sum(ctx.closes[box_end - q + 1 : box_end + 1]) / q
            if abs(end_mean - start_mean) > 0.45 * height:
                continue

            state: RecognitionState = "active"
            direction: DirectionalBias = "neutral"
            bars_ago = 0

            if tail_offset > 0:
                if ctx.last_close > upper + 0.20 * atr:
                    state = "breakout"
                    direction = "bullish"
                    bars_ago = 0 if ctx.closes[last_idx - 1] <= upper + 0.20 * atr else 1
                elif ctx.last_close < lower - 0.20 * atr:
                    state = "breakout"
                    direction = "bearish"
                    bars_ago = 0 if ctx.closes[last_idx - 1] >= lower - 0.20 * atr else 1
                else:
                    continue
            else:
                if not (lower - 0.15 * atr <= ctx.last_close <= upper + 0.15 * atr):
                    continue
                if abs(ctx.last_close - upper) <= 0.45 * atr:
                    state = "testing"
                    direction = "bearish"
                elif abs(ctx.last_close - lower) <= 0.45 * atr:
                    state = "testing"
                    direction = "bullish"

            up_str = ctx.fmt_price(upper)
            lo_str = ctx.fmt_price(lower)
            fresh_zh, fresh_en = freshness_labels(state, bars_ago)
            if state == "breakout":
                title_zh = "横盘箱体向上突破" if direction == "bullish" else "横盘箱体向下跌破"
                title_en = (
                    "Range Box Upside Breakout" if direction == "bullish" else "Range Box Breakdown"
                )
            else:
                title_zh = "横盘震荡箱体"
                title_en = "Horizontal Range Box"

            evidence_zh = f"上沿 {up_str}（{high_touches} 触）· 下沿 {lo_str}（{low_touches} 触）· 持续 {window} 根"
            evidence_en = f"Upper {up_str} ({high_touches}x) · Lower {lo_str} ({low_touches}x) · {window} bars"
            anchors = [ctx.anchor(box_start, upper), ctx.anchor(last_idx, lower)]
            id_anchors = [ChartAnchor(price=up_str), ChartAnchor(price=lo_str)]
            draft = ctx.draft(
                "rectangle",
                anchors,
                f"[{ctx.timeframe} 识别] {title_zh} {lo_str}–{up_str}",
                f"[{ctx.timeframe}] {title_en} {lo_str}–{up_str}",
            )
            ref_price = (
                upper if abs(ctx.last_close - upper) <= abs(ctx.last_close - lower) else lower
            )
            cand = CandidateItem(
                item_id=stable_item_id("range_box", direction, id_anchors),
                category="sr_fib",
                family="range_box",
                direction=direction,
                state=state,
                title_zh=title_zh,
                title_en=title_en,
                freshness_zh=fresh_zh,
                freshness_en=fresh_en,
                evidence_zh=evidence_zh,
                evidence_en=evidence_en,
                bars_ago=bars_ago,
                score=48.0
                + (high_touches + low_touches) * 5.0
                + (15.0 if state != "active" else 0.0),
                start_idx=box_start,
                end_idx=last_idx,
                reference_price=ref_price,
                preview_draft=draft,
                adopt_draft=draft,
            )
            zones = [
                KeyLevelZone(
                    price=upper,
                    label_zh=f"箱体上沿 {up_str}",
                    label_en=f"Box upper {up_str}",
                    category="sr_fib",
                    family="range_box",
                    direction="bearish",
                ),
                KeyLevelZone(
                    price=lower,
                    label_zh=f"箱体下沿 {lo_str}",
                    label_en=f"Box lower {lo_str}",
                    category="sr_fib",
                    family="range_box",
                    direction="bullish",
                ),
            ]
            if best is None or cand.score > best[0].score:
                best = (cand, zones)

    if best is not None:
        return best
    return None, []


def _count_edge_touches(
    series: tuple[float, ...],
    start: int,
    end: int,
    target: float,
    tol: float,
) -> int:
    count = 0
    prev = -999
    for idx in range(start, end + 1):
        if abs(series[idx] - target) <= tol and idx - prev >= 3:
            count += 1
            prev = idx
    return count


def _detect_major_fibonacci(
    ctx: RecognitionContext,
) -> tuple[CandidateItem | None, list[KeyLevelZone]]:
    atr = ctx.latest_atr
    last_idx = ctx.last_idx
    if atr <= 0 or len(ctx.chain) < 2:
        return None, []

    recent_pivots = [p for p in ctx.chain if last_idx - p.index <= 120]
    if len(recent_pivots) < 2:
        return None, []

    high_candidates = [
        (p.index, ctx.highs[p.index]) for p in recent_pivots if p.direction == "high"
    ]
    low_candidates = [(p.index, ctx.lows[p.index]) for p in recent_pivots if p.direction == "low"]
    if not high_candidates or not low_candidates:
        return None, []

    max_h_idx, max_h = max(high_candidates, key=lambda x: x[1])
    min_l_idx, min_l = min(low_candidates, key=lambda x: x[1])
    span = abs(max_h_idx - min_l_idx)
    amplitude = max_h - min_l
    if span < 8 or amplitude < 3.0 * atr:
        return None, []

    # 极点之后还要有至少 3 根回调推进空间
    end_impulse_idx = max(max_h_idx, min_l_idx)
    retrace_age = last_idx - end_impulse_idx
    if retrace_age < 3:
        return None, []
    # 回调走的时间远超推动段本身时，这段推动只是历史背景，不是当前主波段。
    if retrace_age > span * MAX_RETRACEMENT_DURATION_RATIO:
        return None, []

    upswing = min_l_idx < max_h_idx
    use_log = (
        ctx.price_scale == "log"
        and max_h > 0
        and min_l > 0
        and ctx.last_close > 0
        and max_h > min_l
    )
    if upswing:
        # 上涨驱动段 L → H 后的回调：anchor 0 = 100% 起点 L，anchor 1 = 0% 终点 H
        retracement = (
            (math.log(max_h) - math.log(ctx.last_close)) / (math.log(max_h) - math.log(min_l))
            if use_log
            else (max_h - ctx.last_close) / amplitude
        )
        origin_idx, origin_price = min_l_idx, min_l
        extreme_price = max_h
        direction: DirectionalBias = "bullish"
    else:
        # 下跌驱动段 H → L 后的反弹：anchor 0 = 100% 起点 H，anchor 1 = 0% 终点 L
        retracement = (
            (math.log(ctx.last_close) - math.log(min_l)) / (math.log(max_h) - math.log(min_l))
            if use_log
            else (ctx.last_close - min_l) / amplitude
        )
        origin_idx, origin_price = max_h_idx, max_h
        extreme_price = min_l
        direction = "bearish"

    if not (0.33 <= retracement <= 0.70):
        return None, []

    def _fib_price(ratio: float) -> float:
        if use_log:
            return float(extreme_price * ((origin_price / extreme_price) ** ratio))
        return float(extreme_price + (origin_price - extreme_price) * ratio)

    key_ratios = (0.382, 0.5, 0.618)
    nearest_ratio = min(key_ratios, key=lambda r: abs(retracement - r))
    nearest_price = _fib_price(nearest_ratio)
    dist_atr = abs(ctx.last_close - nearest_price) / atr
    state: RecognitionState = "testing" if dist_atr <= 0.55 else "active"
    fresh_zh, fresh_en = freshness_labels(state, 0)

    lvl_str = ctx.fmt_price(nearest_price)
    orig_str = ctx.fmt_price(origin_price)
    ext_str = ctx.fmt_price(extreme_price)
    ratio_txt = f"{nearest_ratio:.3f}".rstrip("0").rstrip(".")

    title_zh = (
        f"主波段斐波那契回调（{ratio_txt} 支撑区）"
        if upswing
        else f"主波段斐波那契反弹（{ratio_txt} 阻力区）"
    )
    title_en = (
        f"Major Swing Fib Pullback ({ratio_txt} Zone)"
        if upswing
        else f"Major Swing Fib Bounce ({ratio_txt} Zone)"
    )
    evidence_zh = f"波段 {orig_str} → {ext_str} · 当前回撤 {retracement * 100:.1f}% · 邻近 {ratio_txt} 档 {lvl_str}"
    evidence_en = f"Swing {orig_str} → {ext_str} · {retracement * 100:.1f}% retraced · near {ratio_txt} ({lvl_str})"

    preview_anchors = [ctx.anchor(origin_idx, origin_price), ctx.anchor(last_idx, extreme_price)]
    id_anchors = [ctx.anchor(origin_idx, origin_price), ctx.anchor(end_impulse_idx, extreme_price)]
    preview_draft = ctx.draft(
        "fibonacci_retracement",
        preview_anchors,
        f"[{ctx.timeframe} 识别] {title_zh} {lvl_str}",
        f"[{ctx.timeframe}] {title_en} {lvl_str}",
    )
    adopt_draft = ctx.draft(
        "fibonacci_retracement",
        id_anchors,
        f"[{ctx.timeframe} 识别] {title_zh} {lvl_str}",
        f"[{ctx.timeframe}] {title_en} {lvl_str}",
    )
    cand = CandidateItem(
        item_id=stable_item_id("fib_retracement", direction, id_anchors),
        category="sr_fib",
        family="fib_retracement",
        direction=direction,
        state=state,
        title_zh=title_zh,
        title_en=title_en,
        freshness_zh=fresh_zh,
        freshness_en=fresh_en,
        evidence_zh=evidence_zh,
        evidence_en=evidence_en,
        bars_ago=0,
        score=52.0
        + (14.0 if state == "testing" else 4.0)
        + (6.0 if nearest_ratio == 0.618 else 0.0),
        start_idx=origin_idx,
        end_idx=last_idx,
        reference_price=nearest_price,
        preview_draft=preview_draft,
        adopt_draft=adopt_draft,
    )
    fib_zones = [
        KeyLevelZone(
            price=_fib_price(r),
            label_zh=f"波段斐波 {r}",
            label_en=f"Swing Fib {r}",
            category="sr_fib",
            family="fib_retracement",
            direction=direction,
        )
        for r in key_ratios
    ]
    return cand, fib_zones
