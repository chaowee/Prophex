"""量化先验箱体可达性、全价位自适应精度、SSE 流式即时取消与编排闭环回归测试（Wave 3 & Wave 4）。"""

from __future__ import annotations

import threading
import time
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
from typing import Any, cast

import httpx
import pytest
from _analysis_orchestrator_harness import (
    StubMarketService,
    StubPersonaRunner,
    final_reporter_overrides,
    pop,
)
from _analysis_orchestrator_harness import (
    candles as harness_candles,
)
from pydantic import SecretStr

from prophex_gateway.config import AppSettings
from prophex_gateway.models.prompting import PersonaType, PromptBuildResult
from prophex_gateway.models.settings import DeepSeekModelSettings
from prophex_gateway.models.tasks import PositionInputs, TaskCreateRequest, WorkflowConfig
from prophex_gateway.models.technical import (
    DerivativeMarketContext,
    MarketAnalysisSnapshot,
    MarketSnapshotCandle,
)
from prophex_gateway.services.analysis.analysis_orchestrator_service import (
    AnalysisOrchestratorService,
)
from prophex_gateway.services.analysis.deterministic_analysis_service import (
    DeterministicAnalysisService,
)
from prophex_gateway.services.analysis.persona_runner_service import (
    PersonaResult,
    PersonaRunnerService,
)
from prophex_gateway.services.analysis.pop_validator_service import PopValidatorService
from prophex_gateway.services.chart.chart_object_service import ChartAssetService
from prophex_gateway.services.deterministic.price_volume import build_price_action
from prophex_gateway.services.infra.event_bus import EventBus
from prophex_gateway.services.infra.provider_registry_service import DeepSeekProviderClient
from prophex_gateway.services.infra.storage import SQLiteStorage
from prophex_gateway.services.prompt_builder.prompt_builder_service import PromptBuilderService
from prophex_gateway.services.report.report_assembler_service import ReportAssemblerService
from prophex_gateway.services.report.report_service import ReportService
from prophex_gateway.services.settings.settings_service import SettingsService
from prophex_gateway.services.task.task_service import TaskService
from prophex_gateway.services.technical.objective_facts_service import ObjectiveFactsService
from prophex_gateway.services.technical.technical_analysis_service import TechnicalAnalysisService
from prophex_gateway.services.trading.position_service import PositionService


def _bar(
    index: int, open_p: float, high_p: float, low_p: float, close_p: float
) -> MarketSnapshotCandle:
    return MarketSnapshotCandle(
        ts=datetime(2026, 6, 1, tzinfo=UTC) + timedelta(hours=index),
        open=f"{open_p:.10f}".rstrip("0").rstrip("."),
        high=f"{high_p:.10f}".rstrip("0").rstrip("."),
        low=f"{low_p:.10f}".rstrip("0").rstrip("."),
        close=f"{close_p:.10f}".rstrip("0").rstrip("."),
        volume="1500",
    )


def _derivatives(symbol: str = "BTCUSDT") -> DerivativeMarketContext:
    return DerivativeMarketContext(
        symbol=symbol,
        collected_at=datetime(2026, 6, 3, tzinfo=UTC),
        funding_rate="0.0001",
        open_interest="5000000",
        open_interest_previous="4900000",
        global_long_short_ratio="1.05",
        taker_buy_sell_ratio="1.08",
        sentiment_direction="neutral",
        sentiment_data_completeness=1.0,
        sentiment_collection_status="complete",
    )


def test_real_technical_compute_unlocks_breakout_retest_failure_reversal_and_segment_departure() -> (
    None
):
    tech_service = TechnicalAnalysisService()
    det_service = DeterministicAnalysisService()

    # 60 根真实历史：前 58 根在 [100, 110] 区间内运行（含高点 125 的更早宽结构提供宽目标），
    # 第 58 根突破 110 收于 112.5，第 59 根回抽触及 109.9 后收于 111.5。
    early_wide = [_bar(i, 120.0, 126.0 if i == 10 else 121.0, 118.0, 120.0) for i in range(30)]
    box_bars = [
        _bar(30 + i, 104.0, 109.8 if i % 2 == 0 else 108.5, 100.2 if i % 3 == 0 else 101.5, 105.0)
        for i in range(28)
    ]
    breakout_bars = [
        *early_wide,
        *box_bars,
        _bar(58, 108.0, 113.2, 107.8, 112.6),
        _bar(59, 112.6, 112.8, 109.7, 111.4),
    ]
    snap = MarketAnalysisSnapshot(
        symbol="BTCUSDT", timeframe="1h", candles=breakout_bars, live_price="111.4"
    )
    facts = tech_service.compute(snap)
    bundle = det_service.compute(
        snapshot=snap,
        technical_facts=facts,
        derivatives_context=_derivatives(),
    )
    by_id = {c.plan_id: c for c in bundle.execution_plans.candidates}
    assert by_id["long_breakout_retest"].trigger_state == "triggered"
    assert by_id["long_breakout_retest"].status == "actionable"
    assert bundle.segment_context is not None
    assert bundle.segment_context.location == "above"
    assert bundle.segment_context.departure is not None
    assert bundle.segment_context.departure.direction == "long"
    assert bundle.segment_context.departure.retest == "held"
    assert bundle.segment_context.departure.close_beyond is True

    # 向下假跌破收回（long_failure_reversal）：第 58 根刺破 100 至 96.5 收 97.5，第 59 根收回 101.8
    reclaim_bars = [
        *early_wide,
        *box_bars,
        _bar(58, 101.0, 101.2, 96.5, 97.5),
        _bar(59, 97.5, 102.2, 97.2, 101.8),
    ]
    reclaim_snap = MarketAnalysisSnapshot(
        symbol="BTCUSDT", timeframe="1h", candles=reclaim_bars, live_price="101.8"
    )
    reclaim_facts = tech_service.compute(reclaim_snap)
    reclaim_bundle = det_service.compute(
        snapshot=reclaim_snap,
        technical_facts=reclaim_facts,
        derivatives_context=_derivatives(),
    )
    reclaim_by_id = {c.plan_id: c for c in reclaim_bundle.execution_plans.candidates}
    assert reclaim_by_id["long_failure_reversal"].trigger_state == "triggered"


