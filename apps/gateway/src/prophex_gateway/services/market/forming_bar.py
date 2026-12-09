"""主周期盘中形成中 K 线只读旁轨提取与异动检测（与已收盘主轨严格隔离）。"""

from __future__ import annotations

import math
from collections.abc import Mapping, Sequence
from datetime import datetime, timezone

from prophex_gateway._utils import safe_float
from prophex_gateway.localization import normalize_output_language
from prophex_gateway.models.technical import (
    FormingBarContext,
    FormingBarShockDirection,
    FormingBarStructureBreach,
    MarketAnalysisSnapshot,
    MarketSnapshotCandle,
    TechnicalFacts,
)
from prophex_gateway.services.infra.number_format import format_adaptive_number
from prophex_gateway.services.market.helpers import ohlc_is_usable
from prophex_gateway.services.market_store.coverage import TIMEFRAME_MS, last_closed_epoch

_SHOCK_DEVIATION_ATR = 1.8
_SHOCK_RANGE_ATR = 2.5
_SHOCK_EDGE_BREACH_ATR = 1.2
_SHOCK_EDGE_MIN_ELAPSED = 0.15


def _parse_row_timestamp(row: Mapping[str, object]) -> tuple[datetime, int] | None:
    raw_ts_ms = row.get("ts_ms")
    if isinstance(raw_ts_ms, int) and not isinstance(raw_ts_ms, bool) and raw_ts_ms > 0:
        dt = datetime.fromtimestamp(raw_ts_ms / 1000.0, tz=timezone.utc)
        return dt, raw_ts_ms
    raw_ts = row.get("ts")
    if isinstance(raw_ts, datetime):
        dt = raw_ts if raw_ts.tzinfo else raw_ts.replace(tzinfo=timezone.utc)
        return dt, int(dt.timestamp() * 1000)
    if isinstance(raw_ts, str) and raw_ts.strip():
        try:
            dt = datetime.fromisoformat(raw_ts.strip().replace("Z", "+00:00"))
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=timezone.utc)
            return dt, int(dt.timestamp() * 1000)
        except ValueError:
            return None
    return None


def _opt_str(value: object) -> str | None:
    if value is None:
        return None
    text = str(value).strip()
    return text if text else None


def extract_forming_candle_from_store_rows(
    rows: Sequence[Mapping[str, object]],
    *,
    timeframe: str,
    now_ms: int,
) -> MarketSnapshotCandle | None:
    """从本地含盘中窗口行中提取严格晚于末根已收盘边界的形成中尾根；不存在或非法则返回 None。"""
    if not rows or timeframe not in TIMEFRAME_MS:
        return None
    cutoff_ms = last_closed_epoch(now_ms, timeframe)
    tail = rows[-1]
    parsed = _parse_row_timestamp(tail)
    if parsed is None:
        return None
    dt, row_open_ms = parsed
    if row_open_ms <= cutoff_ms:
        return None
    o_str = _opt_str(tail.get("open"))
    h_str = _opt_str(tail.get("high"))
    l_str = _opt_str(tail.get("low"))
    c_str = _opt_str(tail.get("close"))
    v_str = _opt_str(tail.get("volume"))
    if not (o_str and h_str and l_str and c_str and v_str):
        return None
    if not ohlc_is_usable((o_str, h_str, l_str, c_str)):
        return None
    raw_trades = tail.get("trade_count")
    trade_count = (
        raw_trades if isinstance(raw_trades, int) and not isinstance(raw_trades, bool) else None
    )
    return MarketSnapshotCandle(
        ts=dt,
        open=o_str,
        high=h_str,
        low=l_str,
        close=c_str,
        volume=v_str,
        quote_volume=_opt_str(tail.get("quote_volume")),
        trade_count=trade_count,
        taker_buy_base_volume=_opt_str(tail.get("taker_buy_base_volume")),
        taker_buy_quote_volume=_opt_str(tail.get("taker_buy_quote_volume")),
    )


def _fmt_price_like(value: float, reference_text: str) -> str:
    decimals = 2
    if "." in reference_text:
        decimals = min(8, max(2, len(reference_text.rstrip("0").split(".", 1)[1])))
    formatted = format_adaptive_number(value, min_digits=decimals)
    return formatted if formatted is not None else reference_text


