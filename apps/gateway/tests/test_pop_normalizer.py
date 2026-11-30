from __future__ import annotations

import logging
from datetime import datetime, timezone
from typing import Literal, cast

from prophex_gateway.json_types import JSONObject, JSONValue
from prophex_gateway.models.prompting import (
    DeterministicAnalysisBundle,
    PersonaPopAnalysis,
    PriorPersonaSummary,
    SentimentAssessmentBlock,
    TechnicalAssessmentBlock,
)
from prophex_gateway.services.analysis.pop_validator_service import PopValidatorService
from prophex_gateway.services.market.market_sentiment import build_sentiment_evidence
from prophex_gateway.services.prompt_builder.output_contract import (
    default_data_sources_for_persona,
)
from prophex_gateway.services.prompt_builder.pop_normalizer import (
    _VALID_DATA_SOURCES,
    enforce_final_report_emphasis,
    extract_missing_sources,
    normalize_analysis,
    normalize_persona,
    normalize_risks,
    normalize_score,
)

GENERATED_AT = datetime(2026, 10, 11, tzinfo=timezone.utc)


def test_normalizers_record_invalid_values_without_raising() -> None:
    reasons: list[str] = []

    assert normalize_persona("unknown", reasons) == "Technical"
    assert normalize_score(1.5, reasons, "overall_score") is None
    assert reasons == ["invalid_persona", "invalid_overall_score"]


def test_missing_sources_reads_the_typed_deterministic_bundle() -> None:
    bundle = DeterministicAnalysisBundle.model_construct(
        technical_assessment=TechnicalAssessmentBlock.model_construct(
            data_profile={"missing_sources": ["funding", "invalid"]},
        ),
        sentiment_assessment=SentimentAssessmentBlock.model_construct(
            data_profile={"missing_sources": ["open_interest"]},
        ),
    )

    assert extract_missing_sources(bundle) == ["funding", "invalid", "open_interest"]


def test_sentiment_evidence_uses_explicit_optional_fields() -> None:
    evidence = build_sentiment_evidence(
        funding_current="0.0001",
        funding_change_bps="+1.0bps",
        open_interest_change_pct=None,
        global_ratio="1.2",
        global_ratio_change_pct=None,
        taker_ratio=None,
        taker_ratio_change_pct=None,
    )

    assert len(evidence) == 2
    assert all("unknown" not in item for item in evidence)


def test_the_prompt_evidence_rebuild_matches_the_collector_face_in_chinese() -> None:
    """提示词证据行在 zh 运行下与采集层持久化的中文面逐字一致——中文运行不能因重建而变句。"""
    from datetime import UTC, datetime

    from prophex_gateway.models.technical import DerivativeMarketContext
    from prophex_gateway.services.prompt_builder.payloads import sentiment_evidence_lines

    context = DerivativeMarketContext(
        symbol="BTCUSDT",
        collected_at=datetime.now(UTC),
        funding_rate="0.0001",
        funding_rate_change_bps="+1.0bps",
        global_long_short_ratio="1.2",
        global_long_short_ratio_change_pct="+0.5%",
        global_long_short_ratio_window_percentile="78",
        taker_buy_sell_ratio="0.9",
        taker_buy_sell_ratio_change_pct="-0.2%",
        taker_buy_sell_ratio_1h="1.1",
        taker_buy_sell_ratio_1h_window_percentile="92",
    )
    expected = build_sentiment_evidence(
        funding_current="0.0001",
        funding_change_bps="+1.0bps",
        open_interest_change_pct=None,
        global_ratio="1.2",
        global_ratio_change_pct="+0.5%",
        global_ratio_percentile="p78",
        taker_ratio="0.9",
        taker_ratio_change_pct="-0.2%",
        taker_1h_value="1.1",
        taker_1h_percentile="p92",
    )
    assert sentiment_evidence_lines(context, "zh-CN") == expected


