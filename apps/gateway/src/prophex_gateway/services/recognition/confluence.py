"""同族几何去重（NMS）与跨维价格带客观共振（Confluence）合成。"""

from __future__ import annotations

from collections.abc import Sequence

from prophex_gateway.services.recognition.context import (
    CandidateItem,
    KeyLevelZone,
    RecognitionContext,
)

CONFLUENCE_BAND_ATR = 0.35
MAX_TOTAL_ITEMS = 20

_STATE_PRIORITY = {
    "breakout": 0,
    "retest": 0,
    "testing": 1,
    "forming_prz": 1,
    "active": 2,
}


def deduplicate_and_annotate_confluence(
    ctx: RecognitionContext,
    candidates: Sequence[CandidateItem],
    zones: Sequence[KeyLevelZone],
) -> list[CandidateItem]:
    if not candidates:
        return []

    atr = ctx.latest_atr
    ordered = sorted(
        candidates,
        key=lambda item: (
            _STATE_PRIORITY.get(item.state, 3),
            -item.score,
            item.bars_ago,
            item.item_id,
        ),
    )

    # 1. 同族同方向近似位去重
    deduped: list[CandidateItem] = []
    for cand in ordered:
        duplicate = False
        for kept in deduped:
            if cand.family != kept.family or cand.direction != kept.direction:
                continue
            if (
                cand.reference_price is not None
                and kept.reference_price is not None
                and abs(cand.reference_price - kept.reference_price) <= CONFLUENCE_BAND_ATR * atr
            ):
                duplicate = True
                break
        if not duplicate:
            deduped.append(cand)

    # 2. 跨维价格带客观共振标注（不同 family 的结构落在 ±0.35 ATR 内）
    for cand in deduped:
        if cand.reference_price is None or cand.family == "key_candle":
            continue
        matched_zh: list[str] = []
        matched_en: list[str] = []
        seen_families = {cand.family}
        for zone in zones:
            if zone.family in seen_families:
                continue
            if abs(zone.price - cand.reference_price) <= CONFLUENCE_BAND_ATR * atr:
                seen_families.add(zone.family)
                matched_zh.append(zone.label_zh)
                matched_en.append(zone.label_en)
            if len(matched_zh) >= 2:
                break
        if matched_zh:
            joined_zh = "、".join(matched_zh)
            lead_sep = " " if joined_zh and joined_zh[0].isascii() else ""
            tail_sep = " " if joined_zh and joined_zh[-1].isascii() else ""
            cand.confluence_zh = f"与{lead_sep}{joined_zh}{tail_sep}价格带重合"
            cand.confluence_en = f"Aligns with {', '.join(matched_en)}"
            cand.score += 8.0 * len(matched_zh)

    deduped.sort(
        key=lambda item: (
            _STATE_PRIORITY.get(item.state, 3),
            -item.score,
            item.bars_ago,
            item.item_id,
        ),
    )
    return deduped[:MAX_TOTAL_ITEMS]
