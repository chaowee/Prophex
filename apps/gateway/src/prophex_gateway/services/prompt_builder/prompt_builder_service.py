# NOTE: Large prompt templates embedded in this module could be extracted to
# separate config files (e.g. YAML/JSON) to make them easier for non-developers
# to edit without touching Python code.
from __future__ import annotations

from typing import Any

from prophex_gateway.localization import normalize_output_language
from prophex_gateway.models.prompting import (
    FINAL_REPORT_PERSONAS,
    PromptBuildRequest,
    PromptBuildResult,
    SentimentFactsPlaceholder,
    TechnicalFactsPromptBlock,
)
from prophex_gateway.services.prompt_builder import layers, payloads
from prophex_gateway.services.prompt_builder.output_contract import (
    build_output_contract,
    default_data_sources_for_persona,
)
from prophex_gateway.services.prompt_builder.persona_layers import receives
from prophex_gateway.services.prompt_builder.sections import (
    format_post_judge_ruling_note,
    format_reference_context_note,
    format_sentiment_appendix_note,
    format_strategic_anchor_note,
    format_strategic_boundaries_note,
    format_technical_appendix_note,
    section_heading,
    shape_final_report_payload,
    shape_history_reference_payload,
    shape_strategic_anchor_payload,
    shape_strategic_boundaries_payload,
)
from prophex_gateway.services.prompt_builder.templates import _DEFAULT_USER_INSTRUCTION