def test_micro_price_and_sub_dollar_contracts_preserve_precision_end_to_end() -> None:
    tech_service = TechnicalAnalysisService()
    det_service = DeterministicAnalysisService()

    for symbol, scale in (("PEPEUSDT", 0.000012), ("DOGEUSDT", 0.165)):
        bars: list[MarketSnapshotCandle] = []
        for idx in range(200):
            mid = scale * (1.0 + 0.002 * idx + 0.015 * ((idx % 10) - 5) / 5)
            bars.append(_bar(idx, mid * 0.995, mid * 1.012, mid * 0.988, mid))
        snap = MarketAnalysisSnapshot(
            symbol=symbol,
            timeframe="1h",
            candles=bars,
            live_price=bars[-1].close,
        )
        facts = tech_service.compute(snap)
        atr_val = float(facts.atr.value or "0")
        assert atr_val > 0, f"{symbol} ATR 不得被截断为 0"
        ema_r = facts.find_reading("ema")
        assert ema_r is not None
        assert "0.00/0.00" not in ema_r.summary

        bundle = det_service.compute(
            snapshot=snap,
            technical_facts=facts,
            derivatives_context=_derivatives(symbol),
        )
        price_action = build_price_action(snap)
        assert price_action["period_close"] > 0
        assert all(item["price"] > 0 for item in price_action["swing_highs"])
        actionable = [c for c in bundle.execution_plans.candidates if c.status == "actionable"]
        assert actionable, f"{symbol} 应能正常产出可执行计划而非因 ATR=0 全军覆没"


