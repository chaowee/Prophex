"""报告事后回放核验的纯解析与分批综合 R 辅助函数。"""

from __future__ import annotations

import re
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from decimal import ROUND_HALF_UP, Decimal

from prophex_gateway.contracts.generated import (
    ReportOutcomeStatus,
    TradeDirection,
)
from prophex_gateway.models.reports import (
    AnalysisReport,
    ExecutionPlan,
    PlanMap,
)
from prophex_gateway.services.infra.price_decimal import finite_decimal
from prophex_gateway.services.infra.time_utils import datetime_to_epoch_ms, iso_to_epoch_ms

_R_QUANTUM = Decimal("0.01")
_RANGE_SPLIT_RE = re.compile(r"\s*(?:–|—|-(?=\s*\d)|\.\.|~)\s*")


@dataclass(frozen=True)
class ParsedTargets:
    tp1: Decimal | None
    tp2: Decimal | None
    runner: Decimal | None


@dataclass(frozen=True)
class CandleRow:
    open_ms: int
    ts: datetime
    open: Decimal
    high: Decimal
    low: Decimal
    close: Decimal


def compute_blended_realized_r(
    *,
    entered: bool,
    status: ReportOutcomeStatus,
    note_code: str | None,
    targets: ParsedTargets,
    tp1_reached: bool,
    tp2_reached: bool,
    runner_reached: bool,
    stopped_out: bool,
    latest_dec: Decimal | None,
    r_of: Callable[[Decimal], Decimal],
) -> tuple[Decimal | None, list[int] | None]:
    """按默认分批比例计算并行参考综合 R，不覆盖主口径 `status` / `realized_r`。

    仅在已入场、含 ≥2 个有效止盈目标且无同根先后歧义/断档时估算：
    - 2 目标：50% / 50%
    - 3 目标：40% / 30% / 30%
    剩余未兑现仓位在触发止损时按 -1.0R 计，持仓未平仓时按最新价浮动 R 计。
    """
    if (
        not entered
        or status in {"ambiguous_intrabar", "data_gap"}
        or note_code == "intrabar_stop_after_partial_tp"
    ):
        return None, None
    tranches: list[tuple[bool, Decimal]] = []
    if targets.tp1 is not None:
        tranches.append((tp1_reached, targets.tp1))
    if targets.tp2 is not None:
        tranches.append((tp2_reached, targets.tp2))
    if targets.runner is not None:
        tranches.append((runner_reached, targets.runner))
    if len(tranches) == 2:
        weights_pct = [50, 50]
    elif len(tranches) == 3:
        weights_pct = [40, 30, 30]
    else:
        return None, None

    total = Decimal(0)
    remaining_pct = 100
    for pct, (reached, level) in zip(weights_pct, tranches, strict=True):
        if reached:
            total += (Decimal(pct) / Decimal(100)) * r_of(level)
            remaining_pct -= pct
    if remaining_pct > 0:
        if status == "target_hit":
            return None, None
        rem_weight = Decimal(remaining_pct) / Decimal(100)
        if stopped_out:
            total += rem_weight * Decimal(-1)
        elif latest_dec is not None:
            total += rem_weight * r_of(latest_dec)
        else:
            return None, None
    return total, weights_pct


def format_r(value: Decimal) -> str:
    quantized = value.quantize(_R_QUANTUM, rounding=ROUND_HALF_UP)
    if quantized == 0:
        return "0.00"
    return format(quantized, "f")


def parse_entry_bounds(entry_zone: str | None, fallback: Decimal) -> tuple[Decimal, Decimal]:
    if not entry_zone or not entry_zone.strip():
        return fallback, fallback
    raw = entry_zone.strip().replace(",", "")
    parts = [p.strip() for p in _RANGE_SPLIT_RE.split(raw) if p.strip()]
    decimals = [d for p in parts if (d := finite_decimal(p)) is not None and d > 0]
    if not decimals:
        single = finite_decimal(raw)
        if single is not None and single > 0:
            return single, single
        return fallback, fallback
    return min(decimals), max(decimals)


