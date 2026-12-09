from __future__ import annotations

from datetime import datetime, timedelta, timezone

from prophex_gateway.json_types import JSONObject
from prophex_gateway.models.prompting import (
    AnalysisExecutionContext,
    PersonaExecutionResult,
    PersonaPop,
    PersonaPopAnalysis,
    PersonaType,
    PopValidationResult,
    PriorPersonaSummary,
    PromptBuildRequest,
    PromptBuildResult,
)
from prophex_gateway.models.tasks import TaskCreateRequest, WorkflowConfig
from prophex_gateway.models.technical import (
    DerivativeMarketContext,
    MarketAnalysisSnapshot,
    MarketSnapshotCandle,
)
from prophex_gateway.services.analysis.deterministic_analysis_service import (
    DeterministicAnalysisService,
)
from prophex_gateway.services.analysis.plan_selection import sync_judge_plan_selection
from prophex_gateway.services.analysis.pop_validator_service import PopValidatorService
from prophex_gateway.services.analysis.workflow_helpers import (
    build_persona_plan,
    group_persona_waves,
)
from prophex_gateway.services.infra.provider_persona_stream import _token_usage
from prophex_gateway.services.prompt_builder.payloads import build_shared_inputs
from prophex_gateway.services.prompt_builder.prompt_builder_service import PromptBuilderService
from prophex_gateway.services.technical.technical_analysis_service import TechnicalAnalysisService


def _sample_snapshot() -> MarketAnalysisSnapshot:
    start = datetime(2026, 6, 1, 0, 0, tzinfo=timezone.utc)
    candles = []
    price = 65000.0
    for idx in range(60):
        ts = start + timedelta(hours=idx)
        price += 40.0 if idx % 3 != 0 else -25.0
        candles.append(
            MarketSnapshotCandle(
                ts=ts,
                open=f"{price - 20:.2f}",
                high=f"{price + 120:.2f}",
                low=f"{price - 110:.2f}",
                close=f"{price:.2f}",
                volume=f"{1200 + idx * 10:.1f}",
                quote_volume=f"{(1200 + idx * 10) * price:.1f}",
                trade_count=500 + idx,
                taker_buy_base_volume=f"{650 + idx * 5:.1f}",
            )
        )
    return MarketAnalysisSnapshot(
        symbol="BTCUSDT",
        timeframe="1h",
        candles=candles,
        live_price=f"{price + 10:.2f}",
        live_price_at=start + timedelta(hours=60, minutes=10),
        quote_volume_24h="500000000",
        trade_count_24h="120000",
    )


def test_group_persona_waves_parallelizes_rebuttal_rounds_double_blind() -> None:
    workflow = WorkflowConfig(
        core_steps=["technical", "sentiment", "debate", "judge"],
        debate_rounds=3,
    )
    waves = group_persona_waves(build_persona_plan(workflow))
    wave_shapes = [[(step[1], step[2], step[3]) for step in wave] for wave in waves]
    assert wave_shapes == [
        [("Technical", 1, False), ("Sentiment", 1, False)],
        [("Long", 1, False), ("Short", 1, False)],
        [("Judge", 1, False)],
        [("Long", 2, True), ("Short", 2, True)],
        [("Judge", 2, False)],
        [("Long", 3, True), ("Short", 3, True)],
        [("Judge", 3, False)],
    ]


def test_judge_fatal_flaw_fields_validated_and_required() -> None:
    validator = PopValidatorService()
    base: JSONObject = {
        "persona": "Judge",
        "analysis": {
            "direction": "neutral",
            "confidence": 0.55,
            "key_points": [{"point": "Box mid", "evidence": "market_facts.live_price"}],
            "risks": ["Whipsaw risk"],
        },
        "summary_short": "Mid-box neutral stand-down.",
        "winner": "neutral",
        "reasoning": "Both sides lack asymmetric R/R at box midpoint, so stay flat until breakout.",
        "selected_plan": None,
        "data_sources_used": ["market_facts"],
        "data_gaps": [],
        "generated_at": datetime(2026, 6, 2, 12, 0, tzinfo=timezone.utc).isoformat(),
    }
    missing_flaw = validator.validate(base)
    assert "missing_judge_fatal_flaw" in (missing_flaw.degraded_reason or "")

    complete = validator.validate(
        {
            **base,
            "bull_fatal_flaw": "Upside target must clear prominent POC wall before reaching 2R.",
            "bear_fatal_flaw": "Spot taker flow remains positive, invalidating immediate breakdown.",
        }
    )
    assert complete.degraded_reason is None
    assert complete.pop.bull_fatal_flaw is not None
    assert complete.pop.bear_fatal_flaw is not None


