"""高阶盘面结构检测器：筹码分布与锚定 VWAP 委托入口、BOLL/KC 挤压蓄势带、趋势门控顺势隐性背离。"""

from __future__ import annotations

import math
from collections.abc import Mapping, Sequence

from prophex_gateway.contracts.generated import (
    DirectionalBias,
)
from prophex_gateway.models.technical import IndicatorSpec
from prophex_gateway.services.recognition.context import (
    CandidateItem,
    KeyLevelZone,
    RecognitionContext,
    freshness_labels,
    stable_item_id,
)
from prophex_gateway.services.recognition.detectors_harmonics_signals import (
    DEFAULT_DIVERGENCE_SPECS,
)
from prophex_gateway.services.recognition.detectors_volume_profile import (
    detect_volume_and_vwap_structures,
)
from prophex_gateway.services.technical.indicator_names import (
    format_divergence_indicator_names,
)
from prophex_gateway.services.technical.indicators import _ema, _format_number

_HiddenDivergenceRow = tuple[str, str, str, str, str, str, int]
_HiddenDivergenceGroups = dict[tuple[int, int, str], list[_HiddenDivergenceRow]]
_HiddenDivergenceMeta = dict[tuple[int, int, str], tuple[float, float]]


def detect_market_regime_structures(
    ctx: RecognitionContext,
    *,
    extra_indicators: Sequence[IndicatorSpec] = (),
) -> tuple[list[CandidateItem], list[KeyLevelZone]]:
    """统一扫描筹码分布位、BOLL/KC 挤压蓄势带、波段极值锚定 VWAP 与趋势门控隐性背离。"""
    items, zones = detect_volume_and_vwap_structures(ctx)

    sq_item, sq_zones = _detect_bollinger_keltner_squeeze(ctx)
    if sq_item is not None:
        items.append(sq_item)
        zones.extend(sq_zones)

    items.extend(_detect_hidden_divergences(ctx, extra_indicators=extra_indicators))
    return items, zones


def _squeeze_flags(
    closes: list[float], highs: list[float], lows: list[float], period: int
) -> list[bool]:
    n = len(closes)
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
    return squeeze_flags


