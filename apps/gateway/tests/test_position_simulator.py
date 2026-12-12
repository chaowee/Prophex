"""持仓管理确定性推演引擎（移损保本/分批止盈/加仓均价与风险预算反推）单测。"""

from __future__ import annotations

from decimal import Decimal

import pytest

from prophex_gateway.services.research_facts.position_simulator import simulate_position_action


def test_move_stop_in_profit_locks_positive_pnl_for_long_and_short() -> None:
    res_long = simulate_position_action(
        symbol="BTCUSDT",
        direction="long",
        action="move_stop",
        entry_price="60000",
        position_size="0.5",
        current_price="66000",
        initial_stop_loss="58000",
        new_stop_loss="62000",
        target_price="72000",
        account_capital="10000",
    )
    assert res_long.stop_in_profit is True
    assert Decimal(res_long.locked_or_at_risk_pnl) == Decimal("1000")
    assert Decimal(res_long.combined_worst_case_pnl) == Decimal("1000")
    assert res_long.remaining_marginal_rr == "1.50"

    res_short = simulate_position_action(
        symbol="ETHUSDT",
        direction="short",
        action="move_stop",
        entry_price="3500",
        position_size="2",
        current_price="3100",
        initial_stop_loss="3700",
        new_stop_loss="3300",
        target_price="2800",
    )
    assert res_short.stop_in_profit is True
    assert Decimal(res_short.locked_or_at_risk_pnl) == Decimal("400")
    assert Decimal(res_short.combined_worst_case_pnl) == Decimal("400")


def test_partial_take_profit_combines_realized_and_remaining_stop_risk() -> None:
    res = simulate_position_action(
        symbol="BTCUSDT",
        direction="long",
        action="partial_take_profit",
        entry_price="60000",
        position_size="1.0",
        current_price="66000",
        initial_stop_loss="58000",
        new_stop_loss="60000",
        reduce_pct="50",
        target_price="72000",
    )
    assert Decimal(res.realized_pnl) == Decimal("3000")
    assert Decimal(res.remaining_size) == Decimal("0.5")
    assert Decimal(res.locked_or_at_risk_pnl) == Decimal("0")
    assert Decimal(res.combined_worst_case_pnl) == Decimal("3000")
    assert res.stop_in_profit is True


def test_scale_in_computes_weighted_average_and_reverse_risk_budget() -> None:
    res = simulate_position_action(
        symbol="BTCUSDT",
        direction="long",
        action="scale_in",
        entry_price="60000",
        position_size="0.5",
        current_price="64000",
        initial_stop_loss="58000",
        new_stop_loss="61000",
        add_price="64000",
        add_size="0.5",
        account_capital="20000",
        max_risk_pct="5",
    )
    assert Decimal(res.new_average_entry) == Decimal("62000")
    assert Decimal(res.remaining_size) == Decimal("1")
    # 1.0 BTC 均价 62000，止损 61000 -> 最坏亏损 -1000 USDT（占 20000 本金的 5%）
    assert Decimal(res.combined_worst_case_pnl) == Decimal("-1000")
    assert res.risk_pct_of_capital == "5.00"
    # 5% 预算 = 1000 USDT；旧仓 0.5 在 61000 止损浮盈 +500 -> 总可用预算 1500 / (64000-61000=3000) = 0.5 BTC
    assert res.max_allowed_scale_in_size is not None
    assert Decimal(res.max_allowed_scale_in_size) == Decimal("0.5")


def test_invalid_inputs_raise_clear_value_error() -> None:
    with pytest.raises(ValueError):
        simulate_position_action(
            symbol="BTCUSDT",
            direction="long",
            action="partial_take_profit",
            entry_price="60000",
            position_size="1",
            current_price="65000",
            new_stop_loss="60000",
            reduce_pct="150",
        )