def test_the_prompt_evidence_rebuild_gives_english_lines_for_en_runs() -> None:
    """EN 运行的证据行是同一批读数的英文镜像；缺格不造行。"""
    from datetime import UTC, datetime

    from prophex_gateway.models.technical import DerivativeMarketContext
    from prophex_gateway.services.prompt_builder.payloads import sentiment_evidence_lines

    context = DerivativeMarketContext(
        symbol="BTCUSDT",
        collected_at=datetime.now(UTC),
        funding_rate="0.0001",
        funding_rate_change_bps="+1.0bps",
        global_long_short_ratio_window_percentile="78",
    )
    lines = sentiment_evidence_lines(context, "en-US")
    assert len(lines) == 1
    assert lines[0].startswith("Current funding rate 0.0001")
    assert "+1.0bps" in lines[0]
    assert not any("资金费率" in line or "多空比" in line for line in lines)
    # 只有读数、没有变化格的行不造"变化 --"以外的空行；全空上下文没有证据行。
    assert (
        sentiment_evidence_lines(
            DerivativeMarketContext(symbol="BTCUSDT", collected_at=datetime.now(UTC)), "en-US"
        )
        == []
    )


def test_every_citable_data_source_survives_normalization() -> None:
    """契约让角色引用的那些来源名，必须都在正常化白名单里。

    白名单外的名字会被**静默丢弃**（那里的注释自己就这么写）：表现是模型确实给了这条证据来源，
    报告里却看不出为什么少了它—— 为 `fibonacci_readouts` 踩过同一格。所以这条不相等就是回归。
    """
    for persona in (
        "Technical",
        "Sentiment",
        "Long",
        "Short",
        "Judge",
        "FinalReporter",
        "Evaluator",
    ):
        citable = set(default_data_sources_for_persona(persona))
        assert citable, f"{persona} 的可引用来源为空——那等于没告诉模型能引什么"
        dropped = sorted(citable - set(_VALID_DATA_SOURCES))
        assert not dropped, f"{persona} 被允许引用却被正常化丢掉的来源：{dropped}"


def test_a_personas_own_input_layer_is_citable_by_it() -> None:
    """`default_data_sources_for_persona` 是**手抄**的，而 prompt 渲染的层名是另一处。

    两边漂移时，模型申报自己确实读过的那一层就会被判 `invalid_data_source`（那是逐字比对
    白名单的判据）。这一格 2026-10-09 真的发生过：Technical 是 `technical_appendix` 层
    **唯一**的接收者（`prompt_builder_service` 只在 `persona == "Technical"` 时渲染它），
    层名就叫 `technical_appendix` 且一直在 `_VALID_DATA_SOURCES` 里，只有这张手抄表漏了它。
    上面那条 ⊆ 断言拦不住这种漏（漏掉一项仍然是子集），所以这一条单独钉。
    """
    assert "technical_appendix" in default_data_sources_for_persona("Technical")


# ---------------------------------------------------------------------------
# 四状态判定值的校验：枚举门、证据交叉核对、方向锚自洽检查。
# ---------------------------------------------------------------------------


def _sentiment_payload(
    states: JSONObject | None = None,
    *,
    persona: str = "Sentiment",
    direction: str = "long",
) -> JSONObject:
    return {
        "persona": persona,
        "analysis": {
            "direction": direction,
            "confidence": 0.6,
            "key_points": [
                {"point": "衍生品背景偏确认", "evidence": "market_facts", "weight": 0.5}
            ],
            "risks": ["费率转负"],
        },
        "summary_short": "情绪面：偏确认。",
        "generated_at": "2026-10-11T00:00:00+00:00",
        "sentiment_states": states,
    }


_FULL_EVIDENCE: dict[str, JSONObject] = {
    # 四格判定证据齐备的一份确定性 sentiment_context（分位口径）：拥挤/持仓/资金流
    # 各自的**自身分位**在场，price_oi_interaction 有一扇配对窗口（杠杆判定的价格腿 + OI 腿）。
    "global_long_short_ratio": {"value": 1.2, "window_percentile": 61},
    "top_trader_position_ratio": {"value": 1.1, "window_percentile": 55},
    "taker_buy_sell_ratio": {"value": 1.1},
    "taker_buy_sell_ratio_1h": {"value": 1.05, "window_percentile": 48},
    "price_oi_interaction": {
        "1h": {"price_change_pct": 0.5, "oi_change_pct": 0.2, "current_relation": "price_up_oi_up"}
    },
}


