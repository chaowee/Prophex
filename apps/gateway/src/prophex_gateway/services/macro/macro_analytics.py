"""宏观序列规格定义、无状态收益率相关性计算与宏观体制/风压分类器。"""

from __future__ import annotations

import math
from collections.abc import Mapping, Sequence
from datetime import UTC, date, datetime
from typing import Final

from prophex_gateway.models.research import (
    CrossAssetCorrelationItem,
    MacroMetricReading,
    MacroPressureLabel,
    MacroRegimeLabel,
)

FRED_SERIES_SPECS: Final[tuple[tuple[str, str, str, str], ...]] = (
    ("DGS10", "美债 10Y 名义利率", "US 10Y Treasury", "%"),
    ("DFII10", "美债 10Y 实际利率", "US 10Y TIPS Real Yield", "%"),
    ("T10Y2Y", "美债 10Y-2Y 利差", "US 10Y-2Y Treasury Spread", "%"),
    ("DTWEXBGS", "广义美元指数", "Broad USD Index", ""),
    ("VIXCLS", "标普波动率 VIX", "CBOE VIX", ""),
    ("BAMLH0A0HYM2", "高收益信用利差 OAS", "US High Yield OAS", "%"),
    ("DEXJPUS", "美元/日元", "USD/JPY", ""),
    ("DEXCHUS", "美元/人民币", "USD/CNY", ""),
)

# 美联储净流动性原始三件套：WALCL/WTREGEN 单位百万美元，RRPONTSYD 单位十亿美元。
FRED_NET_LIQUIDITY_RAW: Final[tuple[str, ...]] = ("WALCL", "WTREGEN", "RRPONTSYD")

# 跨资产日线（主源 Yahoo Finance Chart v8；美股核心指数支持 FRED 官方 CSV 冷备，其余支持 Stooq CSV 尽力冷备）。
CROSS_ASSET_SPECS: Final[tuple[tuple[str, str, str, str | None, str], ...]] = (
    ("^NDX", "纳斯达克 100", "Nasdaq 100", "NASDAQ100", "^ndx"),
    ("^GSPC", "标普 500", "S&P 500", "SP500", "^spx"),
    ("GC=F", "COMEX 黄金", "Gold Futures (COMEX)", None, "xauusd"),
    ("SOXX", "半导体 ETF (SOXX)", "Semiconductors ETF (SOXX)", None, "soxx.us"),
    ("XLU", "公用事业 ETF (XLU)", "US Utilities ETF (XLU)", None, "xlu.us"),
    ("HYG", "高收益债 ETF (HYG)", "US High Yield ETF (HYG)", None, "hyg.us"),
    ("IEF", "美债 7-10Y ETF (IEF)", "US 7-10Y Treasury ETF (IEF)", None, "ief.us"),
    ("ASHR", "沪深 300 ETF (ASHR)", "China A-Shares ETF (ASHR)", None, "ashr.us"),
)


def daily_returns(points: Sequence[tuple[str, float]]) -> dict[str, float]:
    ordered = sorted(points, key=lambda item: item[0])
    returns: dict[str, float] = {}
    for idx in range(1, len(ordered)):
        prev_val = ordered[idx - 1][1]
        cur_day, cur_val = ordered[idx]
        if prev_val > 0 and cur_val > 0:
            returns[cur_day] = (cur_val - prev_val) / prev_val
    return returns


def pearson(xs: Sequence[float], ys: Sequence[float]) -> float | None:
    n = len(xs)
    if n < 8 or n != len(ys):
        return None
    mx = sum(xs) / n
    my = sum(ys) / n
    num = sum((x - mx) * (y - my) for x, y in zip(xs, ys, strict=True))
    dx = math.sqrt(sum((x - mx) ** 2 for x in xs))
    dy = math.sqrt(sum((y - my) ** 2 for y in ys))
    if dx <= 0 or dy <= 0:
        return None
    return round(max(-1.0, min(1.0, num / (dx * dy))), 3)


def percentile_rank(
    values: Sequence[float], current: float, *, min_points: int = 20
) -> float | None:
    if len(values) < min_points:
        return None
    below_or_eq = sum(1 for item in values if item <= current)
    return round(below_or_eq / len(values) * 100.0, 1)


def _parse_iso_day(raw: str) -> date | None:
    try:
        return date.fromisoformat(raw)
    except ValueError:
        return None


def compute_fed_net_liquidity(
    walcl: Sequence[tuple[str, float]],
    tga: Sequence[tuple[str, float]],
    rrp: Sequence[tuple[str, float]],
    *,
    max_lag_days: int = 14,
) -> list[tuple[str, float]]:
    """按 FRED 单位规范计算美联储净流动性（万亿美元）：(WALCL - WTREGEN - RRPONTSYD*1000) / 1e6。"""
    if not walcl or not tga or not rrp:
        return []
    ordered_walcl = sorted(walcl, key=lambda item: item[0])
    ordered_tga = sorted(tga, key=lambda item: item[0])
    ordered_rrp = sorted(rrp, key=lambda item: item[0])
    tga_dates = [_parse_iso_day(day) for day, _ in ordered_tga]
    rrp_dates = [_parse_iso_day(day) for day, _ in ordered_rrp]
    tga_idx = -1
    rrp_idx = -1
    tga_len = len(ordered_tga)
    rrp_len = len(ordered_rrp)
    points: list[tuple[str, float]] = []
    for day, walcl_m in ordered_walcl:
        target_date = _parse_iso_day(day)
        if target_date is None:
            continue
        while tga_idx + 1 < tga_len and ordered_tga[tga_idx + 1][0] <= day:
            tga_idx += 1
        while rrp_idx + 1 < rrp_len and ordered_rrp[rrp_idx + 1][0] <= day:
            rrp_idx += 1
        if tga_idx < 0 or rrp_idx < 0:
            continue
        tga_dt = tga_dates[tga_idx]
        rrp_dt = rrp_dates[rrp_idx]
        if tga_dt is None or rrp_dt is None:
            continue
        if not (0 <= (target_date - tga_dt).days <= max_lag_days):
            continue
        if not (0 <= (target_date - rrp_dt).days <= max_lag_days):
            continue
        net_liq_trillions = (
            walcl_m - ordered_tga[tga_idx][1] - ordered_rrp[rrp_idx][1] * 1000.0
        ) / 1_000_000.0
        if math.isfinite(net_liq_trillions):
            points.append((day, round(net_liq_trillions, 3)))
    return points


