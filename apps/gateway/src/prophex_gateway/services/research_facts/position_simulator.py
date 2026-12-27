"""持仓管理确定性推演计算器（推保本/锁利、分批止盈、回调加仓 What-if）。"""

from __future__ import annotations

from dataclasses import dataclass
from decimal import ROUND_DOWN, ROUND_HALF_UP, Decimal, InvalidOperation, Overflow

from prophex_gateway.contracts.generated import (
    PositionActionKind,
    TradeDirection,
)
from prophex_gateway.localization import localize
from prophex_gateway.models.research import PositionActionSimulation
from prophex_gateway.services.infra.price_decimal import finite_decimal, plain_decimal_str

_TWO = Decimal("0.01")


@dataclass(frozen=True)
class _PositionActionState:
    realized_pnl: Decimal
    remaining_size: Decimal
    new_avg: Decimal
    max_allowed_add: Decimal | None
    notes: list[str]


def _fmt_price(value: Decimal) -> str:
    """自适应价格精度：常规价格保留至多 6 位，微价币（如 PEPE/SHIB）自动放宽至多 12 位防止均价归零。"""
    abs_val = abs(value)
    if abs_val == 0:
        return "0"
    quantum = Decimal("1E-12") if abs_val < Decimal("0.01") else Decimal("1E-6")
    try:
        quantized = value.quantize(quantum, rounding=ROUND_HALF_UP)
        if quantized == 0:
            return plain_decimal_str(value)
        return plain_decimal_str(quantized)
    except (InvalidOperation, Overflow):
        return plain_decimal_str(value)


def _fmt_money(value: Decimal) -> str:
    try:
        quantized = value.quantize(_TWO, rounding=ROUND_HALF_UP)
        if quantized == 0 and value != 0:
            return plain_decimal_str(value.quantize(Decimal("1E-6"), rounding=ROUND_HALF_UP))
        return format(quantized, "f")
    except (InvalidOperation, Overflow):
        return plain_decimal_str(value)


def _fmt_size(value: Decimal) -> str:
    try:
        quantized = value.quantize(Decimal("1E-6"), rounding=ROUND_DOWN)
        if quantized == 0 and value > 0:
            quantized = value.quantize(Decimal("1E-8"), rounding=ROUND_DOWN)
        return plain_decimal_str(quantized)
    except (InvalidOperation, Overflow):
        return plain_decimal_str(value)


def _req_pos_dec(raw: object, name: str) -> Decimal:
    dec = finite_decimal(raw)
    if dec is None or dec <= 0:
        raise ValueError(f"{name} 必须是正有限数值")
    return dec


def _opt_pos_dec(raw: object, name: str) -> Decimal | None:
    if raw is None or (isinstance(raw, str) and not raw.strip()):
        return None
    return _req_pos_dec(raw, name)


def _apply_action(
    *,
    action: PositionActionKind,
    sign: Decimal,
    language: str,
    entry: Decimal,
    size: Decimal,
    cur: Decimal,
    new_stop: Decimal,
    reduce_pct: object,
    reduce_price: object,
    add_size: object,
    add_price: object,
    capital: Decimal | None,
    max_risk: Decimal | None,
) -> _PositionActionState:
    notes: list[str] = []
    realized_pnl = Decimal("0")
    remaining_size = size
    new_avg = entry
    max_allowed_add: Decimal | None = None
    if action == "partial_take_profit":
        pct = _req_pos_dec(reduce_pct, "reduce_pct")
        if pct >= Decimal("100"):
            raise ValueError("reduce_pct 必须小于 100（全平无需剩余止损推演）")
        exec_price = _opt_pos_dec(reduce_price, "reduce_price") or cur
        closed_size = size * (pct / Decimal("100"))
        remaining_size = size - closed_size
        realized_pnl = (exec_price - entry) * sign * closed_size
        notes.append(
            localize(
                "research.facts.sim.realized",
                language,
                price=plain_decimal_str(exec_price),
                pct=plain_decimal_str(pct),
                size=_fmt_size(closed_size),
            )
        )
    elif action == "scale_in":
        exec_add_price = _opt_pos_dec(add_price, "add_price") or cur
        add_qty = _opt_pos_dec(add_size, "add_size")
        if capital is not None and max_risk is not None:
            if max_risk > Decimal("100"):
                raise ValueError("max_risk_pct 必须在 (0, 100] 之间")
            max_loss_budget = capital * (max_risk / Decimal("100"))
            existing_pnl_at_stop = (new_stop - entry) * sign * size
            add_risk_per_unit = (exec_add_price - new_stop) * sign
            if add_risk_per_unit > 0:
                rem_budget = max_loss_budget + existing_pnl_at_stop
                max_allowed_add = max(Decimal("0"), rem_budget / add_risk_per_unit)
                if add_qty is None:
                    add_qty = max_allowed_add
        if add_qty is None:
            raise ValueError(
                "scale_in 需要提供 add_size，或同时提供 account_capital 与 max_risk_pct 反推"
            )
        remaining_size = size + add_qty
        if remaining_size <= 0:
            raise ValueError("加仓后剩余仓位必须大于 0")
        new_avg = (entry * size + exec_add_price * add_qty) / remaining_size
        new_avg_str = _fmt_price(new_avg)
        notes.append(
            localize(
                "research.facts.sim.added",
                language,
                price=plain_decimal_str(exec_add_price),
                size=_fmt_size(add_qty),
                avg=new_avg_str,
            )
        )
    else:
        notes.append(
            localize(
                "research.facts.sim.moved_stop",
                language,
                stop=plain_decimal_str(new_stop),
            )
        )
    return _PositionActionState(
        realized_pnl=realized_pnl,
        remaining_size=remaining_size,
        new_avg=new_avg,
        max_allowed_add=max_allowed_add,
        notes=notes,
    )


