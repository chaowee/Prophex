"""经典图表形态检测器：三角形/楔形/旗形收敛轮廓 + 双顶底（M顶/W底）与头肩顶底颈线。"""

from __future__ import annotations

from prophex_gateway.contracts.generated import (
    DirectionalBias,
    RecognitionState,
)
from prophex_gateway.services.recognition.context import (
    CandidateItem,
    KeyLevelZone,
    RecognitionContext,
    freshness_labels,
    stable_item_id,
)


def detect_classic_patterns(
    ctx: RecognitionContext,
) -> tuple[list[CandidateItem], list[KeyLevelZone]]:
    items: list[CandidateItem] = []
    zones: list[KeyLevelZone] = []

    outline = _detect_converging_outline(ctx)
    if outline is not None:
        items.append(outline[0])
        zones.extend(outline[1])

    double_rev = _detect_double_top_bottom(ctx)
    if double_rev is not None:
        items.append(double_rev[0])
        zones.append(double_rev[1])

    hs_rev = _detect_head_and_shoulders(ctx)
    if hs_rev is not None:
        items.append(hs_rev[0])
        zones.append(hs_rev[1])

    return items, zones


def _detect_converging_outline(
    ctx: RecognitionContext,
) -> tuple[CandidateItem, list[KeyLevelZone]] | None:
    atr = ctx.latest_atr
    last_idx = ctx.last_idx
    if atr <= 0 or len(ctx.chain) < 4:
        return None

    highs_p = [p.index for p in ctx.chain if p.direction == "high"][-4:]
    lows_p = [p.index for p in ctx.chain if p.direction == "low"][-4:]
    if len(highs_p) < 2 or len(lows_p) < 2:
        return None

    upper_pairs: list[tuple[int, int]] = []
    for ha in range(len(highs_p) - 1):
        h1 = highs_p[ha]
        uh1 = ctx.highs[h1]
        for hb in range(ha + 1, len(highs_p)):
            h2 = highs_p[hb]
            if h2 - h1 < 6:
                continue
            u_slope = (ctx.highs[h2] - uh1) / (h2 - h1)
            if abs(u_slope / atr) <= 0.9 and uh1 + u_slope * (last_idx - h1) > 0:
                upper_pairs.append((h1, h2))

    lower_pairs: list[tuple[int, int]] = []
    for la in range(len(lows_p) - 1):
        l1 = lows_p[la]
        ll1 = ctx.lows[l1]
        for lb in range(la + 1, len(lows_p)):
            l2 = lows_p[lb]
            if l2 - l1 < 6:
                continue
            l_slope = (ctx.lows[l2] - ll1) / (l2 - l1)
            if abs(l_slope / atr) <= 0.9 and ll1 + l_slope * (last_idx - l1) > 0:
                lower_pairs.append((l1, l2))

    best: tuple[CandidateItem, list[KeyLevelZone]] | None = None
    for h1, h2 in upper_pairs:
        for l1, l2 in lower_pairs:
            pat_start = min(h1, l1)
            pat_second = max(h2, l2)
            if last_idx - pat_second > 18 or last_idx - pat_start < 12:
                continue
            candidate = _evaluate_four_point_outline(ctx, h1, h2, l1, l2)
            if candidate is not None and (best is None or candidate[0].score > best[0].score):
                best = candidate
    return best


def _classify_outline_family(
    ctx: RecognitionContext,
    *,
    pat_start: int,
    initial_gap: float,
    current_gap: float,
    u_norm: float,
    l_norm: float,
) -> tuple[str, str, str, DirectionalBias] | None:
    # 先判断是否为牛旗 / 熊旗（前置急涨/急跌旗杆 + 反向窄幅倾斜整理）
    flag_kind = _check_flagpole(ctx, pat_start, initial_gap, u_norm, l_norm)
    if flag_kind == "bull_flag":
        return "bull_flag", "看涨牛旗整理", "Bull Flag Consolidation", "bullish"
    if flag_kind == "bear_flag":
        return "bear_flag", "看跌熊旗整理", "Bear Flag Consolidation", "bearish"
    if abs(u_norm) <= 0.03 and l_norm >= 0.035:
        return "ascending_triangle", "上升三角形收敛", "Ascending Triangle", "bullish"
    if u_norm <= -0.035 and abs(l_norm) <= 0.03:
        return "descending_triangle", "下降三角形收敛", "Descending Triangle", "bearish"
    if u_norm > 0.02 and l_norm > u_norm + 0.025 and current_gap < initial_gap * 0.85:
        return "rising_wedge", "上升楔形收敛", "Rising Wedge", "bearish"
    if l_norm < -0.02 and u_norm < l_norm - 0.025 and current_gap < initial_gap * 0.85:
        return "falling_wedge", "下降楔形收敛", "Falling Wedge", "bullish"
    if u_norm <= -0.025 and l_norm >= 0.025 and current_gap < initial_gap * 0.82:
        return "converging_triangle", "对称三角形收敛", "Symmetrical Triangle", "neutral"
    return None