def _sentiment_bundle(
    *,
    sentiment_bias: str = "neutral",
    sentiment_context: dict[str, object] | None = None,
) -> DeterministicAnalysisBundle:
    return DeterministicAnalysisBundle.model_construct(
        technical_assessment=TechnicalAssessmentBlock.model_construct(
            trend_bias=cast(Literal["bullish", "bearish", "neutral"], sentiment_bias),
            momentum_bias=cast(Literal["bullish", "bearish", "neutral"], sentiment_bias),
        ),
        sentiment_assessment=SentimentAssessmentBlock.model_construct(
            sentiment_bias=cast(Literal["bullish", "bearish", "neutral"], sentiment_bias),
            sentiment_context=(_FULL_EVIDENCE if sentiment_context is None else sentiment_context),
        ),
    )


_VALID_STATES: dict[str, JSONValue] = {
    "leverage_regime": "long_buildup",
    "crowding_state": "balanced",
    "positioning_state": "balanced",
    "flow_state": "balanced",
}


def test_sentiment_states_pass_the_enum_gate_untouched() -> None:
    result = PopValidatorService().validate(
        _sentiment_payload(_VALID_STATES),
        deterministic_analysis=_sentiment_bundle(),
    )
    assert result.degraded_reason is None
    assert result.pop.sentiment_states is not None
    assert result.pop.sentiment_states.leverage_regime == "long_buildup"
    assert result.pop.sentiment_states.classified_by == "Sentiment"


def test_an_invalid_state_value_falls_back_to_unknown_with_a_reason() -> None:
    result = PopValidatorService().validate(
        _sentiment_payload({**_VALID_STATES, "crowding_state": "very_crowded"}),
        deterministic_analysis=_sentiment_bundle(),
    )
    assert result.pop.sentiment_states is not None
    assert result.pop.sentiment_states.crowding_state == "unknown", "非法值落回 unknown，不被改写"
    assert result.degraded_reason is not None
    assert "invalid_sentiment_states" in result.degraded_reason


def test_a_missing_states_block_degrades_but_still_yields_all_unknown() -> None:
    payload = _sentiment_payload(None)
    del payload["sentiment_states"]
    result = PopValidatorService().validate(
        payload,
        deterministic_analysis=_sentiment_bundle(),
    )
    assert result.pop.sentiment_states is not None
    assert result.pop.sentiment_states.crowding_state == "unknown"
    assert result.degraded_reason is not None
    assert "missing_sentiment_states" in result.degraded_reason


def test_only_the_sentiment_persona_carries_states() -> None:
    result = PopValidatorService().validate(
        _sentiment_payload(_VALID_STATES, persona="Long"),
        deterministic_analysis=_sentiment_bundle(),
    )
    assert result.pop.sentiment_states is None
    assert result.degraded_reason is None


def test_the_final_reporter_reads_the_sentiment_states() -> None:
    """终稿写 flow_and_positioning 的人必须看得见结构化判定。"""
    from prophex_gateway.models.technical import SentimentStates
    from prophex_gateway.services.analysis.workflow_helpers import filter_prior_summaries

    summary = PriorPersonaSummary(
        persona="Sentiment",
        analysis=PersonaPopAnalysis(direction="neutral", confidence=0.7),
        sentiment_states=SentimentStates(crowding_state="balanced"),
        generated_at=GENERATED_AT,
    )
    visible = filter_prior_summaries("FinalReporter", [summary])
    assert [item.persona for item in visible] == ["Sentiment"]
    assert visible[0].sentiment_states is not None
    assert visible[0].sentiment_states.crowding_state == "balanced"


