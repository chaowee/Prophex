"""存量报告读时无损净化器：纯内存清理历史快照中的替换字符、无引用伪历史对比与旧版百分比区间误解析。"""

from __future__ import annotations

import re

from prophex_gateway.models.report_provenance import (
    ReportCanvasEvidenceEntry,
    ReportInputProvenance,
)
from prophex_gateway.models.reports import AnalysisReport, PriceLadderItem, ReportDigest
from prophex_gateway.services.deterministic.values import fmt_price, to_float
from prophex_gateway.services.technical.indicator_names import (
    has_raw_indicator_token,
    heal_raw_indicator_tokens,
)

_REPLACEMENT_RE = re.compile("\ufffd+")
_SINGLE_LINE_CANVAS_KINDS = frozenset({"horizontal_line", "ray", "trend_line", "anchored_vwap"})
_SUMMARY_PRICE_RE = re.compile(
    r"^(?:线价|价位|锚定\s*VWAP|Line price|Price|Anchored VWAP)\s+([+-]?\d+(?:\.\d+)?)"
)


def _strip_replacement(text: str | None) -> str | None:
    if text is None or "\ufffd" not in text:
        return text
    return _REPLACEMENT_RE.sub("", text).strip()


def _heal_canvas_summary_side(summary: str | None) -> str | None:
    if not summary:
        return summary
    for raw_tail, fixed_tail in (
        (" · 上方", " · 现价在线上方"),
        (" · 下方", " · 现价在线下方"),
        (" · 贴线", " · 现价贴线"),
    ):
        if summary.endswith(raw_tail):
            return summary[: -len(raw_tail)] + fixed_tail
    return summary


def _heal_canvas_entry(
    entry: ReportCanvasEvidenceEntry, *, english: bool = False
) -> tuple[ReportCanvasEvidenceEntry, bool]:
    changed = False
    ref_price = entry.reference_price
    range_text = entry.range_text
    summary = entry.readout_summary
    note = entry.note
    healed_note = heal_raw_indicator_tokens(note, english=english)
    if healed_note != note:
        note = healed_note
        changed = True
    if entry.kind in _SINGLE_LINE_CANVAS_KINDS:
        healed_summary = _heal_canvas_summary_side(summary)
        if healed_summary != summary:
            summary = healed_summary
            changed = True
        if range_text is not None:
            range_text = None
            changed = True
        if ref_price is None and summary:
            match = _SUMMARY_PRICE_RE.match(summary.strip())
            if match:
                val = to_float(match.group(1))
                if val is not None and val > 0:
                    ref_price = fmt_price(val)
                    changed = True
    if not changed:
        return entry, False
    return (
        entry.model_copy(
            update={
                "note": note,
                "reference_price": ref_price,
                "range_text": range_text,
                "readout_summary": summary,
            }
        ),
        True,
    )


def _corrupt_canvas_range_values(item: PriceLadderItem) -> tuple[float, float] | None:
    if "canvas_level" not in item.roles or not item.range_text:
        return None
    parts = [
        to_float(part.strip()) for part in re.split(r"\s*[-–—]\s*", item.range_text) if part.strip()
    ]
    nums = [val for val in parts if val is not None and val > 0]
    if len(nums) == 2 and max(nums) / min(nums) > 10.0:
        return nums[0], nums[1]
    return None


def _repair_canvas_ladder_item(
    item: PriceLadderItem,
    live_price: str | None,
) -> PriceLadderItem:
    values = _corrupt_canvas_range_values(item)
    if values is None:
        return item
    # 旧记录把“距离 - 价格”当成区间；较大的那个才是价位，较小的只是百分比。
    price = max(values)
    live = to_float(live_price)
    distance = item.distance_pct
    side = item.side
    if live is not None and live > 0:
        distance = round((price - live) / live * 100.0, 2)
        side = "above" if price > live else "below" if price < live else "at"
    return item.model_copy(
        update={
            "price": fmt_price(price),
            "range_text": None,
            "distance_pct": distance,
            "side": side,
        }
    )


