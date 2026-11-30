"""技术输入的四种"清单"必须互相对得上：注入的、装在哪、写了读法的、有对照的。"""

from __future__ import annotations

from _canvas_prompt_sample import _derivatives, _deterministic, _snapshot
from _golden_candles import golden_candles

from prophex_gateway.localization import resolve_error_message
from prophex_gateway.models.prompting import PromptBuildRequest, TechnicalFactsPromptBlock
from prophex_gateway.models.tasks import TaskCreateRequest, WorkflowConfig
from prophex_gateway.models.technical import (
    TECHNICAL_APPENDIX_KEYS,
    TECHNICAL_INPUTS,
)
from prophex_gateway.services.prompt_builder.prompt_builder_service import PromptBuilderService
from prophex_gateway.services.prompt_builder.sections import APPENDIX_INDICATOR_NOTES
from prophex_gateway.services.technical.indicator_debug_service import (
    CHECK_COVERAGE,
    DEFAULT_AUDIT_LINE_KEYS,
    CheckCoverage,
)
from prophex_gateway.services.technical.technical_analysis_service import TechnicalAnalysisService


def _input_keys() -> set[str]:
    return {item.key for item in TECHNICAL_INPUTS}


def _appendix_block() -> TechnicalFactsPromptBlock:
    snapshot = _snapshot().model_copy(update={"candles": golden_candles()})
    facts = TechnicalAnalysisService().compute(snapshot)
    request = PromptBuildRequest(
        persona="Technical",
        output_language="zh-CN",
        task=TaskCreateRequest(symbol="BTCUSDT", workflow=WorkflowConfig(core_steps=["technical"])),
        snapshot=snapshot,
        technical_facts=facts,
        deterministic_analysis=_deterministic(),
        derivatives_context=_derivatives(),
    )
    block = PromptBuilderService().build(request).technical_facts
    assert block is not None
    return block


def test_the_request_no_longer_carries_a_technical_options_field() -> None:
    assert "technical_options" not in TaskCreateRequest.model_fields


def test_the_appendix_carries_exactly_the_blocks_that_go_to_it() -> None:
    block = _appendix_block()
    dumped = block.model_dump(mode="json")

    assert set(TECHNICAL_APPENDIX_KEYS) == set(dumped)
    assert "candle_signals" not in dumped
    assert block.price_structure["indicator_mode"] == "preset"
    assert len(block.indicator_readings) == 8


def test_every_appendix_key_has_a_reading_note() -> None:
    notes = {note.key: note for note in APPENDIX_INDICATOR_NOTES}

    assert set(notes) == set(TECHNICAL_APPENDIX_KEYS)
    for key, note in notes.items():
        assert note.zh.strip(), f"{key} 的中文读法是空的"
        assert note.en.strip(), f"{key} 的英文读法是空的"
        assert note.zh != note.en, f"{key} 的两种语言是同一段话（漏译）"


def test_every_input_key_is_compared_or_excluded_with_a_reason() -> None:
    assert set(CHECK_COVERAGE) == _input_keys()
    for key, coverage in CHECK_COVERAGE.items():
        detail = _resolved_excluded_detail(coverage)
        assert coverage.compared or detail, f"{key} 既没对照也没给原因"
        if detail is not None:
            assert detail.strip(), f"{key} 的原因是空话"


def _resolved_excluded_detail(coverage: CheckCoverage) -> str | None:
    if coverage.excluded_detail_key is None:
        return None
    resolved = resolve_error_message(coverage.excluded_detail_key, "zh-CN")
    assert resolved != coverage.excluded_detail_key, f"{coverage.excluded_detail_key} 缺翻译"
    return resolved


def test_the_compared_series_are_exactly_the_rows_the_default_check_produces() -> None:
    compared = {series for coverage in CHECK_COVERAGE.values() for series in coverage.compared}

    assert compared == set(DEFAULT_AUDIT_LINE_KEYS), (
        f"没被任何一块认领的行：{sorted(set(DEFAULT_AUDIT_LINE_KEYS) - compared)}；"
        f"认领了不存在的行：{sorted(compared - set(DEFAULT_AUDIT_LINE_KEYS))}"
    )


def test_the_declared_sections_are_the_ones_the_appendix_uses() -> None:
    sections = [item.section for item in TECHNICAL_INPUTS]

    assert set(sections) == {"technical_appendix", "market_facts"}
    assert len(TECHNICAL_APPENDIX_KEYS) == len(TECHNICAL_INPUTS) - 1
    assert set(TECHNICAL_APPENDIX_KEYS) == _input_keys() - {"candle_signals"}


def test_no_display_copy_carries_markdown_markers() -> None:
    markers = ("`", "**", "##")
    for key, coverage in CHECK_COVERAGE.items():
        text = _resolved_excluded_detail(coverage)
        if text is None:
            continue
        for marker in markers:
            assert marker not in text, f"{key} 的 excluded_detail 里有 {marker!r}：界面会原样印出来"
