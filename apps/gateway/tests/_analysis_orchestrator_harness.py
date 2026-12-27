"""`AnalysisOrchestratorService` 串行测试的共享夹具（非 test 文件，pytest 不收集）。

为什么抽出来：端到端用例与引用单跳用例验的是同一条真件链路（真 SQLite / ReportService /
PromptBuilderService / assembler / TaskService，只桩行情与模型）。夹具抄两份会漂移成
"两个用例各自核一份不同的输入"；放在 `test_analysis_e2e_serial.py` 里又会让那个文件超
750 行预算。这里沿用 `_canvas_prompt_sample.py` 的共享 helper 模式。

只桩**外部世界**：行情与角色运行。其余全是真件。
"""

from __future__ import annotations

import threading
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, cast

from prophex_gateway.config import AppSettings
from prophex_gateway.models.prompting import PersonaType
from prophex_gateway.models.tasks import (
    PositionInputs,
    TaskCreateRequest,
    WorkflowConfig,
)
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
from prophex_gateway.services.analysis.persona_runner_service import PersonaResult
from prophex_gateway.services.analysis.pop_validator_service import PopValidatorService
from prophex_gateway.services.chart.chart_object_service import ChartAssetService
from prophex_gateway.services.infra.event_bus import EventBus
from prophex_gateway.services.infra.storage import SQLiteStorage
from prophex_gateway.services.prompt_builder.persona_layers import citable_sources
from prophex_gateway.services.prompt_builder.prompt_builder_service import PromptBuilderService
from prophex_gateway.services.report.report_assembler_service import ReportAssemblerService
from prophex_gateway.services.report.report_service import ReportService
from prophex_gateway.services.settings.settings_service import SettingsService
from prophex_gateway.services.task.task_service import TaskService
from prophex_gateway.services.technical.objective_facts_service import ObjectiveFactsService
from prophex_gateway.services.technical.technical_analysis_service import TechnicalAnalysisService
from prophex_gateway.services.trading.position_service import PositionService

START = datetime(2025, 12, 17, tzinfo=timezone.utc)
BARS = 240
#: 末根已收盘那根的收盘价——确定性分析里的"基准价"就是它（`deterministic.trend_readings` 的约定）。
LAST_CLOSE = "100"
#: 这一跑里上场角色的集合（`build_persona_plan` 给的计划 + 终稿 + 评估）。
ASSERTED_PERSONAS = (
    "Technical",
    "Sentiment",
    "Long",
    "Short",
    "Judge",
    "FinalReporter",
    "Evaluator",
)
#: 报告的 `persona_views` 只装五个分析与裁决视角——终稿与评估器就是报告本身与审计。
VIEWED_PERSONAS = ASSERTED_PERSONAS[:5]


def candles(count: int = BARS) -> list[MarketSnapshotCandle]:
    """一条确定性的上升序列：240 根日线，从 61 涨到 100，带一段正弦回抽。"""
    result: list[MarketSnapshotCandle] = []
    price = 61.0
    for index in range(count):
        drift = 0.0016
        wave = 0.02 * ((index % 40) - 20) / 20
        previous = price
        price = price * (1 + drift + wave / 40)
        high = price * 1.008
        low = min(previous, price) * 0.992
        result.append(
            MarketSnapshotCandle(
                ts=START + timedelta(days=index),
                open=f"{previous:.2f}",
                high=f"{high:.2f}",
                low=f"{low:.2f}",
                close=f"{price:.2f}",
                volume=f"{1000 + (index % 7) * 50}",
                quote_volume=f"{(1000 + (index % 7) * 50) * price:.2f}",
                trade_count=500 + index % 11,
            )
        )
    last = result[-1]
    result[-1] = last.model_copy(update={"close": LAST_CLOSE, "high": "101.00", "low": "99.00"})
    return result