def build_forming_bar_context(
    snapshot: MarketAnalysisSnapshot,
    *,
    technical_facts: TechnicalFacts | None = None,
    now_ms: int | None = None,
    language: str = "zh-CN",
) -> FormingBarContext | None:
    """构造主周期盘中形成中 K 线只读上下文与极端异动警示。"""
    forming = snapshot.forming_bar_candle
    if forming is None or not snapshot.candles:
        return None
    open_val = safe_float(forming.open)
    high_val = safe_float(forming.high)
    low_val = safe_float(forming.low)
    close_val = safe_float(forming.close)
    if (
        open_val is None
        or high_val is None
        or low_val is None
        or close_val is None
        or open_val <= 0
        or close_val <= 0
    ):
        return None

    live_val = safe_float(snapshot.live_price)
    effective_live = live_val if live_val is not None and live_val > 0 else close_val
    live_text = (
        snapshot.live_price
        if snapshot.live_price and live_val is not None and live_val > 0
        else forming.close
    )
    eff_high = max(high_val, effective_live)
    eff_low = min(low_val, effective_live)

    open_ts = forming.ts if forming.ts.tzinfo else forming.ts.replace(tzinfo=timezone.utc)
    open_ms = int(open_ts.timestamp() * 1000)
    period_ms = TIMEFRAME_MS.get(snapshot.timeframe)
    ref_ms = (
        now_ms
        if now_ms is not None
        else (
            int(
                (
                    snapshot.live_price_at
                    if snapshot.live_price_at.tzinfo
                    else snapshot.live_price_at.replace(tzinfo=timezone.utc)
                ).timestamp()
                * 1000
            )
            if snapshot.live_price_at is not None
            else None
        )
    )
    elapsed_pct: float | None = None
    if ref_ms is not None and period_ms is not None and period_ms > 0:
        elapsed_pct = round(max(0.0, min(1.0, (ref_ms - open_ms) / period_ms)), 3)

    intrabar_change_pct = f"{(effective_live - open_val) / open_val * 100.0:+.2f}%"

    last_close = safe_float(snapshot.candles[-1].close)
    atr_val = safe_float(technical_facts.atr.value) if technical_facts is not None else None
    dev_atr: float | None = None
    range_atr: float | None = None
    if (
        atr_val is not None
        and math.isfinite(atr_val)
        and atr_val > 0
        and last_close is not None
        and last_close > 0
    ):
        dev_atr = (effective_live - last_close) / atr_val
        range_atr = (eff_high - eff_low) / atr_val

    breached_edge: FormingBarStructureBreach = "none"
    if technical_facts is not None:
        structure = technical_facts.structure_context
        res_upper = safe_float(structure.resistance_zone.upper)
        sup_lower = safe_float(structure.support_zone.lower)
        if res_upper is not None and effective_live > res_upper:
            breached_edge = "above_resistance"
        elif sup_lower is not None and effective_live < sup_lower:
            breached_edge = "below_support"

    shock_alert = False
    shock_direction: FormingBarShockDirection = "none"
    if dev_atr is not None:
        edge_shock = (
            breached_edge != "none"
            and abs(dev_atr) >= _SHOCK_EDGE_BREACH_ATR
            and (elapsed_pct is None or elapsed_pct >= _SHOCK_EDGE_MIN_ELAPSED)
        )
        if (
            abs(dev_atr) >= _SHOCK_DEVIATION_ATR
            or (range_atr is not None and range_atr >= _SHOCK_RANGE_ATR)
            or edge_shock
        ):
            shock_alert = True
            shock_direction = "bullish" if dev_atr > 0 else "bearish" if dev_atr < 0 else "none"

    shock_summary: str | None = None
    if shock_alert and dev_atr is not None:
        english = normalize_output_language(language) == "en-US"
        elapsed_txt = f"{round(elapsed_pct * 100)}%" if elapsed_pct is not None else "--"
        if english:
            dir_word = (
                "upside surge"
                if shock_direction == "bullish"
                else "downside selloff"
                if shock_direction == "bearish"
                else "wide-range swing"
            )
            edge_note = (
                "; breached closed-bar resistance"
                if breached_edge == "above_resistance"
                else "; breached closed-bar support"
                if breached_edge == "below_support"
                else ""
            )
            shock_summary = (
                f"Forming {snapshot.timeframe} bar ({elapsed_txt} elapsed) shows intrabar "
                f"{dir_word}: {intrabar_change_pct} ({dev_atr:+.2f}x ATR from last close"
                f"{edge_note}). Closed-bar structure is unchanged; treat as live regime-shift risk."
            )
        else:
            dir_word = (
                "急涨异动"
                if shock_direction == "bullish"
                else "急跌异动"
                if shock_direction == "bearish"
                else "宽幅剧烈波动"
            )
            edge_note = (
                "，且已上穿已收盘阻力上沿"
                if breached_edge == "above_resistance"
                else "，且已下破已收盘支撑下沿"
                if breached_edge == "below_support"
                else ""
            )
            shock_summary = (
                f"当前 {snapshot.timeframe} 未收盘根（已走 {elapsed_txt}）出现盘中{dir_word}："
                f"根内涨跌 {intrabar_change_pct}（相对前收盘偏离 {dev_atr:+.2f} 倍 ATR{edge_note}）；"
                "已收盘结构未改写，需按盘中突变风险复核赔率与止损。"
            )

    return FormingBarContext(
        open_time=open_ts,
        open=forming.open,
        high=_fmt_price_like(eff_high, forming.high) if eff_high > high_val else forming.high,
        low=_fmt_price_like(eff_low, forming.low) if eff_low < low_val else forming.low,
        live_price=live_text,
        volume=forming.volume,
        elapsed_pct=elapsed_pct,
        intrabar_change_pct=intrabar_change_pct,
        deviation_from_last_close_atr=f"{dev_atr:+.2f}" if dev_atr is not None else None,
        intrabar_range_atr=f"{range_atr:.2f}" if range_atr is not None else None,
        breached_structure_edge=breached_edge,
        shock_alert=shock_alert,
        shock_direction=shock_direction,
        shock_summary=shock_summary,
    )