class PromptBuilderService:
    def build(self, request: PromptBuildRequest) -> PromptBuildResult:
        output_language = normalize_output_language(request.output_language)
        has_final_report = request.persona in FINAL_REPORT_PERSONAS
        # 五条共享输入由编排层一次装配，这里只按受众表投影；没有包时
        # （直接单参调用 build 的测试/旧路径）仍逐项构造，输出逐字节不变。
        shared_inputs = getattr(request, "shared_inputs", None)
        market_facts = (
            shared_inputs.market_facts
            if shared_inputs is not None
            else payloads.market_facts(
                request.snapshot,
                request.backgrounds,
                getattr(request, "recognized_structures", ()),
                technical_facts=request.technical_facts,
                output_language=output_language,
            )
        )
        sentiment_facts = (
            shared_inputs.sentiment_facts
            if shared_inputs is not None
            else self._build_sentiment_appendix(request)
        )
        technical_block = (
            shared_inputs.technical_facts
            if shared_inputs is not None
            else self._build_technical_appendix(request)
        )
        reference_summaries = (
            shared_inputs.reference_timeframe_summaries
            if shared_inputs is not None
            else self._build_reference_timeframe_summaries(request)
        )
        deterministic_analysis = (
            shared_inputs.deterministic_analysis
            if shared_inputs is not None
            else request.deterministic_analysis
        )

        metadata = {
            "core_steps": request.task.workflow.core_steps,
            "debate_rounds": request.task.workflow.debate_rounds,
            "include_evaluator": request.task.workflow.include_evaluator,
            "reference_report_enabled": request.task.reference_report_id is not None,
            "debate_requested": "debate" in request.task.workflow.core_steps,
            "timeframe": request.task.timeframe,
            "reference_timeframes": list(request.task.reference_timeframes),
        }

        result = PromptBuildResult(
            persona=request.persona,
            output_language=output_language,
            market_facts=market_facts,
            deterministic_analysis=deterministic_analysis.model_copy(deep=True),
            derivatives_context=request.derivatives_context.model_copy(deep=True),
            technical_facts=technical_block
            if receives(request.persona, "technical_appendix")
            else None,
            sentiment_facts=sentiment_facts
            if receives(request.persona, "sentiment_appendix")
            else None,
            reference_timeframe_summaries=reference_summaries
            if receives(request.persona, "technical_reference_timeframes")
            else [],
            prior_persona_summaries=list(request.prior_persona_summaries),
            reference_card=request.reference_card,
            position_inputs=request.task.position_inputs
            if receives(request.persona, "position_parameters")
            else None,
            final_report_summary=request.final_report_summary if has_final_report else None,
            final_report_digest=request.final_report_digest if has_final_report else None,
            final_report_structured_levels=request.final_report_structured_levels
            if has_final_report
            else None,
            final_position_result=request.final_position_result if has_final_report else None,
            post_judge_ruling=request.post_judge_ruling
            if receives(request.persona, "post_judge_ruling")
            else None,
            strategic_anchor=request.strategic_anchor
            if (
                receives(request.persona, "strategic_boundaries")
                or receives(request.persona, "strategic_anchor")
            )
            else None,
            metadata=metadata,
            market_regime_summary=request.market_regime_summary,
            cross_persona_alerts=list(request.cross_persona_alerts)
            if request.cross_persona_alerts
            else None,
        )

        # 这一层不按角色筛内容：谁收到 `prior_persona_summaries` 由
        # `models.prompting._VISIBLE_PRIOR_PERSONAS` 决定（`orchestrator.helpers.filter_prior_summaries`
        # 按它过滤，Sentiment / Technical 那一格是空集），而"这一层收不收"由 `persona_layers`
        # 从同一张表派生——用例在 `tests/test_prior_summary_visibility.py` 与 `test_persona_layers.py`。
        result.full_prompt = self._render_full_prompt(result, request)
        return result

    # 载荷构造的实现在 `prompt_builder/payloads.py`（纯函数）；这里保留同名薄委托，
    # 调用点与既有用例面不变。拆出去的原因是本文件撞了 750 行预算——**预算是降的方向，
    # 不是抬的方向**。
    def _build_sentiment_appendix(
        self,
        request: PromptBuildRequest,
    ) -> SentimentFactsPlaceholder:
        return payloads.sentiment_appendix(request)

    def _build_technical_appendix(self, request: PromptBuildRequest) -> TechnicalFactsPromptBlock:
        # 同一份块既给提示词，也给报告输入快照；构造只在 `payloads` 里一份。
        return payloads.technical_appendix(request.technical_facts)

    def _build_reference_timeframe_summaries(
        self, request: PromptBuildRequest
    ) -> list[dict[str, object]]:
        return payloads.reference_timeframe_summaries(request)

    def _render_full_prompt(self, result: PromptBuildResult, request: PromptBuildRequest) -> str:
        """Render the layered prompt text from the structured PromptBuildResult.

        Single source of truth for prompt rendering, absorbing the former
        build_layered_prompt track. Consumes strong-typed fields on result/request
        and serializes to JSON where layers require JSON payloads.
        """
        normalized_language = normalize_output_language(result.output_language)
        # 键型是 float 不是 int：人工画布那一层要紧跟 market_facts（5）之后，而 6..19 已经排满，
        # 整体 +1 会改写每一条既有 persona prompt 的字节顺序。用 5.5 插层，既有层相对顺序不动。
        layers_map: dict[float, str] = {}
        # 这一次真正渲染出内容的层名。输出契约要按它过滤默认来源清单：把"这次没有的块"
        # 摆给模型是在邀请它引用不存在的东西（人工画布为空时整层消失）。
        present: set[str] = set()
        layers.populate_persona_intro_layers(
            layers_map, result, request, normalized_language, present
        )
        layers.populate_data_layers(layers_map, result, request, normalized_language, present)
        self._populate_reference_and_output_layers(
            layers_map, result, request, normalized_language, present
        )
        ordered = [layers_map[key] for key in sorted(layers_map)]
        return "\n\n".join(ordered)

    def _populate_reference_and_output_layers(
        self,
        layers_map: dict[float, str],
        result: PromptBuildResult,
        request: PromptBuildRequest,
        normalized_language: str,
        present: set[str],
    ) -> None:
        history_reference = (
            self._history_reference_payload(result)
            if receives(result.persona, "reference_context")
            else None
        )
        final_report = self._final_report_payload(result)
        if history_reference is not None:
            # 历史参考卡全员字节相同，置于共享前缀区（11）以命中 KV 缓存。
            assert result.reference_card is not None
            layers.add_json_layer(
                layers_map,
                11,
                "reference_context",
                history_reference,
                normalized_language,
                note=format_reference_context_note(
                    normalized_language, result.reference_card.content_scope
                ),
                present=present,
            )

        if result.strategic_anchor is not None and receives(result.persona, "strategic_boundaries"):
            layers.add_json_layer(
                layers_map,
                22.5,
                "strategic_boundaries",
                shape_strategic_boundaries_payload(result.strategic_anchor.model_dump(mode="json")),
                normalized_language,
                note=format_strategic_boundaries_note(normalized_language),
                present=present,
            )

        reference_timeframe_summaries = (
            result.reference_timeframe_summaries
            if receives(result.persona, "technical_reference_timeframes")
            else []
        )
        layers.add_json_layer(
            layers_map,
            23,
            "technical_reference_timeframes",
            reference_timeframe_summaries if reference_timeframe_summaries else None,
            normalized_language,
            present=present,
        )
        technical_appendix = self._technical_appendix_payload(result)
        layers.add_json_layer(
            layers_map,
            24,
            "technical_appendix",
            technical_appendix,
            normalized_language,
            note=format_technical_appendix_note(normalized_language),
            present=present,
        )
        sentiment_appendix = (
            result.sentiment_facts.model_dump(mode="json", exclude={"debug"})
            if receives(result.persona, "sentiment_appendix") and result.sentiment_facts is not None
            else None
        )
        layers.add_json_layer(
            layers_map,
            25,
            "sentiment_appendix",
            sentiment_appendix,
            normalized_language,
            note=format_sentiment_appendix_note(normalized_language),
            present=present,
        )
        if result.strategic_anchor is not None and receives(result.persona, "strategic_anchor"):
            layers.add_json_layer(
                layers_map,
                26.5,
                "strategic_anchor",
                shape_strategic_anchor_payload(result.strategic_anchor.model_dump(mode="json")),
                normalized_language,
                note=format_strategic_anchor_note(normalized_language),
                present=present,
            )
        if result.post_judge_ruling is not None and receives(result.persona, "post_judge_ruling"):
            layers.add_json_layer(
                layers_map,
                27,
                "post_judge_ruling",
                result.post_judge_ruling.model_dump(mode="json"),
                normalized_language,
                note=format_post_judge_ruling_note(normalized_language),
                present=present,
            )

        position_params = None
        if (
            receives(result.persona, "position_parameters")
            and result.position_inputs is not None
            and request.risk_per_trade is not None
        ):
            position_params = {
                **result.position_inputs.model_dump(mode="json"),
                "risk_per_trade": request.risk_per_trade,
            }
        layers.add_json_layer(
            layers_map,
            28,
            "position_parameters",
            position_params,
            normalized_language,
            present=present,
        )
        if final_report is not None:
            layers.add_json_layer(
                layers_map,
                29,
                "final_report",
                shape_final_report_payload(final_report),
                normalized_language,
                present=present,
            )

        # 记账必须在**建契约之前**：契约的默认来源清单按"这次真渲染出来的层"过滤。
        present.add("output_format")
        pop_template = self._build_output_contract(result.persona, normalized_language, present)
        layers_map[30] = section_heading("output_format", normalized_language) + "\n" + pop_template

        layers_map[31] = request.user_instruction or _DEFAULT_USER_INSTRUCTION[normalized_language]

    @staticmethod
    def _technical_appendix_payload(prompt: PromptBuildResult) -> dict[str, Any] | None:
        if not receives(prompt.persona, "technical_appendix") or prompt.technical_facts is None:
            return None
        return prompt.technical_facts.model_dump(mode="json")

    @staticmethod
    def _history_reference_payload(prompt: PromptBuildResult) -> dict[str, Any] | None:
        # C 只看 B 自己的有界卡片；不合并 bundle，也不带 B.reference / comparison。
        if prompt.reference_card is None:
            return None
        return shape_history_reference_payload(prompt.reference_card.model_dump(mode="json"))

    @staticmethod
    def _final_report_payload(prompt: PromptBuildResult) -> dict[str, Any] | None:
        if prompt.persona not in FINAL_REPORT_PERSONAS:
            return None
        payload = {
            "summary": prompt.final_report_summary.model_dump(mode="json")
            if prompt.final_report_summary
            else None,
            "digest": prompt.final_report_digest.model_dump(mode="json")
            if prompt.final_report_digest
            else None,
            "structured_levels": (
                prompt.final_report_structured_levels.model_dump(mode="json")
                if prompt.final_report_structured_levels
                else None
            ),
            "position_result": prompt.final_position_result.model_dump(mode="json")
            if prompt.final_position_result
            else None,
        }
        return payload if any(value is not None for value in payload.values()) else None

    # 输出合约的实现在 prompt_builder/output_contract.py（纯函数）；保留静态薄委托
    # 以维持类内调用点与测试直接访问 `PromptBuilderService._default_data_sources_for_persona`
    # 的既有契约。
    @staticmethod
    def _build_output_contract(
        persona: str, output_language: str, present_layers: set[str] | None = None
    ) -> str:
        return build_output_contract(persona, output_language, present_layers)

    @staticmethod
    def _default_data_sources_for_persona(
        persona: str, present_layers: set[str] | None = None
    ) -> list[str]:
        return default_data_sources_for_persona(persona, present_layers)