def _profitable(direction: TradeDirection, price: Decimal, entry: Decimal) -> bool:
    return price > entry if direction == "long" else price < entry


def extract_targets(
    direction: TradeDirection,
    entry: Decimal,
    plan: ExecutionPlan,
    plan_map: PlanMap | None,
) -> ParsedTargets:
    reverse = direction == "short"
    if plan_map is not None and plan_map.targets:
        by_role: dict[str, Decimal] = {}
        for item in plan_map.targets:
            dec = finite_decimal(item.price)
            if dec is not None and _profitable(direction, dec, entry):
                by_role.setdefault(item.role, dec)
        roles = [role for role in ("tp1", "tp2", "runner") if role in by_role]
        sorted_vals = sorted((by_role[role] for role in roles), reverse=reverse)
        ordered_by_role = dict(zip(roles, sorted_vals, strict=True))
        return ParsedTargets(
            tp1=ordered_by_role.get("tp1"),
            tp2=ordered_by_role.get("tp2"),
            runner=ordered_by_role.get("runner"),
        )
    ordered: list[Decimal] = []
    for raw in plan.targets:
        dec = finite_decimal(raw)
        if dec is not None and _profitable(direction, dec, entry):
            ordered.append(dec)
    ordered.sort(reverse=reverse)
    return ParsedTargets(
        tp1=ordered[0] if len(ordered) >= 1 else None,
        tp2=ordered[1] if len(ordered) >= 2 else None,
        runner=ordered[2] if len(ordered) >= 3 else None,
    )


def resolve_timeframe(report: AnalysisReport, plan_map: PlanMap | None) -> str:
    if plan_map is not None and plan_map.management_timeframe:
        return plan_map.management_timeframe
    if report.provenance is not None and report.provenance.primary_timeframe:
        return report.provenance.primary_timeframe
    if report.summary is not None and report.summary.primary_timeframe:
        return report.summary.primary_timeframe
    if report.segment_context is not None and report.segment_context.timeframe:
        return report.segment_context.timeframe
    return "1h"


def resolve_as_of_and_start_ms(report: AnalysisReport, timeframe: str) -> tuple[datetime, int]:
    finalized_utc = report.updated_at.astimezone(UTC)
    finalized_ms = datetime_to_epoch_ms(finalized_utc)
    snapshot_close_ms: int | None = None
    if report.provenance is not None:
        for bg in report.provenance.backgrounds:
            if bg.timeframe == timeframe and bg.as_of:
                try:
                    snapshot_close_ms = iso_to_epoch_ms(bg.as_of)
                    break
                except ValueError:
                    continue
    if snapshot_close_ms is not None:
        as_of_dt = datetime.fromtimestamp(snapshot_close_ms / 1000, tz=UTC)
        start_ms = max(snapshot_close_ms, finalized_ms)
        return as_of_dt, start_ms
    return finalized_utc, finalized_ms


def parse_candles(rows: list[dict[str, object]]) -> list[CandleRow]:
    parsed: list[CandleRow] = []
    for row in rows:
        raw_open_time = row.get("ts")
        open_ms: int | None = None
        if isinstance(raw_open_time, int):
            open_ms = raw_open_time
        elif isinstance(raw_open_time, str):
            try:
                open_ms = iso_to_epoch_ms(raw_open_time)
            except ValueError:
                open_ms = None
        o_dec = finite_decimal(row.get("open"))
        h_dec = finite_decimal(row.get("high"))
        l_dec = finite_decimal(row.get("low"))
        c_dec = finite_decimal(row.get("close"))
        if open_ms is None or o_dec is None or h_dec is None or l_dec is None or c_dec is None:
            continue
        parsed.append(
            CandleRow(
                open_ms=open_ms,
                ts=datetime.fromtimestamp(open_ms / 1000, tz=UTC),
                open=o_dec,
                high=h_dec,
                low=l_dec,
                close=c_dec,
            )
        )
    parsed.sort(key=lambda item: item.open_ms)
    return parsed
