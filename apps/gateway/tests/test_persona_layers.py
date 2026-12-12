"""「哪个角色收到哪些层」只有一份声明，而且**渲染与它必须严格相等**。

这条断言是这一轮收口的落点，它要能红在两个方向：

- **渲染多了**：渲染出某个层，而表里这个角色不该收到它（越权暴露）；
- **渲染少了 / 忘了记账**：表说该收到、内容也在，但渲染没出来——或者渲染出来了而
  `present` 没记上，于是输出契约的默认来源清单少一项，模型如实声明那一项时被判
  `invalid_data_source`（Technical 的 `technical_appendix` 就是这么漏过一次的）。

夹具用**真服务**跑一条合成序列（`TechnicalAnalysisService` + `DeterministicAnalysisService`），
而不是手搓 stub：只有每一层都真有内容，"表里有、渲染没有"才是真的漏，而不是这一层恰好为空。
"""

from __future__ import annotations

import json
import math
import re
from datetime import datetime, timedelta, timezone
from typing import Any, cast

import pytest

from prophex_gateway.models.prompting import (
    _VISIBLE_PRIOR_PERSONAS,
    HistoricalReferenceCard,
    PersonaPopAnalysis,
    PersonaType,
    PostJudgeRulingBlock,
    PriorPersonaSummary,
    PromptBuildRequest,
    ReferenceCardSummary,
)
from prophex_gateway.models.reports import (
    PositionResult,
    ReportDigest,
    ReportSummary,
    StructuredLevels,
)
from prophex_gateway.models.research import StrategicAnchorCard, StrategicZoneBand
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
from prophex_gateway.services.analysis.deterministic_analysis_service import (
    DeterministicAnalysisService,
)
from prophex_gateway.services.deterministic import data_profile
from prophex_gateway.services.prompt_builder import payloads
from prophex_gateway.services.prompt_builder.payloads import build_shared_inputs
from prophex_gateway.services.prompt_builder.persona_layers import (
    ALL_PERSONAS,
    BY_KEY,
    citable_sources,
    citable_sources_in,
    receives,
)
from prophex_gateway.services.prompt_builder.pop_normalizer import evidence_references_known_source
from prophex_gateway.services.prompt_builder.prompt_builder_service import PromptBuilderService
from prophex_gateway.services.prompt_builder.zh_role_contracts import ZH_SECTION_HEADINGS
from prophex_gateway.services.technical.technical_analysis_service import TechnicalAnalysisService

_HEADING_TO_KEY = {v: k for k, v in ZH_SECTION_HEADINGS.items()}
_TS = datetime(2026, 8, 13, tzinfo=timezone.utc)
_BARS = 400


def _candles(timeframe: str) -> list[MarketSnapshotCandle]:
    # 一段确定性的合成序列：趋势 + 摆动 + 成交量起伏。不读库、不联网、每次一样。
    out: list[MarketSnapshotCandle] = []
    for index in range(_BARS):
        drift = index * 3.0
        wave = 40.0 * math.sin(index / 7.0)
        base = 100.0 + drift + wave
        out.append(
            MarketSnapshotCandle(
                ts=_TS + timedelta(hours=index),
                open=str(round(base - 0.5, 2)),
                high=str(round(base + 1.0, 2)),
                low=str(round(base - 1.0, 2)),
                close=str(round(base, 2)),
                volume=str(1000 + 40 * (index % 11)),
            )
        )
    return out


def _snapshot(timeframe: str) -> MarketAnalysisSnapshot:
    return MarketAnalysisSnapshot(
        symbol="BTCUSDT", timeframe=timeframe, candles=_candles(timeframe)
    )


def _derivatives() -> DerivativeMarketContext:
    return DerivativeMarketContext(
        symbol="BTCUSDT",
        collected_at=_TS,
        funding_rate="0.0001",
        funding_rate_previous="0.00008",
        funding_window_mean="0.00009",
        open_interest="1234567",
        open_interest_change_pct="0.4",
        taker_buy_sell_ratio="1.05",
        taker_buy_sell_ratio_window_mean="1.02",
        global_long_short_ratio="1.1",
        premium_index="0.0002",
        sentiment_direction="bullish",
        sentiment_data_completeness=0.9,
    )