def test_streaming_persona_client_aborts_immediately_on_cancel_check(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("PROPHEX_STATE_DIR", str(tmp_path / "state"))
    monkeypatch.setenv("PROPHEX_LOCAL_TOKEN", "stream-cancel-test-token")
    cancel_flag = threading.Event()
    stream_closed = threading.Event()
    chunks_yielded = 0

    class _SlowSseStream(httpx.SyncByteStream):
        def __iter__(self) -> Iterator[bytes]:
            nonlocal chunks_yielded
            chunks_yielded += 1
            yield b'data: {"choices":[{"delta":{"content":"{\\"persona\\":"}}]}\n\n'
            # 第一块已被消费，置位取消后再推第二块：流读取器在块边界检测到取消即刻退出并关闭流，绝不落入下方 5s 慢阻塞
            cancel_flag.set()
            yield b'data: {"choices":[{"delta":{"content":"\\"Long\\","}}]}\n\n'
            if not stream_closed.wait(timeout=5.0):
                chunks_yielded += 1
                yield b'data: {"choices":[{"delta":{"content":"\\"extra\\":1}"}}]}\n\n'
            yield b"data: [DONE]\n\n"

        def close(self) -> None:
            stream_closed.set()

    transport = httpx.MockTransport(
        lambda request: httpx.Response(
            200,
            headers={"Content-Type": "text/event-stream"},
            stream=_SlowSseStream(),
            request=request,
        )
    )
    provider = DeepSeekProviderClient(
        AppSettings.load(),
        client_factory=lambda: httpx.Client(transport=transport),
    )
    runner = PersonaRunnerService(executor_max_workers=2, queue_size=4)
    model = DeepSeekModelSettings(api_key=SecretStr("sk-test"))
    runner.configure(
        settings_service=cast(Any, SimpleNamespace(get_model=lambda: model)),
        provider_registry=provider,
        prompt_builder=cast(PromptBuilderService, object()),
    )
    prompt = PromptBuildResult.model_construct(
        persona="Long", output_language="zh-CN", full_prompt="test", metadata={}
    )
    started = time.perf_counter()
    try:
        result = runner.run_persona(prompt, cancel_check=cancel_flag.is_set, timeout_seconds=10.0)
        elapsed = time.perf_counter() - started
        assert result.success is False
        assert result.degraded_reason == "cancelled"
        assert stream_closed.is_set(), "取消后底层 HTTP 流必须当场关闭"
        assert chunks_yielded == 1, "取消后不得继续消费后续块或发起额外重试"
        assert elapsed < 1.0
    finally:
        runner.shutdown()
        provider.shutdown()


def test_judge_selection_feeds_final_reporter_and_evaluator_defect_retries_final_reporter(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("PROPHEX_STATE_DIR", str(tmp_path / "state"))
    monkeypatch.setenv("PROPHEX_LOCAL_TOKEN", "orchestrator-order-test-token")
    monkeypatch.setenv("PROPHEX_ENCRYPTION_KEY", "MDEyMzQ1Njc4OWFiY2RlZjAxMjM0NTY3ODlhYmNkZWY=")
    app_settings = AppSettings.load()
    storage = SQLiteStorage(app_settings.paths.database_file)
    storage.initialize()
    settings_service = SettingsService(storage, app_settings)
    settings_service.initialize()
    event_bus = EventBus(storage=storage)
    task_service = TaskService(event_bus, storage=storage, monitor_interval_seconds=60)
    report_service = ReportService(storage=storage)
    market_stub = StubMarketService(harness_candles())

    final_reporter_prompts: list[str] = []
    final_reporter_rounds = 0
    evaluator_rounds = 0

    class _OrderInspectingRunner(StubPersonaRunner):
        def run_persona(
            self, prompt: Any, *, cancel_check: Any = None, timeout_seconds: float | None = None
        ) -> PersonaResult:
            nonlocal final_reporter_rounds, evaluator_rounds
            persona: PersonaType = prompt.persona
            if persona == "FinalReporter":
                final_reporter_rounds += 1
                final_reporter_prompts.append(prompt.full_prompt)
            elif persona == "Evaluator":
                evaluator_rounds += 1
            return super().run_persona(
                prompt, cancel_check=cancel_check, timeout_seconds=timeout_seconds
            )

        def _payload_for(self, persona: PersonaType) -> dict[str, Any]:
            if persona == "Judge":
                return pop(
                    persona,
                    winner="long",
                    selected_plan="long_trend",
                    reasoning="上升结构完好且宽目标盈亏比显著占优，选择趋势延续方案。",
                )
            if persona == "FinalReporter":
                overrides = final_reporter_overrides()
                overrides["report_summary_thesis"] = (
                    "终稿二轮已修正未授权引用。"
                    if final_reporter_rounds >= 2
                    else "终稿首轮旧文本。"
                )
                return pop(persona, **overrides)
            if persona == "Evaluator":
                if evaluator_rounds == 1:
                    return pop(
                        persona,
                        consistency=0.5,
                        data_accuracy=0.8,
                        actionability=0.7,
                        overall_score=0.55,
                        is_passed=False,
                        evaluation_summary="终稿章节存在未授权引用。",
                        issues=[
                            {
                                "location": "digest.ic_verdict[0]",
                                "issue_type": "unauthorized_reference",
                                "detail": "unauthorized_reference in digest",
                            }
                        ],
                    )
                return pop(
                    persona,
                    consistency=0.9,
                    data_accuracy=0.9,
                    actionability=0.9,
                    overall_score=0.9,
                    is_passed=True,
                    evaluation_summary="修正通过。",
                    issues=[],
                )
            return super()._payload_for(persona)

    runner_stub = _OrderInspectingRunner(fail_once_on=frozenset({"Technical"}))
    pop_validator = PopValidatorService()
    orchestrator = AnalysisOrchestratorService(
        market_service=cast(Any, market_stub),
        technical_analysis_service=TechnicalAnalysisService(),
        deterministic_analysis_service=DeterministicAnalysisService(),
        chart_asset_service=ChartAssetService(storage),
        objective_facts_service=ObjectiveFactsService(cast(Any, market_stub)),
        prompt_builder_service=PromptBuilderService(),
        persona_runner_service=cast(Any, runner_stub),
        position_service=PositionService(),
        pop_validator_service=pop_validator,
        report_assembler_service=ReportAssemblerService(),
        report_service=report_service,
    )
    orchestrator.set_settings_service(settings_service)

    try:
        req = TaskCreateRequest(
            symbol="BTCUSDT",
            timeframe="1d",
            workflow=WorkflowConfig(
                core_steps=["technical", "sentiment", "debate", "judge", "position"],
                debate_rounds=1,
                include_evaluator=True,
            ),
            position_inputs=PositionInputs(account_capital="10000", risk_per_trade="1"),
        )
        task = task_service.create_task(req)
        orchestrator.execute(task_service, task.task_id)

        finished = task_service.get_task(task.task_id)
        assert finished.report_id is not None
        report = report_service.get(finished.report_id)

        assert report.execution_plans is not None
        if any(c.plan_id == "long_trend" and c.targets for c in report.execution_plans.candidates):
            assert '"selected_plan": "long_trend"' in final_reporter_prompts[0]

        assert final_reporter_rounds == 2
        assert report.summary is not None
        assert report.summary.thesis == "终稿二轮已修正未授权引用。"
        assert report.status == "completed"
        assert report.price_ladder

        raw_inputs = storage.get_report_input(finished.report_id)
        assert raw_inputs is not None
    finally:
        task_service.shutdown()
        storage.close()