def btc_daily_map(btc_candles: Sequence[Mapping[str, object]]) -> list[tuple[str, float]]:
    by_day: dict[str, float] = {}
    for row in btc_candles:
        raw_ts = row.get("ts")
        raw_close = row.get("close")
        if raw_ts is None or raw_close is None:
            continue
        day: str | None = None
        if isinstance(raw_ts, int):
            day = datetime.fromtimestamp(raw_ts / 1000, tz=UTC).strftime("%Y-%m-%d")
        elif isinstance(raw_ts, str) and len(raw_ts) >= 10:
            day = raw_ts[:10]
        try:
            close_val = float(str(raw_close))
        except ValueError:
            continue
        if day and math.isfinite(close_val) and close_val > 0:
            by_day[day] = close_val
    return sorted(by_day.items())


def _safe_metric_float(metric: MacroMetricReading | None) -> float | None:
    if metric is None or not metric.value:
        return None
    try:
        parsed = float(metric.value)
    except ValueError:
        return None
    return parsed if math.isfinite(parsed) else None


def classify_pressure(metrics_by_id: Mapping[str, MacroMetricReading]) -> MacroPressureLabel:
    oas = metrics_by_id.get("BAMLH0A0HYM2")
    vix = metrics_by_id.get("VIXCLS")
    tips = metrics_by_id.get("DFII10")
    dgs10 = metrics_by_id.get("DGS10")

    oas_val = _safe_metric_float(oas)
    vix_val = _safe_metric_float(vix)
    oas_pct = oas.percentile_252d if oas else None
    tips_pct = tips.percentile_252d if tips else None
    dgs10_pct = dgs10.percentile_252d if dgs10 else None
    if (
        oas_val is None
        and vix_val is None
        and oas_pct is None
        and tips_pct is None
        and dgs10_pct is None
    ):
        return "unknown"

    if (oas_val is not None and oas_val >= 5.0) or (
        oas_pct is not None and oas_pct >= 90.0 and vix_val is not None and vix_val >= 28.0
    ):
        return "credit_stress"
    high_rate = (tips_pct is not None and tips_pct >= 70.0) or (
        dgs10_pct is not None and dgs10_pct >= 75.0
    )
    elevated_vix = vix_val is not None and vix_val >= 22.0
    if high_rate or elevated_vix:
        return "tightening"
    return "tailwind"


def classify_regime(correlations: Sequence[CrossAssetCorrelationItem]) -> MacroRegimeLabel:
    by_id = {item.asset_id: item for item in correlations}
    ndx = by_id.get("^NDX") or by_id.get("^GSPC")
    gold = by_id.get("GC=F")
    if (ndx is None or ndx.corr_recent_20d is None) and (
        gold is None or gold.corr_recent_20d is None
    ):
        return "insufficient"
    ndx_c = ndx.corr_recent_20d if ndx and ndx.corr_recent_20d is not None else 0.0
    gold_c = gold.corr_recent_20d if gold and gold.corr_recent_20d is not None else 0.0
    if ndx_c >= 0.55 and gold_c >= 0.45:
        return "cross_asset_drain"
    if ndx_c >= 0.50:
        return "equity_risk_sync"
    if gold_c >= 0.45:
        return "gold_hedge_sync"
    return "crypto_independent"


def regime_summary_text(
    regime: MacroRegimeLabel,
    pressure: MacroPressureLabel,
    *,
    language: str,
) -> str:
    en = language == "en-US"
    if en:
        r_map = {
            "crypto_independent": "Crypto-native pricing",
            "equity_risk_sync": "Equity risk-sync regime",
            "gold_hedge_sync": "Gold/hedge sync regime",
            "cross_asset_drain": "Cross-asset liquidity drain",
            "insufficient": "Macro correlation cache pending",
        }
        p_map = {
            "tailwind": "macro liquidity tailwind",
            "tightening": "rates/volatility tightening",
            "credit_stress": "credit spread stress warning",
            "unknown": "macro rates uncached",
        }
        return f"{r_map[regime]}; {p_map[pressure]}."
    r_zh = {
        "crypto_independent": "加密内生定价",
        "equity_risk_sync": "美股风险偏好同步",
        "gold_hedge_sync": "黄金避险同步",
        "cross_asset_drain": "跨资产流动性同步抽水",
        "insufficient": "跨资产相关性待同步",
    }
    p_zh = {
        "tailwind": "宏观风压温和顺风",
        "tightening": "利率与波动率紧缩承压",
        "credit_stress": "高收益信用利差预警",
        "unknown": "宏观利率序列尚未缓存",
    }
    return f"{r_zh[regime]}；{p_zh[pressure]}。"