def _request(persona: PersonaType) -> PromptBuildRequest:
    """一份**每一层都有内容**的请求。"""
    main = _snapshot("1d")
    references = [_snapshot("4h"), _snapshot("1h")]
    service = TechnicalAnalysisService()
    main_facts = service.compute(main)
    reference_facts = [service.compute(item) for item in references]
    derivatives = _derivatives()
    deterministic = DeterministicAnalysisService()
    bundle = deterministic.compute(
        snapshot=main,
        technical_facts=main_facts,
        derivatives_context=derivatives,
        reference_snapshots=references,
        reference_technical_facts=reference_facts,
    )
    return PromptBuildRequest(
        persona=persona,
        output_language="zh-CN",
        task=TaskCreateRequest(
            symbol="BTCUSDT",
            timeframe="1d",
            workflow=WorkflowConfig(
                core_steps=["technical", "sentiment", "debate", "judge", "position"],
                debate_rounds=1,
            ),
            position_inputs=PositionInputs(account_capital="800"),
        ),
        snapshot=main,
        technical_facts=main_facts,
        deterministic_analysis=bundle,
        derivatives_context=derivatives,
        reference_snapshots=references,
        reference_technical_facts=reference_facts,
        prior_persona_summaries=[
            PriorPersonaSummary(
                persona="Technical",
                analysis=PersonaPopAnalysis(direction="neutral", confidence=0.5),
                summary_short="技术面给的是一段区间里运行。",
                generated_at=_TS,
                round=1,
            )
        ],
        reference_card=HistoricalReferenceCard(
            report_id="rpt_previous",
            symbol="BTCUSDT",
            status="completed",
            content_scope="current_only",
            generated_at=_TS,
            summary=ReferenceCardSummary(
                direction="long",
                confidence="45%",
                thesis="上一份报告的结论。",
            ),
        ),
        final_report_summary=ReportSummary(
            direction="long",
            confidence="50%",
            thesis="终稿摘要。",
            primary_timeframe="1d",
            reference_timeframes=["4h"],
        ),
        final_report_digest=ReportDigest(),
        final_report_structured_levels=StructuredLevels(
            observation_zone="95 - 100",
            invalidation_level="90",
            target_level="120",
            entry_hint="100",
        ),
        final_position_result=PositionResult(
            bias="long",
            account_capital="800",
            risk_per_trade="5",
            max_loss_amount="40",
            suggested_notional="1600",
            suggested_size="0.02",
            summary="按本金与风险算出的仓位。",
        ),
        post_judge_ruling=PostJudgeRulingBlock(
            ruling_state="standby",
            selected_direction="neutral",
            selected_plan=None,
            structured_levels=StructuredLevels(
                observation_zone="95 - 100",
                invalidation_level="90",
                target_level="120",
                entry_hint="100",
            ),
        ),
        strategic_anchor=StrategicAnchorCard(
            anchor_id="anc_test",
            research_id="res_test",
            symbol="BTCUSDT",
            title="宏观顺风基线",
            regime_label="crypto_independent",
            strategic_bias="bullish",
            thesis="大周期回踩承接为主。",
            key_zones=[
                StrategicZoneBand(
                    role="support", label="大周期需求带", price_low="90", price_high="95"
                )
            ],
            invalidation_price="85",
            invalidation_direction="below",
            is_active=True,
            guardrail_status="active",
            updated_at=_TS,
        ),
        market_regime_summary=deterministic.build_market_regime_summary(bundle),
        chart_content=[{"asset_id": "asset_manual"}],
        fibonacci_readouts=[{"asset_id": "asset_manual"}],
        geometry_readouts=[{"asset_id": "asset_line", "kind": "ray", "values": {}}],
        trading_style_template="以证据强度决定执行强度，确认不足时明确等待条件。",
        # 有效风险：生产里编排层总会解析出一个（本次覆盖或设置默认），
        # 所以这份"每层都有内容"的夹具也必须带上它，否则 `position_parameters` 会缺席。
        risk_per_trade="5",
        user_instruction="你是这个分析角色。",
    )


