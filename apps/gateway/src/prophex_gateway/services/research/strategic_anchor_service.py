"""战略基线卡管理与机械自动失效守卫（防僵尸战略静默污染战术分析）。"""

from __future__ import annotations

import re
from collections.abc import Callable
from datetime import UTC, datetime
from decimal import Decimal
from typing import Protocol

from prophex_gateway.contracts.generated import (
    StrategicGuardrailStatus,
)
from prophex_gateway.localization import localize
from prophex_gateway.models.research import (
    MacroRegimeSnapshot,
    StrategicAnchorCard,
    StrategicAnchorUpdateRequest,
)
from prophex_gateway.services.infra.clock import SYSTEM_CLOCK, Clock
from prophex_gateway.services.infra.price_decimal import finite_decimal
from prophex_gateway.services.infra.storage_research import ResearchRepository

_MACRO_RULE_RE = re.compile(
    r"(?P<metric>FED_NET_LIQ|NET_LIQ|10Y\s*TIPS|TIPS|HY\s*OAS|OAS|BAMLH0A0HYM2|DFII10|T10Y2Y|US10Y|DGS10|VIXCLS|VIX)"
    r"\s*(?P<op>>=|<=|>|<)\s*(?P<val>-?\d+(?:\.\d+)?)",
    re.IGNORECASE,
)

_MACRO_METRIC_ALIASES: dict[str, str] = {
    "VIX": "VIXCLS",
    "VIXCLS": "VIXCLS",
    "OAS": "BAMLH0A0HYM2",
    "HY OAS": "BAMLH0A0HYM2",
    "HYOAS": "BAMLH0A0HYM2",
    "BAMLH0A0HYM2": "BAMLH0A0HYM2",
    "TIPS": "DFII10",
    "10Y TIPS": "DFII10",
    "10YTIPS": "DFII10",
    "DFII10": "DFII10",
    "US10Y": "DGS10",
    "DGS10": "DGS10",
    "T10Y2Y": "T10Y2Y",
    "NET_LIQ": "FED_NET_LIQ",
    "FED_NET_LIQ": "FED_NET_LIQ",
}


class AnchorMarketPriceReader(Protocol):
    def live_symbol_ticker(self, symbol: str) -> dict[str, str]: ...


class AnchorMacroReader(Protocol):
    def macro_regime(self, *, language: str = "zh-CN") -> MacroRegimeSnapshot: ...


def _price_invalidation(
    anchor: StrategicAnchorCard,
    *,
    live_price: str | None,
    language: str,
) -> tuple[StrategicGuardrailStatus, str] | None:
    cur_dec = finite_decimal(live_price)
    inv_dec = finite_decimal(anchor.invalidation_price)
    if cur_dec is not None and cur_dec > 0 and inv_dec is not None and inv_dec > 0:
        direction = anchor.invalidation_direction
        if direction is None:
            direction = (
                "below"
                if anchor.strategic_bias == "bullish"
                else ("above" if anchor.strategic_bias == "bearish" else None)
            )
        if direction == "below" and cur_dec <= inv_dec:
            return (
                "price_invalidated",
                localize(
                    "research.anchor.price.floor",
                    language,
                    price=cur_dec,
                    level=inv_dec,
                ),
            )
        if direction == "above" and cur_dec >= inv_dec:
            return (
                "price_invalidated",
                localize(
                    "research.anchor.price.ceiling",
                    language,
                    price=cur_dec,
                    level=inv_dec,
                ),
            )
    return None


