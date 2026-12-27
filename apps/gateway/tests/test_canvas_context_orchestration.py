"""编排层怎么问图：一次分析只读一次资产，不跑检测，把人工图层原样交给每个 persona。

这一层验收的是"次数"与"同一份"：读两次会让不同 persona 看见不同的图；分析再跑一次检测
就等于把图上没有的候选重新塞回模型。
"""

from __future__ import annotations

import threading
from collections.abc import Callable
from pathlib import Path
from types import SimpleNamespace
from typing import Any, cast

from _canvas_prompt_sample import (
    _TS,
    _create,
    _derivatives,
    _deterministic,
    _fib_layer,
    _service,
    _snapshot,
    _technical_facts,
)

from prophex_gateway.contracts.generated import AnalysisTimeframe
from prophex_gateway.models.chart_objects import (
    ChartAnchor,
    ChartAssetCreateRequest,
    ChartAssetResponse,
)
from prophex_gateway.models.prompting import AnalysisExecutionContext, PromptBuildRequest
from prophex_gateway.models.tasks import (
    TaskCreateRequest,
    WorkflowConfig,
)
from prophex_gateway.services.analysis.orchestrator_personas import AnalysisPersonaExecutor
from prophex_gateway.services.analysis.orchestrator_types import ExecutionRunContext
from prophex_gateway.services.analysis.orchestrator_workflow import AnalysisWorkflowStages
from prophex_gateway.services.analysis.workflow_stages import build_objective_backgrounds
from prophex_gateway.services.chart.chart_object_service import ChartAssetService
from prophex_gateway.services.chart.fibonacci_readout import fibonacci_readouts_for
from prophex_gateway.services.geometry_readout import geometry_readouts_for
from prophex_gateway.services.prompt_builder.canvas_context import chart_content_payloads
from prophex_gateway.services.technical.objective_facts_service import ObjectiveFactsService

# 快照的冻结现价（`_snapshot()` 里刻意 ≠ 末根收盘 100）：距现价读数必须按它算。
_BASIS = "101"


class _TimeframeMarket:
    """按请求的周期回一份快照；记录被问过哪些档。"""

    def __init__(self, *, missing: frozenset[str] = frozenset()) -> None:
        self.timeframes: list[str] = []
        self._missing = missing

    def build_snapshot(
        self,
        _symbol: str,
        *,
        timeframe: str,
        progress_callback: Callable[..., None] | None = None,
        output_language: str = "zh-CN",
        should_stop: Callable[[], bool] | None = None,
    ) -> Any:
        del output_language, should_stop
        self.timeframes.append(timeframe)
        if progress_callback is not None:
            progress_callback("market_core_loading")
        if timeframe in self._missing:
            raise ValueError("market_unavailable")
        return _snapshot().model_copy(update={"timeframe": timeframe})


class _CountingChartAssetService:
    """数一下编排层到底问了几次库——"读一次"是语义，不是顺手优化。"""

    def __init__(self, service: ChartAssetService) -> None:
        self._service = service
        self.reads: list[str] = []

    def list_assets(self, symbol: str) -> list[ChartAssetResponse]:
        self.reads.append(symbol)
        return self._service.list_assets(symbol)

    def is_layers_globally_hidden(self) -> bool:
        return self._service.is_layers_globally_hidden()


def _stages_for(
    tmp_path: Path, market_service: Any | None = None
) -> tuple[AnalysisWorkflowStages, _CountingChartAssetService]:
    service = _service(tmp_path)
    reading_service = _CountingChartAssetService(service)
    unused = cast(Any, SimpleNamespace())
    if market_service is None:
        market_service = _TimeframeMarket()
    stages = AnalysisWorkflowStages(
        market_service=cast(Any, market_service),
        technical_analysis_service=cast(
            Any,
            SimpleNamespace(
                compute=lambda _snap, _window=None, *, indicators=None, indicator_mode="preset", output_language="zh-CN": (
                    _technical_facts()
                )
            ),
        ),
        deterministic_analysis_service=cast(
            Any,
            SimpleNamespace(
                compute=lambda **_kwargs: _deterministic(),
                build_market_regime_summary=lambda *_args: {},
            ),
        ),
        chart_asset_service=cast(Any, reading_service),
        objective_facts_service=ObjectiveFactsService(cast(Any, market_service)),
        position_service=unused,
        log_service=None,
        personas=unused,
        finalizer=unused,
    )
    return stages, reading_service