class StubMarketService:
    """只提供"外部世界"的两样东西：K 线快照与一次衍生品背景。"""

    def __init__(self, snapshot_candles: list[MarketSnapshotCandle]) -> None:
        self._candles = snapshot_candles
        self.snapshot_calls: list[tuple[str, str]] = []

    def build_snapshot(
        self,
        symbol: str,
        *,
        timeframe: str,
        progress_callback: Any = None,
        output_language: str = "zh-CN",
        should_stop: Any = None,
    ) -> MarketAnalysisSnapshot:
        del output_language, should_stop
        self.snapshot_calls.append((symbol, timeframe))
        if progress_callback is not None:
            progress_callback("market_core_loaded", candle_count=len(self._candles))
        return MarketAnalysisSnapshot(
            symbol=symbol,
            timeframe=timeframe,
            candles=self._candles,
            quote_volume_24h="1200000",
            trade_count_24h="9000",
            price_change_pct_window="1.20",
            volume_change_pct_window="0.40",
            trade_count_change_pct_window="0.10",
        )

    def build_derivatives_context(
        self, symbol: str, *, progress_callback: Any = None
    ) -> DerivativeMarketContext:
        if progress_callback is not None:
            progress_callback("derivatives_collected")
        return DerivativeMarketContext(
            symbol=symbol,
            collected_at=START + timedelta(days=BARS),
            funding_rate="0.0001",
            funding_rate_previous="0.0001",
            open_interest="100000",
            open_interest_previous="99000",
            global_long_short_ratio="1.0",
            taker_buy_sell_ratio="1.05",
            sentiment_direction="neutral",
            sentiment_data_completeness=1.0,
            sentiment_collection_status="complete",
        )


def pop(persona: PersonaType, **overrides: Any) -> dict[str, Any]:
    """一个 POP 形状的桩产物：`data_sources_used` 与 `evidence` 都从真表派生。"""
    payload: dict[str, Any] = {
        "persona": persona,
        "analysis": {
            "direction": "long",
            "confidence": 0.62,
            "key_points": [
                {
                    "point": "结构压在均线上方",
                    "evidence": "market_facts.price_action",
                    "weight": 0.6,
                },
                {"point": "回抽未破前低", "evidence": "execution_plans.long", "weight": 0.4},
            ],
            "risks": ["放量跌破失效位"],
        },
        "summary_short": f"{persona}：偏多，等回抽。",
        "data_gaps": [],
        "generated_at": "2026-08-13T00:00:00+00:00",
        "data_sources_used": list(citable_sources(persona))[:3],
    }
    payload.update(overrides)
    return payload


def final_reporter_overrides() -> dict[str, Any]:
    """终稿多出来的两组字段：核心论点与四章因果备忘录。"""
    return {
        "report_summary_thesis": "日线上升结构未破，回抽 EMA 支撑后继续向上看。",
        "report_digest": {
            "market_structure": ["日线结构在均线上方，回抽支撑带未破。"],
            "flow_and_positioning": ["资金费率与持仓保持中性，买方主动成交温和占优。"],
            "ic_verdict": ["投委会裁决偏多，采纳区间回抽方案。"],
            "execution_and_risk": ["回抽观察区确认后执行，放量跌破失效位则计划作废。"],
        },
    }