def _rendered_keys(text: str) -> set[str]:
    return {
        _HEADING_TO_KEY[line.strip()]
        for line in text.splitlines()
        if line.strip() in _HEADING_TO_KEY
    }


def _reference_payload(text: str) -> dict[str, Any]:
    block = text.split("=== 历史参考上下文 ===", 1)[1]
    payload, _ = json.JSONDecoder().raw_decode(block[block.index("{") :])
    return cast(dict[str, Any], payload)


def test_reference_context_is_wrapped_once_and_carries_its_scope() -> None:
    built = PromptBuilderService().build(_request("FinalReporter"))
    payload = _reference_payload(built.full_prompt)

    assert set(payload) == {"history_reference"}
    card = payload["history_reference"]
    assert card["report_id"] == "rpt_previous"
    assert card["content_scope"] == "current_only"
    assert "content_scope=current_only" in built.full_prompt
    assert "historical_comparison_summary" in built.full_prompt


def test_rendering_matches_the_table_in_both_directions() -> None:
    builder = PromptBuilderService()
    for persona in sorted(ALL_PERSONAS):
        built = builder.build(_request(persona))
        rendered = _rendered_keys(built.full_prompt)
        expected = {key for key in BY_KEY if receives(persona, key)}
        # 层**内部**的子块可以有自己的渲染标题（`cross_persona_alerts` 就是追加进第 10 层的一段），
        # 它们由表里该角色那些层的 `citable` 声明兜住；除此之外多出来的标题就是越权暴露。
        declared_sub_blocks = {name for key in expected for name in BY_KEY[key].citable}
        leaked = rendered - expected - declared_sub_blocks
        assert not leaked, f"{persona} 渲染出了表里没有的层：{sorted(leaked)}"
        assert expected - rendered == set(), (
            f"{persona} 少了表里该收到的层：{sorted(expected - rendered)}"
        )


def test_rendering_matches_the_table_when_alerts_are_present() -> None:
    """带 `cross_persona_alerts` 的请求也要对得上。

    那一段有自己的渲染标题（`=== 跨角色一致性警告 ===`）却不是"层"——夹具不带它的时候，
    "渲染键集合 == 表"从未在"有警告"这条路径上跑过，而它有标题却不进表的表现是：
    模型引用自己刚读到的那段警告反被判 `invalid_data_source`。
    """
    built = PromptBuilderService().build(
        _request("FinalReporter").model_copy(update={"cross_persona_alerts": ["两边方向相反"]})
    )

    assert "=== 跨角色一致性警告 ===" in built.full_prompt
    assert "两边方向相反" in built.full_prompt
    assert "cross_persona_alerts" in _rendered_keys(built.full_prompt)


_NON_SENTIMENT_PERSONAS: set[str] = {
    "Technical",
    "Long",
    "Short",
    "Judge",
    "FinalReporter",
    "Evaluator",
}

_RESTRICTED_AUDIENCES: dict[str, set[str]] = {
    "canvas_context": _NON_SENTIMENT_PERSONAS,
    "deterministic_technical_assessment": _NON_SENTIMENT_PERSONAS,
    "structured_levels": _NON_SENTIMENT_PERSONAS,
    "execution_plans": {"Long", "Short", "Judge", "FinalReporter", "Evaluator"},
    "segment_context": _NON_SENTIMENT_PERSONAS,
    "position_parameters": {"FinalReporter"},
    "technical_reference_timeframes": {"Technical", "FinalReporter", "Evaluator"},
    "technical_appendix": {"Technical"},
    "sentiment_appendix": {"Sentiment", "FinalReporter", "Evaluator"},
    "final_report": {"FinalReporter", "Evaluator"},
    "post_judge_ruling": {"FinalReporter", "Evaluator"},
    "strategic_boundaries": {"Long", "Short"},
    "strategic_anchor": {"Judge", "FinalReporter", "Evaluator"},
    "prior_summaries": {"Long", "Short", "Judge", "FinalReporter", "Evaluator"},
}


