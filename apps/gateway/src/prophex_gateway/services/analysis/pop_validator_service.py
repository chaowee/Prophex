from __future__ import annotations

import copy

from prophex_gateway.json_types import JSONObject
from prophex_gateway.localization import normalize_output_language
from prophex_gateway.models.prompting import (
    DeterministicAnalysisBundle,
    PersonaExecutionResult,
    PersonaPop,
    PersonaPopAnalysis,
    PopValidationResult,
)
from prophex_gateway.models.reports import QualityScore
from prophex_gateway.services.analysis.pop_persona_validation import (
    validate_persona_specific_fields,
)
from prophex_gateway.services.prompt_builder import pop_normalizer as _normalizer


def _optional_string(payload: JSONObject, field: str) -> str | None:
    value = payload.get(field)
    return value if isinstance(value, str) else None


def _optional_bool(payload: JSONObject, field: str) -> bool | None:
    value = payload.get(field)
    return value if isinstance(value, bool) else None


def _string_items(payload: JSONObject, field: str) -> list[str]:
    value = payload.get(field)
    return [item for item in value if isinstance(item, str)] if isinstance(value, list) else []


class PopValidatorService:
    def validate(
        self,
        payload: JSONObject,
        *,
        deterministic_analysis: DeterministicAnalysisBundle | None = None,
        raw_payload: JSONObject | None = None,
    ) -> PopValidationResult:
        if raw_payload is None:
            payload = self.anchor_payload_to_system_levels(payload, deterministic_analysis)
        degraded_reasons: list[str] = []
        persona = _normalizer.normalize_persona(payload.get("persona"), degraded_reasons)
        lean_persona = persona in {"FinalReporter", "Evaluator"}
        overall_score = _normalizer.normalize_score(
            payload.get("overall_score"), degraded_reasons, "overall_score"
        )
        raw_analysis = payload.get("analysis")
        if persona == "Evaluator" and not isinstance(raw_analysis, dict):
            analysis = PersonaPopAnalysis(
                direction="neutral",
                confidence=overall_score if overall_score is not None else 0.0,
            )
        else:
            analysis_payload: JSONObject = raw_analysis if isinstance(raw_analysis, dict) else {}
            analysis = _normalizer.normalize_analysis(
                analysis_payload,
                degraded_reasons,
                require_points_and_risks=not lean_persona,
            )

        reasoning = _optional_string(payload, "reasoning")
        fallback_summary_source = ""
        if persona == "FinalReporter":
            thesis = payload.get("report_summary_thesis")
            fallback_summary_source = thesis if isinstance(thesis, str) else ""
        elif persona == "Evaluator":
            eval_sum = payload.get("evaluation_summary")
            fallback_summary_source = eval_sum if isinstance(eval_sum, str) else ""
        elif persona == "Judge" and reasoning:
            fallback_summary_source = reasoning
        elif analysis.key_points:
            fallback_summary_source = analysis.key_points[0].point

        raw_summary_short = payload.get("summary_short")
        if (
            not lean_persona
            and not (isinstance(raw_summary_short, str) and raw_summary_short.strip())
            and not fallback_summary_source
        ):
            degraded_reasons.append("missing_summary_short")
        summary_short = _normalizer.normalize_summary_short(
            raw_summary_short, fallback_summary_source
        )

        missing_sources = _normalizer.extract_missing_sources(deterministic_analysis)
        data_gaps = _normalizer.normalize_data_gaps(
            payload.get("data_gaps"), degraded_reasons, missing_sources
        )
        generated_at = _normalizer.normalize_generated_at(
            payload.get("generated_at"), degraded_reasons
        )
        candidates = (
            deterministic_analysis.execution_plans.candidates
            if deterministic_analysis is not None
            else []
        )
        winner = _normalizer.normalize_winner(payload.get("winner"), persona, degraded_reasons)
        selected_plan = _normalizer.normalize_selected_plan(
            payload.get("selected_plan"),
            persona,
            candidates,
            analysis.direction,
            degraded_reasons,
            winner=winner,
        )
        pop = PersonaPop(
            persona=persona,
            analysis=analysis,
            summary_short=summary_short,
            data_gaps=data_gaps,
            sentiment_states=_normalizer.normalize_sentiment_states(
                payload.get("sentiment_states"), persona, degraded_reasons
            ),
            generated_at=generated_at,
            winner=winner,
            reasoning=reasoning,
            bull_fatal_flaw=_optional_string(payload, "bull_fatal_flaw")
            if persona == "Judge"
            else None,
            bear_fatal_flaw=_optional_string(payload, "bear_fatal_flaw")
            if persona == "Judge"
            else None,
            selected_plan=selected_plan,
            data_sources_used=_normalizer.normalize_data_sources(
                payload.get("data_sources_used"), degraded_reasons
            ),
            consistency=_normalizer.normalize_score(
                payload.get("consistency"), degraded_reasons, "consistency"
            ),
            data_accuracy=_normalizer.normalize_score(
                payload.get("data_accuracy"), degraded_reasons, "data_accuracy"
            ),
            actionability=_normalizer.normalize_score(
                payload.get("actionability"), degraded_reasons, "actionability"
            ),
            overall_score=overall_score,
            is_passed=_optional_bool(payload, "is_passed"),
            evaluation_summary=_optional_string(payload, "evaluation_summary"),
            issues=_normalizer.normalize_evaluator_issues(payload.get("issues"))
            if persona == "Evaluator"
            else [],
            warnings=_string_items(payload, "warnings") if persona == "Evaluator" else [],
            repair_suggestions=_string_items(payload, "repair_suggestions")
            if persona == "Evaluator"
            else [],
        )
        validate_persona_specific_fields(pop, degraded_reasons, deterministic_analysis)
        if degraded_reasons:
            degraded_reasons = list(dict.fromkeys(degraded_reasons))
        return PopValidationResult(
            pop=pop,
            degraded_reason=", ".join(degraded_reasons) if degraded_reasons else None,
        )

    def anchor_payload_to_system_levels(
        self,
        payload: JSONObject,
        deterministic_analysis: DeterministicAnalysisBundle | None = None,
    ) -> JSONObject:
        if deterministic_analysis is None:
            return payload
        structured_levels = deterministic_analysis.structured_levels
        anchored = copy.deepcopy(payload)
        if anchored.get("persona") == "FinalReporter":
            anchored["report_structured_levels"] = {
                "observation_zone": structured_levels.observation_zone,
                "invalidation_level": structured_levels.invalidation_level,
                "target_level": structured_levels.target_level,
                "entry_hint": structured_levels.entry_hint,
                "observation_zone_basis": structured_levels.observation_zone_basis,
                "observation_zone_role": structured_levels.observation_zone_role,
                "invalidation_level_basis": structured_levels.invalidation_level_basis,
                "invalidation_level_role": structured_levels.invalidation_level_role,
                "target_level_basis": structured_levels.target_level_basis,
                "target_level_role": structured_levels.target_level_role,
                "entry_hint_basis": structured_levels.entry_hint_basis,
                "entry_hint_role": structured_levels.entry_hint_role,
            }
        return anchored

    def compute_quality_score(
        self,
        persona_results: list[PersonaExecutionResult],
    ) -> QualityScore | None:
        evaluator = next((r for r in reversed(persona_results) if r.persona == "Evaluator"), None)
        if not evaluator:
            return None
        pop = evaluator.validation.pop
        overall_score = pop.overall_score
        if overall_score is None:
            return None
        overall = round(overall_score * 100)
        dimensions = {
            name: round(score * 100)
            for name, score in (
                ("consistency", pop.consistency),
                ("data_accuracy", pop.data_accuracy),
                ("actionability", pop.actionability),
            )
            if score is not None
        }
        return QualityScore(overall=overall, dimensions=dimensions)

    @staticmethod
    def _direction_divergence_warnings(
        persona_map: dict[str, PersonaExecutionResult], language: str
    ) -> list[str]:
        technical = persona_map.get("Technical")
        sentiment = persona_map.get("Sentiment")
        if not technical or not sentiment:
            return []
        tech_dir = technical.validation.pop.analysis.direction
        sent_dir = sentiment.validation.pop.analysis.direction
        if not (
            (tech_dir == "long" and sent_dir == "short")
            or (tech_dir == "short" and sent_dir == "long")
        ):
            return []
        english = normalize_output_language(language) == "en-US"
        tech_label = "long" if tech_dir == "long" else "short"
        sent_label = "long" if sent_dir == "long" else "short"
        if english:
            return [
                f"Technical and sentiment readings diverge: technical leans {tech_label} "
                f"while sentiment leans {sent_label}"
            ]
        zh_tech = "多" if tech_dir == "long" else "空"
        zh_sent = "多" if sent_dir == "long" else "空"
        return [f"技术面与情绪面背离：技术面偏{zh_tech}但情绪面偏{zh_sent}"]

    @staticmethod
    def _long_short_conflict_warnings(
        persona_map: dict[str, PersonaExecutionResult], language: str
    ) -> list[str]:
        long_pr = persona_map.get("Long")
        short_pr = persona_map.get("Short")
        if not long_pr or not short_pr:
            return []
        if long_pr.validation.pop.analysis.direction == short_pr.validation.pop.analysis.direction:
            return []
        judge = persona_map.get("Judge")
        judge_winner = judge.validation.pop.winner if judge else None
        if judge_winner is None or judge_winner == "neutral":
            if normalize_output_language(language) == "en-US":
                return ["Long and short directions conflict; the judge did not pick a side"]
            return ["多空方向存在分歧，裁判未明确偏向"]
        return []

    def check_cross_persona_consistency(
        self,
        persona_results: list[PersonaExecutionResult],
        language: str = "zh-CN",
    ) -> list[str]:
        persona_map: dict[str, PersonaExecutionResult] = {pr.persona: pr for pr in persona_results}
        warnings = self._direction_divergence_warnings(persona_map, language)
        warnings.extend(self._long_short_conflict_warnings(persona_map, language))
        return warnings