def _build_active_squeeze(
    ctx: RecognitionContext,
    *,
    highs: list[float],
    lows: list[float],
    last_idx: int,
    active_run: int,
) -> tuple[CandidateItem | None, list[KeyLevelZone]]:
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
    # 展示右端随最新收盘推进，稳定身份锚定在挤压起点时刻与上下沿。
    id_anchors = [ctx.anchor(sq_start, upper), ctx.anchor(sq_start, lower)]
    draft = ctx.draft(
        "rectangle",
        anchors,
        f"[{ctx.timeframe} 识别] {title_zh} {lo_str}–{up_str}",
        f"[{ctx.timeframe}] {title_en} {lo_str}–{up_str}",
    )
    mid = (upper + lower) / 2.0
    cand = CandidateItem(
        item_id=stable_item_id("volatility_squeeze", "neutral", id_anchors),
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


def _detect_squeeze_release(
    ctx: RecognitionContext,
    *,
    squeeze_flags: list[bool],
    highs: list[float],
    lows: list[float],
    last_idx: int,
    atr: float,
) -> CandidateItem | None:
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
            direction: DirectionalBias = "bullish"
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
        prior_vols = [v for v in ctx.volumes[sq_start:rel_idx] if v > 0]
        avg_sq_vol = sum(prior_vols) / len(prior_vols) if prior_vols else 0.0
        rel_vol = ctx.volumes[rel_idx]
        vol_confirmed = avg_sq_vol > 0 and rel_vol >= 1.2 * avg_sq_vol
        fresh_zh, fresh_en = freshness_labels("breakout", release_offset)
        vol_note_zh = " · 放量确认" if vol_confirmed else " · 量能未显著放大"
        vol_note_en = " · volume confirmed" if vol_confirmed else " · low-volume release"
        evidence_zh = f"蓄势 {prior_run} 根后张口释放 · 突破前挤压带 {lo_str}–{up_str}{vol_note_zh}"
        evidence_en = (
            f"Released after {prior_run}-bar squeeze · prior box {lo_str}–{up_str}{vol_note_en}"
        )
        anchors = [ctx.anchor(sq_start, upper), ctx.anchor(last_idx, lower)]
        id_anchors = [ctx.anchor(sq_start, upper), ctx.anchor(rel_idx, lower)]
        draft = ctx.draft(
            "rectangle",
            anchors,
            f"[{ctx.timeframe} 识别] {title_zh} {lo_str}–{up_str}",
            f"[{ctx.timeframe}] {title_en} {lo_str}–{up_str}",
        )
        base_score = 72.0 if vol_confirmed else 62.0
        return CandidateItem(
            item_id=stable_item_id("volatility_squeeze_release", direction, id_anchors),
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
            score=base_score - release_offset * 3.0,
            start_idx=sq_start,
            end_idx=last_idx,
            reference_price=ref_p,
            preview_draft=draft,
            adopt_draft=draft,
        )
    return None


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

    squeeze_flags = _squeeze_flags(closes, highs, lows, 20)
    last_idx = ctx.last_idx
    # 情形 A：当前仍处在连续挤压蓄势中（≥ 4 根）
    active_run = 0
    cursor = last_idx
    while cursor >= 0 and squeeze_flags[cursor]:
        active_run += 1
        cursor -= 1

    if active_run >= 4:
        return _build_active_squeeze(
            ctx, highs=highs, lows=lows, last_idx=last_idx, active_run=active_run
        )
    cand = _detect_squeeze_release(
        ctx,
        squeeze_flags=squeeze_flags,
        highs=highs,
        lows=lows,
        last_idx=last_idx,
        atr=atr,
    )
    if cand is None:
        return None, []
    return cand, []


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
    up = ema_up or swing_up
    down = ema_down or swing_down
    if up and down:
        return False, False
    return up, down


def _divergence_specs(extra_indicators: Sequence[IndicatorSpec]) -> list[IndicatorSpec]:
    seen_types: set[str] = set()
    specs: list[IndicatorSpec] = []
    for spec in (*DEFAULT_DIVERGENCE_SPECS, *extra_indicators):
        if spec.type not in seen_types:
            seen_types.add(spec.type)
            specs.append(spec)
    return specs


def _scan_hidden_bullish(
    ctx: RecognitionContext,
    div_series: Mapping[str, Sequence[float | None]],
    low_idxs: list[int],
    grouped: _HiddenDivergenceGroups,
    first_meta: _HiddenDivergenceMeta,
) -> None:
    atr = ctx.latest_atr
    last_idx = ctx.last_idx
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


def _scan_hidden_bearish(
    ctx: RecognitionContext,
    div_series: Mapping[str, Sequence[float | None]],
    high_idxs: list[int],
    grouped: _HiddenDivergenceGroups,
    first_meta: _HiddenDivergenceMeta,
) -> None:
    atr = ctx.latest_atr
    last_idx = ctx.last_idx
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


def _build_hidden_divergence_items(
    ctx: RecognitionContext,
    grouped: _HiddenDivergenceGroups,
    first_meta: _HiddenDivergenceMeta,
    last_idx: int,
) -> list[CandidateItem]:
    items: list[CandidateItem] = []
    ordered_keys = sorted(grouped.keys(), key=lambda k: (last_idx - k[1], -len(grouped[k])))
    for key in ordered_keys[:2]:
        left_idx, right_idx, kind = key
        ind_list = grouped[key]
        l_price, r_price = first_meta[key]
        is_bull = kind == "bullish_hidden"
        direction: DirectionalBias = "bullish" if is_bull else "bearish"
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


def _detect_hidden_divergences(
    ctx: RecognitionContext,
    *,
    extra_indicators: Sequence[IndicatorSpec],
) -> list[CandidateItem]:
    uptrend, downtrend = _trend_regime_flags(ctx)
    if not uptrend and not downtrend:
        return []

    specs = _divergence_specs(extra_indicators)
    div_series = ctx.divergence_series(specs)
    last_idx = ctx.last_idx
    low_idxs = [p.index for p in ctx.chain if p.direction == "low"]
    high_idxs = [p.index for p in ctx.chain if p.direction == "high"]

    grouped: _HiddenDivergenceGroups = {}
    first_meta: _HiddenDivergenceMeta = {}
    if uptrend and len(low_idxs) >= 2:
        _scan_hidden_bullish(ctx, div_series, low_idxs, grouped, first_meta)
    if downtrend and len(high_idxs) >= 2:
        _scan_hidden_bearish(ctx, div_series, high_idxs, grouped, first_meta)
    return _build_hidden_divergence_items(ctx, grouped, first_meta, last_idx)
