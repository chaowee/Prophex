"""图表内容进 prompt 的形状、筛选与文本约定。

`chart_content` 只装人画的资产；这里既断言"带了什么"，也断言"没带什么"——样式、可见性、
版本与任何识别字段都不进模型。
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Literal, cast

from _canvas_prompt_sample import (
    _create,
    _derivatives,
    _deterministic,
    _fib_layer,
    _service,
    _snapshot,
    _technical_facts,
)

from prophex_gateway.models.prompting import PromptBuildRequest
from prophex_gateway.models.tasks import TaskCreateRequest, WorkflowConfig
from prophex_gateway.services.chart.fibonacci_readout import fibonacci_readouts_for
from prophex_gateway.services.prompt_builder.canvas_context import (
    chart_content_payloads,
    chart_context_section,
)
from prophex_gateway.services.prompt_builder.pop_normalizer import normalize_data_sources
from prophex_gateway.services.prompt_builder.prompt_builder_service import PromptBuilderService
from prophex_gateway.services.prompt_builder.sections import format_canvas_context_note

_ZH_HEADING = "=== 图表内容 ==="
_EN_HEADING = "=== CHART CONTENT ==="
_LONG_NOTE = "关键位" + ("测" * 1997)


def _render(
    chart_content: list[dict[str, Any]],
    language: str,
    fibonacci_readouts: list[dict[str, Any]] | None = None,
    geometry_readouts: list[dict[str, Any]] | None = None,
) -> str:
    result = PromptBuilderService().build(
        PromptBuildRequest(
            persona="Technical",
            output_language=cast(Literal["zh-CN", "en-US"], language),
            task=TaskCreateRequest(
                symbol="BTCUSDT", workflow=WorkflowConfig(core_steps=["technical"])
            ),
            snapshot=_snapshot(),
            technical_facts=_technical_facts(),
            deterministic_analysis=_deterministic(),
            derivatives_context=_derivatives(),
            chart_content=chart_content,
            fibonacci_readouts=fibonacci_readouts or [],
            geometry_readouts=geometry_readouts or [],
        )
    )
    return result.full_prompt


# --- 装配纯函数 ---------------------------------------------------------------


def test_chart_content_keeps_exactly_the_contract_keys(tmp_path: Path) -> None:
    stored = _create(_service(tmp_path), price="111", note="前高")

    payload = chart_content_payloads([stored])[0]

    assert set(payload) == {"asset_id", "display_label", "kind", "anchors", "note"}
    assert payload["display_label"] == "#1 horizontal_line @ 111 (前高)"
    assert payload["kind"] == "horizontal_line"
    assert payload["note"] == "前高"
    assert payload["anchors"][0]["price"] == "111"
    assert set(payload["anchors"][0]) == {"time", "price"}


def test_payload_carries_no_styling_no_visibility_and_no_recognition_fields(
    tmp_path: Path,
) -> None:
    stored = _create(_service(tmp_path), price="111")

    dumped = json.dumps(chart_content_payloads([stored]), ensure_ascii=False)

    for forbidden in (
        "style",
        "visibility_",
        "version",
        "created_at",
        "origin",
        "candidate",
        "confidence",
        "invalidation",
        "evidence",
    ):
        assert forbidden not in dumped, f"{forbidden} 不该出现在分析载荷里"


def test_every_asset_enters_the_payload_once_in_stable_order(tmp_path: Path) -> None:
    service = _service(tmp_path)
    created = [_create(service, price=str(100 + index)) for index in range(3)]

    payloads = chart_content_payloads(service.list_assets("BTCUSDT"))
    ids = [payload["asset_id"] for payload in payloads]

    assert ids == [item.asset_id for item in created]
    assert len(ids) == len(set(ids))


def test_note_is_forwarded_byte_for_byte_at_the_length_cap(tmp_path: Path) -> None:
    stored = _create(_service(tmp_path), note=_LONG_NOTE)

    payload = chart_content_payloads([stored])[0]

    assert payload["note"] == _LONG_NOTE
    assert len(payload["note"]) == 2000


def test_chart_section_carries_all_three_keys_as_given() -> None:
    """三个键恒在，缺的那一侧是空数组而不是省略。"""
    assert chart_context_section([], [], []) == {
        "chart_content": [],
        "fibonacci_readouts": [],
        "geometry_readouts": [],
    }
    assert chart_context_section([{"asset_id": "x"}], [], [])["geometry_readouts"] == []
    assert chart_context_section([], [{"asset_id": "fib"}], [])["chart_content"] == []
    assert chart_context_section([], [], [{"asset_id": "line"}])["fibonacci_readouts"] == []


# --- 进模型的文本 -------------------------------------------------------------


def test_chart_content_renders_right_after_market_facts(tmp_path: Path) -> None:
    stored = _create(_service(tmp_path), price="111", note="这是我压不动的位置")

    prompt = _render(chart_content_payloads([stored]), "zh-CN")

    assert prompt.index("=== 市场事实 ===") < prompt.index(_ZH_HEADING)
    assert prompt.index(_ZH_HEADING) < prompt.index("=== 跨周期衍生品市场背景 ===")
    assert stored.asset_id in prompt
    assert "这是我压不动的位置" in prompt
    assert "note 是用户自己的话/意图，不是系统结论" in prompt
    assert "尺度对不齐是周期层级的差异，不是缺陷" in prompt
    assert "asset_id 必须照抄原样" in prompt
    assert "- horizontal_line（1 个锚点）：" in prompt
    assert prompt.count(stored.asset_id) == 1


def test_the_section_is_always_present_and_says_when_the_chart_is_empty() -> None:
    prompt = _render([], "zh-CN")

    assert _ZH_HEADING in prompt
    assert '"chart_content": []' in prompt
    assert '"geometry_readouts": []' in prompt
    assert "chart_content 为空表示图上没有资产" in prompt
    assert "空数组表示没有可读几何，不表示图上没有这个资产" in prompt
    assert "manual_objects" not in prompt
    assert "rule_candidates" not in prompt
    assert "pattern_vs_structure" not in prompt


def test_readouts_alone_still_render_in_the_same_section() -> None:
    prompt = _render([], "zh-CN", fibonacci_readouts=[{"asset_id": "fib_orphan"}])

    assert _ZH_HEADING in prompt
    assert "fib_orphan" in prompt


def test_geometry_readouts_render_in_the_same_section() -> None:
    prompt = _render(
        [],
        "zh-CN",
        geometry_readouts=[{"asset_id": "line_orphan", "kind": "ray", "values": {}}],
    )

    assert _ZH_HEADING in prompt
    assert "line_orphan" in prompt
    assert '"geometry_readouts": [' in prompt
    assert "空数组表示没有可读几何" in prompt
    assert "谐波只给实测比例" in prompt
    assert "vertical_line、text、marker、arrow 没有几何读数" in prompt
    assert "readout_status 是 ok、partial 或 unavailable" in prompt
    assert "projected=true" in prompt
    assert "time_span_collapsed=true" in prompt


def test_english_prompt_carries_the_same_section(tmp_path: Path) -> None:
    stored = _create(_service(tmp_path), price="111")

    prompt = _render(chart_content_payloads([stored]), "en-US")

    assert _EN_HEADING in prompt
    assert stored.asset_id in prompt
    assert "difference of timeframe level, not a defect" in prompt
    assert "hand-drawn" in prompt
    assert "not a family verdict" in prompt


# --- 比例读数：派生值进同一格 -------------------------------------------


def test_a_hand_drawn_fib_s_readout_shares_the_section(tmp_path: Path) -> None:
    service = _service(tmp_path)
    layer = _fib_layer(service)
    content = chart_content_payloads(service.list_assets("BTCUSDT"))

    prompt = _render(
        content,
        "zh-CN",
        fibonacci_readouts=fibonacci_readouts_for(content, basis_price="11000"),
    )

    assert '"fibonacci_readouts": [' in prompt
    assert '"price": "11000"' in prompt
    assert '"direction": "at"' in prompt
    assert layer.asset_id in prompt
    assert "它是对那一段的算术解释，不是用户写下的判断" in prompt
    assert "带 unavailable_reason 的条目表示资产在图上但读不出" in prompt


# --- POP 归一化：白名单缺项是静默丢弃 -----------------------------------------


def test_pop_normalizer_keeps_the_chart_content_sources() -> None:
    degraded: list[str] = []

    normalized = normalize_data_sources(
        ["chart_content", "fibonacci_readouts", "geometry_readouts"],
        degraded,
    )

    assert normalized == ["chart_content", "fibonacci_readouts", "geometry_readouts"]
    assert degraded == []


def test_the_canvas_note_no_longer_names_the_pattern_table() -> None:
    for language in ("zh-CN", "en-US"):
        note = format_canvas_context_note(language)
        assert "pattern_vs_structure" not in note
        assert "recognition" not in note