def test_the_final_reporter_levels_carry_their_basis_and_role() -> None:
    """成品价位与授权依据一并锚到系统值——依据从来不来自模型。

    确定性 `structured_levels` 两条分支都写死 8 个 basis/role；锚定只带 4 个价位，
    报告里依据六格全 null，Evaluator 每次记 traceability_loss。
    """
    from prophex_gateway.models.reports import StructuredLevels

    validator = PopValidatorService()
    bundle = DeterministicAnalysisBundle.model_construct(
        structured_levels=StructuredLevels(
            observation_zone="1.00 - 2.00",
            invalidation_level="0.90",
            target_level="3.00",
            entry_hint="2.00",
            observation_zone_basis="execution_plan.entry_zone",
            observation_zone_role="long entry observation zone",
            invalidation_level_basis="execution_plan.invalidation_level",
            invalidation_level_role="current setup is invalid after this level breaks",
            target_level_basis="execution_plan.targets[0]",
            target_level_role="first structure target that passes minimum RR filter",
            entry_hint_basis="execution_plan.entry_price_hint",
            entry_hint_role="reference price used for risk/reward calculation",
        ),
        technical_assessment=TechnicalAssessmentBlock.model_construct(),
        sentiment_assessment=SentimentAssessmentBlock.model_construct(),
    )
    anchored = validator.anchor_payload_to_system_levels({"persona": "FinalReporter"}, bundle)
    assert isinstance(anchored, dict)
    levels = cast("dict[str, object]", anchored["report_structured_levels"])
    assert levels["observation_zone"] == "1.00 - 2.00", "价位锚定照旧"
    assert levels["observation_zone_basis"] == "execution_plan.entry_zone"
    assert levels["entry_hint_role"] == "reference price used for risk/reward calculation"
    keys = cast("list[str]", list(levels))
    assert len([key for key in keys if key.endswith("_basis")]) == 4
    assert len([key for key in keys if key.endswith("_role")]) == 4


# ---------------------------------------------------------------------------
# 内联强调预算执法：封闭词表（对称 delimiter）、段级/报告级双层预算、
# 超限剥语法留内文、畸形一律按字面。
# ---------------------------------------------------------------------------


def _emphasis_digest(result: tuple[object, object, bool]) -> dict[str, object]:
    """执法结果的 digest 侧收窄：非 dict 形状让断言自己炸，而不是让类型系统闭眼。"""
    _, digest, exceeded = result
    assert isinstance(digest, dict)
    return cast("dict[str, object]", digest)


def test_emphasis_within_budget_passes_through_untouched() -> None:
    thesis = "**关键**：回抽不破。"
    digest = {
        "market_structure": ["**结构**在均线上方", "++多头确认++"],
        "execution_and_risk": ["--跌破--则作废"],
        "historical_comparison_summary": "与上一份一致。",
    }
    cleaned_thesis, cleaned_digest, exceeded = enforce_final_report_emphasis(thesis, digest)
    assert exceeded is False
    assert cleaned_thesis == thesis
    assert cleaned_digest == digest


def test_emphasis_over_budget_strips_the_mark_but_keeps_the_text() -> None:
    """段预算 2：thesis 三处加粗 → 第三处剥语法留字。报告级额度同步被消费。"""
    cleaned_thesis, _, exceeded = enforce_final_report_emphasis("**a** **b** **c**", None)
    assert cleaned_thesis == "**a** **b** c"
    assert exceeded is True


def test_the_report_level_bold_budget_spans_sections_and_thesis() -> None:
    """报告级 ≤6：thesis 用掉 2，两节各用 2 后第 7 处剥。"""
    digest = {
        "market_structure": ["**a** **b** **c**"],
        "flow_and_positioning": ["**d** **e** **f**"],
    }
    result = enforce_final_report_emphasis("**t1** **t2**", digest)
    cleaned = _emphasis_digest(result)
    assert cleaned["market_structure"] == ["**a** **b** c"]
    assert cleaned["flow_and_positioning"] == ["**d** **e** f"]
    assert result[2] is True


def test_each_tint_type_has_its_own_budget() -> None:
    digest = {"market_structure": ["++一++++二++++三++++四++", "--一--!!警!!"]}
    cleaned = _emphasis_digest(enforce_final_report_emphasis(None, digest))
    points = cleaned["market_structure"]
    assert isinstance(points, list)
    assert points[0] == "++一++++二++++三++四", "多头色第 4 处超预算剥除（闭合符随语法一起剥掉）"
    assert points[1] == "--一--!!警!!", "另两种色各自独立的额度不受影响"