def test_kv_cache_shared_prefix_stays_byte_identical_across_roles_and_post_judge() -> None:
    snapshot = _sample_snapshot()
    request = TaskCreateRequest(
        symbol="BTCUSDT",
        timeframe="1h",
        output_language="zh-CN",
        workflow=WorkflowConfig(),
    )
    tech_facts = TechnicalAnalysisService().compute(snapshot)
    derivatives = DerivativeMarketContext(
        symbol="BTCUSDT",
        collected_at=datetime(2026, 6, 3, 12, 0, tzinfo=timezone.utc),
        funding_rate="0.0001",
        open_interest="120000000",
        global_long_short_ratio="1.15",
        taker_buy_sell_ratio="1.05",
    )
    deterministic = DeterministicAnalysisService().compute(
        snapshot=snapshot,
        technical_facts=tech_facts,
        derivatives_context=derivatives,
        output_language="zh-CN",
    )
    shared = build_shared_inputs(
        snapshot=snapshot,
        technical_facts=tech_facts,
        deterministic_analysis=deterministic,
        derivatives_context=derivatives,
        backgrounds=[],
        reference_snapshots=[],
        reference_technical_facts=[],
        output_language="zh-CN",
    )
    context = AnalysisExecutionContext(
        task=request,
        symbol="BTCUSDT",
        output_language="zh-CN",
        snapshot=snapshot,
        technical_facts=tech_facts,
        deterministic_analysis=deterministic,
        derivatives_context=derivatives,
        market_regime_summary=DeterministicAnalysisService.build_market_regime_summary(
            deterministic
        ),
        prompt_input_bundle=shared,
    )
    builder = PromptBuilderService()

    def _build(
        persona: PersonaType, priors: list[PriorPersonaSummary] | None = None
    ) -> PromptBuildResult:
        return builder.build(
            PromptBuildRequest(
                persona=persona,
                output_language="zh-CN",
                task=request,
                snapshot=snapshot,
                technical_facts=tech_facts,
                deterministic_analysis=context.deterministic_analysis,
                derivatives_context=derivatives,
                shared_inputs=context.prompt_input_bundle,
                post_judge_ruling=context.post_judge_ruling,
                market_regime_summary=context.market_regime_summary,
                prior_persona_summaries=priors or [],
            )
        )

    tech_prompt = _build("Technical")
    long_prompt = _build("Long")
    short_prompt = _build("Short")
    judge_prompt = _build("Judge")

    # Simulate Judge neutral ruling mutating context.deterministic_analysis
    judge_pop = PersonaPop(
        persona="Judge",
        analysis=PersonaPopAnalysis(direction="neutral", confidence=0.5),
        winner="neutral",
        selected_plan=None,
        reasoning="Stay flat inside range.",
        bull_fatal_flaw="Overhead resistance.",
        bear_fatal_flaw="Strong support below.",
        generated_at=datetime(2026, 6, 3, 12, 1, tzinfo=timezone.utc),
    )
    sync_judge_plan_selection(
        context,
        [
            PersonaExecutionResult(
                persona="Judge",
                prompt=judge_prompt,
                validation=PopValidationResult(pop=judge_pop),
            )
        ],
    )
    assert context.prompt_input_bundle is shared
    assert context.post_judge_ruling is not None

    final_prompt = _build("FinalReporter")
    eval_prompt = _build("Evaluator")

    # All plan-audience roles (Long, Short, Judge, FinalReporter, Evaluator) share the exact same
    # immutable prefix up to the role intro line ("你是加密买方交易台").
    marker = "\n\n你是加密买方交易台"
    prefixes = [
        p.full_prompt.split(marker, 1)[0]
        for p in (long_prompt, short_prompt, judge_prompt, final_prompt, eval_prompt)
    ]
    assert len(set(prefixes)) == 1
    assert len(prefixes[0]) > 2000
    assert "=== 终审定型裁决 ===" in final_prompt.full_prompt
    assert "=== 终审定型裁决 ===" in eval_prompt.full_prompt
    assert "=== 终审定型裁决 ===" not in judge_prompt.full_prompt

    # Technical shares everything before execution_plans with Long
    plan_marker = "\n\n=== 执行方案 ==="
    tech_prefix = tech_prompt.full_prompt.split(marker, 1)[0]
    long_pre_plan = long_prompt.full_prompt.split(plan_marker, 1)[0]
    assert tech_prefix == long_pre_plan


def test_token_usage_maps_prompt_tokens_details_cached_tokens() -> None:
    parsed = _token_usage(
        {
            "prompt_tokens": 5000,
            "completion_tokens": 300,
            "prompt_tokens_details": {"cached_tokens": 4200},
        }
    )
    assert parsed == {
        "prompt_tokens": 5000,
        "completion_tokens": 300,
        "prompt_cache_hit_tokens": 4200,
    }
