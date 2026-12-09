"""客观背景层的提示词注解：按周期的 POC/VAH/VAL + 九条末根信号。"""

from __future__ import annotations

from prophex_gateway.localization import normalize_output_language


def format_backgrounds_line(background_count: int, lang: str) -> str:
    """按周期背景：主周期与参考周期各一条，不跨档冒充。"""
    if normalize_output_language(lang) == "en-US":
        if background_count == 0:
            return (
                "backgrounds is empty this run: the objective backgrounds could not be computed. "
                "That is a data gap, not evidence that no value area or signal exists."
            )
        return (
            "backgrounds lists one objective block per timeframe: POC/VAH/VAL plus all nine "
            "last-closed-bar candle signals. Each block belongs only to its own timeframe; roles "
            "mark analysis_main or analysis_reference, and a timeframe appears once even when it "
            "has both roles. These are objective facts, not candidates and "
            "not conclusions: never treat one timeframe's level as another timeframe's, never ask "
            "the user to accept or ignore a background, and never infer a direction where a "
            "signal's direction is 'none'."
        )
    if background_count == 0:
        return "backgrounds 这次是空表：按周期的客观背景算不出来。那是数据缺口，不表示价值区或信号不存在。"
    return (
        "backgrounds 按周期各列一条：POC/VAH/VAL + 九条末根已收盘 K 线信号的**全部**布尔读数。"
        "每条只属于它自己的 timeframe；roles 标明 analysis_main 或 analysis_reference，"
        "同一周期多角色时只出现一次。它们是客观事实，不是候选、不是结论："
        "不得把一档的位当成另一档的位，不得请用户去接受或忽略任何一条，也不得在 direction 为 "
        "none 时自行解释方向。"
    )