def test_the_section_bold_budget_is_shared_across_lines() -> None:
    """契约承诺的是每章至多 2 处——预算在章内累减。"""
    digest = {
        "market_structure": ["**一**", "**二**", "**三**"],
        "execution_and_risk": ["**四**", "**五**"],
    }
    result = enforce_final_report_emphasis(None, digest)
    cleaned = _emphasis_digest(result)
    assert cleaned["market_structure"] == ["**一**", "**二**", "三"], "同一章第 3 处超预算"
    assert cleaned["execution_and_risk"] == ["**四**", "**五**"], "换一章重新有一份额度"
    assert result[2] is True, "节级超限也要计进 exceeded（用户要能看见）"


def test_over_cap_lists_are_truncated_with_a_server_side_trace(
    caplog: object,
) -> None:
    """摘要列表超上限：按契约已声明的上限截断，并且留一条服务端痕迹。"""
    reasons: list[str] = []
    with caplog.at_level(logging.INFO):  # type: ignore[attr-defined]
        risks = normalize_risks(["a", "b", "c", "d"], reasons)

    assert risks == ["a", "b", "c"]
    assert reasons == [], "截断不是降级：理由列表保持干净"
    assert "risks" in caplog.text and "cap" in caplog.text  # type: ignore[attr-defined]


def test_a_tint_body_may_contain_its_own_delimiter_character() -> None:
    """非贪婪 + 不跨行：内文含 `-`（价格区间）、`+`（涨跌号）的标记照常计数。"""
    digest = {
        "execution_and_risk": ["--入场带 86317.1193-87385.10 失守才作废--，+2.22% 的偏离不算 ++"]
    }
    cleaned = _emphasis_digest(enforce_final_report_emphasis(None, digest))
    points = cleaned["execution_and_risk"]
    assert isinstance(points, list)
    assert points[0] == "--入场带 86317.1193-87385.10 失守才作废--，+2.22% 的偏离不算 ++"


def test_fields_that_do_not_carry_emphasis_get_stripped_entirely() -> None:
    digest = {
        "historical_comparison_summary": "**摘要**不该有强调",
        "market_structure": ["++正常++"],
    }
    result = enforce_final_report_emphasis(None, digest)
    cleaned = _emphasis_digest(result)
    assert cleaned["historical_comparison_summary"] == "摘要不该有强调"
    assert result[2] is False


def test_unclosed_markers_are_not_counted_and_pass_through() -> None:
    """正则只认闭合对：写了一半的标记不进预算、渲染层按字面处理。"""
    thesis = "**没闭合的加粗和 ++没闭合的色"
    cleaned_thesis, _, exceeded = enforce_final_report_emphasis(thesis, None)
    assert cleaned_thesis == thesis
    assert exceeded is False


def test_legacy_brace_markers_are_literal_text_now() -> None:
    """换表回归钉：旧花括号形态（含实机见过的对称包裹 `{!}文本{!}`）一律按字面——
    不进预算、不被剥、**不被吞字符**（旧解析器会把两端误配成一整对、吐出 `}文本{` 残片）。"""
    legacy = "结论是低强度多头，{!}背离与量能都不支持加码{!}。{+旧的多头标记+}"
    cleaned_thesis, _, exceeded = enforce_final_report_emphasis(legacy, None)
    assert cleaned_thesis == legacy, "旧形态不许被改动——它现在是普通文字"
    assert exceeded is False


def test_a_state_without_its_evidence_is_flagged_as_a_mismatch() -> None:
    """同族：判了值、证据源却不在场 → `sentiment_states_mismatch` 降级。

    证据可用性读确定性 `sentiment_context`——那是判定原料的唯一来源。
    """
    validator = PopValidatorService()
    no_evidence = validator.validate(
        _sentiment_payload({**_VALID_STATES, "crowding_state": "crowded_longs"}),
        deterministic_analysis=_sentiment_bundle(sentiment_context={}),
    )
    assert no_evidence.degraded_reason is not None
    assert "sentiment_states_mismatch" in no_evidence.degraded_reason

    with_evidence = validator.validate(
        _sentiment_payload(
            {
                "leverage_regime": "unknown",
                "crowding_state": "crowded_longs",
                "positioning_state": "unknown",
                "flow_state": "unknown",
            }
        ),
        deterministic_analysis=_sentiment_bundle(
            sentiment_context={"global_long_short_ratio": {"value": 2.4, "window_percentile": 96}}
        ),
    )
    assert with_evidence.degraded_reason is None, "证据在场时同样的判定必须放行"


