"""Aggregated localization tables for gateway user-facing copy.

Each domain module owns two key tables with identical key sets: ``TEXT_ZH`` and
``TEXT_EN``. The public resolver lives in ``prophex_gateway.localization``; services
never import these tables directly.
"""

from __future__ import annotations

from prophex_gateway.localization_text import (
    chat,
    common,
    deterministic,
    evidence,
    market,
    reports,
    research,
    research_evidence,
    research_facts,
    system,
    technical,
    technical_signal,
    technical_summary,
)

_MODULES = (
    common,
    chat,
    deterministic,
    evidence,
    market,
    reports,
    research,
    research_evidence,
    research_facts,
    system,
    technical,
    technical_signal,
    technical_summary,
)


def _merge(attribute: str) -> dict[str, str]:
    merged: dict[str, str] = {}
    for module in _MODULES:
        table = getattr(module, attribute)
        overlap = merged.keys() & table.keys()
        if overlap:
            duplicated = ", ".join(sorted(overlap))
            raise ValueError(f"duplicate localization keys in {attribute}: {duplicated}")
        merged.update(table)
    return merged


TEXT_ZH = _merge("TEXT_ZH")
TEXT_EN = _merge("TEXT_EN")
TOOL_OUTCOME_ZH = chat.TOOL_OUTCOME_ZH
TOOL_OUTCOME_EN = chat.TOOL_OUTCOME_EN
TOOL_OUTCOME_LEGACY_EN = chat.TOOL_OUTCOME_LEGACY_EN