def _evaluate_outline_state(
    ctx: RecognitionContext,
    *,
    h1: int,
    h2: int,
    l1: int,
    l2: int,
    uh1: float,
    ll1: float,
    u_slope: float,
    l_slope: float,
    upper_now: float,
    lower_now: float,
    atr: float,
    base_dir: DirectionalBias,
    pat_start: int,
    last_idx: int,
) -> tuple[RecognitionState, DirectionalBias, int] | None:
    # 校验中间 K 线收盘不越界，允许末 1~4 根发生有效突破
    break_idx: int | None = None
    for k in range(pat_start, last_idx + 1):
        uy = uh1 + u_slope * (k - h1)
        ly = ll1 + l_slope * (k - l1)
        atr_k = ctx.atr_at(k)
        ck = ctx.closes[k]
        if ck > uy + 0.12 * atr_k or ck < ly - 0.12 * atr_k:
            confirmed_at = max(h2, l2) + ctx.swing_window
            if k >= confirmed_at and last_idx - k <= 3:
                break_idx = k
                break
            return None

    state: RecognitionState = "active"
    bars_ago = 0
    direction: DirectionalBias = base_dir
    if break_idx is not None:
        if ctx.last_close > upper_now + 0.15 * atr:
            state = "breakout"
            direction = "bullish"
            bars_ago = last_idx - break_idx
        elif ctx.last_close < lower_now - 0.15 * atr:
            state = "breakout"
            direction = "bearish"
            bars_ago = last_idx - break_idx
        else:
            return None
    else:
        if not (lower_now - 0.15 * atr <= ctx.last_close <= upper_now + 0.15 * atr):
            return None
        if min(abs(ctx.last_close - upper_now), abs(ctx.last_close - lower_now)) <= 0.45 * atr:
            state = "testing"
    return state, direction, bars_ago