def test_direction_anchor_conflict_needs_the_classified_leverage_state() -> None:
    """自洽检查：direction 与确定性 bias 打架**且**角色自判的杠杆状态在退场象限。

    bias 冲突单独不触发——旧分支用错值族（"long_unwind" 不在任何 Literal）比较恒 False，
    这条用例钉住替换后的语义：long + long_liquidation/short_buildup 才是自相矛盾。
    """
    validator = PopValidatorService()
    conflicting = validator.validate(
        _sentiment_payload({**_VALID_STATES, "leverage_regime": "long_liquidation"}),
        deterministic_analysis=_sentiment_bundle(sentiment_bias="bearish"),
    )
    assert conflicting.degraded_reason is not None
    assert "direction_anchor_conflict" in conflicting.degraded_reason

    not_confirmed = validator.validate(
        _sentiment_payload({**_VALID_STATES, "leverage_regime": "mixed"}),
        deterministic_analysis=_sentiment_bundle(sentiment_bias="bearish"),
    )
    assert not_confirmed.degraded_reason is None, "bias 冲突但没有自判确认腿时不触发"

    short_side = validator.validate(
        _sentiment_payload(
            {**_VALID_STATES, "leverage_regime": "short_covering"}, direction="short"
        ),
        deterministic_analysis=_sentiment_bundle(sentiment_bias="bullish"),
    )
    assert short_side.degraded_reason is not None
    assert "direction_anchor_conflict" in short_side.degraded_reason


def test_a_low_score_cannot_be_self_reported_as_passed() -> None:
    """评估器的否决必须是运行时的：分数低于阈值时，"通过"不能被当成结论。

    反过来不成立：分数高于阈值但评估器明确判不通过，仍保留它的否决。
    """
    validator = PopValidatorService()
    low = validator.validate(
        {
            "persona": "Evaluator",
            "summary_short": "评估摘要",
            "data_gaps": [],
            "overall_score": 0.2,
            "is_passed": True,
            "evaluation_summary": "自报通过但分数很低",
        }
    )
    assert low.pop.is_passed is False
    assert low.degraded_reason is not None
    assert "is_passed_threshold_violation" in low.degraded_reason

    explicit_veto = validator.validate(
        {
            "persona": "Evaluator",
            "summary_short": "评估摘要",
            "data_gaps": [],
            "overall_score": 0.9,
            "is_passed": False,
            "evaluation_summary": "分数高但评估器仍否决",
        }
    )
    assert explicit_veto.pop.is_passed is False, "自报不通过不能被分数改回通过"


def test_cited_asset_ids_are_deduped_and_bad_shapes_degrade() -> None:
    reasons: list[str] = []

    analysis = normalize_analysis(
        {
            "direction": "neutral",
            "confidence": 0.5,
            "cited_asset_ids": ["a1", " a1 ", "", 3],
        },
        reasons,
    )

    assert analysis.cited_asset_ids == ["a1"]
    assert "invalid_cited_asset_ids" in reasons


def test_single_pass_emphasis_budget_handles_hyphenated_ranges_and_nested_markers() -> None:
    thesis, digest, exceeded = enforce_final_report_emphasis(
        "++目标 65000--66000++，跌破 --63000-- 止损；!!注意 --64500-- 破位!!",
        {
            "execution_and_risk": [
                "++加仓 67000--68000++，++止盈 69000++，++超额多头 70000++",
            ],
            "historical_comparison_summary": "!!延续 --64500-- 观察!!",
        },
    )

    assert thesis == "++目标 65000--66000++，跌破 --63000-- 止损；!!注意 --64500-- 破位!!"
    assert exceeded is True
    assert isinstance(digest, dict)
    assert digest["execution_and_risk"] == ["++加仓 67000--68000++，++止盈 69000++，超额多头 70000"]
    assert digest["historical_comparison_summary"] == "延续 64500 观察"
