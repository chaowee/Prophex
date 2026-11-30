"""三个"判据在短历史或小价格上永远取不到"的边界。

这三条都不是算错一位小数，而是**某个结论结构上不可能出现**：

- `_price_vs_average` 的容差是绝对值 1e-4，在 1e-5 报价的合约上比价格本身还大 ⇒
  `above`/`below` 永远拿不到，`trend_bias` 恒 neutral；
- `_structure_context` 的"前高"在不足 21 根时把末根自己算进去，而 `close > high` 不可能 ⇒
  短历史上 `breakout_attempt` 永不出现，文案却仍写"近20根K线高点"；
- `_atr` 的首值固定除以 period，恰好 period 根时只有 period-1 个可用项 ⇒ 系统性偏低 1/period，
  而 `compression` 的判据正读它。
"""

from __future__ import annotations

from prophex_gateway.services.technical.indicators import _atr
from prophex_gateway.services.technical.technical_analysis_service import TechnicalAnalysisService


def test_a_micro_cap_contract_can_still_be_above_or_below_its_ema() -> None:
    price, ema = 0.00001, 0.000005

    assert TechnicalAnalysisService._price_vs_average(price, ema) == "above"


def test_an_ordinary_price_still_reads_equal_as_at() -> None:
    # 反方向：按比例之后"正好相等"仍然要给 at，否则 `spread_pct` 那一路会拿零去除。
    assert TechnicalAnalysisService._price_vs_average(65000.0, 65000.0) == "at"
    assert TechnicalAnalysisService._price_vs_average(65001.0, 65000.0) == "above"


def test_a_breakout_is_reachable_on_a_short_history() -> None:
    # 19 根的前高是 28，末根收 28.5（高 29）：按"除末根之外"的前高就是突破。
    highs = [float(10 + index) for index in range(19)] + [29.0]
    lows = [value - 2.0 for value in highs]
    closes = [value - 1.0 for value in highs[:-1]] + [28.5]

    context = TechnicalAnalysisService._structure_context(highs, lows, closes, [None])

    assert context.state_code == "breakout_attempt"
    assert "28" in context.state or "突破" in context.state


def test_a_single_bar_history_claims_no_breakout() -> None:
    # 只有一根时"前高"不能拿别处的数，也不该宣布突破。
    context = TechnicalAnalysisService._structure_context([10.0], [9.0], [9.5], [None])

    assert context.state_code != "breakout_attempt"


def test_the_first_atr_average_uses_the_ranges_that_exist() -> None:
    bars = 14
    highs = [102.0] * bars
    lows = [98.0] * bars
    closes = [100.0] * bars

    # 每根的真实波幅都是 4.0：第一值就该是 4.0，而不是被 period 摊薄的 3.714…。
    assert _atr(highs, lows, closes, period=bars)[bars - 1] == 4.0
    # 多一根之后仍然一致（判据不能只在边界上成立）。
    assert _atr(highs + [102.0], lows + [98.0], closes + [100.0], period=bars)[bars] == 4.0