def _run_technical_stage(
    stages: AnalysisWorkflowStages, request: TaskCreateRequest, task_service: Any | None = None
) -> tuple[Any, int]:
    recorder = (
        task_service
        if task_service is not None
        else cast(Any, SimpleNamespace(record_stage_event=lambda *_args, **_kwargs: None))
    )
    built = stages.build_technical_context(
        recorder,
        "tsk_1",
        request,
        ExecutionRunContext(
            report_id="rpt_1",
            stage_specs=["technical_facts"],
            total_stages=1,
            started_at=0.0,
            timeout_event=threading.Event(),
            timer=cast(Any, None),
        ),
        0,
        _snapshot(),
        _derivatives(),
    )
    assert built is not None
    return built


def _request(reference_timeframes: list[AnalysisTimeframe] | None = None) -> TaskCreateRequest:
    return TaskCreateRequest(
        symbol="BTCUSDT",
        workflow=WorkflowConfig(core_steps=["technical"]),
        reference_timeframes=[] if reference_timeframes is None else reference_timeframes,
    )


def _rectangle_layer(service: ChartAssetService) -> ChartAssetResponse:
    return service.create_asset(
        ChartAssetCreateRequest(
            symbol="BTCUSDT",
            kind="rectangle",
            anchors=[
                ChartAnchor(time=_TS, price="90"),
                ChartAnchor(time=_TS, price="110"),
            ],
        )
    )


def test_one_analysis_reads_the_canvas_once_and_never_runs_detection(tmp_path: Path) -> None:
    service = _service(tmp_path)
    stored = _create(service, price="111", note="前高")
    fib = _fib_layer(service)
    rectangle = _rectangle_layer(service)
    stages, reading_service = _stages_for(tmp_path)

    context, completed_stages = _run_technical_stage(stages, _request())

    assert reading_service.reads == ["BTCUSDT"]
    assert completed_stages == 1
    assert context.chart_content == chart_content_payloads([stored, fib, rectangle])
    assert [readout["asset_id"] for readout in context.fibonacci_readouts] == [fib.asset_id]
    assert context.fibonacci_readouts[0]["basis"] == {
        "price": _BASIS,
        "source": "live_price",
    }
    assert [readout["asset_id"] for readout in context.geometry_readouts] == [
        stored.asset_id,
        rectangle.asset_id,
    ]
    assert [readout["kind"] for readout in context.geometry_readouts] == [
        "horizontal_line",
        "rectangle",
    ]
    assert context.geometry_readouts[0]["basis"]["source"] == "analysis_main"
    # 几何的距现价基准也是同一口冻结价，不是末根收盘价。
    assert context.geometry_readouts[0]["basis"]["price"] == _BASIS


class _CapturingPromptBuilder:
    def __init__(self) -> None:
        self.requests: list[PromptBuildRequest] = []

    def build(self, request: PromptBuildRequest) -> Any:
        self.requests.append(request)
        return cast(Any, SimpleNamespace(metadata={}))


def test_every_persona_prompt_receives_the_same_chart_context(tmp_path: Path) -> None:
    service = _service(tmp_path)
    _create(service, price="111", note="前高")
    fib = _fib_layer(service)
    _rectangle_layer(service)
    assets = service.list_assets("BTCUSDT")
    chart_content = chart_content_payloads(assets)
    readouts = fibonacci_readouts_for(chart_content, basis_price=_BASIS)
    geometry = geometry_readouts_for(chart_content, snapshot=_snapshot(), current_price=_BASIS)
    builder = _CapturingPromptBuilder()
    executor = AnalysisPersonaExecutor(
        prompt_builder_service=cast(Any, builder),
        persona_runner_service=cast(Any, SimpleNamespace()),
        pop_validator_service=cast(Any, SimpleNamespace()),
        log_service=None,
        finalizer=cast(Any, SimpleNamespace()),
        get_global_timeout=lambda: 600,
    )
    context = AnalysisExecutionContext(
        task=_request(),
        symbol="BTCUSDT",
        snapshot=_snapshot(),
        technical_facts=_technical_facts(),
        deterministic_analysis=_deterministic(),
        derivatives_context=_derivatives(),
        chart_content=chart_content,
        fibonacci_readouts=readouts,
        geometry_readouts=geometry,
    )

    for persona in ("Technical", "Long", "Judge", "FinalReporter"):
        executor._build_persona_prompt(
            request=context.task,
            context=context,
            results=[],
            persona=cast(Any, persona),
            stage_id=f"stage_{persona}",
            round_index=0,
            is_rebuttal=False,
            correction_hints=None,
        )

    assert len(builder.requests) == 4
    assert [request.chart_content for request in builder.requests] == [chart_content] * 4
    assert [request.fibonacci_readouts for request in builder.requests] == [readouts] * 4
    assert [request.geometry_readouts for request in builder.requests] == [geometry] * 4
    assert fib.asset_id in str(builder.requests[0].fibonacci_readouts)


