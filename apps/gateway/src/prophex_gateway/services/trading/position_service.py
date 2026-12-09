from __future__ import annotations

import re
from decimal import ROUND_DOWN, Decimal, InvalidOperation
from typing import cast

from prophex_gateway.localization import format_position_summary, normalize_output_language
from prophex_gateway.models.reports import TRADE_SIDES, PositionResult, TradeBias
from prophex_gateway.services.deterministic.constants import MIN_PLAN_RR
from prophex_gateway.services.infra.price_decimal import plain_decimal_str

# 用正则提取数字部分，避免脆弱的链式 replace 误伤包含货币名的值
_NUMERIC_PATTERN = re.compile(r"^[+-]?(?:\d+(?:\.\d+)?|\.\d+)$")


class PositionService:
    def estimate(
        self,
        *,
        symbol: str,
        price: str,
        direction: str,
        account_capital: str | None,
        risk_per_trade: str | None,
        entry_price_hint: str | None,
        stop_loss_hint: str | None,
        target_price_hint: str | None = None,
        min_rr: str = str(MIN_PLAN_RR),
        output_language: str = "zh-CN",
    ) -> PositionResult | None:
        if account_capital is None or risk_per_trade is None:
            return None
        try:
            capital = self._to_decimal(account_capital)
            risk = self._normalize_percent(risk_per_trade)
            basis_price = self._to_decimal(entry_price_hint or price)
            stop_price = (
                self._to_decimal(stop_loss_hint)
                if stop_loss_hint is not None and stop_loss_hint.strip()
                else None
            )
            target_price = self._to_decimal(target_price_hint) if target_price_hint else None
            min_rr_decimal = self._to_decimal(min_rr)
        except InvalidOperation:
            return None
        if capital <= 0 or risk <= 0 or basis_price <= 0:
            return None

        direction_bias = cast(
            TradeBias,
            direction if direction in TRADE_SIDES else "neutral",
        )
        max_loss_amount = capital * risk
        if direction_bias == "neutral":
            return self._watch_only_result(
                symbol=symbol,
                direction=direction,
                entry_price_hint=entry_price_hint,
                stop_loss_hint=stop_loss_hint,
                target_price_hint=target_price_hint,
                account_capital=self._fmt(capital),
                risk_per_trade=risk_per_trade,
                max_loss_amount=self._fmt(max_loss_amount),
                reason="no directional bias",
                output_language=output_language,
            )
        if stop_price is None or stop_price <= Decimal("0"):
            return self._watch_only_result(
                symbol=symbol,
                direction=direction,
                entry_price_hint=entry_price_hint,
                stop_loss_hint=stop_loss_hint,
                target_price_hint=target_price_hint,
                account_capital=self._fmt(capital),
                risk_per_trade=risk_per_trade,
                max_loss_amount=self._fmt(max_loss_amount),
                reason="invalid stop distance",
                output_language=output_language,
            )
        price_gap = abs(basis_price - stop_price)
        if price_gap <= Decimal("0"):
            return self._watch_only_result(
                symbol=symbol,
                direction=direction,
                entry_price_hint=entry_price_hint,
                stop_loss_hint=stop_loss_hint,
                target_price_hint=target_price_hint,
                account_capital=self._fmt(capital),
                risk_per_trade=risk_per_trade,
                max_loss_amount=self._fmt(max_loss_amount),
                reason="invalid stop distance",
                output_language=output_language,
            )
        # 距离与回报都取 `abs`，所以"价位与方向矛盾"必须显式判——算术不会替你判：
        # 多头把止损摆在入场价之上、或把 target 填在入场价之下，`abs` 会把它算成一个
        # 合格的盈亏比，界面就把一笔按方向必亏的单子摆成机会。neutral 没有方向可判，保持不判。
        long_side_ok = stop_price < basis_price and (
            target_price is None or target_price > basis_price
        )
        short_side_ok = stop_price > basis_price and (
            target_price is None or target_price < basis_price
        )
        if not (long_side_ok if direction_bias == "long" else short_side_ok):
            return self._watch_only_result(
                symbol=symbol,
                direction=direction,
                entry_price_hint=entry_price_hint,
                stop_loss_hint=stop_loss_hint,
                target_price_hint=target_price_hint,
                account_capital=self._fmt(capital),
                risk_per_trade=risk_per_trade,
                max_loss_amount=self._fmt(max_loss_amount),
                reason="stop/target on the wrong side of entry",
                output_language=output_language,
                risk_per_unit=self._fmt_price_gap(price_gap),
            )
        rr = None
        if target_price is not None:
            reward = abs(target_price - basis_price)
            rr = reward / price_gap if price_gap > 0 else None
            if rr is not None and rr < min_rr_decimal:
                return self._watch_only_result(
                    symbol=symbol,
                    direction=direction,
                    entry_price_hint=entry_price_hint,
                    stop_loss_hint=stop_loss_hint,
                    target_price_hint=target_price_hint,
                    account_capital=self._fmt(capital),
                    risk_per_trade=risk_per_trade,
                    max_loss_amount=self._fmt(max_loss_amount),
                    reason=f"RR below {min_rr}",
                    output_language=output_language,
                    risk_per_unit=self._fmt_price_gap(price_gap),
                    rr=self._fmt(rr),
                )
        raw_size = max_loss_amount / price_gap
        suggested_size = self._quantize_size_down(raw_size)
        if suggested_size <= Decimal("0"):
            return self._watch_only_result(
                symbol=symbol,
                direction=direction,
                entry_price_hint=entry_price_hint,
                stop_loss_hint=stop_loss_hint,
                target_price_hint=target_price_hint,
                account_capital=self._fmt(capital),
                risk_per_trade=risk_per_trade,
                max_loss_amount=self._fmt(max_loss_amount),
                reason="position size rounds down to zero",
                output_language=output_language,
                risk_per_unit=self._fmt_price_gap(price_gap),
                rr=self._fmt(rr) if rr is not None else None,
            )
        suggested_notional = suggested_size * basis_price
        size_str = format(suggested_size.normalize(), "f")
        return PositionResult(
            bias=direction_bias,
            entry_price_hint=entry_price_hint,
            stop_loss_hint=stop_loss_hint,
            target_price_hint=target_price_hint,
            risk_per_unit=self._fmt_price_gap(price_gap),
            rr=self._fmt(rr) if rr is not None else None,
            watch_only_reason=None,
            account_capital=self._fmt(capital),
            risk_per_trade=risk_per_trade,
            max_loss_amount=self._fmt(max_loss_amount),
            suggested_notional=self._fmt(suggested_notional),
            suggested_size=size_str,
            summary=format_position_summary(
                symbol=symbol,
                direction=direction_bias,
                account_capital=self._fmt(capital),
                risk_per_trade=risk_per_trade,
                suggested_notional=self._fmt(suggested_notional),
                language=output_language,
            ),
        )

    def _watch_only_result(
        self,
        *,
        symbol: str,
        direction: str,
        entry_price_hint: str | None,
        stop_loss_hint: str | None,
        target_price_hint: str | None,
        account_capital: str,
        risk_per_trade: str,
        max_loss_amount: str,
        reason: str,
        output_language: str,
        risk_per_unit: str | None = None,
        rr: str | None = None,
    ) -> PositionResult:
        direction_bias = cast(
            TradeBias,
            direction if direction in TRADE_SIDES else "neutral",
        )
        direction_zh = {"long": "做多", "short": "做空", "neutral": "观望"}.get(
            direction_bias, direction_bias
        )
        reason_zh_map = {
            "no directional bias": "无方向偏向",
            "invalid stop distance": "止损距离无效",
            "stop/target on the wrong side of entry": "止损或目标位于入场价错误一侧",
            "position size rounds down to zero": "折算数量不足最小精度",
        }
        reason_zh = reason_zh_map.get(reason, reason)
        if reason.startswith("RR below "):
            reason_zh = f"盈亏比低于 {reason.removeprefix('RR below ')}"
        summary = (
            f"{symbol} {direction_bias} watch-only: {reason}."
            if normalize_output_language(output_language) == "en-US"
            else f"{symbol} {direction_zh}仅观察：{reason_zh}。"
        )
        return PositionResult(
            bias=direction_bias,
            entry_price_hint=entry_price_hint,
            stop_loss_hint=stop_loss_hint,
            target_price_hint=target_price_hint,
            risk_per_unit=risk_per_unit,
            rr=rr,
            watch_only_reason=reason,
            account_capital=account_capital,
            risk_per_trade=risk_per_trade,
            max_loss_amount=max_loss_amount,
            suggested_notional="0",
            suggested_size="0",
            summary=summary,
        )

    @staticmethod
    def _to_decimal(value: str) -> Decimal:
        # 用正则提取数字部分，避免脆弱的链式 replace 误伤包含货币名的值
        normalized = value.strip().replace(",", "")
        if not _NUMERIC_PATTERN.fullmatch(normalized):
            raise InvalidOperation("value must be a strict decimal")
        return Decimal(normalized)

    @staticmethod
    def _normalize_percent(value: str) -> Decimal:
        risk = PositionService._to_decimal(value)
        if risk <= 0 or risk > Decimal("100"):
            raise InvalidOperation("risk must be between zero and 100 percent")
        return risk / Decimal("100")

    @staticmethod
    def _quantize_size_down(value: Decimal) -> Decimal:
        """仓位数量保守向下截断（1E-6 步进，极小仓位退至 1E-8），绝不向上进位突破单笔最大风险。"""
        quantized = value.quantize(Decimal("1E-6"), rounding=ROUND_DOWN)
        if quantized == 0 and value > 0:
            quantized = value.quantize(Decimal("1E-8"), rounding=ROUND_DOWN)
        return quantized

    @staticmethod
    def _fmt_price_gap(value: Decimal) -> str:
        return plain_decimal_str(value.normalize())

    @staticmethod
    def _fmt(value: Decimal) -> str:
        quantized = value.quantize(Decimal("0.01"))
        if quantized == 0 and value != 0:
            # `"0"` 是 `_watch_only_result` 表示"没有仓位"的那个串。一个确实算出来、只是小到
            # 两位小数装不下的仓位不能借用它——同一个串不能同时说"有，很小"和"没有"。
            # 只在这种情况下放宽精度，其余金额的两位小数显示不变。
            quantized = value.quantize(Decimal("1E-8"))
        return format(quantized.normalize(), "f")
