"""趋势线与平行通道检测器（外包络无实体贯穿铁律 + ATR 斜率门控）。"""

from __future__ import annotations

from prophex_gateway.models.chart_objects import ChartAssetKind
from prophex_gateway.models.recognition import RecognitionDirection, RecognitionState
from prophex_gateway.services.recognition.context import (
    CandidateItem,
    KeyLevelZone,
    RecognitionContext,
    freshness_labels,
    pct_distance_str,
    stable_item_id,
)

MIN_TRENDLINE_SPAN = 12
MIN_TWO_TOUCH_SPAN = 18
MIN_SLOPE_ATR = 0.025
MAX_SLOPE_ATR = 1.15
CLOSE_TOLERANCE_ATR = 0.05
WICK_TOLERANCE_ATR = 0.35
TOUCH_TOLERANCE_ATR = 0.28
BREAKOUT_MARGIN_ATR = 0.20
MAX_ACTIVE_DIST_ATR = 4.2


def detect_trend_and_channels(
    ctx: RecognitionContext,
) -> tuple[list[CandidateItem], list[KeyLevelZone]]:
    items: list[CandidateItem] = []
    zones: list[KeyLevelZone] = []

    low_pivots = [p.index for p in ctx.chain if p.direction == "low"]
    high_pivots = [p.index for p in ctx.chain if p.direction == "high"]

    rising_lines = _scan_trendlines(ctx, low_pivots[-10:], is_rising=True)
    falling_lines = _scan_trendlines(ctx, high_pivots[-10:], is_rising=False)

    for cand, i1, i2, slope, p1 in (*rising_lines, *falling_lines):
        items.append(cand)
        if cand.reference_price is not None and cand.state in {"testing", "active", "retest"}:
            zones.append(
                KeyLevelZone(
                    price=cand.reference_price,
                    label_zh=cand.title_zh,
                    label_en=cand.title_en,
                    category="trend_channel",
                    family=cand.family,
                    direction=cand.direction,
                )
            )
        # 仅在完好趋势线上进一步检测平行通道
        if cand.state in {"testing", "active"}:
            channel = _try_build_channel(
                ctx,
                i1=i1,
                i2=i2,
                slope=slope,
                p1=p1,
                is_rising=cand.family == "rising_trendline",
                opposite_pivots=high_pivots if cand.family == "rising_trendline" else low_pivots,
            )
            if channel is not None:
                items.append(channel[0])
                zones.extend(channel[1])

    return items, zones


def _scan_trendlines(
    ctx: RecognitionContext,
    pivot_indices: list[int],
    *,
    is_rising: bool,
) -> list[tuple[CandidateItem, int, int, float, float]]:
    results: list[tuple[CandidateItem, int, int, float, float]] = []
    last_idx = ctx.last_idx
    atr = ctx.latest_atr
    if atr <= 0 or len(pivot_indices) < 2:
        return results

    prices = ctx.lows if is_rising else ctx.highs
    family = "rising_trendline" if is_rising else "falling_trendline"

    for pos_a in range(len(pivot_indices) - 1):
        i1 = pivot_indices[pos_a]
        p1 = prices[i1]
        for pos_b in range(pos_a + 1, len(pivot_indices)):
            i2 = pivot_indices[pos_b]
            span = i2 - i1
            if span < MIN_TRENDLINE_SPAN:
                continue
            p2 = prices[i2]
            if is_rising and p2 <= p1:
                continue
            if not is_rising and p2 >= p1:
                continue
            slope = (p2 - p1) / span
            norm_slope = abs(slope) / atr
            if not (MIN_SLOPE_ATR <= norm_slope <= MAX_SLOPE_ATR):
                continue

            proj_now = p1 + slope * (last_idx - i1)
            if proj_now <= 0:
                continue

            eval_res = _evaluate_line_integrity(
                ctx,
                i1=i1,
                i2=i2,
                p1=p1,
                slope=slope,
                is_rising=is_rising,
                same_pivots=pivot_indices,
            )
            if eval_res is None:
                continue

            state, bars_ago, touches, direction = eval_res
            total_span = last_idx - i1
            if touches < 3 and total_span < MIN_TWO_TOUCH_SPAN:
                continue

            dist_atr = abs(ctx.last_close - proj_now) / atr
            if state in {"testing", "active"} and dist_atr > MAX_ACTIVE_DIST_ATR:
                continue

            cand = _build_trendline_candidate(
                ctx,
                family=family,
                is_rising=is_rising,
                i1=i1,
                i2=i2,
                p1=p1,
                p2=p2,
                proj_now=proj_now,
                touches=touches,
                total_span=total_span,
                state=state,
                bars_ago=bars_ago,
                direction=direction,
                dist_atr=dist_atr,
            )
            results.append((cand, i1, i2, slope, p1))

    # 按评分排序后对同侧高重叠趋势线做去重（保留前 2 条独立尺度趋势线）
    results.sort(key=lambda item: item[0].score, reverse=True)
    kept: list[tuple[CandidateItem, int, int, float, float]] = []
    for entry in results:
        cand = entry[0]
        if any(
            cand.reference_price is not None
            and existing[0].reference_price is not None
            and abs(cand.reference_price - existing[0].reference_price) <= 0.45 * atr
            for existing in kept
        ):
            continue
        kept.append(entry)
        if len(kept) >= 2:
            break
    return kept


