"""行情流与上游之间的控制面：集合差分与错误帧解析。

**为什么单独成模块**：这两件事是纯逻辑（不碰连接、不碰锁、不看时钟），而
`market_stream_service` 那一半是"拿着连接做 I/O"。把纯的那半独立成模块，单测就能直接
盯住；留在服务里就得先造一条假连接与一个线程才能问一句"这两个集合差在哪"。

**上游口径**（Binance USDT-M 期货的 WebSocket 行情流，见
`https://developers.binance.com/docs/derivatives/usds-margined-futures/websocket-market-streams/`）：
订阅可以在**已开连接**上动态改，请求形如
`{"method": "SUBSCRIBE", "params": ["btcusdt@kline_1h"], "id": 1}`，成功回
`{"result": null, "id": 1}`，失败回 `{"code": .., "msg": "..", "id": ..}`。
另有三个限制决定了调用方的形状，所以它们也记在这里：

1. **JSON 消息 ≤5 条/秒**（含 PING/PONG 帧），超了上游**直接断连**——所以控制消息之间必须有
   间隔，而且每次发送前要重算一遍差分：连点换周期于是合并成一条，而不是排队把那个上限打满。
2. 单连接 ≤1024 条流——本仓的规模（自选 ≤50 + 一个图表标的）离它很远，列在这里是为了让
   "要不要分片"这个问题以后不必重新查文档。
3. 连接最长 24 小时——这条是"重连逻辑不能省"的理由：动态订阅省掉的是**无谓**的重连，
   不是全部重连。
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass


@dataclass(frozen=True)
class UpstreamControlError:
    """上游对一条控制消息的拒绝（`{"code": .., "msg": "..", "id": ..}`）。

    `request_id` 可与 `market_stream_service` 发出的那条消息对上：本服务只发 SUBSCRIBE /
    UNSUBSCRIBE，所以它指的就是"哪一次订阅没被接受"。
    """

    code: int
    message: str
    request_id: int | None


def stream_diff(
    applied: frozenset[str], desired: frozenset[str]
) -> tuple[tuple[str, ...], tuple[str, ...]]:
    """`(该订阅的, 该退订的)`——两个元组都排过序。

    排序是为了可断言：上游不在乎顺序，而测试与日志在乎（同一组差分两次跑出两个顺序，
    会让"这次到底改了什么"这句话在日志里不可比对）。
    """
    return tuple(sorted(desired - applied)), tuple(sorted(applied - desired))


def subscribed_families(streams: list[str] | tuple[str, ...] | frozenset[str]) -> frozenset[str]:
    """这些流名里出现过的**族**（`ticker` / `kline`）。

    送达裁决按族计时：一个族全在静默，与"整条链路一帧不来"是两件事，而后者正是
    那次事故的形状——只死一族更难发现。族名就从流名认：上游的流名是 `<symbol>@<族>` 或
    `<symbol>@kline_<周期>`，不需要第三张要人工维护的映射表。
    """
    families: set[str] = set()
    for stream in streams:
        _, _, suffix = stream.partition("@")
        families.add(suffix.split("_", 1)[0] if suffix else stream)
    return frozenset(families)


def stream_symbol(stream: str) -> str | None:
    """从 `btcusdt@kline_1h` 这类流名取交易对；没有 `@` 或前缀为空时返回 `None`。"""
    head, sep, _ = stream.partition("@")
    return head.upper() if sep and head else None


def parse_control_error(payload: Mapping[str, object]) -> UpstreamControlError | None:
    """从上游帧里认出"这是一条控制消息的拒绝"，认不出就回 `None`（"不是"）。

    **判据里那条 `"e" not in payload` 是守卫，不是洁癖**：本服务认识的两种行情事件
    （`24hrTicker` / `kline`）都带 `e`，而控制消息的回复不带。少了它，日后任何一种新事件只要
    恰好带 `code` / `msg` 两个键，就会被这里当成拒绝吃掉——而"事件被静默吞掉"正是本仓吃过
    几次亏的形状。宁可漏认一条控制错误（它只影响日志），不可误吃一条行情。

    `payload` 传的是**已拆过 `data` 的那一层**（见 `market_stream_service.handle_raw_event`）：
    `/stream` 合并流把数据包在 `{"stream": .., "data": ..}` 里，而控制消息的回复两种形状都出现过，
    调用方拆一层之后本函数对两种形状同样成立。
    """
    if "e" in payload:
        return None
    code = payload.get("code")
    message = payload.get("msg")
    if not isinstance(code, int) or isinstance(code, bool) or not isinstance(message, str):
        return None
    raw_id = payload.get("id")
    request_id = raw_id if isinstance(raw_id, int) and not isinstance(raw_id, bool) else None
    return UpstreamControlError(code=code, message=message, request_id=request_id)
