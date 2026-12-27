"""报告的制作溯源。

报告正文回答"模型说了什么"；这一层回答"模型这次收到了什么"。
它从装配上下文里取事实，不重算任何判据：

- 图表内容账直接数 `chart_content` 的条目；
- 背景的 `as_of` / `data_source` 逐字抄 `MarketBackgroundBlock`；
- 输入降级由衍生品采集状态判定；
- 内容降级由 persona 结果自己的 `degraded_reason` 判定，失败且没有结果的阶段只记
  "阶段降级、原因未记录"，不替它编一个原因。
"""

from __future__ import annotations

import re
from collections.abc import Mapping, Sequence
from typing import Any

from prophex_gateway.contracts.generated import (
    DegradationKind,
    IndicatorMode,
    IndicatorPresetId,
)
from prophex_gateway.models.prompting import AnalysisExecutionContext, PersonaExecutionResult
from prophex_gateway.models.report_provenance import (
    CanvasCitationVia,
    CanvasReadoutKind,
    CanvasReadoutStatus,
    ReportBackgroundProvenance,
    ReportCanvasCitation,
    ReportCanvasEvidence,
    ReportCanvasEvidenceEntry,
    ReportDegradation,
    ReportInputProvenance,
    ReportRecognizedStructureEntry,
)
from prophex_gateway.models.reports import PERSONA_VIEW_ORDER
from prophex_gateway.models.tasks import TaskCreateRequest
from prophex_gateway.models.technical import (
    TECHNICAL_INPUTS,
    format_indicator_spec,
)
from prophex_gateway.services.chart.fibonacci_readout import FIBONACCI_READOUT_KINDS
from prophex_gateway.services.deterministic.values import fmt_price, to_float
from prophex_gateway.services.geometry_readout import READOUT_KINDS
from prophex_gateway.services.report.canvas_account import canvas_readout_summary
from prophex_gateway.services.report.structure_account import build_chart_content_account

StageDegradationMap = Mapping[str, tuple[DegradationKind, str | None]]


def build_input_provenance(
    request: TaskCreateRequest,
    context: AnalysisExecutionContext,
    persona_results: Sequence[PersonaExecutionResult],
    degraded_stages: Sequence[str] | None = None,
    *,
    stage_degradations: StageDegradationMap | None = None,
) -> ReportInputProvenance:
    """把这一次运行的输入与降级事实收成报告的一格。

    `context` 在各处测试里可能是窄桩件，所以除 `request` 外的字段一律 `getattr` 取，
    缺了就按"没有这一格"处理；不因为溯源缺失让报告装配失败。
    """

    raw_chart_content = tuple(getattr(context, "chart_content", ()) or ())
    chart_content = build_chart_content_account(raw_chart_content)
    derivatives = getattr(context, "derivatives_context", None)
    backgrounds = _backgrounds(context)
    objective = getattr(request, "objective_timeframe", None)
    degradations: list[ReportDegradation] = []

    if derivatives is not None and derivatives.sentiment_collection_status != "complete":
        degradations.append(
            ReportDegradation(
                stage_id="data_gathering",
                kind="input",
                reason="market_derivatives_partial",
                missing_sources=len(derivatives.sentiment_missing_sources),
                wait_ms=derivatives.sentiment_wait_ms,
            )
        )

    latest_by_stage: dict[str, PersonaExecutionResult] = {}
    for result in persona_results:
        stage_id = _stage_id_of(result)
        if stage_id is None:
            continue
        latest_by_stage[stage_id] = result

    covered_content_stages = set(latest_by_stage)
    for stage_id, result in latest_by_stage.items():
        reason = _degraded_reason_of(result)
        if reason:
            degradations.append(ReportDegradation(stage_id=stage_id, kind="content", reason=reason))

    # 没有对应 persona 结果的降级阶段（如仓位输入降级、非关键 persona 执行失败）：
    # 优先使用编排层记录的结构化 `(kind, reason)`，未提供时只记原因未记录。
    has_derivatives_degradation = any(item.stage_id == "data_gathering" for item in degradations)
    for stage_id in degraded_stages or []:
        if stage_id in covered_content_stages:
            continue
        recorded = stage_degradations.get(stage_id) if stage_degradations is not None else None
        if (
            stage_id == "data_gathering"
            and has_derivatives_degradation
            and (recorded is None or recorded[1] == "market_derivatives_partial")
        ):
            continue
        kind, stage_reason = recorded if recorded is not None else ("content", None)
        degradations.append(ReportDegradation(stage_id=stage_id, kind=kind, reason=stage_reason))

    raw_mode = getattr(request, "indicator_mode", "preset")
    indicator_mode: IndicatorMode = "custom" if raw_mode == "custom" else "preset"
    raw_preset = getattr(request, "indicator_preset", None)
    preset_choices: tuple[IndicatorPresetId, ...] = (
        "balanced",
        "trend_breakout",
        "range_reversion",
        "orderflow_pa",
    )
    resolved_preset = next((item for item in preset_choices if item == raw_preset), None)
    indicator_preset: IndicatorPresetId | None = (
        (resolved_preset or ("balanced" if raw_preset is None else None))
        if indicator_mode == "preset"
        else None
    )
    effective_fn = getattr(request, "effective_indicators", None)
    indicators_used = (
        [format_indicator_spec(spec) for spec in effective_fn()] if callable(effective_fn) else []
    )
    return ReportInputProvenance(
        primary_timeframe=str(request.timeframe),
        reference_timeframes=[str(item) for item in request.reference_timeframes],
        objective_timeframe=str(objective) if objective else None,
        indicator_mode=indicator_mode,
        indicator_preset=indicator_preset,
        indicators_used=indicators_used,
        technical_input_keys=[item.key for item in TECHNICAL_INPUTS],
        chart_content=chart_content,
        backgrounds=backgrounds,
        degradations=_dedupe(degradations),
        canvas_evidence=_canvas_evidence(
            raw_chart_content,
            getattr(context, "fibonacci_readouts", ()) or (),
            getattr(context, "geometry_readouts", ()) or (),
            persona_results,
            getattr(request, "output_language", "zh-CN"),
        ),
        recognized_structures=_recognized_structures(context),
        strategic_anchor_id=getattr(getattr(context, "strategic_anchor", None), "anchor_id", None),
        strategic_anchor_title=getattr(getattr(context, "strategic_anchor", None), "title", None),
        strategic_anchor_invalidated_reason=_optional_str(
            getattr(context, "strategic_anchor_invalidated_reason", None)
        ),
    )


