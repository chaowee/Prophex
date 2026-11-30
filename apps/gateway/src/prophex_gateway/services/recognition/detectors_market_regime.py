"""高阶盘面结构检测器：POC 筹码峰与高量带、顺势隐性背离、BOLL/KC 挤压蓄势带、波段极值锚定 VWAP 回测。"""

from __future__ import annotations

import math
import re
from collections.abc import Sequence

from prophex_gateway.models.recognition import RecognitionDirection, RecognitionState
from prophex_gateway.models.technical import IndicatorSpec
from prophex_gateway.services.infra.price_metrics import reference_range
from prophex_gateway.services.market.market_levels import volume_profile_zones
from prophex_gateway.services.recognition.context import (
    CandidateItem,
    KeyLevelZone,
    RecognitionContext,
    freshness_labels,
    pct_distance_str,
    stable_item_id,
)
from prophex_gateway.services.recognition.detectors_harmonics_signals import (
    DEFAULT_DIVERGENCE_SPECS,
)
from prophex_gateway.services.technical.indicator_names import (
    format_divergence_indicator_names,
)
from prophex_gateway.services.technical.indicator_semantics import evaluate_indicators
from prophex_gateway.services.technical.indicators import _ema, _format_number

_RANGE_NUM_RE = re.compile(r"([+-]?(?:\d+(?:\.\d+)?|\.\d+))")


def detect_market_regime_structures(
    ctx: RecognitionContext,
    *,
    extra_indicators: Sequence[IndicatorSpec] = (),
) -> tuple[list[CandidateItem], list[KeyLevelZone]]:
    """统一扫描筹码分布位、BOLL/KC 挤压蓄势带、波段极值锚定 VWAP 与趋势门控隐性背离。"""
    items: list[CandidateItem] = []
    zones: list[KeyLevelZone] = []

    vp_items, vp_zones = _detect_volume_profile_nodes(ctx)
    items.extend(vp_items)
    zones.extend(vp_zones)

    sq_item, sq_zones = _detect_bollinger_keltner_squeeze(ctx)
    if sq_item is not None:
        items.append(sq_item)
        zones.extend(sq_zones)

    vwap_items, vwap_zones = _detect_swing_anchored_vwap(ctx)
    items.extend(vwap_items)
    zones.extend(vwap_zones)

    items.extend(_detect_hidden_divergences(ctx, extra_indicators=extra_indicators))
    return items, zones