def _evaluate_four_point_outline(
    ctx: RecognitionContext,
    h1: int,
    h2: int,
    l1: int,
    l2: int,
) -> tuple[CandidateItem, list[KeyLevelZone]] | None:
    atr = ctx.latest_atr
    last_idx = ctx.last_idx
    uh1, uh2 = ctx.highs[h1], ctx.highs[h2]
    ll1, ll2 = ctx.lows[l1], ctx.lows[l2]

    u_slope = (uh2 - uh1) / (h2 - h1)
    l_slope = (ll2 - ll1) / (l2 - l1)
    u_norm = u_slope / atr
    l_norm = l_slope / atr

    if abs(u_norm) > 0.9 or abs(l_norm) > 0.9:
        return None

    pat_start = min(h1, l1)
    upper_now = uh1 + u_slope * (last_idx - h1)
    lower_now = ll1 + l_slope * (last_idx - l1)
    initial_gap = (uh1 + u_slope * (max(h1, l1) - h1)) - (ll1 + l_slope * (max(h1, l1) - l1))
    current_gap = upper_now - lower_now
    # 拒绝上下轨已越过交点倒挂（past_apex）或初始开口不成立的变形
    if initial_gap <= 0.8 * atr or current_gap <= 0.25 * atr or upper_now <= 0 or lower_now <= 0:
        return None

    classification = _classify_outline_family(
        ctx,
        pat_start=pat_start,
        initial_gap=initial_gap,
        current_gap=current_gap,
        u_norm=u_norm,
        l_norm=l_norm,
    )
    if classification is None:
        return None
    family, title_zh, title_en, base_dir = classification
    evaluated = _evaluate_outline_state(
        ctx,
        h1=h1,
        h2=h2,
        l1=l1,
        l2=l2,
        uh1=uh1,
        ll1=ll1,
        u_slope=u_slope,
        l_slope=l_slope,
        upper_now=upper_now,
        lower_now=lower_now,
        atr=atr,
        base_dir=base_dir,
        pat_start=pat_start,
        last_idx=last_idx,
    )
    if evaluated is None:
        return None
    state, direction, bars_ago = evaluated

    fresh_zh, fresh_en = freshness_labels(state, bars_ago)
    up_str = ctx.fmt_price(upper_now)
    lo_str = ctx.fmt_price(lower_now)
    slope_diff = l_slope - u_slope
    apex_note_zh = ""
    apex_note_en = ""
    if slope_diff > 1e-9:
        bars_to_apex = round(current_gap / slope_diff)
        if 1 <= bars_to_apex <= 60:
            apex_note_zh = f" · 距交点约 {bars_to_apex} 根"
            apex_note_en = f" · ~{bars_to_apex}b to apex"

    evidence_zh = f"上轨投影 {up_str} · 下轨投影 {lo_str}{apex_note_zh}"
    evidence_en = f"Upper {up_str} · Lower {lo_str}{apex_note_en}"

    anchors = [
        ctx.anchor(h1, uh1),
        ctx.anchor(h2, uh2),
        ctx.anchor(l1, ll1),
        ctx.anchor(l2, ll2),
    ]
    draft = ctx.draft(
        "pattern_outline",
        anchors,
        f"[{ctx.timeframe} 识别] {title_zh} ({lo_str}–{up_str})",
        f"[{ctx.timeframe}] {title_en} ({lo_str}–{up_str})",
    )
    ref_price = (
        upper_now
        if direction == "bullish"
        else lower_now
        if direction == "bearish"
        else (upper_now + lower_now) / 2.0
    )
    cand = CandidateItem(
        item_id=stable_item_id(family, direction, anchors),
        category="classic_pattern",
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
        score=58.0 + (18.0 if state == "breakout" else 8.0 if state == "testing" else 0.0),
        start_idx=pat_start,
        end_idx=last_idx,
        reference_price=ref_price,
        preview_draft=draft,
        adopt_draft=draft,
    )
    zones = [
        KeyLevelZone(
            price=upper_now,
            label_zh=f"{title_zh}上轨",
            label_en=f"{title_en} upper",
            category="classic_pattern",
            family=family,
            direction="bearish",
        ),
        KeyLevelZone(
            price=lower_now,
            label_zh=f"{title_zh}下轨",
            label_en=f"{title_en} lower",
            category="classic_pattern",
            family=family,
            direction="bullish",
        ),
    ]
    return cand, zones


def _check_flagpole(
    ctx: RecognitionContext,
    pat_start: int,
    channel_gap: float,
    u_norm: float,
    l_norm: float,
) -> str | None:
    if pat_start < 6:
        return None
    atr = ctx.atr_at(pat_start)
    pole_start = max(0, pat_start - 9)
    pole_low = min(ctx.lows[pole_start : pat_start + 1])
    pole_high = max(ctx.highs[pole_start : pat_start + 1])
    pole_amp = pole_high - pole_low
    if pole_amp < 2.6 * atr or channel_gap > 0.60 * pole_amp:
        return None
    # 牛旗：急涨旗杆后向右下倾斜平行回撤
    if (
        ctx.closes[pat_start] - ctx.opens[pole_start] >= 2.0 * atr
        and -0.45 <= u_norm <= -0.01
        and -0.45 <= l_norm <= -0.01
        and abs(u_norm - l_norm) <= 0.12
    ):
        return "bull_flag"
    # 熊旗：急跌旗杆后向右上倾斜平行反抽
    if (
        ctx.opens[pole_start] - ctx.closes[pat_start] >= 2.0 * atr
        and 0.01 <= u_norm <= 0.45
        and 0.01 <= l_norm <= 0.45
        and abs(u_norm - l_norm) <= 0.12
    ):
        return "bear_flag"
    return None