def simulate_position_action(
    *,
    symbol: str,
    direction: TradeDirection,
    action: PositionActionKind,
    entry_price: object,
    position_size: object,
    current_price: object,
    new_stop_loss: object,
    initial_stop_loss: object = None,
    target_price: object = None,
    reduce_pct: object = None,
    reduce_price: object = None,
    add_size: object = None,
    add_price: object = None,
    account_capital: object = None,
    max_risk_pct: object = None,
    language: str = "zh-CN",
) -> PositionActionSimulation:
    """用 Decimal 精确推演持仓管理动作，绝不落单、绝不修改本地状态。"""
    entry = _req_pos_dec(entry_price, "entry_price")
    size = _req_pos_dec(position_size, "position_size")
    cur = _req_pos_dec(current_price, "current_price")
    new_stop = _req_pos_dec(new_stop_loss, "new_stop_loss")
    init_stop = _opt_pos_dec(initial_stop_loss, "initial_stop_loss")
    target = _opt_pos_dec(target_price, "target_price")
    capital = _opt_pos_dec(account_capital, "account_capital")
    max_risk = _opt_pos_dec(max_risk_pct, "max_risk_pct")

    sign = Decimal("1") if direction == "long" else Decimal("-1")

    # 原始 1R 基准（用于把锁利/剩余风险折算成 R 倍数）
    initial_r_amount: Decimal | None = None
    if init_stop is not None:
        init_risk_unit = (entry - init_stop) * sign
        if init_risk_unit > 0:
            initial_r_amount = init_risk_unit * size

    action_state = _apply_action(
        action=action,
        sign=sign,
        language=language,
        entry=entry,
        size=size,
        cur=cur,
        new_stop=new_stop,
        reduce_pct=reduce_pct,
        reduce_price=reduce_price,
        add_size=add_size,
        add_price=add_price,
        capital=capital,
        max_risk=max_risk,
    )
    realized_pnl = action_state.realized_pnl
    remaining_size = action_state.remaining_size
    new_avg = action_state.new_avg
    max_allowed_add = action_state.max_allowed_add
    notes = action_state.notes

    # 触发新止损时剩余仓位的盈亏（正数 = 已锁利，负数 = 仍暴露风险）
    locked_or_risk_pnl = (new_stop - new_avg) * sign * remaining_size
    combined_worst_pnl = realized_pnl + locked_or_risk_pnl
    stop_in_profit = locked_or_risk_pnl >= 0

    if (cur - new_stop) * sign <= 0:
        notes.append(localize("research.facts.sim.stop_crossed_warning", language))

    locked_or_risk_r: str | None = None
    if initial_r_amount is not None and initial_r_amount > 0:
        r_val = combined_worst_pnl / initial_r_amount
        locked_or_risk_r = _fmt_money(r_val)

    # 现价到目标 vs 现价到新止损的边际剩余盈亏比
    marginal_rr: str | None = None
    if target is not None:
        rem_reward = (target - cur) * sign
        rem_risk = (cur - new_stop) * sign
        if rem_reward > 0 and rem_risk > 0:
            rr_val = rem_reward / rem_risk
            marginal_rr = _fmt_money(rr_val)
            if rr_val < Decimal("1.0"):
                notes.append(
                    localize(
                        "research.facts.sim.marginal_rr",
                        language,
                        rr=marginal_rr,
                    )
                )

    risk_pct_cap: str | None = None
    if capital is not None:
        worst_loss = max(Decimal("0"), -combined_worst_pnl)
        risk_pct_cap = _fmt_money((worst_loss / capital) * Decimal("100"))

    return PositionActionSimulation(
        symbol=symbol.upper(),
        direction=direction,
        action=action,
        entry_price=plain_decimal_str(entry),
        current_price=plain_decimal_str(cur),
        position_size=_fmt_size(size),
        new_average_entry=_fmt_price(new_avg),
        remaining_size=_fmt_size(remaining_size),
        remaining_notional=_fmt_money(remaining_size * cur),
        new_stop_loss=plain_decimal_str(new_stop),
        stop_in_profit=stop_in_profit,
        realized_pnl=_fmt_money(realized_pnl),
        locked_or_at_risk_pnl=_fmt_money(locked_or_risk_pnl),
        combined_worst_case_pnl=_fmt_money(combined_worst_pnl),
        locked_or_at_risk_r=locked_or_risk_r,
        remaining_marginal_rr=marginal_rr,
        risk_pct_of_capital=risk_pct_cap,
        max_allowed_scale_in_size=_fmt_size(max_allowed_add)
        if max_allowed_add is not None
        else None,
        notes=notes,
    )