def test_the_remaining_context_values_reach_every_persona_prompt() -> None:
    builder = _CapturingPromptBuilder()
    executor = AnalysisPersonaExecutor(
        prompt_builder_service=cast(Any, builder),
        persona_runner_service=cast(Any, SimpleNamespace()),
        pop_validator_service=cast(
            Any,
            SimpleNamespace(
                check_cross_persona_consistency=lambda _results, _language: ["方向不一致"]
            ),
        ),
        log_service=None,
        finalizer=cast(Any, SimpleNamespace()),
        get_global_timeout=lambda: 600,
    )
    executor.set_settings_service(
        cast(
            Any,
            SimpleNamespace(
                trading_style_template=lambda language: SimpleNamespace(
                    default_template=f"风格@{language}"
                ),
                prompt_role=lambda role_id, language=None: SimpleNamespace(
                    default_template=f"角色:{role_id}"
                ),
            ),
        )
    )
    regime: dict[str, Any] = {"trend": {"state": "rising_structure"}, "volatility": {"atr": "12"}}
    context = AnalysisExecutionContext(
        task=_request(),
        symbol="BTCUSDT",
        snapshot=_snapshot(),
        technical_facts=_technical_facts(),
        deterministic_analysis=_deterministic(),
        derivatives_context=_derivatives(),
        market_regime_summary=regime,
    )
    two_results = cast(Any, [SimpleNamespace(), SimpleNamespace()])

    for persona in ("Technical", "Judge", "FinalReporter"):
        executor._build_persona_prompt(
            request=context.task,
            context=context,
            results=two_results,
            persona=cast(Any, persona),
            stage_id=f"stage_{persona}",
            round_index=0,
            is_rebuttal=False,
            correction_hints=None,
        )

    assert [request.market_regime_summary for request in builder.requests] == [regime] * 3
    assert [request.cross_persona_alerts for request in builder.requests] == [
        None,
        None,
        ["方向不一致"],
    ]
    assert [request.trading_style_template for request in builder.requests] == ["风格@zh-CN"] * 3
    assert [request.user_instruction for request in builder.requests] == [
        "角色:technical",
        "角色:judge",
        "角色:finalreporter",
    ]


def test_the_pop_source_names_cover_every_chart_context_key() -> None:
    from prophex_gateway.models.prompting import MarketFactsBlock
    from prophex_gateway.services.prompt_builder.canvas_context import chart_context_section
    from prophex_gateway.services.prompt_builder.persona_layers import BY_KEY
    from prophex_gateway.services.prompt_builder.pop_normalizer import _VALID_DATA_SOURCES

    keys = set(chart_context_section([], [], []))
    assert keys == {"chart_content", "fibonacci_readouts", "geometry_readouts"}
    assert "backgrounds" in MarketFactsBlock.model_fields, "按周期背景不在 market_facts 里了"
    assert "backgrounds" in BY_KEY["market_facts"].citable
    assert "levels" not in BY_KEY["market_facts"].citable
    assert "backgrounds" not in BY_KEY["canvas_context"].citable
    missing = keys - set(_VALID_DATA_SOURCES)
    assert not missing, f"这些层读数没进 `pop_normalizer._VALID_DATA_SOURCES`：{sorted(missing)}"
    assert {"backgrounds", "market_facts"} <= set(_VALID_DATA_SOURCES)