def _detect_double_top_bottom(
    ctx: RecognitionContext,
) -> tuple[CandidateItem, KeyLevelZone] | None:
    atr = ctx.latest_atr
    last_idx = ctx.last_idx
    if atr <= 0 or len(ctx.chain) < 3:
        return None

    # 从最近摆动三元组检查双底 (L1 - H_neck - L2) 与双顶 (H1 - L_neck - H2)
    for pos in range(len(ctx.chain) - 1, 1, -1):
        p1, p_mid, p2 = ctx.chain[pos - 2], ctx.chain[pos - 1], ctx.chain[pos]
        if last_idx - p2.index > 16:
            break
        span = p2.index - p1.index
        if not (6 <= span <= 65):
            continue

        if p1.direction == "low" and p_mid.direction == "high" and p2.direction == "low":
            v1, nk, v2 = ctx.lows[p1.index], ctx.highs[p_mid.index], ctx.lows[p2.index]
            if abs(v1 - v2) > 0.38 * atr or (nk - max(v1, v2)) < 1.8 * atr:
                continue
            if any(
                ctx.lows[k] < min(v1, v2) - 0.15 * atr for k in range(p2.index + 1, last_idx + 1)
            ):
                continue
            return _build_double_reversal(
                ctx,
                is_bottom=True,
                i1=p1.index,
                i2=p2.index,
                v1=v1,
                v2=v2,
                neck_idx=p_mid.index,
                neck_price=nk,
            )

        if p1.direction == "high" and p_mid.direction == "low" and p2.direction == "high":
            v1, nk, v2 = ctx.highs[p1.index], ctx.lows[p_mid.index], ctx.highs[p2.index]
            if abs(v1 - v2) > 0.38 * atr or (min(v1, v2) - nk) < 1.8 * atr:
                continue
            if any(
                ctx.highs[k] > max(v1, v2) + 0.15 * atr for k in range(p2.index + 1, last_idx + 1)
            ):
                continue
            return _build_double_reversal(
                ctx,
                is_bottom=False,
                i1=p1.index,
                i2=p2.index,
                v1=v1,
                v2=v2,
                neck_idx=p_mid.index,
                neck_price=nk,
            )
    return None


def _build_double_reversal(
    ctx: RecognitionContext,
    *,
    is_bottom: bool,
    i1: int,
    i2: int,
    v1: float,
    v2: float,
    neck_idx: int,
    neck_price: float,
) -> tuple[CandidateItem, KeyLevelZone] | None:
    atr = ctx.latest_atr
    last_idx = ctx.last_idx
    broke_idx: int | None = None
    for k in range(i2 + ctx.swing_window, last_idx + 1):
        if is_bottom and ctx.closes[k] > neck_price + 0.15 * atr:
            broke_idx = k
            break
        if not is_bottom and ctx.closes[k] < neck_price - 0.15 * atr:
            broke_idx = k
            break

    if broke_idx is not None:
        bars_ago = last_idx - broke_idx
        if bars_ago > 5:
            return None
        if is_bottom and ctx.last_close <= neck_price:
            return None
        if not is_bottom and ctx.last_close >= neck_price:
            return None
        state: RecognitionState = "breakout"
    else:
        # 右端摆动点尚未确认之前已经越线、且没有确认后的收盘突破：不补一个不可证明的突破。
        if is_bottom and ctx.last_close > neck_price:
            return None
        if not is_bottom and ctx.last_close < neck_price:
            return None
        # 尚未突破颈线：现价需向颈线推进（过半程）才有实战盯盘价值
        mid_level = (neck_price + (max(v1, v2) if is_bottom else min(v1, v2))) / 2.0
        if is_bottom and ctx.last_close < mid_level:
            return None
        if not is_bottom and ctx.last_close > mid_level:
            return None
        state = "testing"
        bars_ago = 0

    direction: DirectionalBias = "bullish" if is_bottom else "bearish"
    family = "double_bottom" if is_bottom else "double_top"
    nk_str = ctx.fmt_price(neck_price)
    p1_str = ctx.fmt_price(v1)
    p2_str = ctx.fmt_price(v2)

    if is_bottom:
        title_zh = "双底反转（颈线已突破）" if state == "breakout" else "双底构筑（颈线待破）"
        title_en = (
            "Double Bottom (Neckline Broken)"
            if state == "breakout"
            else "Double Bottom (Testing Neckline)"
        )
        evidence_zh = f"左底 {p1_str} / 右底 {p2_str} · 颈线 {nk_str}"
        evidence_en = f"Bottoms {p1_str} / {p2_str} · Neckline {nk_str}"
    else:
        title_zh = "双顶反转（颈线已跌破）" if state == "breakout" else "双顶构筑（颈线待破）"
        title_en = (
            "Double Top (Neckline Broken)"
            if state == "breakout"
            else "Double Top (Testing Neckline)"
        )
        evidence_zh = f"左顶 {p1_str} / 右顶 {p2_str} · 颈线 {nk_str}"
        evidence_en = f"Tops {p1_str} / {p2_str} · Neckline {nk_str}"

    fresh_zh, fresh_en = freshness_labels(state, bars_ago)
    anchors = [ctx.anchor(neck_idx, neck_price)]
    draft = ctx.draft(
        "horizontal_line",
        anchors,
        f"[{ctx.timeframe} 识别] {title_zh} · 颈线 {nk_str}",
        f"[{ctx.timeframe}] {title_en} · Neckline {nk_str}",
    )
    cand = CandidateItem(
        item_id=stable_item_id(family, direction, [ctx.anchor(i1, v1), ctx.anchor(i2, v2)]),
        category="classic_pattern",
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
        score=62.0 + (16.0 if state == "breakout" else 6.0),
        start_idx=i1,
        end_idx=last_idx,
        reference_price=neck_price,
        preview_draft=draft,
        adopt_draft=draft,
    )
    zone = KeyLevelZone(
        price=neck_price,
        label_zh=f"{'双底' if is_bottom else '双顶'}颈线 {nk_str}",
        label_en=f"{'Double bottom' if is_bottom else 'Double top'} neckline {nk_str}",
        category="classic_pattern",
        family=family,
        direction=direction,
    )
    return cand, zone