def _parse_price_pair(raw: str) -> tuple[float, float] | None:
    nums = [float(m) for m in _RANGE_NUM_RE.findall(raw)]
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

    vp = volume_profile_zones(ctx.candles, reference_range(ctx.candles))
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
            draft = ctx.draft(
                "horizontal_line",
                anchors,
                f"[{ctx.timeframe} 识别] {title_zh} {poc_str}",
                f"[{ctx.timeframe}] {title_en} {poc_str}",
            )
            items.append(
                CandidateItem(
                    item_id=stable_item_id("volume_poc", direction, anchors),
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
        draft = ctx.draft(
            "rectangle",
            anchors,
            f"[{ctx.timeframe} 识别] {hvn_zh} {lo_str}–{hi_str}",
            f"[{ctx.timeframe}] {hvn_en} {lo_str}–{hi_str}",
        )
        items.append(
            CandidateItem(
                item_id=stable_item_id("volume_hvn", hvn_dir, anchors),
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


def _detect_bollinger_keltner_squeeze(
    ctx: RecognitionContext,
) -> tuple[CandidateItem | None, list[KeyLevelZone]]:
    closes = list(ctx.closes)
    highs = list(ctx.highs)
    lows = list(ctx.lows)
    n = len(closes)
    atr = ctx.latest_atr
    if n < 28 or atr <= 0:
        return None, []

    period = 20
    kc_mid = _ema(closes, period)
    tr: list[float] = [
        highs[i] - lows[i]
        if i == 0
        else max(highs[i] - lows[i], abs(highs[i] - closes[i - 1]), abs(lows[i] - closes[i - 1]))
        for i in range(n)
    ]
    kc_atr: list[float | None] = [None] * n
    kc_atr[period - 1] = sum(tr[:period]) / period
    for i in range(period, n):
        prev_atr = kc_atr[i - 1]
        assert prev_atr is not None
        kc_atr[i] = (prev_atr * (period - 1) + tr[i]) / period

    squeeze_flags: list[bool] = [False] * n
    for i in range(period - 1, n):
        mid_k = kc_mid[i]
        atr_k = kc_atr[i]
        if mid_k is None or atr_k is None:
            continue
        win = closes[i + 1 - period : i + 1]
        b_mid = sum(win) / period
        b_std = math.sqrt(sum((val - b_mid) ** 2 for val in win) / period)
        b_up, b_dn = b_mid + 2.0 * b_std, b_mid - 2.0 * b_std
        k_up, k_dn = mid_k + 1.5 * atr_k, mid_k - 1.5 * atr_k
        squeeze_flags[i] = b_up < k_up and b_dn > k_dn

    last_idx = ctx.last_idx
    # 情形 A：当前仍处在连续挤压蓄势中（≥ 4 根）
    active_run = 0
    cursor = last_idx
    while cursor >= 0 and squeeze_flags[cursor]:
        active_run += 1
        cursor -= 1

    if active_run >= 4:
        sq_start = last_idx - active_run + 1
        upper = max(highs[sq_start : last_idx + 1])
        lower = min(lows[sq_start : last_idx + 1])
        if upper <= lower:
            return None, []
        up_str, lo_str = ctx.fmt_price(upper), ctx.fmt_price(lower)
        fresh_zh, fresh_en = freshness_labels("testing", 0)
        title_zh = "波动率挤压蓄势带（BOLL 缩入 KC）"
        title_en = "Volatility Squeeze Zone (BB Inside KC)"
        evidence_zh = f"布林带连续 {active_run} 根收敛于肯特纳通道内 · 蓄势箱体 {lo_str}–{up_str}"
        evidence_en = f"Bollinger inside Keltner for {active_run} bars · range {lo_str}–{up_str}"
        anchors = [ctx.anchor(sq_start, upper), ctx.anchor(last_idx, lower)]
        draft = ctx.draft(
            "rectangle",
            anchors,
            f"[{ctx.timeframe} 识别] {title_zh} {lo_str}–{up_str}",
            f"[{ctx.timeframe}] {title_en} {lo_str}–{up_str}",
        )
        mid = (upper + lower) / 2.0
        cand = CandidateItem(
            item_id=stable_item_id("volatility_squeeze", "neutral", anchors),
            category="classic_pattern",
            family="volatility_squeeze",
            direction="neutral",
            state="testing",
            title_zh=title_zh,
            title_en=title_en,
            freshness_zh=fresh_zh,
            freshness_en=fresh_en,
            evidence_zh=evidence_zh,
            evidence_en=evidence_en,
            bars_ago=0,
            score=62.0 + min(active_run, 12) * 1.2,
            start_idx=sq_start,
            end_idx=last_idx,
            reference_price=mid,
            preview_draft=draft,
            adopt_draft=draft,
        )
        zones = [
            KeyLevelZone(
                price=upper,
                label_zh=f"挤压蓄势上沿 {up_str}",
                label_en=f"Squeeze upper {up_str}",
                category="classic_pattern",
                family="volatility_squeeze",
                direction="bearish",
            ),
            KeyLevelZone(
                price=lower,
                label_zh=f"挤压蓄势下沿 {lo_str}",
                label_en=f"Squeeze lower {lo_str}",
                category="classic_pattern",
                family="volatility_squeeze",
                direction="bullish",
            ),
        ]
        return cand, zones

    # 情形 B：刚在末 1～2 根结束连续挤压并向一侧有效放量释放
    for release_offset in (0, 1):
        rel_idx = last_idx - release_offset
        if rel_idx < 6 or squeeze_flags[rel_idx]:
            continue
        prior_run = 0
        scan = rel_idx - 1
        while scan >= 0 and squeeze_flags[scan]:
            prior_run += 1
            scan -= 1
        if prior_run < 5:
            continue
        sq_start = rel_idx - prior_run
        upper = max(highs[sq_start:rel_idx])
        lower = min(lows[sq_start:rel_idx])
        if upper <= lower:
            continue
        if ctx.last_close > upper + 0.18 * atr:
            direction: RecognitionDirection = "bullish"
            title_zh = "波动率挤压向上突破释放"
            title_en = "Volatility Squeeze Upside Release"
            ref_p = upper
        elif ctx.last_close < lower - 0.18 * atr:
            direction = "bearish"
            title_zh = "波动率挤压向下跌破释放"
            title_en = "Volatility Squeeze Downside Release"
            ref_p = lower
        else:
            continue
        up_str, lo_str = ctx.fmt_price(upper), ctx.fmt_price(lower)
        fresh_zh, fresh_en = freshness_labels("breakout", release_offset)
        evidence_zh = f"蓄势 {prior_run} 根后张口释放 · 突破前挤压带 {lo_str}–{up_str}"
        evidence_en = f"Released after {prior_run}-bar squeeze · prior box {lo_str}–{up_str}"
        anchors = [ctx.anchor(sq_start, upper), ctx.anchor(last_idx, lower)]
        draft = ctx.draft(
            "rectangle",
            anchors,
            f"[{ctx.timeframe} 识别] {title_zh} {lo_str}–{up_str}",
            f"[{ctx.timeframe}] {title_en} {lo_str}–{up_str}",
        )
        cand = CandidateItem(
            item_id=stable_item_id("volatility_squeeze_release", direction, anchors),
            category="classic_pattern",
            family="volatility_squeeze",
            direction=direction,
            state="breakout",
            title_zh=title_zh,
            title_en=title_en,
            freshness_zh=fresh_zh,
            freshness_en=fresh_en,
            evidence_zh=evidence_zh,
            evidence_en=evidence_en,
            bars_ago=release_offset,
            score=72.0 - release_offset * 3.0,
            start_idx=sq_start,
            end_idx=last_idx,
            reference_price=ref_p,
            preview_draft=draft,
            adopt_draft=draft,
        )
        return cand, []

    return None, []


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


def _trend_regime_flags(ctx: RecognitionContext) -> tuple[bool, bool]:
    """顺势隐性背离的独立趋势段门控：均线多空排列或相邻摆动高低点同向推进。"""
    closes = list(ctx.closes)
    ema20 = _ema(closes, 20)[-1]
    ema60 = _ema(closes, 60)[-1] if len(closes) >= 60 else None
    highs_p = [ctx.highs[p.index] for p in ctx.chain if p.direction == "high"][-2:]
    lows_p = [ctx.lows[p.index] for p in ctx.chain if p.direction == "low"][-2:]

    swing_up = (
        len(highs_p) == 2 and len(lows_p) == 2 and highs_p[1] > highs_p[0] and lows_p[1] > lows_p[0]
    )
    swing_down = (
        len(highs_p) == 2 and len(lows_p) == 2 and highs_p[1] < highs_p[0] and lows_p[1] < lows_p[0]
    )
    ema_up = ema20 is not None and ema60 is not None and ctx.last_close > ema60 and ema20 > ema60
    ema_down = ema20 is not None and ema60 is not None and ctx.last_close < ema60 and ema20 < ema60
    return (ema_up or swing_up), (ema_down or swing_down)


def _detect_hidden_divergences(
    ctx: RecognitionContext,
    *,
    extra_indicators: Sequence[IndicatorSpec],
) -> list[CandidateItem]:
    uptrend, downtrend = _trend_regime_flags(ctx)
    if not uptrend and not downtrend:
        return []

    seen_types: set[str] = set()
    specs: list[IndicatorSpec] = []
    for spec in (*DEFAULT_DIVERGENCE_SPECS, *extra_indicators):
        if spec.type not in seen_types:
            seen_types.add(spec.type)
            specs.append(spec)

    _, div_series = evaluate_indicators(
        specs,
        opens=list(ctx.opens),
        highs=list(ctx.highs),
        lows=list(ctx.lows),
        closes=list(ctx.closes),
        volumes=list(ctx.volumes),
        taker_buy_volumes=list(ctx.taker_buys),
        atr_series=list(ctx.atr_series),
    )

    atr = ctx.latest_atr
    last_idx = ctx.last_idx
    low_idxs = [p.index for p in ctx.chain if p.direction == "low"]
    high_idxs = [p.index for p in ctx.chain if p.direction == "high"]

    grouped: dict[tuple[int, int, str], list[tuple[str, str, str, str, str, str, int]]] = {}
    first_meta: dict[tuple[int, int, str], tuple[float, float]] = {}

    if uptrend and len(low_idxs) >= 2:
        for left, right in zip(low_idxs, low_idxs[1:], strict=False):
            pivot_age = last_idx - right
            if pivot_age > 16 or right - left > 85 or right - left < 5:
                continue
            bars_ago = max(0, pivot_age - ctx.swing_window)
            l_p, r_p = ctx.lows[left], ctx.lows[right]
            if r_p <= l_p + 0.08 * atr:
                continue
            if any(ctx.lows[k] < r_p - 0.45 * atr for k in range(right + 1, last_idx + 1)):
                continue
            for raw_key, values in div_series.items():
                if len(values) != len(ctx.candles):
                    continue
                lv, rv = values[left], values[right]
                if lv is None or rv is None or not (rv < lv):
                    continue
                zh_t, zh_d, en_t, en_d = format_divergence_indicator_names(raw_key)
                bucket = grouped.setdefault((left, right, "bullish_hidden"), [])
                if all(entry[0] != zh_t for entry in bucket):
                    bucket.append(
                        (zh_t, zh_d, en_t, en_d, _format_number(lv), _format_number(rv), bars_ago)
                    )
                    first_meta[(left, right, "bullish_hidden")] = (l_p, r_p)

    if downtrend and len(high_idxs) >= 2:
        for left, right in zip(high_idxs, high_idxs[1:], strict=False):
            pivot_age = last_idx - right
            if pivot_age > 16 or right - left > 85 or right - left < 5:
                continue
            bars_ago = max(0, pivot_age - ctx.swing_window)
            l_p, r_p = ctx.highs[left], ctx.highs[right]
            if r_p >= l_p - 0.08 * atr:
                continue
            if any(ctx.highs[k] > r_p + 0.45 * atr for k in range(right + 1, last_idx + 1)):
                continue
            for raw_key, values in div_series.items():
                if len(values) != len(ctx.candles):
                    continue
                lv, rv = values[left], values[right]
                if lv is None or rv is None or not (rv > lv):
                    continue
                zh_t, zh_d, en_t, en_d = format_divergence_indicator_names(raw_key)
                bucket = grouped.setdefault((left, right, "bearish_hidden"), [])
                if all(entry[0] != zh_t for entry in bucket):
                    bucket.append(
                        (zh_t, zh_d, en_t, en_d, _format_number(lv), _format_number(rv), bars_ago)
                    )
                    first_meta[(left, right, "bearish_hidden")] = (l_p, r_p)

    items: list[CandidateItem] = []
    ordered_keys = sorted(grouped.keys(), key=lambda k: (last_idx - k[1], -len(grouped[k])))
    for key in ordered_keys[:2]:
        left_idx, right_idx, kind = key
        ind_list = grouped[key]
        l_price, r_price = first_meta[key]
        is_bull = kind == "bullish_hidden"
        direction: RecognitionDirection = "bullish" if is_bull else "bearish"
        bars_ago = ind_list[0][6]
        names_zh = " / ".join(entry[0] for entry in ind_list[:3])
        names_en = " / ".join(entry[2] for entry in ind_list[:3])
        _, zh_detail, _, en_detail, l_ind, r_ind, _ = ind_list[0]

        title_zh = f"{names_zh} 顺势隐性{'底背离' if is_bull else '顶背离'}"
        title_en = f"{names_en} Hidden {'Bullish' if is_bull else 'Bearish'} Divergence"
        fresh_zh = f"右端确认 · {bars_ago} 根前" if bars_ago > 0 else "最新摆动确认"
        fresh_en = f"{bars_ago}b since pivot" if bars_ago > 0 else "Just confirmed"
        lp_str, rp_str = ctx.fmt_price(l_price), ctx.fmt_price(r_price)
        swing_note_zh = "低点抬高" if is_bull else "高点降低"
        swing_note_en = "Higher low" if is_bull else "Lower high"
        evidence_zh = f"{swing_note_zh} {lp_str} → {rp_str} · {zh_detail} {l_ind} → {r_ind}"
        evidence_en = f"{swing_note_en} {lp_str} → {rp_str} · {en_detail} {l_ind} → {r_ind}"

        anchors = [ctx.anchor(left_idx, l_price), ctx.anchor(right_idx, r_price)]
        draft = ctx.draft(
            "trend_line",
            anchors,
            f"[{ctx.timeframe} 识别] {title_zh}",
            f"[{ctx.timeframe}] {title_en}",
        )
        items.append(
            CandidateItem(
                item_id=stable_item_id("hidden_divergence", direction, anchors),
                category="signal_divergence",
                family="hidden_divergence",
                direction=direction,
                state="active",
                title_zh=title_zh,
                title_en=title_en,
                freshness_zh=fresh_zh,
                freshness_en=fresh_en,
                evidence_zh=evidence_zh,
                evidence_en=evidence_en,
                bars_ago=bars_ago,
                score=57.0 + len(ind_list) * 6.5 - bars_ago * 1.1,
                start_idx=left_idx,
                end_idx=right_idx,
                reference_price=r_price,
                preview_draft=draft,
                adopt_draft=draft,
            )
        )

    return items
