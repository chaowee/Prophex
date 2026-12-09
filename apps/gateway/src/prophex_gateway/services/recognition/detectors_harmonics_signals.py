"""谐波形态（含 PRZ 投影）、指标顶底背离与关键位门控 K 线反转信号检测器。"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Final

from prophex_gateway.contracts import SHARED_CONSTANTS
from prophex_gateway.models.recognition import RecognitionDirection, RecognitionState
from prophex_gateway.models.technical import IndicatorSpec
from prophex_gateway.services.recognition.context import (
    CandidateItem,
    KeyLevelZone,
    RecognitionContext,
    freshness_labels,
    stable_item_id,
)
from prophex_gateway.services.technical.candle_signals import candle_signals_at
from prophex_gateway.services.technical.divergence import divergence_readings
from prophex_gateway.services.technical.indicator_names import (
    format_divergence_indicator_names,
)

_HARMONIC_LABELS: Final[dict[str, tuple[str, str]]] = {
    "gartley": ("加特利", "Gartley"),
    "bat": ("蝙蝠", "Bat"),
    "butterfly": ("蝴蝶", "Butterfly"),
    "crab": ("螃蟹", "Crab"),
    "deep_crab": ("深海蟹", "Deep Crab"),
    "shark": ("鲨鱼", "Shark"),
    "five_o": ("5-0", "5-0"),
    "cypher": ("赛弗", "Cypher"),
}

DEFAULT_DIVERGENCE_SPECS: Final[tuple[IndicatorSpec, ...]] = (
    IndicatorSpec(type="macd", params=[12, 26, 9]),
    IndicatorSpec(type="rsi", params=[14]),
    IndicatorSpec(type="cvd", params=[20]),
    IndicatorSpec(type="obv", params=[30]),
)


def detect_harmonics_and_signals(
    ctx: RecognitionContext,
    *,
    key_zones: Sequence[KeyLevelZone],
    extra_indicators: Sequence[IndicatorSpec] = (),
) -> list[CandidateItem]:
    items: list[CandidateItem] = []

    harmonic_items, harmonic_zones = _detect_harmonics(ctx)
    items.extend(harmonic_items)

    all_zones = [*key_zones, *harmonic_zones]
    items.extend(_detect_divergences(ctx, extra_indicators=extra_indicators))
    items.extend(_detect_location_gated_candles(ctx, key_zones=all_zones))

    return items


def _widened_band(family: str, key: str) -> tuple[float, float] | None:
    harmonics_cfg = SHARED_CONSTANTS["harmonics"]
    tol = float(harmonics_cfg["band_tolerance"])
    family_bands = harmonics_cfg["bands"].get(family, {})
    raw = family_bands.get(key)
    if raw is None:
        return None
    return max(0.0, float(raw[0]) - tol), float(raw[1]) + tol


def _detect_harmonics(
    ctx: RecognitionContext,
) -> tuple[list[CandidateItem], list[KeyLevelZone]]:
    atr = ctx.latest_atr
    last_idx = ctx.last_idx
    if atr <= 0 or len(ctx.chain) < 4:
        return [], []

    families = tuple(SHARED_CONSTANTS["harmonics"]["bands"].keys())
    items: list[CandidateItem] = []
    zones: list[KeyLevelZone] = []

    def _pivot_price(idx: int, direction: str) -> float:
        return ctx.highs[idx] if direction == "high" else ctx.lows[idx]

    # 1. 已成型五点 XABCD 谐波
    if len(ctx.chain) >= 5:
        for pos in range(len(ctx.chain) - 1, 3, -1):
            pts = ctx.chain[pos - 4 : pos + 1]
            d_pt = pts[4]
            pivot_age = last_idx - d_pt.index
            if pivot_age > 15:
                break
            bars_ago = max(0, pivot_age - ctx.swing_window)
            x, a, b, c, d = (_pivot_price(p.index, p.direction) for p in pts)
            xa, ab, bc, xc = abs(x - a), abs(a - b), abs(b - c), abs(x - c)
            if xa <= 0 or ab <= 0 or bc <= 0:
                continue
            bullish = x < a and b < a and c > b and d < c
            bearish = x > a and b > a and c < b and d > c
            if not (bullish or bearish):
                continue
            # 确认 D 点之后未被大幅打穿失效
            if bullish and any(
                ctx.lows[k] < d - 0.5 * atr for k in range(d_pt.index + 1, last_idx + 1)
            ):
                continue
            if bearish and any(
                ctx.highs[k] > d + 0.5 * atr for k in range(d_pt.index + 1, last_idx + 1)
            ):
                continue

            ratios: dict[str, float] = {
                "ab_xa": ab / xa,
                "bc_ab": bc / ab,
                "cd_bc": abs(c - d) / bc,
                "ad_xa": abs(a - d) / xa,
            }
            if xc > 0:
                ratios["cd_xc"] = abs(c - d) / xc

            matched = [
                fam
                for fam in families
                if all(
                    (band := _widened_band(fam, key)) is not None
                    and key in ratios
                    and band[0] <= ratios[key] <= band[1]
                    for key in SHARED_CONSTANTS["harmonics"]["bands"][fam]
                )
            ]
            if not matched:
                continue

            def _family_error(
                family_name: str,
                measured: dict[str, float] = ratios,
            ) -> float:
                family_bands = SHARED_CONSTANTS["harmonics"]["bands"][family_name]
                errs: list[float] = []
                for key, raw_band in family_bands.items():
                    mid = (float(raw_band[0]) + float(raw_band[1])) / 2.0
                    errs.append(abs(measured[key] - mid) / max(mid, 1e-6))
                return sum(errs) / max(len(errs), 1)

            fam = min(matched, key=_family_error)
            fam_zh, fam_en = _HARMONIC_LABELS.get(fam, (fam, fam))
            direction: RecognitionDirection = "bullish" if bullish else "bearish"
            dist_atr = abs(ctx.last_close - d) / atr
            state: RecognitionState = "testing" if dist_atr <= 0.7 else "active"
            fresh_zh, fresh_en = freshness_labels(state, bars_ago)
            d_str = ctx.fmt_price(d)

            title_zh = f"{'看涨' if bullish else '看跌'}{fam_zh}谐波"
            title_en = f"{'Bullish' if bullish else 'Bearish'} {fam_en} Harmonic"
            evidence_zh = (
                f"AB/XA {ratios['ab_xa']:.2f} · BC/AB {ratios['bc_ab']:.2f} · "
                f"AD/XA {ratios['ad_xa']:.2f} · 反转点 {d_str}"
            )
            evidence_en = (
                f"AB/XA {ratios['ab_xa']:.2f} · BC/AB {ratios['bc_ab']:.2f} · "
                f"AD/XA {ratios['ad_xa']:.2f} · D at {d_str}"
            )
            anchors = [
                ctx.anchor(pts[0].index, x),
                ctx.anchor(pts[1].index, a),
                ctx.anchor(pts[2].index, b),
                ctx.anchor(pts[3].index, c),
                ctx.anchor(pts[4].index, d),
            ]
            draft = ctx.draft(
                "harmonic",
                anchors,
                f"[{ctx.timeframe} 识别] {title_zh} ({d_str})",
                f"[{ctx.timeframe}] {title_en} ({d_str})",
            )
            items.append(
                CandidateItem(
                    item_id=stable_item_id(f"harmonic_{fam}", direction, anchors),
                    category="classic_pattern",
                    family="harmonic",
                    direction=direction,
                    state=state,
                    title_zh=title_zh,
                    title_en=title_en,
                    freshness_zh=fresh_zh,
                    freshness_en=fresh_en,
                    evidence_zh=evidence_zh,
                    evidence_en=evidence_en,
                    bars_ago=bars_ago,
                    score=65.0 + (12.0 if state == "testing" else 0.0),
                    start_idx=pts[0].index,
                    end_idx=last_idx,
                    reference_price=d,
                    preview_draft=draft,
                    adopt_draft=draft,
                )
            )
            zones.append(
                KeyLevelZone(
                    price=d,
                    label_zh=f"{fam_zh}谐波反转位 {d_str}",
                    label_en=f"{fam_en} D {d_str}",
                    category="classic_pattern",
                    family="harmonic",
                    direction=direction,
                )
            )
            break

    # 2. 成型中四点 XABC → 潜在反转区 PRZ 投影预警
    if not items and len(ctx.chain) >= 4:
        pts4 = ctx.chain[-4:]
        if last_idx - pts4[3].index <= 20:
            x, a, b, c = (_pivot_price(p.index, p.direction) for p in pts4)
            xa, ab, bc = abs(x - a), abs(a - b), abs(b - c)
            bullish4 = x < a and b < a and c > b
            bearish4 = x > a and b > a and c < b
            if xa > 0 and ab > 0 and bc > 0 and (bullish4 or bearish4):
                partial = {"ab_xa": ab / xa, "bc_ab": bc / ab}
                prz_candidates: list[tuple[str, float, float]] = []
                for fam in families:
                    fam_spec = SHARED_CONSTANTS["harmonics"]["bands"][fam]
                    partial_keys = [k for k in ("ab_xa", "bc_ab") if k in fam_spec]
                    if not all(
                        (band := _widened_band(fam, k)) is not None
                        and band[0] <= partial[k] <= band[1]
                        for k in partial_keys
                    ):
                        continue
                    proj_key = "cd_xc" if "cd_xc" in fam_spec else "ad_xa"
                    proj_band = _widened_band(fam, proj_key)
                    if proj_band is None:
                        continue
                    anchor_val = c if proj_key == "cd_xc" else a
                    p_low_raw = anchor_val + proj_band[0] * (x - anchor_val)
                    p_high_raw = anchor_val + proj_band[1] * (x - anchor_val)
                    low_b, high_b = min(p_low_raw, p_high_raw), max(p_low_raw, p_high_raw)
                    if high_b > 0 and low_b > 0:
                        prz_candidates.append((fam, low_b, high_b))

                for fam, low_b, high_b in prz_candidates:
                    prz_mid = (low_b + high_b) / 2.0
                    # 现价必须朝 D 方向运行且进入 PRZ 预警射程（≤1.4 ATR）
                    if bullish4 and not (
                        ctx.last_close < c and abs(ctx.last_close - prz_mid) <= 1.4 * atr
                    ):
                        continue
                    if bearish4 and not (
                        ctx.last_close > c and abs(ctx.last_close - prz_mid) <= 1.4 * atr
                    ):
                        continue
                    fam_zh, fam_en = _HARMONIC_LABELS.get(fam, (fam, fam))
                    direction = "bullish" if bullish4 else "bearish"
                    fresh_zh, fresh_en = freshness_labels("forming_prz", 0)
                    lo_str, hi_str = ctx.fmt_price(low_b), ctx.fmt_price(high_b)
                    mid_str = ctx.fmt_price(prz_mid)
                    title_zh = f"{'看涨' if bullish4 else '看跌'}{fam_zh}潜在反转区（投影）"
                    title_en = f"Projected {'Bullish' if bullish4 else 'Bearish'} {fam_en} PRZ"
                    evidence_zh = (
                        f"前三腿已达标（AB/XA {partial['ab_xa']:.2f} · BC/AB {partial['bc_ab']:.2f}）· "
                        f"投影反转带 {lo_str}–{hi_str}"
                    )
                    evidence_en = (
                        f"AB/XA {partial['ab_xa']:.2f} · BC/AB {partial['bc_ab']:.2f} · "
                        f"Projected PRZ {lo_str}–{hi_str}"
                    )
                    anchors = [
                        ctx.anchor(pts4[0].index, x),
                        ctx.anchor(pts4[1].index, a),
                        ctx.anchor(pts4[2].index, b),
                        ctx.anchor(pts4[3].index, c),
                        ctx.anchor(last_idx, prz_mid),
                    ]
                    draft = ctx.draft(
                        "harmonic",
                        anchors,
                        f"[{ctx.timeframe} 投影] {title_zh} {lo_str}–{hi_str}",
                        f"[{ctx.timeframe} Projection] {title_en} {lo_str}–{hi_str}",
                    )
                    items.append(
                        CandidateItem(
                            item_id=stable_item_id(f"harmonic_prz_{fam}", direction, anchors[:4]),
                            category="classic_pattern",
                            family="harmonic",
                            direction=direction,
                            state="forming_prz",
                            title_zh=title_zh,
                            title_en=title_en,
                            freshness_zh=fresh_zh,
                            freshness_en=fresh_en,
                            evidence_zh=evidence_zh,
                            evidence_en=evidence_en,
                            bars_ago=0,
                            score=63.0,
                            start_idx=pts4[0].index,
                            end_idx=last_idx,
                            reference_price=prz_mid,
                            preview_draft=draft,
                            adopt_draft=draft,
                        )
                    )
                    zones.append(
                        KeyLevelZone(
                            price=prz_mid,
                            label_zh=f"{fam_zh}投影反转区 {mid_str}",
                            label_en=f"{fam_en} PRZ {mid_str}",
                            category="classic_pattern",
                            family="harmonic",
                            direction=direction,
                        )
                    )
                    break

    return items, zones


def _detect_divergences(
    ctx: RecognitionContext,
    *,
    extra_indicators: Sequence[IndicatorSpec],
) -> list[CandidateItem]:
    seen_types: set[str] = set()
    specs: list[IndicatorSpec] = []
    for spec in (*DEFAULT_DIVERGENCE_SPECS, *extra_indicators):
        if spec.type not in seen_types:
            seen_types.add(spec.type)
            specs.append(spec)

    div_series = ctx.divergence_series(specs)
    readings = divergence_readings(
        ctx.candles,
        ctx.highs,
        ctx.lows,
        div_series,
        window=ctx.swing_window,
    )

    atr = ctx.latest_atr
    last_idx = ctx.last_idx
    grouped: dict[tuple[int, int, str], list[tuple[str, str, str, str, str, str, int]]] = {}
    first_meta: dict[tuple[int, int, str], tuple[float, float]] = {}

    for r in readings:
        if r.bars_since_right > 18:
            continue
        is_bull = r.kind == "bullish_regular"
        r_price = float(r.right_price)
        l_price = float(r.left_price)
        if is_bull and any(
            ctx.lows[k] < r_price - 0.6 * atr for k in range(r.right_index + 1, last_idx + 1)
        ):
            continue
        if not is_bull and any(
            ctx.highs[k] > r_price + 0.6 * atr for k in range(r.right_index + 1, last_idx + 1)
        ):
            continue

        key = (r.left_index, r.right_index, r.kind)
        zh_title, zh_detail, en_title, en_detail = format_divergence_indicator_names(r.indicator)
        bucket = grouped.setdefault(key, [])
        if all(existing[0] != zh_title for existing in bucket):
            bucket.append(
                (
                    zh_title,
                    zh_detail,
                    en_title,
                    en_detail,
                    r.left_indicator,
                    r.right_indicator,
                    r.bars_since_right,
                )
            )
            first_meta[key] = (l_price, r_price)

    items: list[CandidateItem] = []
    for (left_idx, right_idx, kind), ind_list in grouped.items():
        l_price, r_price = first_meta[(left_idx, right_idx, kind)]
        is_bull = kind == "bullish_regular"
        direction: RecognitionDirection = "bullish" if is_bull else "bearish"
        bars_ago = max(0, ind_list[0][6] - ctx.swing_window)
        names_zh = " / ".join(entry[0] for entry in ind_list[:3])
        names_en = " / ".join(entry[2] for entry in ind_list[:3])
        _, zh_detail, _, en_detail, l_ind, r_ind, _ = ind_list[0]

        title_zh = f"{names_zh} 常规{'底背离' if is_bull else '顶背离'}"
        title_en = f"{names_en} Regular {'Bullish' if is_bull else 'Bearish'} Divergence"
        fresh_zh = f"右端确认 · {bars_ago} 根前" if bars_ago > 0 else "最新摆动确认"
        fresh_en = f"{bars_ago}b since pivot" if bars_ago > 0 else "Just confirmed"

        lp_str, rp_str = ctx.fmt_price(l_price), ctx.fmt_price(r_price)
        evidence_zh = f"价格 {lp_str} → {rp_str} · {zh_detail} {l_ind} → {r_ind}"
        evidence_en = f"Price {lp_str} → {rp_str} · {en_detail} {l_ind} → {r_ind}"

        anchors = [ctx.anchor(left_idx, l_price), ctx.anchor(right_idx, r_price)]
        draft = ctx.draft(
            "trend_line",
            anchors,
            f"[{ctx.timeframe} 识别] {title_zh}",
            f"[{ctx.timeframe}] {title_en}",
        )
        items.append(
            CandidateItem(
                item_id=stable_item_id("divergence", direction, anchors),
                category="signal_divergence",
                family="divergence",
                direction=direction,
                state="active",
                title_zh=title_zh,
                title_en=title_en,
                freshness_zh=fresh_zh,
                freshness_en=fresh_en,
                evidence_zh=evidence_zh,
                evidence_en=evidence_en,
                bars_ago=bars_ago,
                score=56.0 + len(ind_list) * 7.0 - bars_ago * 1.2,
                start_idx=left_idx,
                end_idx=right_idx,
                reference_price=r_price,
                preview_draft=draft,
                adopt_draft=draft,
            )
        )
        if len(items) >= 3:
            break

    return items


def _detect_location_gated_candles(
    ctx: RecognitionContext,
    *,
    key_zones: Sequence[KeyLevelZone],
) -> list[CandidateItem]:
    atr = ctx.latest_atr
    last_idx = ctx.last_idx
    if atr <= 0 or last_idx < 5:
        return []

    items: list[CandidateItem] = []
    prior_highs = [
        p for p in ctx.chain if p.direction == "high" and p.index <= last_idx - ctx.swing_window
    ]
    prior_lows = [
        p for p in ctx.chain if p.direction == "low" and p.index <= last_idx - ctx.swing_window
    ]

    for idx in range(last_idx, max(1, last_idx - 3) - 1, -1):
        bars_ago = last_idx - idx
        sigs = candle_signals_at(ctx.candles, idx)
        hi, lo, cl, op = ctx.highs[idx], ctx.lows[idx], ctx.closes[idx], ctx.opens[idx]

        # 1. 优先检查经典 2B 假突破收回（刺破前显著摆动高低点后收盘拉回）
        reclaim_bull = next(
            (
                p
                for p in reversed(prior_lows[-4:])
                if lo < ctx.lows[p.index] - 0.06 * atr
                and cl > ctx.lows[p.index] + 0.04 * atr
                and all(
                    ctx.closes[k] >= ctx.lows[p.index] - 0.1 * atr for k in range(p.index + 1, idx)
                )
            ),
            None,
        )
        if reclaim_bull is not None:
            sw_str = ctx.fmt_price(ctx.lows[reclaim_bull.index])
            items.append(
                _build_candle_item(
                    ctx,
                    idx=idx,
                    bars_ago=bars_ago,
                    direction="bullish",
                    marker_price=lo,
                    title_zh="前低假跌破收回（2B 反转）",
                    title_en="Prior Swing Low Sweep & Reclaim (2B)",
                    evidence_zh=f"下影刺破前低 {sw_str} 至 {ctx.fmt_price(lo)}，收盘拉回 {ctx.fmt_price(cl)}",
                    evidence_en=f"Pierced prior low {sw_str} to {ctx.fmt_price(lo)}, closed back at {ctx.fmt_price(cl)}",
                    score=68.0 - bars_ago * 4.0,
                )
            )
            if len(items) >= 2:
                break
            continue

        reclaim_bear = next(
            (
                p
                for p in reversed(prior_highs[-4:])
                if hi > ctx.highs[p.index] + 0.06 * atr
                and cl < ctx.highs[p.index] - 0.04 * atr
                and all(
                    ctx.closes[k] <= ctx.highs[p.index] + 0.1 * atr for k in range(p.index + 1, idx)
                )
            ),
            None,
        )
        if reclaim_bear is not None:
            sw_str = ctx.fmt_price(ctx.highs[reclaim_bear.index])
            items.append(
                _build_candle_item(
                    ctx,
                    idx=idx,
                    bars_ago=bars_ago,
                    direction="bearish",
                    marker_price=hi,
                    title_zh="前高假突破收回（2B 反转）",
                    title_en="Prior Swing High Sweep & Reclaim (2B)",
                    evidence_zh=f"上影刺破前高 {sw_str} 至 {ctx.fmt_price(hi)}，收盘跌回 {ctx.fmt_price(cl)}",
                    evidence_en=f"Pierced prior high {sw_str} to {ctx.fmt_price(hi)}, closed back at {ctx.fmt_price(cl)}",
                    score=68.0 - bars_ago * 4.0,
                )
            )
            if len(items) >= 2:
                break
            continue

        # 2. 位置门控的经典 K 线信号（必须触及已识别的关键结构位才产出）
        if not key_zones or (hi - lo) < 0.35 * atr:
            continue

        matched_support = next(
            (
                z
                for z in key_zones
                if z.direction in {"bullish", "neutral"}
                and lo - 0.25 * atr <= z.price <= hi + 0.15 * atr
                and cl >= z.price - 0.10 * atr
            ),
            None,
        )
        matched_resistance = next(
            (
                z
                for z in key_zones
                if z.direction in {"bearish", "neutral"}
                and lo - 0.15 * atr <= z.price <= hi + 0.25 * atr
                and cl <= z.price + 0.10 * atr
            ),
            None,
        )

        if matched_support is not None and (
            sigs["bullish_engulfing"] or (sigs["long_lower_wick"] and cl >= op)
        ):
            pat_zh = "看涨吞没" if sigs["bullish_engulfing"] else "锤子线长下影拒斥"
            pat_en = (
                "Bullish Engulfing" if sigs["bullish_engulfing"] else "Bullish Hammer Rejection"
            )
            items.append(
                _build_candle_item(
                    ctx,
                    idx=idx,
                    bars_ago=bars_ago,
                    direction="bullish",
                    marker_price=lo,
                    title_zh=f"关键位{pat_zh}",
                    title_en=f"{pat_en} at Key Level",
                    evidence_zh=f"回测「{matched_support.label_zh}」收出{pat_zh}（收于 {ctx.fmt_price(cl)}）",
                    evidence_en=f"Tested {matched_support.label_en} and printed {pat_en} (close {ctx.fmt_price(cl)})",
                    score=61.0 - bars_ago * 4.0,
                )
            )
        elif matched_resistance is not None and (
            sigs["bearish_engulfing"] or (sigs["long_upper_wick"] and cl <= op)
        ):
            pat_zh = "看跌吞没" if sigs["bearish_engulfing"] else "射击之星长上影受阻"
            pat_en = "Bearish Engulfing" if sigs["bearish_engulfing"] else "Shooting Star Rejection"
            items.append(
                _build_candle_item(
                    ctx,
                    idx=idx,
                    bars_ago=bars_ago,
                    direction="bearish",
                    marker_price=hi,
                    title_zh=f"关键位{pat_zh}",
                    title_en=f"{pat_en} at Key Level",
                    evidence_zh=f"触及「{matched_resistance.label_zh}」收出{pat_zh}（收于 {ctx.fmt_price(cl)}）",
                    evidence_en=f"Tested {matched_resistance.label_en} and printed {pat_en} (close {ctx.fmt_price(cl)})",
                    score=61.0 - bars_ago * 4.0,
                )
            )
        elif (matched_support is not None or matched_resistance is not None) and sigs["doji"]:
            zone = matched_support or matched_resistance
            assert zone is not None
            items.append(
                _build_candle_item(
                    ctx,
                    idx=idx,
                    bars_ago=bars_ago,
                    direction="neutral",
                    marker_price=cl,
                    title_zh="关键位十字星驻留",
                    title_en="Key-Level Doji Indecision",
                    evidence_zh=f"在「{zone.label_zh}」附近收十字星，多空分歧加剧",
                    evidence_en=f"Doji printed at {zone.label_en}",
                    score=50.0 - bars_ago * 4.0,
                )
            )

        if len(items) >= 2:
            break

    return items


def _build_candle_item(
    ctx: RecognitionContext,
    *,
    idx: int,
    bars_ago: int,
    direction: RecognitionDirection,
    marker_price: float,
    title_zh: str,
    title_en: str,
    evidence_zh: str,
    evidence_en: str,
    score: float,
) -> CandidateItem:
    fresh_zh = "最新收盘 K 线" if bars_ago == 0 else f"{bars_ago} 根前收盘"
    fresh_en = "Latest closed bar" if bars_ago == 0 else f"{bars_ago}b ago"
    anchors = [ctx.anchor(idx, marker_price)]
    draft = ctx.draft(
        "marker",
        anchors,
        f"[{ctx.timeframe} 识别] {title_zh}",
        f"[{ctx.timeframe}] {title_en}",
    )
    return CandidateItem(
        item_id=stable_item_id("key_candle", direction, anchors),
        category="signal_divergence",
        family="key_candle",
        direction=direction,
        state="testing" if bars_ago == 0 else "active",
        title_zh=title_zh,
        title_en=title_en,
        freshness_zh=fresh_zh,
        freshness_en=fresh_en,
        evidence_zh=evidence_zh,
        evidence_en=evidence_en,
        bars_ago=bars_ago,
        score=score,
        start_idx=max(0, idx - 3),
        end_idx=idx,
        reference_price=marker_price,
        preview_draft=draft,
        adopt_draft=draft,
    )