def _recognized_structures(
    context: AnalysisExecutionContext,
) -> list[ReportRecognizedStructureEntry] | None:
    """抄录本次主周期确定性扫描注入的结构摘要；未记录该槽位的桩件保持 None。"""
    raw = getattr(context, "recognized_structures", None)
    if raw is None or not isinstance(raw, Sequence) or isinstance(raw, (str, bytes)):
        return None
    entries: list[ReportRecognizedStructureEntry] = []
    for item in raw:
        if not isinstance(item, Mapping):
            continue
        item_id = _optional_str(item.get("item_id"))
        title = _optional_str(item.get("title"))
        if not item_id or not title:
            continue
        score_raw = item.get("score")
        bars_raw = item.get("bars_ago")
        entries.append(
            ReportRecognizedStructureEntry(
                item_id=item_id,
                category=str(item.get("category") or ""),
                family=str(item.get("family") or ""),
                direction=str(item.get("direction") or "neutral"),
                state=_optional_str(item.get("state")),
                title=title,
                freshness_label=_optional_str(item.get("freshness_label")),
                bars_ago=int(bars_raw)
                if isinstance(bars_raw, int) and not isinstance(bars_raw, bool)
                else 0,
                score=float(score_raw)
                if isinstance(score_raw, (int, float)) and not isinstance(score_raw, bool)
                else None,
                reference_price=_optional_str(item.get("reference_price")),
                confluence_note=_optional_str(item.get("confluence_note")),
            )
        )
    return entries