def _macro_invalidation(
    anchor: StrategicAnchorCard,
    macro: MacroRegimeSnapshot | None,
    *,
    language: str,
) -> tuple[StrategicGuardrailStatus, str] | None:
    if macro is not None and anchor.invalidation_macro_rule:
        rule = anchor.invalidation_macro_rule.strip()
        if "credit_stress" in rule.lower() and macro.pressure == "credit_stress":
            return (
                "macro_invalidated",
                localize("research.anchor.macro.credit_stress", language),
            )
        for match in _MACRO_RULE_RE.finditer(rule):
            key_norm = " ".join(match.group("metric").upper().split())
            series_id = _MACRO_METRIC_ALIASES.get(key_norm, key_norm)
            op = match.group("op")
            threshold = Decimal(match.group("val"))
            metric = next((m for m in macro.metrics if m.series_id == series_id), None)
            actual = finite_decimal(metric.value) if metric is not None else None
            if actual is not None:
                triggered = (
                    (op == ">=" and actual >= threshold)
                    or (op == ">" and actual > threshold)
                    or (op == "<=" and actual <= threshold)
                    or (op == "<" and actual < threshold)
                )
                if triggered:
                    metric_display = localize(
                        f"research.anchor.metric_display.{series_id}",
                        language,
                        fallback=series_id,
                    )
                    return (
                        "macro_invalidated",
                        localize(
                            "research.anchor.macro.rule_breached",
                            language,
                            metric=metric_display,
                            actual=actual,
                            op=op,
                            threshold=threshold,
                        ),
                    )
    return None


def evaluate_anchor_guardrail(
    anchor: StrategicAnchorCard,
    *,
    live_price: str | None,
    macro: MacroRegimeSnapshot | None,
    now: datetime,
    language: str = "zh-CN",
) -> tuple[StrategicGuardrailStatus, str | None]:
    """确定性检验战略基线卡的 3 条机械红线（有效期 / 价格证伪位 / 宏观阈值）。"""
    if not anchor.is_active:
        status = anchor.guardrail_status if anchor.guardrail_status != "active" else "inactive"
        return status, anchor.guardrail_reason

    now_utc = now.astimezone(UTC)
    if anchor.expires_at is not None and now_utc >= anchor.expires_at.astimezone(UTC):
        stamp = anchor.expires_at.astimezone(UTC).strftime("%Y-%m-%d %H:%M UTC")
        return (
            "expired",
            localize("research.anchor.expired", language, stamp=stamp),
        )

    price_result = _price_invalidation(anchor, live_price=live_price, language=language)
    if price_result is not None:
        return price_result
    macro_result = _macro_invalidation(anchor, macro, language=language)
    if macro_result is not None:
        return macro_result
    return "active", None