def _evaluate_line_integrity(
    ctx: RecognitionContext,
    *,
    i1: int,
    i2: int,
    p1: float,
    slope: float,
    is_rising: bool,
    same_pivots: list[int],
) -> tuple[RecognitionState, int, int, RecognitionDirection] | None:
    last_idx = ctx.last_idx
    first_close_break: int | None = None

    for k in range(i1, last_idx + 1):
        line_y = p1 + slope * (k - i1)
        atr_k = ctx.atr_at(k)
        close_k = ctx.closes[k]
        wick_k = ctx.lows[k] if is_rising else ctx.highs[k]

        if is_rising:
            close_violated = close_k < line_y - CLOSE_TOLERANCE_ATR * atr_k
            wick_violated = wick_k < line_y - WICK_TOLERANCE_ATR * atr_k
        else:
            close_violated = close_k > line_y + CLOSE_TOLERANCE_ATR * atr_k
            wick_violated = wick_k > line_y + WICK_TOLERANCE_ATR * atr_k

        if close_violated:
            first_close_break = k
            break
        if wick_violated and k not in (i1, i2):
            # 未发生收盘突破前出现过深影线刺穿，视为趋势线不干净
            if k < last_idx - 4:
                return None

    # 统计突破前独立摆动触点（间隔至少 4 根）
    check_until = (first_close_break - 1) if first_close_break is not None else last_idx
    touches = 0
    last_touch_idx = -999
    pivot_prices = ctx.lows if is_rising else ctx.highs
    for p_idx in same_pivots:
        if p_idx < i1 or p_idx > check_until:
            continue
        if p_idx - last_touch_idx < 4:
            continue
        line_y = p1 + slope * (p_idx - i1)
        if abs(pivot_prices[p_idx] - line_y) <= TOUCH_TOLERANCE_ATR * ctx.atr_at(p_idx):
            touches += 1
            last_touch_idx = p_idx
    if touches < 2:
        return None

    proj_now = p1 + slope * (last_idx - i1)
    atr_now = ctx.latest_atr

    if first_close_break is None:
        dist_atr = abs(ctx.last_close - proj_now) / atr_now
        if is_rising and ctx.last_close < proj_now:
            return None
        if not is_rising and ctx.last_close > proj_now:
            return None
        state: RecognitionState = "testing" if dist_atr <= 0.75 else "active"
        direction: RecognitionDirection = "bullish" if is_rising else "bearish"
        return state, 0, touches, direction

    # 第二锚点要等右侧摆动窗口走完才可见；突破若发生在它可见之前，这条线当时并不存在。
    if first_close_break < i2 + ctx.swing_window:
        return None
    # 仅保留发生在近期尾窗（最近 5 根内）且突破前已稳定运行 ≥15 根的破位
    bars_since_break = last_idx - first_close_break
    if first_close_break - i1 < 15 or bars_since_break > 4:
        return None

    line_at_break = p1 + slope * (first_close_break - i1)
    atr_break = ctx.atr_at(first_close_break)
    if is_rising:
        # 上升支撑线被有效跌破 → 空头破位/回抽反压
        if ctx.closes[first_close_break] > line_at_break - BREAKOUT_MARGIN_ATR * atr_break:
            return None
        if ctx.last_close >= proj_now:
            return None
        retesting = bars_since_break >= 1 and (proj_now - ctx.highs[last_idx]) <= 0.45 * atr_now
        return ("retest" if retesting else "breakout"), bars_since_break, touches, "bearish"

    # 下降压制线被有效突破 → 多头突破/回踩支撑
    if ctx.closes[first_close_break] < line_at_break + BREAKOUT_MARGIN_ATR * atr_break:
        return None
    if ctx.last_close <= proj_now:
        return None
    retesting = bars_since_break >= 1 and (ctx.lows[last_idx] - proj_now) <= 0.45 * atr_now
    return ("retest" if retesting else "breakout"), bars_since_break, touches, "bullish"


