"""`normalize_analysis` 的取值契约：置信度只在 0–1 之内才算数，越界一律折成 0.0 并记原因。

为什么单独钉这一条（此前 `normalize_analysis` **零测试**）：
`PersonaPopAnalysis.confidence` 的声明只是 `float`，**不带 `ge` / `le`** —— 区间判据只活在这个
normalizer 里。而界面拿它乘 100 显示（`PersonaView.confidence` → 工作台报告栏那格
`Math.round(view.confidence * 100)%`）：模型回一个百分比风格的 `85` 时，没有这道判据就会在界面上
印成 8500%，而"结果降级"那一格也不会亮（`invalid_confidence` 正是点亮它的东西）。
所以这里钉的是**边界本身**，不是"函数写得对"。
"""

from __future__ import annotations

from typing import Any

from prophex_gateway.services.prompt_builder.pop_normalizer import normalize_analysis


def _analyze(payload: dict[str, Any]) -> tuple[str, float, list[str]]:
    reasons: list[str] = []
    analysis = normalize_analysis(payload, reasons)
    return analysis.direction, analysis.confidence, reasons


def test_a_percent_style_confidence_is_folded_and_said_so() -> None:
    """0–1 之外的数（模型爱写的百分比风格）不许原样通过：它会在界面变成 8500%。"""
    direction, confidence, reasons = _analyze({"direction": "long", "confidence": 85})

    assert confidence == 0.0
    assert "invalid_confidence" in reasons, "折成 0 是判定，不是修数——不记原因就是瞒着降级这件事"
    assert direction == "long", "置信度不合格不该顺带改掉方向（两格各有各的判据）"


def test_a_non_numeric_confidence_is_folded_too() -> None:
    """ "high" 这种词面答案不是"没读到"，也不是置信度：折成 0.0 并记原因。"""
    _, confidence, reasons = _analyze({"direction": "short", "confidence": "high"})

    assert confidence == 0.0
    assert "invalid_confidence" in reasons


def test_the_valid_range_is_passed_through_untouched() -> None:
    """反方向对照：合法值必须**原样**通过，否则上面两条靠"什么都折成 0"就能变绿。

    两端各取一次——判据写的是 `0.0 <= x <= 1.0`（含端点），写成 `< 1.0` 就会把满置信度判成非法。
    """
    for value, expected in [(0.42, 0.42), (0.0, 0.0), (1.0, 1.0)]:
        _, confidence, reasons = _analyze({"direction": "neutral", "confidence": value})

        assert confidence == expected
        assert "invalid_confidence" not in reasons


def test_an_unknown_direction_becomes_neutral_and_says_so() -> None:
    """同一函数的另一半：认不出的方向折成 `neutral`，但**必须**留下 `invalid_direction`。

    没有那条原因，"模型判了中性"与"模型根本没判"在下游就分不开了（界面靠 `degraded_labels`
    点亮「结果降级」，AGENTS §2 的那一族）。
    """
    direction, confidence, reasons = _analyze({"direction": "buy", "confidence": 0.6})

    assert direction == "neutral"
    assert confidence == 0.6, "方向不合格不该连置信度一起吞掉"
    assert "invalid_direction" in reasons