def _detect_head_and_shoulders(
    ctx: RecognitionContext,
) -> tuple[CandidateItem, KeyLevelZone] | None:
    atr = ctx.latest_atr
    last_idx = ctx.last_idx
    if atr <= 0 or len(ctx.chain) < 5:
        return None

    for pos in range(len(ctx.chain) - 1, 3, -1):
        ls, nk1, hd, nk2, rs = ctx.chain[pos - 4 : pos + 1]
        if last_idx - rs.index > 16:
            break
        left_span = hd.index - ls.index
        right_span = rs.index - hd.index
        if left_span < 4 or right_span < 4 or not (0.33 <= right_span / left_span <= 3.0):
            continue
        nk_span = nk2.index - nk1.index
        if nk_span < 4:
            continue

        # 头肩底：LS(low) - NK1(high) - H(low) - NK2(high) - RS(low)
        if ls.direction == "low" and hd.direction == "low" and rs.direction == "low":
            ls_p, hd_p, rs_p = ctx.lows[ls.index], ctx.lows[hd.index], ctx.lows[rs.index]
            nk1_p, nk2_p = ctx.highs[nk1.index], ctx.highs[nk2.index]
            if hd_p > min(ls_p, rs_p) - 0.8 * atr or abs(ls_p - rs_p) > 0.65 * atr:
                continue
            if any(ctx.lows[k] < hd_p - 0.15 * atr for k in range(rs.index + 1, last_idx + 1)):
                continue
            nk_slope = (nk2_p - nk1_p) / nk_span
            if abs(nk_slope) > 0.25 * atr:
                continue
            res = _build_hs_candidate(
                ctx,
                inverse=True,
                ls_idx=ls.index,
                rs_idx=rs.index,
                hd_price=hd_p,
                nk1_idx=nk1.index,
                nk1_p=nk1_p,
                nk2_idx=nk2.index,
                nk2_p=nk2_p,
                nk_slope=nk_slope,
            )
            if res is not None:
                return res

        # 头肩顶：LS(high) - NK1(low) - H(high) - NK2(low) - RS(high)
        if ls.direction == "high" and hd.direction == "high" and rs.direction == "high":
            ls_p, hd_p, rs_p = ctx.highs[ls.index], ctx.highs[hd.index], ctx.highs[rs.index]
            nk1_p, nk2_p = ctx.lows[nk1.index], ctx.lows[nk2.index]
            if hd_p < max(ls_p, rs_p) + 0.8 * atr or abs(ls_p - rs_p) > 0.65 * atr:
                continue
            if any(ctx.highs[k] > hd_p + 0.15 * atr for k in range(rs.index + 1, last_idx + 1)):
                continue
            nk_slope = (nk2_p - nk1_p) / nk_span
            if abs(nk_slope) > 0.25 * atr:
                continue
            res = _build_hs_candidate(
                ctx,
                inverse=False,
                ls_idx=ls.index,
                rs_idx=rs.index,
                hd_price=hd_p,
                nk1_idx=nk1.index,
                nk1_p=nk1_p,
                nk2_idx=nk2.index,
                nk2_p=nk2_p,
                nk_slope=nk_slope,
            )
            if res is not None:
                return res
    return None