def _build_trendline_candidate(
    ctx: RecognitionContext,
    *,
    family: str,
    is_rising: bool,
    i1: int,
    i2: int,
    p1: float,
    p2: float,
    proj_now: float,
    touches: int,
    total_span: int,
    state: RecognitionState,
    bars_ago: int,
    direction: RecognitionDirection,
    dist_atr: float,
) -> CandidateItem:
    fresh_zh, fresh_en = freshness_labels(state, bars_ago)
    proj_str = ctx.fmt_price(proj_now)
    dist_str = pct_distance_str(proj_now, ctx.last_close)

    adopt_kind: ChartAssetKind
    if state in {"breakout", "retest"}:
        if is_rising:
            title_zh = "上升趋势线跌破回抽" if state == "retest" else "上升支撑趋势线跌破"
            title_en = (
                "Broken Rising Trendline Retest"
                if state == "retest"
                else "Rising Support Trendline Breakdown"
            )
        else:
            title_zh = "下降趋势线突破回踩" if state == "retest" else "下降压制趋势线突破"
            title_en = (
                "Falling Trendline Breakout Retest"
                if state == "retest"
                else "Falling Resistance Trendline Breakout"
            )
        adopt_kind = "trend_line"
        anchors = [ctx.anchor(i1, p1), ctx.anchor(ctx.last_idx, proj_now)]
    else:
        title_zh = "上升支撑趋势线" if is_rising else "下降压制趋势线"
        title_en = "Rising Support Trendline" if is_rising else "Falling Resistance Trendline"
        adopt_kind = "ray"
        anchors = [ctx.anchor(i1, p1), ctx.anchor(i2, p2)]

    evidence_zh = (
        f"{touches} 次摆动触碰 · 跨度 {total_span} 根 · 当前投影 {proj_str}（距现价 {dist_str}）"
    )
    evidence_en = f"{touches} swing touches · {total_span} bars · projected {proj_str} ({dist_str})"
    note_zh = f"[{ctx.timeframe} 识别] {title_zh} · 投影 {proj_str}"
    note_en = f"[{ctx.timeframe}] {title_en} · proj {proj_str}"

    # item_id 只用趋势线自身的两个锚点；突破状态的可视锚点会随最新投影价变化，不能进 id。
    id_anchors = [ctx.anchor(i1, p1), ctx.anchor(i2, p2)]
    draft = ctx.draft(adopt_kind, anchors, note_zh, note_en)
    score = (
        touches * 16.0
        + min(total_span, 80) * 0.25
        + (22.0 if state in {"testing", "breakout", "retest"} else max(0.0, 12.0 - dist_atr * 3.0))
    )
    return CandidateItem(
        item_id=stable_item_id(family, direction, id_anchors),
        category="trend_channel",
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
        start_idx=i1,
        end_idx=ctx.last_idx,
        reference_price=proj_now,
        preview_draft=draft,
        adopt_draft=draft,
    )


