"""English copy for assembler-produced report fields."""

from __future__ import annotations

from prophex_gateway.localization import normalize_output_language


def unsourced_number(where: str, number: str) -> str:
    return (
        f"{where} contains {number}, but that number cannot be found in the input "
        "sent to the model for this run. Rounding does not create a new number; "
        "check where it came from."
    )


def thesis_missing() -> str:
    return (
        "The final report has no core thesis sentence (report_summary_thesis); the "
        "Analysis conclusions cell only shows the placeholder."
    )


def direction_conflict(model_direction: str, plan_direction: str) -> str:
    return (
        f"The model conclusion is {model_direction}, while the system execution plan "
        f"is {plan_direction}; read the report against the execution plan."
    )


def dropped_levels(reason: str) -> str:
    return (
        "Structured levels did not meet the shape requirements and were dropped by "
        f"the system: {reason}."
    )


def emphasis_exceeded() -> str:
    return (
        "The final report exceeded the emphasis budget (bold ≤6 overall and ≤2 per "
        "chapter, each semantic colour ≤3); the excess marks were stripped while "
        "the text was kept, so the body reads one notch flatter than requested."
    )


def digest_dropped(drops: str) -> str:
    return (
        f"Part of the report body could not be read in: {drops}. The other chapters "
        "still render; the missing chapter does not exist in this report rather than "
        "being an empty chapter."
    )


def trigger_breaks_grade(
    direction: str,
    reference_price: str,
    reference_rr: float,
    reference_grade: str,
    current_price: str,
    trigger_rr: float,
    trigger_grade: str,
) -> str:
    return (
        f"The {direction} plan's grade was calculated at the reference price "
        f"{reference_price} (R/R {reference_rr:.2f}, grade {reference_grade}), but "
        f"the live price at analysis start was {current_price}; at the live price the "
        f"same stop and targets only support R/R {trigger_rr:.2f} "
        f"(grade {trigger_grade}). That grade therefore rests on a price the plan's own "
        "confirmation rule does not guarantee you can fill."
    )


def confidence_unassessed() -> str:
    return "Not assessed"


def reference_missing(language: str = "zh-CN") -> str:
    if normalize_output_language(language) == "en-US":
        return "No historical comparison summary was generated."
    return "未生成历史对比摘要。"
