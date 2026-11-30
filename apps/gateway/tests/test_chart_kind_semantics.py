"""手画工具语义表的契约：19 个 kind 全覆盖、双语、锚点数不另抄一份。"""

from __future__ import annotations

from prophex_gateway.models.chart_objects import REQUIRED_ASSET_ANCHOR_COUNTS
from prophex_gateway.services.chart.chart_kind_semantics import (
    CHART_KIND_SEMANTICS,
    render_kind_semantics,
)
from prophex_gateway.services.geometry_readout import READOUT_KINDS, TIME_BASED_KINDS


def test_every_drawable_kind_has_a_semantic_entry() -> None:
    assert set(CHART_KIND_SEMANTICS) == set(REQUIRED_ASSET_ANCHOR_COUNTS)
    assert set(READOUT_KINDS) <= set(CHART_KIND_SEMANTICS)
    for kind, entry in CHART_KIND_SEMANTICS.items():
        assert entry["en"].strip(), kind
        assert entry["zh"].strip(), kind
        assert "domain=" in entry["en"], kind
        assert "domain=" in entry["zh"], kind


def test_harmonic_semantics_explain_null_bullish_and_zero_denominator() -> None:
    entry = CHART_KIND_SEMANTICS["harmonic"]

    assert "bullish" in entry["en"] and "bullish" in entry["zh"]
    assert "denominator" in entry["en"]
    assert "分母" in entry["zh"]


def test_the_readout_boundary_is_explicit() -> None:
    """新增 kind 必须显式决定进不进 geometry_readouts；斐波那契仍住兄弟块。"""
    assert set(READOUT_KINDS) == {
        "horizontal_line",
        "trend_line",
        "ray",
        "parallel_channel",
        "anchored_vwap",
        "rectangle",
        "measure",
        "risk_reward",
        "harmonic",
        "pattern_outline",
        "gann_fan",
        "fibonacci_fan",
        "elliott_impulse",
        "elliott_correction",
    }
    assert set(REQUIRED_ASSET_ANCHOR_COUNTS) - set(READOUT_KINDS) == {
        "fibonacci_retracement",
        "fibonacci_extension",
        "vertical_line",
        "text",
        "arrow",
        "marker",
    }
    assert READOUT_KINDS[0] == "horizontal_line"
    assert READOUT_KINDS[-1] == "elliott_correction"


def test_the_time_based_boundary_is_explicit() -> None:
    """未来锚点投影与同 bar 时间空间只对时间型读数开放；价格型只读 price。"""
    assert TIME_BASED_KINDS == {
        "trend_line",
        "ray",
        "parallel_channel",
        "anchored_vwap",
        "pattern_outline",
        "gann_fan",
        "fibonacci_fan",
        "measure",
    }
    assert set(READOUT_KINDS) - TIME_BASED_KINDS == {
        "horizontal_line",
        "rectangle",
        "risk_reward",
        "harmonic",
        "elliott_impulse",
        "elliott_correction",
    }


def test_rendering_uses_the_shared_anchor_counts_and_stable_order() -> None:
    lines = render_kind_semantics(
        ["parallel_channel", "horizontal_line", "horizontal_line", "unknown"],
        "zh-CN",
    )

    assert len(lines) == 2
    assert lines[0].startswith("- horizontal_line（1 个锚点）：")
    assert lines[1].startswith("- parallel_channel（3 个锚点）：")
    assert "unknown" not in "\n".join(lines)


def test_english_and_chinese_are_both_renderable() -> None:
    english = render_kind_semantics(["ray"], "en-US")
    chinese = render_kind_semantics(["ray"], "zh-CN")

    assert english[0].startswith("- ray (2 anchors): ")
    assert chinese[0].startswith("- ray（2 个锚点）：")
    assert "extends forward" in english[0]
    assert "向前延长" in chinese[0]


def test_all_kinds_can_be_rendered_in_the_declared_order() -> None:
    lines = render_kind_semantics(CHART_KIND_SEMANTICS, "en-US")

    assert len(lines) == len(REQUIRED_ASSET_ANCHOR_COUNTS)
    assert lines[0].startswith("- horizontal_line ")
    assert lines[-1].startswith("- elliott_correction ")