def _canvas_evidence(
    chart_content: Sequence[Any],
    fibonacci_readouts: Sequence[Any],
    geometry_readouts: Sequence[Any],
    persona_results: Sequence[PersonaExecutionResult],
    language: str = "zh-CN",
) -> ReportCanvasEvidence:
    """每条手画资产的读数状态 + 角色引用；确定性拼装，不读 LLM 的自由文本结论。"""
    assets = [item for item in chart_content if isinstance(item, Mapping)]
    known_ids = [str(item.get("asset_id") or "") for item in assets]
    known = {asset_id for asset_id in known_ids if asset_id}
    fib = _readout_map(fibonacci_readouts)
    geometry = _readout_map(geometry_readouts)
    citations = _persona_citations(persona_results, known)
    entries: list[ReportCanvasEvidenceEntry] = []
    for item in assets:
        asset_id = str(item.get("asset_id") or "")
        if not asset_id:
            continue
        kind = str(item.get("kind") or "")
        readout_name, readout = _readout_for(kind, asset_id, fib, geometry)
        anchors = item.get("anchors")
        anchor_count = (
            len(anchors)
            if isinstance(anchors, Sequence) and not isinstance(anchors, (str, bytes))
            else 0
        )
        note = item.get("note")
        ref_price, range_text = _canvas_price_bounds(kind, readout)
        entries.append(
            ReportCanvasEvidenceEntry(
                asset_id=asset_id,
                kind=kind,
                readout=readout_name,
                readout_status=_readout_status(readout),
                unavailable_reason=_readout_reason(readout),
                projected=bool(readout.get("projected")) if readout else False,
                time_span_collapsed=(
                    bool(readout.get("time_span_collapsed")) if readout else False
                ),
                anchor_count=anchor_count,
                note=note if isinstance(note, str) and note else None,
                reference_price=ref_price,
                range_text=range_text,
                readout_summary=canvas_readout_summary(kind, readout, language),
                citations=citations.get(asset_id, []),
            )
        )
    return ReportCanvasEvidence(
        entries=entries,
        uncited_asset_ids=[entry.asset_id for entry in entries if not entry.citations],
    )


def _canvas_price_bounds(
    kind: str, readout: Mapping[str, Any] | None
) -> tuple[str | None, str | None]:
    """从结构化 readout 字典精确提取画布对象的参考价位或区间，供空间价位尺使用。"""
    if readout is None or readout.get("readout_status") != "ok":
        return None, None
    if kind in FIBONACCI_READOUT_KINDS:
        nearest = readout.get("nearest")
        if isinstance(nearest, Mapping):
            val = to_float(str(nearest.get("price") or ""))
            if val is not None and val > 0:
                return fmt_price(val), None
        return None, None
    values = readout.get("values")
    if not isinstance(values, Mapping):
        return None, None
    if kind == "horizontal_line":
        val = to_float(str(values.get("price") or ""))
        return (fmt_price(val), None) if val is not None and val > 0 else (None, None)
    if kind in {"ray", "trend_line"}:
        val = to_float(str(values.get("line_price") or ""))
        return (fmt_price(val), None) if val is not None and val > 0 else (None, None)
    if kind == "anchored_vwap":
        val = to_float(str(values.get("vwap_price") or ""))
        return (fmt_price(val), None) if val is not None and val > 0 else (None, None)
    pair_keys: dict[str, tuple[str, str]] = {
        "parallel_channel": ("base_line_price", "parallel_line_price"),
        "rectangle": ("lower_price", "upper_price"),
        "pattern_outline": ("lower_line_price", "upper_line_price"),
    }
    if kind in pair_keys:
        k1, k2 = pair_keys[kind]
        v1 = to_float(str(values.get(k1) or ""))
        v2 = to_float(str(values.get(k2) or ""))
        if v1 is not None and v2 is not None and v1 > 0 and v2 > 0:
            lo, hi = min(v1, v2), max(v1, v2)
            mid = (lo + hi) / 2.0
            if abs(hi - lo) > 1e-9:
                return fmt_price(mid), f"{fmt_price(lo)} - {fmt_price(hi)}"
            return fmt_price(lo), None
    return None, None


def _readout_map(readouts: Sequence[Any]) -> dict[str, Mapping[str, Any]]:
    mapped: dict[str, Mapping[str, Any]] = {}
    for item in readouts:
        if not isinstance(item, Mapping):
            continue
        asset_id = item.get("asset_id")
        if isinstance(asset_id, str) and asset_id:
            mapped[asset_id] = item
    return mapped


def _readout_for(
    kind: str,
    asset_id: str,
    fibonacci_readouts: Mapping[str, Mapping[str, Any]],
    geometry_readouts: Mapping[str, Mapping[str, Any]],
) -> tuple[CanvasReadoutKind, Mapping[str, Any] | None]:
    if kind in FIBONACCI_READOUT_KINDS:
        return "fibonacci", fibonacci_readouts.get(asset_id)
    if kind in READOUT_KINDS:
        return "geometry", geometry_readouts.get(asset_id)
    return "none", None


