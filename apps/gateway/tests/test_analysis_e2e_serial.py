"""端到端串行用例：`AnalysisOrchestratorService.execute` 跑完 → **报告真的落库**。

**为什么不打 `POST /api/v1/tasks`**：那条路由把执行交给守护线程，用例只能轮询着等
（`TaskService._launch_execution`），而 `execute` 本身就是同步的——串行调它走的是同一条链路
（行情 → 技术事实 → 确定性分析 → 六个角色 → 仓位 → 终稿 → 评估 → 装配 → 落库），
差别只在"谁来喊开始、谁来等结束"。轮询会把"报告落库了没有"变成一条时序竞态用例，
而它要守的东西与调度无关。入队那一段（活跃任务拒绝、队列满、行情闸门）各有自己的用例，
不在这里重复。

**桩只有两处**：行情（外部网络）与角色运行（外部模型）。其余全是真件——真的
`TechnicalAnalysisService` / `DeterministicAnalysisService` / `ChartObjectService` /
`PromptBuilderService` / `PositionService` /
`PopValidatorService` / `ReportAssemblerService` / `ReportChartSuggestionService` / `ReportService` /
`TaskService`（真事件总线 + 真 SQLite 文件）。

这就是本用例存在的理由：这些接缝从前**零覆盖**——桩件替换掉的是"外部世界"，
而"装配器读得懂校验器的产物"、"报告能序列化进库"、"终稿的四个成品槽位填得上"这三条
恰恰都是真件之间的约定，任何一条对不上都只会在实机的一次真分析里以一份烂报告的形式出现。
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest
from _analysis_orchestrator_harness import (
    ASSERTED_PERSONAS,
    VIEWED_PERSONAS,
    AnalysisHarness,
    StubPersonaRunner,
    reports_for_task,
)

from prophex_gateway.config import AppSettings
from prophex_gateway.models.settings import SettingsUpdateRequest
from prophex_gateway.models.tasks import PositionInputs
from prophex_gateway.services.analysis.persona_runner_service import PersonaResult
from prophex_gateway.services.infra.storage import SQLiteStorage
from prophex_gateway.services.settings.settings_service import SettingsService


def test_a_full_run_persists_one_completed_report(tmp_path: Path) -> None:
    """一次分析的终点是一条落库的报告：状态、八个角色、关键字段都在。"""
    harness = AnalysisHarness(tmp_path, StubPersonaRunner())
    task_id = harness.run()

    reports = reports_for_task(harness, task_id)
    assert len(reports) == 1, "一次 execute 落一份报告（检查点与终稿覆盖同一条记录）"
    report = reports[0]
    assert report.status == "completed"
    # 有 FinalReporter 的运行才盖 current-only 章。
    assert report.content_scope == "current_only"
    assert report.partial_reason is None
    assert report.failed_stage is None
    # 降级是"这一跑里哪一段没拿到东西"，终稿自己认过的账——干净跑必须一条都没有。
    assert report.degraded_stages == []

    assert report.summary is not None
    assert report.summary.thesis
    assert report.summary.direction in {"long", "short", "neutral"}
    # 完整运行落一份共享输入快照，且与终稿同 report_id。
    inputs = harness.report_service.get_inputs(report.report_id)
    assert inputs.available and inputs.snapshot is not None
    assert inputs.snapshot.report_id == report.report_id
    with harness.storage.read_connection() as connection:
        assert (
            connection.execute(
                "SELECT COUNT(*) FROM report_inputs WHERE report_id = ?", (report.report_id,)
            ).fetchone()[0]
            == 1
        )
    # 价位与执行计划由**确定性分析**给（不是模型的话），所以它必须真算出来了。
    assert report.structured_levels is not None
    assert report.structured_levels.observation_zone
    assert report.execution_plans is not None
    assert report.execution_plans.long_plan is not None
    assert report.execution_plans.short_plan is not None
    assert report.execution_plans.selected_direction in {"long", "short", "neutral"}
    # Judge 选中的方案在 position 之前生效：报告、结构化价位与仓位读的是同一张。
    assert report.execution_plans.selected_plan == "long_range"
    assert report.execution_plans.long_plan.plan_id == "long_range"
    # 目标地图：TP1 是系统按管理周期结构选的，结构化价位与执行目标跟它走。
    plan_map = report.execution_plans.plan_map
    assert plan_map is not None and plan_map.plan_id == "long_range"
    tp1 = plan_map.target_for("tp1")
    assert tp1 is not None
    assert report.structured_levels.target_level == tp1.price
    assert report.execution_plans.long_plan.selected_target == tp1.price
    assert report.execution_plans.long_plan.trigger_state is None
    # 箱体结构是这次快照算出来的机器读数；没有结构窗口才是 None（这次有）。
    assert report.segment_context is not None
    assert report.segment_context.timeframe
    # 多周期读数：按主周期分两侧，随报告公开；这次主周期 1d、参考 4h，低侧有读数。
    assert report.timeframe_alignment is not None
    assert report.timeframe_alignment.lower.detail
    assert report.timeframe_alignment.higher.detail == []
    assert report.provenance is not None
    assert report.provenance.objective_timeframe == "1w"

    assert [view.persona for view in report.persona_views] == list(VIEWED_PERSONAS)
    assert report.digest is not None
    assert report.digest.market_structure
    assert report.digest.execution_and_risk
    assert report.execution_plans.ruling_state == "actionable_selected"
    assert report.price_ladder
    assert any("live_price" in item.roles for item in report.price_ladder)
    ladder_prices = [float(item.price) for item in report.price_ladder]
    assert ladder_prices == sorted(ladder_prices, reverse=True)
    assert report.quality_score is not None
    assert report.quality_score.overall == 88
    # 参考腿真的被取过（4h 由请求显式给出，不是默认推断）。
    assert ("BTCUSDT", "4h") in harness.market_service.snapshot_calls

    task = harness.task_service.get_task(task_id)
    assert task.status.value == "completed"
    assert task.report_id == report.report_id


def test_stage_events_carry_a_short_summary_for_the_live_views(tmp_path: Path) -> None:
    """过程可见只读 `summary_short`：事件里不塞 narrative（那是报告正文，不是进度条）。"""
    harness = AnalysisHarness(tmp_path, StubPersonaRunner())
    task_id = harness.run()

    events = harness.event_bus.get_events_after_seq(task_id, 0)
    technical = [
        event
        for event in events
        if event["event_type"] == "stage_completed"
        and event["payload"].get("persona") == "Technical"
    ]
    assert technical, "Technical 完成时应有一条 stage_completed"
    payload = technical[-1]["payload"]
    assert isinstance(payload.get("summary_short"), str) and payload["summary_short"]
    assert "narrative" not in payload


def test_a_parse_failure_retries_once_and_the_stage_completes(tmp_path: Path) -> None:
    """解析失败重试一次——Long 首坏后好，辩论不单边、无降级标记。

    实机那次损失是 Long 因坏 JSON 降级缺席，辩论塌成单边。重试发生在失败记账之前：
    成功就没有 degraded 标记，报告页头不必说"可信度打折"。第二次提示词带着解析重试的
    纠正提示（`=== CORRECTION HINTS ===`）——重试不是原样重发。
    """
    harness = AnalysisHarness(tmp_path, StubPersonaRunner(fail_once_on=frozenset({"Long"})))
    task_id = harness.run()

    reports = reports_for_task(harness, task_id)
    assert len(reports) == 1
    assert reports[0].status == "completed"
    assert reports[0].degraded_stages == [], "重试成功的阶段不进降级账"

    long_calls = [index for index, persona in enumerate(harness.runner.calls) if persona == "Long"]
    assert len(long_calls) == 2, "Long 首坏后重试了一次"
    retry_meta = harness.runner.prompts_meta[long_calls[1]]
    assert "correction_hints" in retry_meta, "重试的提示词要带上解析纠正提示（metadata 注入）"
    assert any("解析失败" in hint for hint in retry_meta["correction_hints"])
    assert any(view.persona == "Long" for view in reports[0].persona_views), (
        "重试成功的 Long 照常进各方观点——辩论不单边"
    )


def test_a_non_parse_failure_does_not_retry(tmp_path: Path) -> None:
    """传输/其它失败不走解析重试：provider 级已有 2 次重试，编排层不再叠一层。"""
    harness = AnalysisHarness(tmp_path, StubPersonaRunner(fail_on=frozenset({"Long"})))
    task_id = harness.run()

    reports = reports_for_task(harness, task_id)
    assert reports[0].degraded_stages == ["long_round_1"]
    assert len([persona for persona in harness.runner.calls if persona == "Long"]) == 1


def test_a_critical_persona_parse_failure_also_retries_once(tmp_path: Path) -> None:
    """解析重试**含关键角色**——FinalReporter 首坏后好，整任务不报废。"""
    harness = AnalysisHarness(
        tmp_path, StubPersonaRunner(fail_once_on=frozenset({"FinalReporter"}))
    )
    task_id = harness.run()

    reports = reports_for_task(harness, task_id)
    assert len(reports) == 1
    assert reports[0].status == "completed", "重试成功后任务照常走完"
    assert reports[0].degraded_stages == []

    fr_calls = [
        index for index, persona in enumerate(harness.runner.calls) if persona == "FinalReporter"
    ]
    assert len(fr_calls) == 2, "FinalReporter 首坏后重试了一次"
    retry_meta = harness.runner.prompts_meta[fr_calls[1]]
    assert any("解析失败" in hint for hint in retry_meta.get("correction_hints", []))


def test_a_critical_persona_that_stays_broken_still_aborts(tmp_path: Path) -> None:
    """重试**不改变降级语义**：FinalReporter 两次都坏 → 照旧终止整任务（只多花一次调用）。"""

    class _AlwaysBadFinalReporter(StubPersonaRunner):
        def run_persona(self, prompt: Any, **kwargs: Any) -> PersonaResult:
            if prompt.persona == "FinalReporter":
                with self._lock:
                    self.calls.append("FinalReporter")
                    self.prompts.append(prompt.full_prompt)
                    self.prompts_meta.append(dict(getattr(prompt, "metadata", {}) or {}))
                return PersonaResult(
                    success=False,
                    error="provider_parse_failure",
                    degraded_reason="Expecting ',' delimiter",
                    finish_reason="stop",
                )
            return super().run_persona(prompt, **kwargs)

    harness = AnalysisHarness(tmp_path, _AlwaysBadFinalReporter())
    with pytest.raises(RuntimeError, match="FinalReporter"):
        harness.run()
    assert len([persona for persona in harness.runner.calls if persona == "FinalReporter"]) == 2, (
        "关键角色也走一次重试，仍失败才终止"
    )


def test_every_role_prompt_carries_the_upstream_summaries_it_may_read(tmp_path: Path) -> None:
    """波次并行与上下文传递契约：同波并行、跨波按序提交上游摘要。"""
    harness = AnalysisHarness(tmp_path, StubPersonaRunner())
    task_id = harness.run()
    assert reports_for_task(harness, task_id), "先要有报告，再谈它的提示词"
    assert set(harness.runner.calls) == set(ASSERTED_PERSONAS)
    assert set(harness.runner.calls[:2]) == {"Technical", "Sentiment"}
    assert set(harness.runner.calls[2:4]) == {"Long", "Short"}
    assert harness.runner.calls[4:] == ["Judge", "FinalReporter", "Evaluator"]

    prompts = dict(zip(harness.runner.calls, harness.runner.prompts, strict=True))
    assert "=== 上游分析摘要 ===" not in prompts["Technical"]
    assert "=== 上游分析摘要 ===" not in prompts["Sentiment"]
    judge = prompts["Judge"]
    assert "=== 上游分析摘要 ===" in judge
    for upstream in ("Technical", "Sentiment", "Long", "Short"):
        assert f"{upstream}：偏多，等回抽。" in judge, f"判官读不到 {upstream} 的摘要"
    final_reporter = prompts["FinalReporter"]
    for upstream in ("Technical", "Sentiment", "Long", "Short", "Judge"):
        assert f"{upstream}：偏多，等回抽。" in final_reporter


def _settings_with_risk(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, risk: str
) -> SettingsService:
    monkeypatch.setenv("PROPHEX_STATE_DIR", str(tmp_path / "state"))
    monkeypatch.setenv("PROPHEX_LOCAL_TOKEN", "e2e-profile-token")
    monkeypatch.setenv("PROPHEX_ENCRYPTION_KEY", "MDEyMzQ1Njc4OWFiY2RlZjAxMjM0NTY3ODlhYmNkZWY=")
    app_settings = AppSettings.load()
    settings_storage = SQLiteStorage(app_settings.paths.database_file)
    settings_storage.initialize()
    settings_service = SettingsService(settings_storage, app_settings)
    settings_service.initialize()
    payload = SettingsUpdateRequest.model_validate(settings_service.get().model_dump())
    payload.trading_profile.risk_per_trade_percent = risk
    settings_service.update(payload)
    return settings_service


def test_the_default_risk_reaches_the_final_reporter_and_the_position_result(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """设置里的默认单笔风险走完整条路：终稿仓位参数与报告里的仓位结果读同一个值。"""
    harness = AnalysisHarness(
        tmp_path,
        StubPersonaRunner(),
        settings_service=_settings_with_risk(tmp_path, monkeypatch, "2"),
    )
    task_id = harness.run()

    reports = reports_for_task(harness, task_id)
    assert len(reports) == 1
    result = reports[0].position_result
    assert result is not None and result.risk_per_trade == "2"
    final_prompt = next(
        prompt
        for prompt, persona in zip(harness.runner.prompts, harness.runner.calls, strict=True)
        if persona == "FinalReporter"
    )
    assert '"risk_per_trade": "2"' in final_prompt
    for prompt in harness.runner.prompts:
        assert "=== 交易偏好 ===" not in prompt


def test_a_per_run_risk_overrides_the_saved_default(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """本次覆盖优先：设置默认 2%，本次请求 1.5% → 仓位与提示词都用 1.5%。"""
    harness = AnalysisHarness(
        tmp_path,
        StubPersonaRunner(),
        settings_service=_settings_with_risk(tmp_path, monkeypatch, "2"),
    )
    request = harness.request()
    assert request.position_inputs is not None
    request.position_inputs = PositionInputs(account_capital="800", risk_per_trade="1.5")
    task_id = harness.task_service.create_task(request).task_id
    harness.orchestrator.execute(harness.task_service, task_id)

    reports = reports_for_task(harness, task_id)
    result = reports[0].position_result
    assert result is not None and result.risk_per_trade == "1.5"
    final_prompt = next(
        prompt
        for prompt, persona in zip(harness.runner.prompts, harness.runner.calls, strict=True)
        if persona == "FinalReporter"
    )
    assert '"risk_per_trade": "1.5"' in final_prompt


def test_a_failed_evaluator_still_persists_a_partial_report(tmp_path: Path) -> None:
    """评估器失败：报告照落库（partial + 说得出是谁失败），异常继续往上抛。"""
    harness = AnalysisHarness(tmp_path, StubPersonaRunner(fail_on=frozenset({"Evaluator"})))

    task_id = harness.task_service.create_task(harness.request()).task_id
    with pytest.raises(RuntimeError, match="Evaluator"):
        harness.orchestrator.execute(harness.task_service, task_id)

    reports = reports_for_task(harness, task_id)
    assert len(reports) == 1
    report = reports[0]
    assert report.status == "partial"
    assert report.partial_reason == "stage_failed"
    assert report.failed_stage == "evaluator"
    # 前面六个观点的成果不能因为最后一步失败而丢掉。
    assert report.summary is not None
    assert [view.persona for view in report.persona_views] == list(VIEWED_PERSONAS)
    # 异常往上抛给 `TaskService._run_execution`（它才是记"任务失败"的那一层），
    # 所以这里任务还停在 running——这正是分工，不是漏记。
    assert harness.task_service.get_task(task_id).status.value == "running"


def test_an_evaluator_that_does_not_pass_downgrades_the_report(tmp_path: Path) -> None:
    """质量审计没过：报告落库为 partial，原因写"未通过"而不是"缺质量分"。"""
    harness = AnalysisHarness(tmp_path, StubPersonaRunner(evaluator_passed=False))
    task_id = harness.run()

    reports = reports_for_task(harness, task_id)
    assert len(reports) == 1
    report = reports[0]
    assert report.status == "partial"
    assert report.partial_reason == "evaluator_not_passed"
    assert report.failed_stage is None
    assert report.quality_score is not None
    assert report.quality_score.overall == 40
    assert harness.task_service.get_task(task_id).status.value == "completed"


def test_a_critical_assembly_failure_keeps_the_prior_personas(tmp_path: Path) -> None:
    """终稿关键角色失败时，前面已经付过费的观点不能整批丢掉。"""
    harness = AnalysisHarness(tmp_path, StubPersonaRunner(fail_on=frozenset({"FinalReporter"})))

    task_id = harness.task_service.create_task(harness.request()).task_id
    with pytest.raises(RuntimeError, match="FinalReporter"):
        harness.orchestrator.execute(harness.task_service, task_id)

    reports = reports_for_task(harness, task_id)
    assert len(reports) == 1
    report = reports[0]
    assert report.status == "partial"
    assert report.partial_reason == "stage_failed"
    assert report.failed_stage == "final_report"
    assert report.persona_views, "上游角色已经产出的内容必须留在报告里"


def test_judge_neutral_ruling_clears_selected_plan_and_projects_resting_watch(
    tmp_path: Path,
) -> None:
    """Judge 裁决中性观望时，selected_plan 清空为 None，转为 resting_watch 且不强算仓位。"""

    class _NeutralJudgeRunner(StubPersonaRunner):
        def _payload_for(self, persona: Any) -> dict[str, Any]:
            if persona == "Judge":
                return {
                    **super()._payload_for("Technical"),
                    "persona": "Judge",
                    "analysis": {
                        "direction": "neutral",
                        "confidence": 0.50,
                        "key_points": [
                            {
                                "point": "现价远离双向最优入场带",
                                "evidence": "execution_plans.candidates",
                                "weight": 0.7,
                            }
                        ],
                        "risks": ["盲目追价赔率不足"],
                    },
                    "winner": "neutral",
                    "selected_plan": None,
                    "reasoning": "双向现价赔率不足，保持空仓等待右侧条件单触发。",
                }
            if persona == "FinalReporter":
                base = super()._payload_for("FinalReporter")
                base["analysis"] = {"direction": "neutral", "confidence": 0.50}
                return base
            return super()._payload_for(persona)

    harness = AnalysisHarness(tmp_path, _NeutralJudgeRunner())
    task_id = harness.run()
    report = reports_for_task(harness, task_id)[0]

    assert report.status == "completed"
    assert report.execution_plans is not None
    assert report.execution_plans.selected_direction == "neutral"
    assert report.execution_plans.selected_plan is None
    assert report.execution_plans.plan_map is None
    assert report.execution_plans.ruling_state in {"resting_watch", "standby"}
    assert report.position_result is None
    assert report.price_ladder