def test_the_audiences_are_what_the_product_promises() -> None:
    for key, expected in _RESTRICTED_AUDIENCES.items():
        assert set(BY_KEY[key].audience) == expected, key
    for key, layer in BY_KEY.items():
        if key in _RESTRICTED_AUDIENCES:
            continue
        assert set(layer.audience) == set(ALL_PERSONAS), f"{key} 不是给全体角色的，请登记进期望表"


def test_the_rendered_contract_lists_exactly_the_layers_that_are_present() -> None:
    """从**渲染出来的那份文本**里把契约的默认清单读回来，与文本里出现的层对账。

    这一条钉的是 `build` 里那份 `present` 的**活体记账**：先前只钉了"两个纯函数同输入同答案"，
    而记账错（少记一层）的表现是契约清单里少一项——模型如实声明那一项就被判 `invalid_data_source`。
    那条错只有在这条路径上才露得出来，因为它读的是真渲染产物。
    """
    builder = PromptBuilderService()
    for persona in sorted(ALL_PERSONAS):
        built = builder.build(_request(persona))
        rendered = _rendered_keys(built.full_prompt)
        assert set(_contract_data_sources(built.full_prompt)) == set(
            citable_sources_in(persona, rendered)
        ), persona


def test_every_citable_name_is_recognizable_on_the_evidence_side() -> None:
    """两条通道认同一批名字：可引用的一定能被 `evidence` 侧认出。

    此前没有任何用例直接钉 evidence 通道，而一次收口把 `reference_timeframe_summaries`
    移出集合、指令却仍在教模型写它——模型照做就被判 `invalid_key_point_evidence`（降级）。
    """
    for persona in sorted(ALL_PERSONAS):
        for name in citable_sources(persona):
            assert evidence_references_known_source(name), (persona, name)
            # 子路径引用（`structured_levels.observation_zone`）也要认得出。
            assert evidence_references_known_source(f"{name}.some_field"), (persona, name)


def _contract_data_sources(full_prompt: str) -> list[str]:
    """从渲染好的提示词里把输出契约 JSON 的 `data_sources_used` 读回来。"""
    match = re.search(r'"data_sources_used": \[(.*?)\]', full_prompt, re.S)
    assert match is not None, "渲染产物里没有 data_sources_used，这条断言读不到东西"
    return re.findall(r'"([^"]+)"', match.group(1))


def test_the_contract_default_lists_only_the_layers_actually_rendered() -> None:
    """输出契约的默认来源清单按"这次真有的块"过滤——把没有的块摆出来是在邀请模型引用它。

    图表内容那一层**恒在**（`chart_content` 为空也是事实），但旧的三个子块名不该再出现；
    其余按周期存在的层照旧在默认清单里。
    """
    request = _request("Long")
    without_canvas = request.model_copy(
        update={
            "chart_content": [],
            "fibonacci_readouts": [],
            "geometry_readouts": [],
        }
    )
    built = PromptBuilderService().build(without_canvas)

    assert "=== 图表内容 ===" in built.full_prompt
    assert '"chart_content":[]' in built.full_prompt
    assert "manual_objects" not in built.full_prompt
    assert "rule_candidates" not in built.full_prompt
    assert "kept_structures" not in built.full_prompt
    # 其余层都在，所以它们的名字照旧出现在默认清单里。
    assert "chart_content" in _contract_data_sources(built.full_prompt)
    assert "market_facts" in built.full_prompt
    assert "execution_plans" in built.full_prompt


def test_the_table_agrees_with_the_prior_summary_visibility_table() -> None:
    """上游摘要的可见性只有一份声明：`models.prompting._VISIBLE_PRIOR_PERSONAS`。

    `persona_layers` 从它派生"这一层收不收"，渲染再按派生值决定要不要出这一层。
    抄成两份的表现是：那张表里把某人设成空集，而 prompt 里照旧给他一份别人的摘要。
    """
    for persona, visible in _VISIBLE_PRIOR_PERSONAS.items():
        assert receives(persona, "prior_summaries") is bool(visible), persona
    # Evaluator 在那张表里是特例（看全部）。
    assert receives("Evaluator", "prior_summaries") is True


