"""行情流的"在不在送帧"判据。

`MarketStreamService` 负责连接与分发；这一层只回答系统诊断问的那个问题：上游此刻
到底在不在推数据。连接可以一直 ESTABLISHED 而一帧都不来，所以"连着"不算证据。

按族各判一次：全局那一格问的是"这条链路送不送帧"，而只死一族（`@kline_*` 停了、
`@ticker` 照推）时，它会照旧说"推送正常"，而图是冻的。两族都是秒级节奏
（`@ticker` 实测约 2 秒一条、`@kline` 约 0.33 秒），同一个门槛对两族都成立。
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from datetime import datetime

from prophex_gateway.localization import localize, resolve_error_message
from prophex_gateway.models.system import StreamDelivery
from prophex_gateway.services.infra.clock import SYSTEM_CLOCK, Clock
from prophex_gateway.services.market.market_stream_protocol import subscribed_families

#: "连着却没帧"判成异常的门槛（秒）。依据是上游的推送节奏：本服务订的两族都是秒级——
#: `@ticker`（24hrTicker）实测**约 2 秒**一条、`@kline` 约 0.33 秒一条（那次量测），
#: 所以"一分钟没有一帧"不是安静、是没在送。取 60 倍是为了不误报——冷门时段、刚连上、
#: 订阅刚切换的那几秒都落在这条线内。
STREAM_SILENCE_THRESHOLD_SECONDS = 60.0
#: 同连接 `ticker` 族在最近窗口内仍有来帧，说明底层 TCP/WS 链路存活。
TICKER_LIVELY_WINDOW_SECONDS = 15.0
#: 链路存活时，单只低流动性合约可能数分钟无成交而不推 `kline`，放宽静默上限避免频繁拆连。
ILLIQUID_KLINE_SILENCE_CEILING_SECONDS = 300.0


def is_upstream_silent(
    *,
    applied_streams: Iterable[str],
    last_family_monotonic: Mapping[str, float],
    family_subscribed_at: Mapping[str, float],
    connected_at: float | None,
    last_frame_age_seconds: float | None,
    now_monotonic: float,
) -> bool:
    """判定共享上游连接是否因静默需要重建。"""
    families = subscribed_families(list(applied_streams))
    if families:
        ticker_last = last_family_monotonic.get("ticker")
        ticker_lively = (
            "ticker" in families
            and ticker_last is not None
            and (now_monotonic - ticker_last) <= TICKER_LIVELY_WINDOW_SECONDS
        )
        for family in families:
            baseline = last_family_monotonic.get(family)
            if baseline is None:
                baseline = family_subscribed_at.get(family, connected_at)
            if baseline is None:
                continue
            ceiling = (
                ILLIQUID_KLINE_SILENCE_CEILING_SECONDS
                if family == "kline" and ticker_lively
                else STREAM_SILENCE_THRESHOLD_SECONDS
            )
            if now_monotonic - baseline > ceiling:
                return True
        return False
    if last_frame_age_seconds is not None:
        return last_frame_age_seconds > STREAM_SILENCE_THRESHOLD_SECONDS
    if connected_at is not None:
        return now_monotonic - connected_at > STREAM_SILENCE_THRESHOLD_SECONDS
    return False


def build_stream_delivery(
    *,
    streams: Iterable[str],
    last_frame_at: datetime | None,
    family_frame_at: Mapping[str, datetime],
    family_subscribed_at: Mapping[str, datetime] | None = None,
    language: str = "zh-CN",
    now: datetime | None = None,
    clock: Clock = SYSTEM_CLOCK,
) -> StreamDelivery:
    """把"最后一帧"翻译成诊断可用的结论；没有订阅时上游空闲是正常的。"""
    stream_list = list(streams)
    families = subscribed_families(stream_list)
    last = last_frame_at
    if not families:
        return StreamDelivery(
            ok=True,
            detail=resolve_error_message("stream_no_subscriptions", language),
            last_frame_at=last,
        )
    current = now if now is not None else clock.now()
    silent: list[str] = []
    for family in sorted(families):
        at = family_frame_at.get(family)
        if at is None:
            subscribed_at = (
                family_subscribed_at.get(family) if family_subscribed_at is not None else None
            )
            if (
                subscribed_at is not None
                and (current - subscribed_at).total_seconds() <= STREAM_SILENCE_THRESHOLD_SECONDS
            ):
                continue
            silent.append(resolve_error_message("stream_family_no_frames", language, family=family))
            continue
        age = int((current - at).total_seconds())
        if age > STREAM_SILENCE_THRESHOLD_SECONDS:
            silent.append(
                resolve_error_message("stream_family_silent", language, family=family, age=age)
            )
        if last is None or at > last:
            last = at
    if silent:
        head = resolve_error_message("stream_subscribed", language, count=len(stream_list))
        return StreamDelivery(
            ok=False,
            detail=head + localize("market.stream.separator", language).join(silent),
            last_frame_at=last,
        )
    if last is None:
        return StreamDelivery(
            ok=True,
            detail=resolve_error_message("stream_awaiting_first_frame", language),
            last_frame_at=None,
        )
    age = int((current - last).total_seconds())
    return StreamDelivery(
        ok=True,
        detail=resolve_error_message("stream_push_healthy", language, age=age),
        last_frame_at=last,
    )
