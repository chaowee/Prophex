"""技术面阶段：加载参考周期、确定性分析并装配 AnalysisExecutionContext。"""

from __future__ import annotations

from collections.abc import Callable
from types import SimpleNamespace
from typing import Any, Literal

from prophex_gateway.models.prompting import AnalysisExecutionContext
from prophex_gateway.models.tasks import TaskCreateRequest
from prophex_gateway.models.technical import (
    REQUIRED_ANALYSIS_BARS,
    DerivativeMarketContext,
    MarketAnalysisSnapshot,
    required_analysis_bars_for_specs,
)
from prophex_gateway.services.analysis import technical_context as tech
from prophex_gateway.services.analysis.deterministic_analysis_service import (
    DeterministicAnalysisService,
)
from prophex_gateway.services.analysis.orchestrator_types import ExecutionRunContext
from prophex_gateway.services.analysis.recognition_context import build_recognized_structures
from prophex_gateway.services.analysis.workflow_stages import (
    build_objective_backgrounds,
    record_stage_completed,
    record_stage_started,
    stage_index,
)
from prophex_gateway.services.chart.chart_object_service import ChartAssetService
from prophex_gateway.services.chart.fibonacci_readout import fibonacci_readouts_for
from prophex_gateway.services.geometry_readout import geometry_readouts_for
from prophex_gateway.services.infra.protocols import TaskServiceProtocol
from prophex_gateway.services.market.market_service import MarketService
from prophex_gateway.services.prompt_builder.canvas_context import chart_content_payloads
from prophex_gateway.services.recognition.recognition_service import RecognitionService
from prophex_gateway.services.technical.objective_facts_service import ObjectiveFactsService
from prophex_gateway.services.technical.technical_analysis_service import TechnicalAnalysisService