class _RecordingTaskService:
    def __init__(self) -> None:
        self.events: list[tuple[str, str, dict[str, Any]]] = []

    def record_stage_event(
        self,
        _task_id: str,
        stage_id: str,
        event_type: str,
        payload: dict[str, Any],
        **_progress: Any,
    ) -> None:
        self.events.append((stage_id, event_type, payload))


def test_a_reference_leg_backfill_reaches_the_timeline(tmp_path: Path) -> None:
    """参考腿真补了数时，根数账必须跟着事件出去，而不是崩掉整次分析。"""
    detail = "分析窗口 600 根，缺 230 根，补回 0 根，仍缺 230 根"

    class BackfillingMarket(_TimeframeMarket):
        def build_snapshot(
            self,
            _symbol: str,
            *,
            timeframe: str,
            progress_callback: Callable[..., None] | None = None,
            output_language: str = "zh-CN",
            should_stop: Callable[[], bool] | None = None,
        ) -> Any:
            del output_language, should_stop
            self.timeframes.append(timeframe)
            if progress_callback is not None:
                progress_callback("market_core_loading")
                progress_callback("market_backfill", backfill_detail=detail)
            return _snapshot().model_copy(update={"timeframe": timeframe})

    market = BackfillingMarket()
    task_service = _RecordingTaskService()
    stages, _ = _stages_for(tmp_path, market_service=market)

    _run_technical_stage(stages, _request(reference_timeframes=["1w"]), task_service=task_service)

    # 参考腿 1w 之后，目标周期（1h 分析的默认 4h）单独取一份快照：它不进参考集，
    # 但 TP2 要读它。两次调用都走同一个 build_snapshot。
    assert market.timeframes == ["1w", "4h"]
    progress = [
        payload
        for _stage, event_type, payload in task_service.events
        if event_type == "stage_progress"
    ]
    assert {
        "stage_id": "technical_facts",
        "note": "market_core_loading",
        "reference_timeframe": "1w",
    } in progress
    assert {
        "stage_id": "technical_facts",
        "note": "market_backfill",
        "reference_timeframe": "1w",
        "backfill_detail": detail,
    } in progress


def test_the_technical_stage_reports_chart_asset_count(tmp_path: Path) -> None:
    service = _service(tmp_path)
    _create(service, price="100")
    stages, _ = _stages_for(tmp_path, market_service=_TimeframeMarket(missing=frozenset({"1h"})))
    task_service = _RecordingTaskService()

    _run_technical_stage(stages, _request(), task_service=task_service)

    payload = next(
        payload for _stage, event, payload in task_service.events if event == "stage_completed"
    )
    assert payload["chart_assets"] == 1
    assert payload["geometry_readouts"] == 1
    assert "asset_timeframes" not in payload
    assert "lane_states" not in payload
    assert "candidates_total" not in payload


def test_backgrounds_cover_main_and_reference_timeframes_without_duplicates() -> None:
    main = _snapshot().model_copy(update={"timeframe": "1h"})
    reference = _snapshot().model_copy(update={"timeframe": "4h"})
    request = TaskCreateRequest(
        symbol="BTCUSDT",
        timeframe="1h",
        reference_timeframes=["4h"],
        workflow=WorkflowConfig(core_steps=["technical"]),
    )

    backgrounds = build_objective_backgrounds(
        request,
        main,
        [reference],
        ObjectiveFactsService(cast(Any, SimpleNamespace())),
    )

    by_timeframe = {background.timeframe: background for background in backgrounds}
    assert list(by_timeframe) == ["1h", "4h"], "同一周期只能出现一次"
    assert by_timeframe["1h"].roles == ["analysis_main"]
    assert by_timeframe["4h"].roles == ["analysis_reference"]
    for background in backgrounds:
        assert {level["kind"] for level in background.levels} <= {"poc", "vah", "val"}
        assert len(background.candle_signals) == 9


def test_the_analysis_payload_carries_per_timeframe_backgrounds(tmp_path: Path) -> None:
    stages, _ = _stages_for(tmp_path)

    context, _ = _run_technical_stage(stages, _request())

    assert context.backgrounds, "主周期至少应有一条背景"
    for background in context.backgrounds:
        assert {level["kind"] for level in background.levels} <= {"poc", "vah", "val"}
        assert len(background.candle_signals) == 9
        assert background.roles
        assert background.data_source == "live"
