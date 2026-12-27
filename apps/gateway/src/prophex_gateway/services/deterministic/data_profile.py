"""输入可用性与时效：这份快照/背景数据**有什么、覆盖到哪一刻**。

这里的八个函数同属一件事："送进来的东西齐不齐、旧不旧"——技术面与情绪面各一对
available/missing 清单，外加三个时效读数（快照覆盖边界、快照年龄、背景数据年龄）。
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

from prophex_gateway.contracts.generated import TIMEFRAME_MS
from prophex_gateway.models.technical import DerivativeMarketContext, MarketAnalysisSnapshot
from prophex_gateway.services.deterministic.constants import (
    SENTIMENT_SOURCES_ALL,
    TECH_SOURCES_ALL,
)
from prophex_gateway.services.infra.clock import SYSTEM_CLOCK, Clock


def list_available_tech_sources(snapshot: MarketAnalysisSnapshot) -> list[str]:
    sources: list[str] = []
    if snapshot.candles:
        sources.append("candles")
    if snapshot.volume_change_pct_window is not None:
        sources.append("volume_profile")
    if snapshot.trade_count_change_pct_window is not None:
        sources.append("trade_activity")
    return sources


def list_missing_tech_sources(snapshot: MarketAnalysisSnapshot) -> list[str]:
    return sorted(TECH_SOURCES_ALL - set(list_available_tech_sources(snapshot)))


def list_available_sentiment_sources(context: DerivativeMarketContext) -> list[str]:
    sources: list[str] = []
    if context.funding_rate is not None:
        sources.append("funding_rate")
    if context.open_interest is not None:
        sources.append("open_interest")
    if context.global_long_short_ratio is not None:
        sources.append("global_long_short_ratio")
    if context.taker_buy_sell_ratio is not None:
        sources.append("taker_buy_sell_ratio")
    if context.top_trader_long_short_account_ratio is not None:
        sources.append("top_trader_account_ratio")
    if context.top_trader_long_short_position_ratio is not None:
        sources.append("top_trader_position_ratio")
    return sources


def list_missing_sentiment_sources(context: DerivativeMarketContext) -> list[str]:
    return sorted(SENTIMENT_SOURCES_ALL - set(list_available_sentiment_sources(context)))


def _snapshot_coverage_boundary(snapshot: MarketAnalysisSnapshot) -> datetime | None:
    """快照的数据**覆盖到哪一刻**：最后一根已收盘 K 线的收盘边界。

    `candles[-1].ts` 是开盘时间；一根 K 线走到自己的收盘边界才算"覆盖完这一段"。
    拿开盘时间当数据年龄的起点，日线级快照会被读成天然滞后一整天以上——那是口径在
    撒谎，不是数据旧（③）。周期时长取 `TIMEFRAME_MS`（本仓唯一周期真源）；
    认不出的周期返回 None，渲染层据此**省略**时效行，而不是编一个数。
    """
    if not snapshot.candles:
        return None
    period_ms = TIMEFRAME_MS.get(snapshot.timeframe)
    if period_ms is None:
        return None
    return snapshot.candles[-1].ts + timedelta(milliseconds=period_ms)


def calc_freshness(snapshot: MarketAnalysisSnapshot, *, clock: Clock | None = None) -> float | None:
    """快照数据距今多少分钟——从覆盖边界（最后一根已收盘 K 线的收盘时刻）起算。

    时钟回拨或边界在未来时不返回负数：负的"距今"不是多新鲜，是一句没人能执行的话。
    快照没有 K 线或周期认不出时返回 None——调用方把那一格整个省掉，不给 0 冒充"刚取的"。
    """
    boundary = _snapshot_coverage_boundary(snapshot)
    if boundary is None:
        return None
    delta = (clock or SYSTEM_CLOCK).now() - boundary
    return round(max(delta.total_seconds() / 60.0, 0.0), 1)


def calc_coverage_end(snapshot: MarketAnalysisSnapshot) -> str | None:
    """覆盖边界的 ISO 串（UTC）——提示词里「覆盖至 X」的那一格，与 `calc_freshness` 同一边界。"""
    boundary = _snapshot_coverage_boundary(snapshot)
    return boundary.isoformat() if boundary is not None else None


def calc_context_freshness(collected_at: datetime, *, clock: Clock | None = None) -> float:
    """衍生品/情绪数据距今多少分钟——同一个问题，答案住在 `collected_at` 上。

    时钟回拨或上游给了未来时刻时不返回负数：`-0.3 分钟` 不是"多新鲜"，是一句没人能执行的话。
    """
    observed = collected_at if collected_at.tzinfo else collected_at.replace(tzinfo=timezone.utc)
    delta = (clock or SYSTEM_CLOCK).now() - observed
    return round(max(delta.total_seconds() / 60.0, 0.0), 1)