class TechnicalContextStage:
    def __init__(
        self,
        *,
        market_service: MarketService,
        technical_analysis_service: TechnicalAnalysisService,
        deterministic_analysis_service: DeterministicAnalysisService,
        chart_asset_service: ChartAssetService,
        objective_facts_service: ObjectiveFactsService,
        recognition_service: RecognitionService,
        abort_pre_context: Callable[
            [TaskServiceProtocol, str, TaskCreateRequest, ExecutionRunContext], bool
        ],
        make_should_stop: Callable[
            [TaskServiceProtocol, str, ExecutionRunContext], Callable[[], bool]
        ],
        stage_progress_cb: Callable[..., Callable[..., None]],
    ) -> None:
        self._market_service = market_service
        self._technical_analysis_service = technical_analysis_service
        self._deterministic_analysis_service = deterministic_analysis_service
        self._chart_asset_service = chart_asset_service
        self._objective_facts_service = objective_facts_service
        self._recognition_service = recognition_service
        self._abort_pre_context = abort_pre_context
        self._make_should_stop = make_should_stop
        self._stage_progress_cb = stage_progress_cb

    def build(
        self,
        task_service: TaskServiceProtocol,
        task_id: str,
        request: TaskCreateRequest,
        run: ExecutionRunContext,
        completed_stages: int,
        snapshot: MarketAnalysisSnapshot,
        derivatives_context: DerivativeMarketContext,
    ) -> tuple[AnalysisExecutionContext, int] | None:
        technical_facts = self._compute_technical_facts(
            task_service, task_id, request, run, snapshot
        )
        reference_snapshots = self._load_reference_snapshots(
            task_service, task_id, request, run, snapshot
        )
        if reference_snapshots is None:
            return None
        reference_technical_facts = tech.reference(
            self._technical_analysis_service, request, reference_snapshots
        )
        objective_snapshot = self._resolve_objective_snapshot(
            task_service, task_id, request, run, snapshot, reference_snapshots
        )
        if objective_snapshot is False:
            return None
        objective_technical_facts = tech.objective_facts(
            self._technical_analysis_service,
            request,
            objective_snapshot,
            reference_snapshots,
            reference_technical_facts,
        )
        chart_payload = self._build_chart_payload(request, snapshot, reference_snapshots)
        deterministic_analysis = self._compute_deterministic_analysis(
            request=request,
            snapshot=snapshot,
            technical_facts=technical_facts,
            derivatives_context=derivatives_context,
            reference_snapshots=reference_snapshots,
            reference_technical_facts=reference_technical_facts,
            objective_snapshot=objective_snapshot,
            objective_technical_facts=objective_technical_facts,
            chart_content=chart_payload.chart_content,
            geometry_readouts=chart_payload.geometry_readouts,
            recognized_structures=chart_payload.recognized_structures,
        )
        market_regime_summary = self._deterministic_analysis_service.build_market_regime_summary(
            deterministic_analysis
        )
        completed_stages += 1
        record_stage_completed(
            task_service,
            task_id,
            "technical_facts",
            completed_stages,
            run.total_stages,
            {
                "generated_at": technical_facts.generated_at.isoformat(),
                "chart_assets": len(chart_payload.chart_content),
                "geometry_readouts": len(chart_payload.geometry_readouts),
            },
            "technical_facts_complete",
        )
        context = AnalysisExecutionContext(
            task=request,
            symbol=request.symbol,
            output_language=request.output_language,
            snapshot=snapshot,
            technical_facts=technical_facts,
            deterministic_analysis=deterministic_analysis,
            derivatives_context=derivatives_context,
            reference_snapshots=reference_snapshots,
            reference_technical_facts=reference_technical_facts,
            objective_snapshot=objective_snapshot,
            objective_technical_facts=objective_technical_facts,
            market_regime_summary=market_regime_summary,
            chart_content=chart_payload.chart_content,
            fibonacci_readouts=chart_payload.fibonacci_readouts,
            geometry_readouts=chart_payload.geometry_readouts,
            backgrounds=chart_payload.backgrounds,
            recognized_structures=chart_payload.recognized_structures,
        )
        return context, completed_stages

    def _compute_technical_facts(
        self,
        task_service: TaskServiceProtocol,
        task_id: str,
        request: TaskCreateRequest,
        run: ExecutionRunContext,
        snapshot: MarketAnalysisSnapshot,
    ) -> Any:
        technical_stage_index = stage_index(run.stage_specs, "technical_facts")
        record_stage_started(
            task_service,
            task_id,
            "technical_facts",
            technical_stage_index,
            run.total_stages,
            "technical_facts_computing",
        )
        return tech.facts(self._technical_analysis_service, request, snapshot)

    def _load_reference_snapshots(
        self,
        task_service: TaskServiceProtocol,
        task_id: str,
        request: TaskCreateRequest,
        run: ExecutionRunContext,
        snapshot: MarketAnalysisSnapshot,
    ) -> list[MarketAnalysisSnapshot] | None:
        should_stop = self._make_should_stop(task_service, task_id, run)
        technical_stage_index = stage_index(run.stage_specs, "technical_facts")

        required_bars = required_analysis_bars_for_specs(request.effective_indicators())

        def _load_reference(timeframe: str) -> MarketAnalysisSnapshot:
            progress_cb = self._stage_progress_cb(
                task_service,
                task_id,
                "technical_facts",
                technical_stage_index,
                run.total_stages,
                fixed_extra={"reference_timeframe": timeframe},
            )
            ref_snap = (
                self._market_service.build_snapshot(
                    request.symbol,
                    timeframe=timeframe,
                    output_language=request.output_language,
                    progress_callback=progress_cb,
                    should_stop=should_stop,
                    limit=required_bars,
                )
                if required_bars > REQUIRED_ANALYSIS_BARS
                else self._market_service.build_snapshot(
                    request.symbol,
                    timeframe=timeframe,
                    output_language=request.output_language,
                    progress_callback=progress_cb,
                    should_stop=should_stop,
                )
            )
            return tech.align_snapshot_anchor(snapshot, ref_snap)

        loaded_refs = tech.load_reference_snapshots(
            request.reference_timeframes,
            _load_reference,
            lambda: self._abort_pre_context(task_service, task_id, request, run),
        )
        if loaded_refs is None:
            return None
        if self._abort_pre_context(task_service, task_id, request, run):
            return None
        return loaded_refs

    def _resolve_objective_snapshot(
        self,
        task_service: TaskServiceProtocol,
        task_id: str,
        request: TaskCreateRequest,
        run: ExecutionRunContext,
        snapshot: MarketAnalysisSnapshot,
        reference_snapshots: list[MarketAnalysisSnapshot],
    ) -> MarketAnalysisSnapshot | None | Literal[False]:
        should_stop = self._make_should_stop(task_service, task_id, run)
        raw_objective = tech.objective_snapshot(
            request,
            reference_snapshots,
            lambda symbol, timeframe: self._market_service.build_snapshot(
                symbol,
                timeframe=timeframe,
                output_language=request.output_language,
                should_stop=should_stop,
            ),
        )
        if self._abort_pre_context(task_service, task_id, request, run):
            return False
        return (
            tech.align_snapshot_anchor(snapshot, raw_objective)
            if raw_objective is not None
            else None
        )

    def _build_chart_payload(
        self,
        request: TaskCreateRequest,
        snapshot: MarketAnalysisSnapshot,
        reference_snapshots: list[MarketAnalysisSnapshot],
    ) -> Any:
        assets = (
            []
            if self._chart_asset_service.is_layers_globally_hidden()
            else self._chart_asset_service.list_assets(request.symbol)
        )
        window_start = snapshot.candles[0].ts if snapshot.candles else None
        window_end = snapshot.candles[-1].ts if snapshot.candles else None
        chart_content = chart_content_payloads(
            assets,
            timeframe=request.timeframe,
            window_start=window_start,
            window_end=window_end,
        )
        backgrounds = build_objective_backgrounds(
            request,
            snapshot,
            reference_snapshots,
            self._objective_facts_service,
        )
        recognized_structures = build_recognized_structures(
            self._recognition_service,
            snapshot=snapshot,
            request=request,
            reference_snapshots=reference_snapshots,
        )
        fibonacci_readouts = fibonacci_readouts_for(
            chart_content,
            basis_price=snapshot.live_price,
            price_scale=request.price_scale,
        )
        anchored_reader = getattr(self._market_service, "build_anchored_snapshot", None)
        geometry_readouts = geometry_readouts_for(
            chart_content,
            snapshot=snapshot,
            current_price=snapshot.live_price,
            price_scale=request.price_scale,
            anchored_snapshot_reader=(
                (
                    lambda anchor_time: anchored_reader(
                        request.symbol, request.timeframe, anchor_time, end_time=window_end
                    )
                )
                if callable(anchored_reader)
                else None
            ),
        )
        return SimpleNamespace(
            chart_content=chart_content,
            backgrounds=backgrounds,
            recognized_structures=recognized_structures,
            fibonacci_readouts=fibonacci_readouts,
            geometry_readouts=geometry_readouts,
        )

    def _compute_deterministic_analysis(
        self,
        *,
        request: TaskCreateRequest,
        snapshot: MarketAnalysisSnapshot,
        technical_facts: Any,
        derivatives_context: DerivativeMarketContext,
        reference_snapshots: list[MarketAnalysisSnapshot],
        reference_technical_facts: Any,
        objective_snapshot: MarketAnalysisSnapshot | None,
        objective_technical_facts: Any,
        chart_content: list[Any],
        geometry_readouts: list[Any],
        recognized_structures: list[Any],
    ) -> Any:
        return self._deterministic_analysis_service.compute(
            snapshot=snapshot,
            technical_facts=technical_facts,
            derivatives_context=derivatives_context,
            reference_snapshots=reference_snapshots,
            reference_technical_facts=reference_technical_facts,
            objective_snapshot=objective_snapshot,
            objective_technical_facts=objective_technical_facts,
            objective_timeframe=request.objective_timeframe,
            chart_content=chart_content,
            geometry_readouts=geometry_readouts,
            recognized_structures=recognized_structures,
            output_language=request.output_language,
        )