def test_shared_inputs_match_the_existing_payloads() -> None:
    """共享包装配出来的五条，与旧路径逐项是同一份事实。"""
    request = _request("Technical")
    shared = build_shared_inputs(
        snapshot=request.snapshot,
        technical_facts=request.technical_facts,
        deterministic_analysis=request.deterministic_analysis,
        derivatives_context=request.derivatives_context,
        backgrounds=request.backgrounds,
        reference_snapshots=request.reference_snapshots,
        reference_technical_facts=request.reference_technical_facts,
        output_language=request.output_language,
    )

    assert shared.market_facts == payloads.market_facts(request.snapshot, request.backgrounds)
    assert shared.technical_facts == payloads.technical_appendix(request.technical_facts)
    assert shared.reference_timeframe_summaries == payloads.reference_timeframe_summaries(request)
    assert shared.sentiment_facts == payloads.sentiment_appendix(request)
    assert shared.deterministic_analysis == request.deterministic_analysis


def test_shared_inputs_keep_each_persona_prompt_byte_identical(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """换成一个包只是少构造几次；每个角色收到的 prompt 必须一字不差。

    `data_freshness_minutes` 按“”算，两次构造相隔零点几秒就会差 0.1——那是时钟在变，
    不是共享输入在变。冻结时钟，这条断言才只在“两条路径真的产出了不同内容”时变红。
    """

    class _FrozenClock:
        @staticmethod
        def now(tz: timezone | None = None) -> datetime:
            return _TS if tz is not None else _TS.replace(tzinfo=None)

    monkeypatch.setattr(data_profile, "datetime", _FrozenClock)
    base = _request("Technical")
    shared = build_shared_inputs(
        snapshot=base.snapshot,
        technical_facts=base.technical_facts,
        deterministic_analysis=base.deterministic_analysis,
        derivatives_context=base.derivatives_context,
        backgrounds=base.backgrounds,
        reference_snapshots=base.reference_snapshots,
        reference_technical_facts=base.reference_technical_facts,
        output_language=base.output_language,
    )
    builder = PromptBuilderService()
    for persona in ("Technical", "Sentiment", "Long", "Judge", "FinalReporter", "Evaluator"):
        direct = _request(persona)
        with_shared = direct.model_copy(update={"shared_inputs": shared})
        assert builder.build(direct).full_prompt == builder.build(with_shared).full_prompt, persona


def test_the_citable_names_come_from_the_same_table() -> None:
    """可引用名 = 收到的层名 + 那些层里的子块名。"""
    for persona in sorted(ALL_PERSONAS):
        names = set(citable_sources(persona))
        received = [key for key in BY_KEY if receives(persona, key)]
        assert set(received) <= names, persona
        for layer_key in received:
            assert set(BY_KEY[layer_key].citable) <= names, (persona, layer_key)


def test_every_declared_layer_can_be_rendered() -> None:
    """表里的每一层都得有一个真的渲染标题。

    一个拼错的键（表里写着 `market_regime_summary` 而渲染用的是 `market_regime`）不会让
    "渲染 ⊆ 表"红——那一层永远不出现，两边都不报错。所以这一条单独钉：表里的键必须在
    标题表里有一份 `=== … ===` 对应它（也就是渲染层真的画得出这一层）。
    """
    missing = sorted(key for key in BY_KEY if key not in ZH_SECTION_HEADINGS)
    assert not missing, f"表里这些层没有渲染标题（键名与渲染处不一致）：{missing}"


def test_the_present_layers_drive_the_contract_list() -> None:
    """契约里那份默认清单 == "这次真渲染出来的层"的可引用名。

    它是模型照抄的起点：少一项的表现是模型如实声明了它用过的块、那句话却被判无效。
    """
    builder = PromptBuilderService()
    for persona in sorted(ALL_PERSONAS):
        built = builder.build(_request(persona))
        rendered = _rendered_keys(built.full_prompt)
        assert set(builder._default_data_sources_for_persona(persona, rendered)) == set(
            citable_sources_in(persona, rendered)
        ), persona
