"""将确定性图表识别结果浓缩为分析管线只读结构摘要（与人工手绘画布严格区分）。"""

from __future__ import annotations

from typing import Final

from prophex_gateway.models.tasks import TaskCreateRequest
from prophex_gateway.models.technical import MarketAnalysisSnapshot
from prophex_gateway.services.recognition.recognition_service import RecognitionService

MAX_RECOGNIZED_STRUCTURES: Final[int] = 6


def build_recognized_structures(
    recognition_service: RecognitionService | None,
    *,
    snapshot: MarketAnalysisSnapshot,
    request: TaskCreateRequest,
) -> list[dict[str, object]]:
    """对主周期已收盘 K 线执行纯本地确定性扫描，浓缩前 6 条高置信度结构与共振价格带。

    剥离仅供前端预览的 `preview_draft` / `adopt_draft` 坐标数组，保持提示词高信噪比；
    每一条均代表系统客观算法检测结果，不同于人工确认落库的 `chart_content` 资产。
    """
    if recognition_service is None or not snapshot.candles:
        return []
    scan = recognition_service.scan(
        symbol=request.symbol,
        timeframe=request.timeframe,
        candles=snapshot.candles,
        scale="standard",
        language=request.output_language,
        extra_indicators=request.effective_indicators(),
    )
    if scan.status != "ok" or not scan.items:
        return []

    selected = sorted(
        scan.items,
        # 分数已经包含 confluence 加分；布尔键只做同分时的次级排序，不能压过分数。
        key=lambda item: (item.score, item.confluence_note is not None, -item.bars_ago),
        reverse=True,
    )[:MAX_RECOGNIZED_STRUCTURES]

    compact: list[dict[str, object]] = []
    for item in selected:
        entry: dict[str, object] = {
            "item_id": item.item_id,
            "category": item.category,
            "family": item.family,
            "direction": item.direction,
            "state": item.state,
            "title": item.title,
            "freshness_label": item.freshness_label,
            "bars_ago": item.bars_ago,
            "score": round(item.score, 3),
            "reference_price": item.reference_price,
            "evidence": item.evidence,
        }
        if item.confluence_note:
            entry["confluence_note"] = item.confluence_note
        compact.append(entry)
    return compact