class StubPersonaRunner:
    """按角色产出 POP 的桩件；`fail_on` / `fail_once_on` 模拟失败与解析重试。"""

    def __init__(
        self,
        *,
        fail_on: frozenset[str] = frozenset(),
        fail_once_on: frozenset[str] = frozenset(),
        evaluator_passed: bool = True,
    ):
        self._lock = threading.Lock()
        self._fail_on = fail_on
        self._fail_once_on = fail_once_on
        self._parse_failures: dict[str, int] = {}
        self._evaluator_passed = evaluator_passed
        self.calls: list[PersonaType] = []
        self.prompts: list[str] = []
        self.prompts_meta: list[dict[str, Any]] = []

    def run_persona(
        self,
        prompt: Any,
        *,
        cancel_check: Any = None,
        timeout_seconds: float | None = None,
    ) -> PersonaResult:
        del cancel_check, timeout_seconds
        persona: PersonaType = prompt.persona
        with self._lock:
            self.calls.append(persona)
            self.prompts.append(prompt.full_prompt)
            self.prompts_meta.append(dict(getattr(prompt, "metadata", {}) or {}))
            if persona in self._fail_on:
                return PersonaResult(
                    success=False,
                    error="provider_error",
                    degraded_reason="provider_unavailable",
                )
            if persona in self._fail_once_on:
                seen = self._parse_failures.get(persona, 0)
                self._parse_failures[persona] = seen + 1
                if seen == 0:
                    return PersonaResult(
                        success=False,
                        error="provider_parse_failure",
                        degraded_reason="Expecting property name enclosed in double quotes",
                        finish_reason="stop",
                    )
        return PersonaResult(success=True, data=self._payload_for(persona), finish_reason="stop")

    def _payload_for(self, persona: PersonaType) -> dict[str, Any]:
        if persona == "Sentiment":
            return pop(
                persona,
                sentiment_states={
                    "leverage_regime": "unknown",
                    "crowding_state": "unknown",
                    "positioning_state": "unknown",
                    "flow_state": "unknown",
                },
            )
        if persona == "Judge":
            return pop(
                persona,
                winner="long",
                selected_plan="long_range",
                bull_fatal_flaw="多方假定上方阻力带能一次消化，尚未得到放量突破确认。",
                bear_fatal_flaw="空方缺少收破前低与失效位的收盘证据，逆主趋势做空依据不足。",
                reasoning=(
                    "双方都承认回抽没有跌破前低，空方也没能拿出收在失效位下方的证据，"
                    "而多方的入场条件更贴近当下的价格结构，所以这一轮判多方。"
                ),
            )
        if persona == "FinalReporter":
            return pop(persona, **final_reporter_overrides())
        if persona == "Evaluator":
            score = 0.88 if self._evaluator_passed else 0.40
            return pop(
                persona,
                consistency=score,
                data_accuracy=score,
                actionability=score,
                overall_score=score,
                is_passed=self._evaluator_passed,
                evaluation_summary="结论与确定性锚点一致，价位引用可追溯。",
                issues=[],
                warnings=[],
                repair_suggestions=[],
            )
        return pop(persona)


class AnalysisHarness:
    def __init__(
        self,
        tmp_path: Path,
        runner: StubPersonaRunner,
        *,
        settings_service: SettingsService | None = None,
    ) -> None:
        self.storage = SQLiteStorage(tmp_path / "prophex.db")
        self.storage.initialize()
        chart_assets = ChartAssetService(self.storage)
        self.report_service = ReportService(self.storage)
        self.event_bus = EventBus(self.storage)
        self.task_service = TaskService(self.event_bus, storage=self.storage)
        self.market_service = StubMarketService(candles())
        self.runner = runner
        self.orchestrator = AnalysisOrchestratorService(
            market_service=cast(Any, self.market_service),
            technical_analysis_service=TechnicalAnalysisService(),
            deterministic_analysis_service=DeterministicAnalysisService(),
            chart_asset_service=chart_assets,
            objective_facts_service=ObjectiveFactsService(cast(Any, self.market_service)),
            prompt_builder_service=PromptBuilderService(),
            persona_runner_service=cast(Any, runner),
            position_service=PositionService(),
            pop_validator_service=PopValidatorService(),
            report_assembler_service=ReportAssemblerService(),
            report_service=self.report_service,
        )
        if settings_service is None:
            settings_service = SettingsService(self.storage, AppSettings.load())
            settings_service.initialize()
        self.orchestrator.set_settings_service(settings_service)

    def request(self) -> TaskCreateRequest:
        return TaskCreateRequest(
            symbol="BTCUSDT",
            timeframe="1d",
            reference_timeframes=["4h"],
            workflow=WorkflowConfig(
                core_steps=["technical", "sentiment", "debate", "judge", "position"],
                debate_rounds=1,
                include_evaluator=True,
            ),
            position_inputs=PositionInputs(account_capital="100000"),
        )

    def run(self) -> str:
        """建任务并串行跑完（不挂 orchestrator，所以不会起工作线程）。"""
        task_id = self.task_service.create_task(self.request()).task_id
        assert self.task_service.get_task(task_id).status.value == "running"
        self.orchestrator.execute(self.task_service, task_id)
        return task_id

    def saved_reports(self) -> list[Any]:
        items, _total = self.report_service.list(symbol="BTCUSDT", limit=100, offset=0)
        return [self.report_service.get(item.report_id) for item in items]


def reports_for_task(harness: AnalysisHarness, task_id: str) -> list[Any]:
    return [report for report in harness.saved_reports() if report.task_id == task_id]