class StrategicAnchorService:
    """战略基线卡读写、微调、生效切换与读取时实时失效守卫。"""

    def __init__(
        self,
        repository: ResearchRepository,
        *,
        market_reader: AnchorMarketPriceReader,
        macro_reader: AnchorMacroReader | None = None,
        now_fn: Callable[[], datetime] | None = None,
        clock: Clock = SYSTEM_CLOCK,
    ) -> None:
        self._repo = repository
        self._market = market_reader
        self._macro = macro_reader
        self._now_fn = now_fn or clock.now

    def _live_price_for(self, symbol: str | None) -> str | None:
        target = symbol or "BTCUSDT"
        return self._market.live_symbol_ticker(target).get("price")

    def _check_and_persist(
        self,
        anchor: StrategicAnchorCard,
        *,
        macro: MacroRegimeSnapshot | None = None,
        language: str = "zh-CN",
    ) -> StrategicAnchorCard:
        if not anchor.is_active:
            return anchor
        now = self._now_fn().astimezone(UTC)
        already_expired = anchor.expires_at is not None and now >= anchor.expires_at.astimezone(UTC)
        live = (
            self._live_price_for(anchor.symbol)
            if not already_expired and anchor.invalidation_price
            else None
        )
        eff_macro = (
            macro
            if macro is not None
            else (
                self._macro.macro_regime(language=language)
                if not already_expired
                and anchor.invalidation_macro_rule
                and self._macro is not None
                else None
            )
        )
        new_status, reason = evaluate_anchor_guardrail(
            anchor, live_price=live, macro=eff_macro, now=now, language=language
        )
        if new_status == "active":
            if anchor.guardrail_status != "active" or anchor.guardrail_reason is not None:
                updated = anchor.model_copy(
                    update={
                        "guardrail_status": "active",
                        "guardrail_reason": None,
                        "updated_at": now,
                    }
                )
                self._repo.save_anchor(updated)
                return updated
            return anchor

        # 触发机械红线：自动停用并落库，防止后续分析继续读到僵尸战略。
        disabled = anchor.model_copy(
            update={
                "is_active": False,
                "guardrail_status": new_status,
                "guardrail_reason": reason,
                "updated_at": now,
            }
        )
        self._repo.save_anchor(disabled)
        return disabled

    def get_effective_anchor(
        self,
        symbol: str | None = None,
        *,
        macro: MacroRegimeSnapshot | None = None,
        language: str = "zh-CN",
    ) -> tuple[StrategicAnchorCard | None, StrategicAnchorCard | None]:
        """返回 `(当前仍有效的战略基线卡, 若刚触线停用则返回该失效卡)`。

        优先匹配该标的专属生效卡，其次回退到全局生效卡（`symbol=None`）。
        """
        candidates = self._repo.list_active_anchors(symbol=symbol)
        first_tripped: StrategicAnchorCard | None = None
        for card in candidates:
            checked = self._check_and_persist(card, macro=macro, language=language)
            if checked.is_active and checked.guardrail_status == "active":
                return checked, first_tripped
            if first_tripped is None:
                first_tripped = checked
        return None, first_tripped

    def list_active_anchors(
        self, *, symbol: str | None = None, language: str = "zh-CN"
    ) -> list[StrategicAnchorCard]:
        raw = self._repo.list_active_anchors(symbol=symbol)
        checked = [self._check_and_persist(item, language=language) for item in raw]
        return [item for item in checked if item.is_active]

    def update_anchor(
        self,
        anchor_id: str,
        patch: StrategicAnchorUpdateRequest,
        *,
        language: str = "zh-CN",
    ) -> StrategicAnchorCard:
        existing = self._repo.get_anchor(anchor_id)
        if existing is None:
            raise KeyError(anchor_id)
        now = self._now_fn().astimezone(UTC)
        updates: dict[str, object] = {"updated_at": now}
        clearable_fields = frozenset(
            {
                "invalidation_price",
                "invalidation_direction",
                "invalidation_macro_rule",
                "expires_at",
            }
        )
        for field_name in (
            "title",
            "strategic_bias",
            "thesis",
            "key_zones",
            "invalidation_price",
            "invalidation_direction",
            "invalidation_macro_rule",
            "invalidation_summary",
            "expires_at",
            "is_active",
        ):
            val = getattr(patch, field_name)
            if val is not None or (
                field_name in clearable_fields and field_name in patch.model_fields_set
            ):
                updates[field_name] = val

        candidate = existing.model_copy(update=updates)
        if candidate.is_active:
            already_expired = (
                candidate.expires_at is not None and now >= candidate.expires_at.astimezone(UTC)
            )
            live = (
                self._live_price_for(candidate.symbol)
                if not already_expired and candidate.invalidation_price
                else None
            )
            macro = (
                self._macro.macro_regime(language=language)
                if not already_expired
                and candidate.invalidation_macro_rule
                and self._macro is not None
                else None
            )
            g_status, g_reason = evaluate_anchor_guardrail(
                candidate, live_price=live, macro=macro, now=now, language=language
            )
            if g_status != "active":
                candidate = candidate.model_copy(
                    update={
                        "is_active": False,
                        "guardrail_status": g_status,
                        "guardrail_reason": g_reason,
                    }
                )
            else:
                candidate = candidate.model_copy(
                    update={"guardrail_status": "active", "guardrail_reason": None}
                )
        else:
            candidate = candidate.model_copy(
                update={"guardrail_status": "inactive", "guardrail_reason": None}
            )
        self._repo.save_anchor(candidate, deactivate_peers=candidate.is_active)
        return candidate
