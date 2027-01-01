"""分析腿的技术事实入口：结构摆动窗口固定 base 5，按周期自动换算。

窗口公式只在 `technical.swing_window` 一处；检测参数由市场层默认规则决定，分析请求不携带。
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from concurrent.futures import ThreadPoolExecutor

from prophex_gateway.models.tasks import TaskCreateRequest
from prophex_gateway.models.technical import MarketAnalysisSnapshot, TechnicalFacts
from prophex_gateway.services.infra.cancellable_pool import (
    CancellableWaitCancelled,
    wait_future_cancellable,
)
from prophex_gateway.services.technical.swing_window import DEFAULT_WINDOW, window_for_timeframe
from prophex_gateway.services.technical.technical_analysis_service import TechnicalAnalysisService


def structure_window_for(timeframe: str) -> int:
    return window_for_timeframe(DEFAULT_WINDOW, timeframe)


def facts(
    service: TechnicalAnalysisService,
    request: TaskCreateRequest,
    snapshot: MarketAnalysisSnapshot,
) -> TechnicalFacts:
    return service.compute(
        snapshot,
        structure_window_for(snapshot.timeframe),
        indicators=request.effective_indicators(),
        indicator_mode=request.indicator_mode,
        output_language=request.output_language,
    )


def reference(
    service: TechnicalAnalysisService,
    request: TaskCreateRequest,
    snapshots: Sequence[MarketAnalysisSnapshot],
) -> list[TechnicalFacts]:
    return [facts(service, request, snapshot) for snapshot in snapshots]


def load_reference_snapshots(
    timeframes: Sequence[str],
    load_one: Callable[[str], MarketAnalysisSnapshot],
    abort_check: Callable[[], bool],
) -> list[MarketAnalysisSnapshot] | None:
    """并发拉取多个参考周期快照，中止时立即取消尚未启动的队列且不吞掉真实错误。"""
    if not timeframes:
        return []
    if abort_check():
        return None
    if len(timeframes) == 1:
        try:
            return [load_one(timeframes[0])]
        except Exception:
            if abort_check():
                return None
            raise
    pool = ThreadPoolExecutor(max_workers=min(4, len(timeframes)))
    aborted = False
    snapshots: list[MarketAnalysisSnapshot] = []
    try:
        futures = [pool.submit(load_one, tf) for tf in timeframes]
        for fut in futures:
            try:
                snapshots.append(wait_future_cancellable(fut, cancel_check=abort_check))
            except CancellableWaitCancelled:
                aborted = True
                return None
            except Exception:
                if abort_check():
                    aborted = True
                    return None
                aborted = True
                raise
        return snapshots
    finally:
        pool.shutdown(wait=not aborted, cancel_futures=aborted)


def align_snapshot_anchor(
    primary: MarketAnalysisSnapshot,
    secondary: MarketAnalysisSnapshot,
) -> MarketAnalysisSnapshot:
    """将参考/目标周期快照的实时价与价格时刻锚定到主快照，确保同一次任务全周期共享同一口实时基准价。"""
    if primary.live_price is None:
        return secondary
    if (
        secondary.live_price == primary.live_price
        and secondary.live_price_at == primary.live_price_at
    ):
        return secondary
    return secondary.model_copy(
        update={
            "live_price": primary.live_price,
            "live_price_at": primary.live_price_at,
        }
    )


def objective_snapshot(
    request: TaskCreateRequest,
    reference_snapshots: Sequence[MarketAnalysisSnapshot],
    build_snapshot: Callable[..., MarketAnalysisSnapshot],
) -> MarketAnalysisSnapshot | None:
    """目标周期快照：已在参考周期里就复用，否则单独取一份；取不到返回 `None`。

    参考腿取不到会让整次分析失败（那是用户明确勾选的输入）；目标周期是 TP2 的来源，
    取不到时只该让 TP2 缺席并在目标地图里说明，不能因此连 TP1 都不给。所以这里吞掉
    `market_unavailable`，由地图的 `objective_timeframe_unavailable` 注记承担。
    """
    timeframe = request.objective_timeframe
    if timeframe is None:
        return None
    existing = next((item for item in reference_snapshots if item.timeframe == timeframe), None)
    if existing is not None:
        return existing
    try:
        return build_snapshot(request.symbol, timeframe=timeframe)
    except ValueError:
        return None


def objective_facts(
    service: TechnicalAnalysisService,
    request: TaskCreateRequest,
    snapshot: MarketAnalysisSnapshot | None,
    reference_snapshots: Sequence[MarketAnalysisSnapshot],
    reference_technical_facts: Sequence[TechnicalFacts],
) -> TechnicalFacts | None:
    """目标周期的事实：与参考腿同周期时直接复用，避免同一份快照算两遍。"""
    if snapshot is None:
        return None
    for index, reference_snapshot in enumerate(reference_snapshots):
        if reference_snapshot.timeframe == snapshot.timeframe and index < len(
            reference_technical_facts
        ):
            return reference_technical_facts[index]
    return facts(service, request, snapshot)