def _build_hs_candidate(
    ctx: RecognitionContext,
    *,
    inverse: bool,
    ls_idx: int,
    rs_idx: int,
    hd_price: float,
    nk1_idx: int,
    nk1_p: float,
    nk2_idx: int,
    nk2_p: float,
    nk_slope: float,
) -> tuple[CandidateItem, KeyLevelZone] | None:
    atr = ctx.latest_atr
    last_idx = ctx.last_idx
    nk_now = nk1_p + nk_slope * (last_idx - nk1_idx)
    if nk_now <= 0:
        return None

    broke_idx: int | None = None
    for k in range(rs_idx + ctx.swing_window, last_idx + 1):
        nky = nk1_p + nk_slope * (k - nk1_idx)
        if inverse and ctx.closes[k] > nky + 0.15 * atr:
            broke_idx = k
            break
        if not inverse and ctx.closes[k] < nky - 0.15 * atr:
            broke_idx = k
            break

    if broke_idx is not None:
        bars_ago = last_idx - broke_idx
        if bars_ago > 5:
            return None
        if inverse and ctx.last_close <= nk_now:
            return None
        if not inverse and ctx.last_close >= nk_now:
            return None
        state: RecognitionState = "breakout"
    else:
        if inverse and ctx.last_close > nk_now:
            return None
        if not inverse and ctx.last_close < nk_now:
            return None
        if abs(ctx.last_close - nk_now) > 1.8 * atr:
            return None
        state = "testing"
        bars_ago = 0

    direction: DirectionalBias = "bullish" if inverse else "bearish"
    family = "inverse_head_and_shoulders" if inverse else "head_and_shoulders"
    nk_str = ctx.fmt_price(nk_now)
    hd_str = ctx.fmt_price(hd_price)

    if inverse:
        title_zh = "头肩底反转（颈线已突破）" if state == "breakout" else "头肩底构筑（右肩成型）"
        title_en = (
            "Inverse Head & Shoulders (Broken)"
            if state == "breakout"
            else "Inverse Head & Shoulders (Testing Neckline)"
        )
    else:
        title_zh = "头肩顶反转（颈线已跌破）" if state == "breakout" else "头肩顶构筑（右肩成型）"
        title_en = (
            "Head & Shoulders Top (Broken)"
            if state == "breakout"
            else "Head & Shoulders Top (Testing Neckline)"
        )

    fresh_zh, fresh_en = freshness_labels(state, bars_ago)
    evidence_zh = f"头部极值 {hd_str} · 当前颈线位 {nk_str}"
    evidence_en = f"Head {hd_str} · Neckline {nk_str}"

    anchors = [ctx.anchor(nk1_idx, nk1_p), ctx.anchor(last_idx, nk_now)]
    id_anchors = [ctx.anchor(nk1_idx, nk1_p), ctx.anchor(nk2_idx, nk2_p)]
    draft = ctx.draft(
        "trend_line",
        anchors,
        f"[{ctx.timeframe} 识别] {title_zh} · 颈线 {nk_str}",
        f"[{ctx.timeframe}] {title_en} · Neckline {nk_str}",
    )
    cand = CandidateItem(
        item_id=stable_item_id(family, direction, id_anchors),
        category="classic_pattern",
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
        score=66.0 + (16.0 if state == "breakout" else 8.0),
        start_idx=ls_idx,
        end_idx=last_idx,
        reference_price=nk_now,
        preview_draft=draft,
        adopt_draft=draft,
    )
    zone = KeyLevelZone(
        price=nk_now,
        label_zh=f"{'头肩底' if inverse else '头肩顶'}颈线 {nk_str}",
        label_en=f"{'Inv. H&S' if inverse else 'H&S'} neckline {nk_str}",
        category="classic_pattern",
        family=family,
        direction=direction,
    )
    return cand, zone