def sanitize_loaded_report(report: AnalysisReport) -> AnalysisReport:
    """读取存量报告时进行纯内存兼容净化，不改动底层数据库记录。"""
    updates: dict[str, object] = {}

    if report.summary is not None and "\ufffd" in report.summary.thesis:
        updates["summary"] = report.summary.model_copy(
            update={"thesis": _strip_replacement(report.summary.thesis) or ""}
        )

    if report.digest is not None:
        digest = report.digest
        digest_updates: dict[str, object] = {}
        for key in ("market_structure", "flow_and_positioning", "ic_verdict", "execution_and_risk"):
            lines = getattr(digest, key)
            if isinstance(lines, list) and any("\ufffd" in line for line in lines):
                digest_updates[key] = [_strip_replacement(line) or "" for line in lines]
        if report.reference is None and digest.historical_comparison_summary is not None:
            digest_updates["historical_comparison_summary"] = None
        elif (
            digest.historical_comparison_summary is not None
            and "\ufffd" in digest.historical_comparison_summary
        ):
            digest_updates["historical_comparison_summary"] = _strip_replacement(
                digest.historical_comparison_summary
            )
        if digest_updates:
            updates["digest"] = cast_digest(digest, digest_updates)

    if report.quality_issues and any("\ufffd" in item.detail for item in report.quality_issues):
        updates["quality_issues"] = [
            item.model_copy(update={"detail": _strip_replacement(item.detail) or ""})
            if "\ufffd" in item.detail
            else item
            for item in report.quality_issues
        ]

    is_english = report.output_language == "en-US"
    provenance: ReportInputProvenance | None = report.provenance
    prov_changed = False
    if provenance is not None and provenance.canvas_evidence.entries:
        healed_entries: list[ReportCanvasEvidenceEntry] = []
        for entry in provenance.canvas_evidence.entries:
            healed, entry_changed = _heal_canvas_entry(entry, english=is_english)
            healed_entries.append(healed)
            prov_changed = prov_changed or entry_changed
        if prov_changed:
            provenance = provenance.model_copy(
                update={
                    "canvas_evidence": provenance.canvas_evidence.model_copy(
                        update={"entries": healed_entries}
                    )
                }
            )
            updates["provenance"] = provenance

    if provenance is not None and provenance.recognized_structures:
        rec_changed = False
        healed_recs = []
        for item in provenance.recognized_structures:
            healed_title = heal_raw_indicator_tokens(item.title, english=is_english) or item.title
            if healed_title != item.title:
                healed_recs.append(item.model_copy(update={"title": healed_title}))
                rec_changed = True
            else:
                healed_recs.append(item)
        if rec_changed:
            provenance = provenance.model_copy(update={"recognized_structures": healed_recs})
            updates["provenance"] = provenance

    if any(_corrupt_canvas_range_values(item) is not None for item in report.price_ladder):
        # 只修误解析的那一格：取区间里真正的价位，重算距离；其余档位和已落库的 ATR 容差不动。
        updates["price_ladder"] = [
            _repair_canvas_ladder_item(item, report.live_price) for item in report.price_ladder
        ]
    elif report.price_ladder and any(
        item.label_hint and has_raw_indicator_token(item.label_hint) for item in report.price_ladder
    ):
        updates["price_ladder"] = [
            item.model_copy(
                update={
                    "label_hint": heal_raw_indicator_tokens(item.label_hint, english=is_english)
                }
            )
            if item.label_hint and has_raw_indicator_token(item.label_hint)
            else item
            for item in report.price_ladder
        ]

    return report.model_copy(update=updates) if updates else report


def cast_digest(digest: ReportDigest, updates: dict[str, object]) -> ReportDigest:
    return digest.model_copy(update=updates)
