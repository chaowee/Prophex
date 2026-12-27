"""目标阶梯的排序与来源。

`targets` 是报告逐档显示的价格列表，`target_refs` 是同一批价格的来源。两者必须
**从同一份有序条目生成**：各排一次序、各截一次 6 格，就会出现"报告说这一档是量度、
而它对应的价格是另一档"的静默错位。

排序按"离主目标多近"而不是按来源：主目标附近的整数关/量度也要进得来；来源只随
每一档一起带出，不参与排序（它的身份仍然重要，只是不在这一步决定顺序）。
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

from prophex_gateway.contracts.generated import (
    PlanTargetSource,
    TradeDirection,
)
from prophex_gateway.models.reports import PlanTargetRef
from prophex_gateway.models.technical import MultiWindowStructure
from prophex_gateway.services.deterministic.constants import WIDE_TARGET_LADDER_LIMIT
from prophex_gateway.services.deterministic.values import fmt_price, to_float
from prophex_gateway.services.deterministic.wide_targets import TargetCandidate, wide_targets


@dataclass(frozen=True)
class LadderEntry:
    price: float
    source: PlanTargetSource
    timeframe: str | None
    note: str | None


def ladder_entry(candidate: TargetCandidate) -> LadderEntry:
    return LadderEntry(
        price=candidate.price,
        source=candidate.source,
        timeframe=candidate.timeframe or None,
        note=candidate.note,
    )


def target_entries(
    primary: TargetCandidate,
    wide: Sequence[TargetCandidate],
    near: float | None,
    *,
    timeframe: str | None,
    near_note: str,
) -> list[LadderEntry]:
    """主目标在前，其余按离主目标距离排，近端目标最后；最多 `WIDE_TARGET_LADDER_LIMIT` 项。"""
    entries = [ladder_entry(primary)]
    for target in sorted(wide, key=lambda item: abs(item.price - primary.price)):
        if all(entry.price != target.price for entry in entries):
            entries.append(ladder_entry(target))
    if near is not None and all(entry.price != near for entry in entries):
        # 近端目标是"这一档结构在哪"的锚，不能因为宽目标多就被截掉：给它留最后一格。
        entries = [
            *entries[: WIDE_TARGET_LADDER_LIMIT - 1],
            LadderEntry(
                price=near,
                source="range_structure",
                timeframe=timeframe,
                note=near_note,
            ),
        ]
    return entries[:WIDE_TARGET_LADDER_LIMIT]


def target_strings(entries: Sequence[LadderEntry]) -> list[str]:
    return [fmt_price(entry.price) for entry in entries]


def target_refs(entries: Sequence[LadderEntry]) -> list[PlanTargetRef]:
    return [
        PlanTargetRef(
            price=fmt_price(entry.price),
            source=entry.source,
            timeframe=entry.timeframe,
            note=entry.note,
        )
        for entry in entries
    ]


def failure_reversal_entries(
    *,
    direction: TradeDirection,
    edge: float,
    primary: MultiWindowStructure,
    prior_lower: float | None,
    prior_upper: float | None,
    ladder: Sequence[TargetCandidate],
    atr: float,
    timeframe: str | None,
) -> list[LadderEntry]:
    """失败反转的目标阶梯：对侧区间边界在前，对侧之外的宽结构目标在后，不混入箱内微摆动。"""
    raw_boundaries = (
        (
            to_float(primary.resistance_zone.lower),
            prior_upper,
            to_float(primary.resistance_zone.upper),
        )
        if direction == "long"
        else (
            to_float(primary.support_zone.upper),
            prior_lower,
            to_float(primary.support_zone.lower),
        )
    )
    boundary_prices: list[float] = []
    for candidate in raw_boundaries:
        if candidate is None:
            continue
        beyond = candidate > edge if direction == "long" else candidate < edge
        if beyond and all(
            fmt_price(existing) != fmt_price(candidate) for existing in boundary_prices
        ):
            boundary_prices.append(candidate)
    boundary_prices.sort(reverse=direction == "short")
    if not boundary_prices:
        return []
    entries = [
        LadderEntry(
            price=price,
            source="range_structure",
            timeframe=timeframe,
            note=f"{primary.window}-bar opposite edge",
        )
        for price in boundary_prices
    ]
    far_boundary = boundary_prices[-1]
    extra = wide_targets(
        ladder,
        direction=direction,
        entry=far_boundary,
        atr=atr,
        near_distance=None,
    )
    structural_extra = [item for item in extra if item.source != "round_number"] or list(extra)
    structural_extra.sort(key=lambda item: abs(item.price - edge))
    for item in structural_extra:
        if all(fmt_price(existing.price) != fmt_price(item.price) for existing in entries):
            entries.append(ladder_entry(item))
    return entries[:WIDE_TARGET_LADDER_LIMIT]