def _try_build_channel(
    ctx: RecognitionContext,
    *,
    i1: int,
    i2: int,
    slope: float,
    p1: float,
    is_rising: bool,
    opposite_pivots: list[int],
) -> tuple[CandidateItem, list[KeyLevelZone]] | None:
    last_idx = ctx.last_idx
    atr = ctx.latest_atr
    opp_prices = ctx.highs if is_rising else ctx.lows

    candidates_in_span = [idx for idx in opposite_pivots if i1 <= idx <= last_idx]
    if len(candidates_in_span) < 2:
        return None

    offsets = [(idx, opp_prices[idx] - (p1 + slope * (idx - i1))) for idx in candidates_in_span]
    # 上升趋势线的对侧高点偏移必须为正；下降趋势线对侧低点偏移必须为负
    valid_offsets = [
        (idx, off)
        for idx, off in offsets
        if (off > 1.2 * atr if is_rising else off < -1.2 * atr) and abs(off) <= 8.0 * atr
    ]
    if len(valid_offsets) < 2:
        return None

    # 单趟计算收盘相对基准斜线的包络极值，避免对每个候选偏移量重复遍历全窗口 K 线
    if is_rising:
        limit_residual = max(
            ctx.closes[k] - (p1 + slope * (k - i1)) - 0.12 * ctx.atr_at(k)
            for k in range(i1, last_idx + 1)
        )
    else:
        limit_residual = min(
            ctx.closes[k] - (p1 + slope * (k - i1)) + 0.12 * ctx.atr_at(k)
            for k in range(i1, last_idx + 1)
        )

    # 寻找对侧最贴合外包络且至少有 2 个摆动点共振的平行偏移量
    best_offset: float | None = None
    best_anchor_idx = valid_offsets[0][0]
    best_touches = 0
    for anchor_idx, candidate_off in valid_offsets:
        if (is_rising and limit_residual > candidate_off) or (
            not is_rising and limit_residual < candidate_off
        ):
            continue
        touch_band = max(0.32 * atr, abs(candidate_off) * 0.14)
        matched = [
            idx for idx, other_off in valid_offsets if abs(other_off - candidate_off) <= touch_band
        ]
        # 确保对侧触点间隔 ≥4 根
        distinct = 0
        prev = -999
        for m_idx in matched:
            if m_idx - prev >= 4:
                distinct += 1
                prev = m_idx
        if distinct >= 2 and distinct > best_touches:
            best_touches = distinct
            best_offset = candidate_off
            best_anchor_idx = anchor_idx

    if best_offset is None:
        return None

    base_now = p1 + slope * (last_idx - i1)
    opp_now = base_now + best_offset
    if base_now <= 0 or opp_now <= 0:
        return None

    upper_now = max(base_now, opp_now)
    lower_now = min(base_now, opp_now)
    dist_edge = min(abs(ctx.last_close - upper_now), abs(ctx.last_close - lower_now)) / atr
    state: RecognitionState = "testing" if dist_edge <= 0.7 else "active"
    fresh_zh, fresh_en = freshness_labels(state, 0)
    direction: RecognitionDirection = "bullish" if is_rising else "bearish"

    title_zh = "上升平行通道" if is_rising else "下降平行通道"
    title_en = "Ascending Parallel Channel" if is_rising else "Descending Parallel Channel"
    up_str = ctx.fmt_price(upper_now)
    lo_str = ctx.fmt_price(lower_now)
    evidence_zh = f"对侧 {best_touches} 次触碰 · 当前通道上沿 {up_str} / 下沿 {lo_str}"
    evidence_en = f"{best_touches} opposite touches · channel {lo_str} – {up_str}"

    p2 = p1 + slope * (i2 - i1)
    opp_anchor_price = p1 + slope * (best_anchor_idx - i1) + best_offset
    anchors = [
        ctx.anchor(i1, p1),
        ctx.anchor(last_idx, base_now),
        ctx.anchor(best_anchor_idx, opp_anchor_price),
    ]
    id_anchors = [
        ctx.anchor(i1, p1),
        ctx.anchor(i2, p2),
        ctx.anchor(best_anchor_idx, opp_anchor_price),
    ]
    draft = ctx.draft(
        "parallel_channel",
        anchors,
        f"[{ctx.timeframe} 识别] {title_zh} ({lo_str}–{up_str})",
        f"[{ctx.timeframe}] {title_en} ({lo_str}–{up_str})",
    )
    near_price = (
        upper_now
        if abs(ctx.last_close - upper_now) < abs(ctx.last_close - lower_now)
        else lower_now
    )
    cand = CandidateItem(
        item_id=stable_item_id("parallel_channel", direction, id_anchors),
        category="trend_channel",
        family="parallel_channel",
        direction=direction,
        state=state,
        title_zh=title_zh,
        title_en=title_en,
        freshness_zh=fresh_zh,
        freshness_en=fresh_en,
        evidence_zh=evidence_zh,
        evidence_en=evidence_en,
        bars_ago=0,
        score=54.0 + best_touches * 8.0 + (12.0 if state == "testing" else 0.0),
        start_idx=i1,
        end_idx=last_idx,
        reference_price=near_price,
        preview_draft=draft,
        adopt_draft=draft,
    )
    channel_zones = [
        KeyLevelZone(
            price=upper_now,
            label_zh=f"{title_zh}上沿",
            label_en=f"{title_en} upper",
            category="trend_channel",
            family="parallel_channel",
            direction="bearish",
        ),
        KeyLevelZone(
            price=lower_now,
            label_zh=f"{title_zh}下沿",
            label_en=f"{title_en} lower",
            category="trend_channel",
            family="parallel_channel",
            direction="bullish",
        ),
    ]
    return cand, channel_zones