def _persona_citations(
    persona_results: Sequence[PersonaExecutionResult],
    known_ids: set[str],
) -> dict[str, list[ReportCanvasCitation]]:
    """合并结构化 `cited_asset_ids` 与 evidence 里的 asset_id 子串。

    只认“明确引用”：结构化字段是模型自己声明的，evidence 是它照抄的 asset_id；
    纯转述（没写 id）不会被算进去，台账如实显示“未被引用”。
    """
    latest: dict[str, Any] = {}
    for result in reversed(persona_results):
        persona = _persona_of(result)
        if persona is None or persona in latest:
            continue
        analysis = _analysis_of(result)
        if analysis is not None:
            latest[persona] = analysis
    ordered = [persona for persona in PERSONA_VIEW_ORDER if persona in latest]
    ordered.extend(persona for persona in latest if persona not in ordered)

    citations: dict[str, list[ReportCanvasCitation]] = {asset_id: [] for asset_id in known_ids}
    for persona in ordered:
        analysis = latest[persona]
        structured = {
            asset_id
            for asset_id in _string_list(getattr(analysis, "cited_asset_ids", ()))
            if asset_id in known_ids
        }
        evidence_texts = _evidence_texts(analysis)
        evidence_ids = {
            asset_id
            for asset_id in known_ids
            if any(_mentions_asset_id(text, asset_id) for text in evidence_texts)
        }
        for asset_id in known_ids:
            via: list[CanvasCitationVia] = []
            if asset_id in structured:
                via.append("structured")
            if asset_id in evidence_ids:
                via.append("evidence")
            if via:
                citations[asset_id].append(ReportCanvasCitation(persona=persona, via=via))
    return citations


def _mentions_asset_id(text: str, asset_id: str) -> bool:
    """只认完整标识：短 ID 不能因为恰好是另一个串的子串就被算作引用。"""
    return (
        re.search(
            rf"(?<![A-Za-z0-9]){re.escape(asset_id)}(?![A-Za-z0-9])",
            text,
            re.IGNORECASE,
        )
        is not None
    )


def _persona_of(result: PersonaExecutionResult) -> str | None:
    persona = getattr(result, "persona", None)
    return persona if isinstance(persona, str) and persona else None


def _analysis_of(result: PersonaExecutionResult) -> Any:
    validation = getattr(result, "validation", None)
    pop = getattr(validation, "pop", None)
    return getattr(pop, "analysis", None)


def _evidence_texts(analysis: Any) -> list[str]:
    points = getattr(analysis, "key_points", ()) or ()
    texts: list[str] = []
    for point in points:
        evidence = getattr(point, "evidence", None)
        if isinstance(evidence, str) and evidence:
            texts.append(evidence)
    return texts


def _string_list(value: object) -> list[str]:
    if not isinstance(value, Sequence) or isinstance(value, (str, bytes)):
        return []
    seen: set[str] = set()
    items: list[str] = []
    for item in value:
        if not isinstance(item, str):
            continue
        normalized = item.strip()
        if normalized and normalized not in seen:
            seen.add(normalized)
            items.append(normalized)
    return items


def _readout_status(readout: Mapping[str, Any] | None) -> CanvasReadoutStatus | None:
    if readout is None:
        return None
    status = readout.get("readout_status")
    if status == "ok":
        return "ok"
    if status == "partial":
        return "partial"
    if status == "unavailable":
        return "unavailable"
    return None


def _readout_reason(readout: Mapping[str, Any] | None) -> str | None:
    if readout is None:
        return None
    return _optional_str(readout.get("unavailable_reason"))


def _backgrounds(context: AnalysisExecutionContext) -> list[ReportBackgroundProvenance]:
    return [
        ReportBackgroundProvenance(
            timeframe=block.timeframe,
            roles=list(block.roles),
            as_of=block.as_of,
            data_source=block.data_source,
        )
        for block in (getattr(context, "backgrounds", ()) or ())
    ]


def _stage_id_of(result: PersonaExecutionResult) -> str | None:
    metadata: Any = getattr(result.prompt, "metadata", None)
    if not isinstance(metadata, dict):
        return None
    stage_id = metadata.get("stage_id")
    return str(stage_id) if stage_id else None


def _degraded_reason_of(result: PersonaExecutionResult) -> str | None:
    validation_reason = getattr(result.validation, "degraded_reason", None)
    runtime_reason = getattr(result, "runtime_degraded_reason", None)
    return _optional_str(validation_reason) or _optional_str(runtime_reason)


def _dedupe(items: Sequence[ReportDegradation]) -> list[ReportDegradation]:
    seen: set[tuple[str, str, str | None]] = set()
    unique: list[ReportDegradation] = []
    for item in items:
        key = (item.stage_id, item.kind, item.reason)
        if key in seen:
            continue
        seen.add(key)
        unique.append(item)
    return unique


def _optional_str(value: object) -> str | None:
    return value if isinstance(value, str) and value else None
