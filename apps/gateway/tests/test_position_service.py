from __future__ import annotations

import pytest

from prophex_gateway.models.tasks import PositionInputs
from prophex_gateway.services.trading.position_service import PositionService


def test_position_risk_input_uses_percent_semantics() -> None:
    result = PositionService().estimate(
        symbol="BTCUSDT",
        price="100",
        direction="long",
        account_capital="1,000",
        risk_per_trade="1",
        entry_price_hint="100",
        stop_loss_hint="90",
    )

    assert result is not None
    assert result.max_loss_amount == "10"
    assert result.suggested_size == "1"


@pytest.mark.parametrize("capital", ["abc100", "0", "-1"])
def test_position_inputs_reject_non_numeric_or_non_positive_capital(capital: str) -> None:
    with pytest.raises(ValueError):
        PositionInputs(account_capital=capital)


def test_position_service_refuses_an_invalid_risk_instead_of_sizing_it() -> None:
    result = PositionService().estimate(
        symbol="BTCUSDT",
        price="100",
        direction="long",
        account_capital="1000",
        risk_per_trade="101",
        entry_price_hint="100",
        stop_loss_hint="90",
    )

    assert result is None


def test_a_long_target_below_entry_is_not_scored_as_an_actionable_plan() -> None:
    """`reward` 与 `price_gap` 都取 `abs`，所以方向矛盾的价位不会自己露馅。

    多头把 target 填在入场价之下，按 `abs` 是 2000 的"回报"对 1000 的风险 = 2:1 合格；
    按方向则是一笔必亏的单子。它必须被报成 watch-only，而不是摆成机会。
    """
    result = PositionService().estimate(
        symbol="BTCUSDT",
        price="65000",
        direction="long",
        account_capital="1000",
        risk_per_trade="1",
        entry_price_hint="65000",
        stop_loss_hint="64000",
        target_price_hint="63000",
    )

    assert result is not None
    assert result.watch_only_reason == "stop/target on the wrong side of entry"
    assert result.rr is None
    assert result.suggested_size == "0"


def test_a_long_stop_above_entry_is_watch_only_too() -> None:
    result = PositionService().estimate(
        symbol="BTCUSDT",
        price="65000",
        direction="long",
        account_capital="1000",
        risk_per_trade="1",
        entry_price_hint="65000",
        stop_loss_hint="66000",
    )

    assert result is not None
    assert result.watch_only_reason == "stop/target on the wrong side of entry"


def test_a_direction_consistent_short_stays_actionable() -> None:
    """反方向钉住：判据不能只是一路报"不成立"，否则这条守卫只是把仓位模块关掉。"""
    result = PositionService().estimate(
        symbol="BTCUSDT",
        price="65000",
        direction="short",
        account_capital="1000",
        risk_per_trade="1",
        entry_price_hint="65000",
        stop_loss_hint="66000",
        target_price_hint="62000",
    )

    assert result is not None
    assert result.watch_only_reason is None
    assert result.bias == "short"
    assert result.rr == "3"


def test_a_nonzero_size_is_never_printed_as_the_watch_only_zero() -> None:
    """两位小数把小仓位印成 `"0"`，而 `"0"` 正是 watch-only 行表示"没有仓位"的串。"""
    result = PositionService().estimate(
        symbol="BTCUSDT",
        price="65000",
        direction="long",
        account_capital="100",
        risk_per_trade="0.5",
        entry_price_hint="65000",
        stop_loss_hint="64675",
    )

    assert result is not None
    assert result.watch_only_reason is None
    assert result.suggested_size != "0"
    assert float(result.suggested_size) > 0

    only = PositionService().estimate(
        symbol="BTCUSDT",
        price="65000",
        direction="long",
        account_capital="100",
        risk_per_trade="0.5",
        entry_price_hint="65000",
        stop_loss_hint="65000",
    )

    assert only is not None
    assert only.watch_only_reason == "invalid stop distance"
    assert only.suggested_size == "0", "哨兵那一格的含义是「没有仓位」，不能被别的形状共用"


def test_position_service_never_substitutes_price_for_missing_stop_or_sizes_neutral() -> None:
    missing_stop = PositionService().estimate(
        symbol="BTCUSDT",
        price="66000",
        direction="long",
        account_capital="1000",
        risk_per_trade="1",
        entry_price_hint="65000",
        stop_loss_hint=None,
    )
    assert missing_stop is not None
    assert missing_stop.watch_only_reason == "invalid stop distance"
    assert missing_stop.suggested_size == "0"

    neutral = PositionService().estimate(
        symbol="BTCUSDT",
        price="65000",
        direction="neutral",
        account_capital="1000",
        risk_per_trade="1",
        entry_price_hint="65000",
        stop_loss_hint="64000",
    )
    assert neutral is not None
    assert neutral.watch_only_reason == "no directional bias"
    assert neutral.suggested_size == "0"


def test_position_size_rounds_conservatively_down_without_inflating_risk() -> None:
    result = PositionService().estimate(
        symbol="BTCUSDT",
        price="65000",
        direction="long",
        account_capital="1000",
        risk_per_trade="1",
        entry_price_hint="65000",
        stop_loss_hint="63039.22",
    )
    assert result is not None
    assert result.watch_only_reason is None
    # 10 / 1960.78 ≈ 0.00510001 -> 保守向下截断为 0.0051，绝不能按 0.01 向上四舍五入成 0.01（风险翻倍）
    assert float(result.suggested_size) <= 10.0 / (65000.0 - 63039.22)
    assert result.suggested_size == "0.0051"
