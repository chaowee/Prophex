"""将确定性图表识别结果浓缩为分析管线只读结构摘要（与人工手绘画布严格区分）。"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Final

from prophex_gateway._utils import safe_float
from prophex_gateway.contracts.generated import TIMEFRAME_MS
from prophex_gateway.models.recognition import RecognitionItem
from prophex_gateway.models.tasks import TaskCreateRequest
from prophex_gateway.models.technical import MarketAnalysisSnapshot
from prophex_gateway.services.recognition.recognition_service import RecognitionService

MAX_RECOGNIZED_STRUCTURES: Final[int] = 6
MAX_HIGHEST_REF_STRUCTURES: Final[int] = 3
HIGHEST_REF_MIN_SCORE: Final[float] = 60.0


def _compact_entry(item: RecognitionItem, *, timeframe: str, scope: str) -> dict[str, object]:
    entry: dict[str, object] = {
        "item_id": item.item_id,
        "timeframe": timeframe,
        "scope": scope,
        "category": item.category,
        "family": item.family,
        "direction": item.direction,
        "state": item.state,
        "intrabar_status": item.intrabar_status,
        "title": item.title,
        "freshness_label": item.freshness_label,
        "bars_ago": item.bars_ago,
        "score": round(item.score, 3),
        "reference_price": item.reference_price,
        "evidence": item.evidence,
    }
    if item.intrabar_note:
        entry["intrabar_note"] = item.intrabar_note
    if item.confluence_note:
        entry["confluence_note"] = item.confluence_note
    return entry


def _highest_reference_snapshot(
    primary_timeframe: str,
    reference_snapshots: Sequence[MarketAnalysisSnapshot],
) -> MarketAnalysisSnapshot | None:
    primary_ms = TIMEFRAME_MS.get(primary_timeframe, 0)
    higher = [
        snap
        for snap in reference_snapshots
        if snap.candles and TIMEFRAME_MS.get(snap.timeframe, 0) > primary_ms
    ]
    if not higher:
        return None
    return max(higher, key=lambda snap: TIMEFRAME_MS.get(snap.timeframe, 0))


def build_recognized_structures(
    recognition_service: RecognitionService | None,
    *,
    snapshot: MarketAnalysisSnapshot,
    request: TaskCreateRequest,
    reference_snapshots: Sequence[MarketAnalysisSnapshot] = (),
) -> list[dict[str, object]]:
    """对主周期与最高参考周期已收盘 K 线执行纯本地确定性扫描，浓缩高置信度结构与共振价格带。

    剥离仅供前端预览的 `preview_draft` / `adopt_draft` 坐标数组，保持提示词高信噪比；
    每一条均代表系统客观算法检测结果，不同于人工确认落库的 `chart_content` 资产，
    且绝不绕过用户手绘主权生成竞争性执行方案。
    """
    if recognition_service is None or not snapshot.candles:
        return []
    live_price = safe_float(snapshot.live_price)
    indicators = request.effective_indicators()
    scan = recognition_service.scan(
        symbol=request.symbol,
        timeframe=request.timeframe,
        candles=snapshot.candles,
        scale="standard",
        price_scale=request.price_scale,
        language=request.output_language,
        extra_indicators=indicators,
        live_price=live_price,
    )
    compact: list[dict[str, object]] = []
    if scan.status == "ok" and scan.items:
        selected = sorted(
            scan.items,
            # 分数已经包含 confluence 加分；布尔键只做同分时的次级排序，不能压过分数。
            key=lambda item: (item.score, item.confluence_note is not None, -item.bars_ago),
            reverse=True,
        )[:MAX_RECOGNIZED_STRUCTURES]
        compact.extend(
            _compact_entry(item, timeframe=request.timeframe, scope="primary") for item in selected
        )

    highest_ref = _highest_reference_snapshot(request.timeframe, reference_snapshots)
    if highest_ref is not None:
        ref_scan = recognition_service.scan(
            symbol=request.symbol,
            timeframe=highest_ref.timeframe,
            candles=highest_ref.candles,
            scale="standard",
            price_scale=request.price_scale,
            language=request.output_language,
            extra_indicators=indicators,
            live_price=live_price,
        )
        if ref_scan.status == "ok" and ref_scan.items:
            high_scoring = [item for item in ref_scan.items if item.score >= HIGHEST_REF_MIN_SCORE]
            top_ref = sorted(
                high_scoring,
                key=lambda item: (item.score, item.confluence_note is not None, -item.bars_ago),
                reverse=True,
            )[:MAX_HIGHEST_REF_STRUCTURES]
            compact.extend(
                _compact_entry(
                    item, timeframe=highest_ref.timeframe, scope="highest_reference_timeframe"
                )
                for item in top_ref
            )
    return compact
