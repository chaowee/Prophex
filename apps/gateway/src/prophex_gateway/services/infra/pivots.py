"""摆动结构的**唯一算法**：仓里"什么算摆动点"只有这一处定义。

它有两份派生，不是一个参数开关：

- `local_extremes` —— 给定窗口下的局部极值，**不折叠、不截断、不舍入**。`market_facts` 那两处
  消费者吃这一份：它们要的正是"每根满足条件的 K 线"，各自再套自己的上限与价格格式。
- `alternating_chain` —— 对前者做**同向折叠**（连续同向只留极值），得到严格交替的链。
  几何检测器吃这一份。

为什么交替必须是引擎的一步而不是消费者的事：`smartmoneyconcepts.bos_choch` 的判据写死在
`highs_lows_order[-4:] == [-1, 1, -1, 1]` 上，喂它非交替序列的表现是**一条 BOS 都不出、不报错**。
反过来，把折叠当成唯一输出又会让 `market_facts` 少点。所以一份算法、两份派生。

`Pivot` 只带 `(方向, 索引)`，**不带价格**：三个既有产出方给的摆动点价格实测都是那根 K 线自己的
`high` 或 `low`（`round(x, 1)` / `_format_number` / 上游的 `Level` 只是格式化路径不同）。价格由
消费者从 `candles[index]` 取，格式化分歧就不会在算法层生根。

参数全部显式：`valid_indices` 由调用方给，引擎不自己猜"哪些下标算数"——`build_price_action` 的
`valid` 是"五个字段都能解析"的那一组，比"`high` 非空"更严；把它换成引擎自算会让极少数脏数据下
的 `market_facts` 输出静默改变。
"""

from __future__ import annotations

from collections import deque
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Literal

PivotDirection = Literal["high", "low"]

#: 「最近几个摆动点」是呈现口径，不是结构算法的一部分：算法给全量，消费者各自截这一刀。
SWING_POINT_LIMIT = 5

_DIRECTIONS: dict[str, PivotDirection] = {"high": "high", "low": "low"}


def swing_direction(mode: str) -> PivotDirection | None:
    """调用方给的 `"high"` / `"low"` → `PivotDirection`，不是这两个字就是 `None`。

    两处 `market_facts` 消费者都做这一次转换，而类型检查器不会因为 `mode in {"high", "low"}`
    把 `str` 收窄成 `Literal`——所以收成一处，调用方判 `None`。
    """
    return _DIRECTIONS.get(mode)


@dataclass(frozen=True)
class Pivot:
    """一个摆动点：方向 + 它落在哪个输入序列的下标上。

    `index` 是**传给引擎的那条序列的绝对下标**，不是"距最新一根"的偏移——后者是 `market_facts`
    的账（它的切片起点会变），而几何检测器要的是"哪根 K 线"。
    """

    direction: PivotDirection
    index: int


def local_extremes(
    values: Sequence[float | None],
    valid_indices: Sequence[int],
    *,
    window: int,
    direction: PivotDirection,
) -> tuple[int, ...]:
    """窗口内的高低点下标，**按序列从左到右**升序。

    平台包容（`>=` / `<=`）：一根 K 线与邻居等高时两边都算极值，折叠留给 `alternating_chain`
    或消费者的上限去决定留哪个。这里不替它们决定。

    `values[i]` 为 `None` 时既不算候选也不作为邻居（`valid_indices` 之外的下标一律不看），
    与 `window * 2 + 1` 的长度守卫一起，都是 `find_swing_points` 原有的语义。
    """
    indices = tuple(valid_indices)
    length = len(indices)
    span = window * 2 + 1
    if window < 1 or length < span:
        return ()
    found: list[int] = []
    dq: deque[tuple[int, float]] = deque()
    non_none = 0
    nan_count = 0
    is_high = direction == "high"
    for right in range(length):
        raw_val = values[indices[right]]
        if raw_val is not None:
            non_none += 1
            if raw_val != raw_val:
                nan_count += 1
            else:
                if is_high:
                    while dq and dq[-1][1] <= raw_val:
                        dq.pop()
                else:
                    while dq and dq[-1][1] >= raw_val:
                        dq.pop()
                dq.append((right, raw_val))
        expired = right - span
        if expired >= 0:
            old_val = values[indices[expired]]
            if old_val is not None:
                non_none -= 1
                if old_val != old_val:
                    nan_count -= 1
            if dq and dq[0][0] <= expired:
                dq.popleft()
        if right >= span - 1 and nan_count == 0 and non_none >= 2 and dq:
            center_idx = indices[right - window]
            center_val = values[center_idx]
            if center_val is None:
                continue
            if is_high:
                if center_val >= dq[0][1]:
                    found.append(center_idx)
            elif center_val <= dq[0][1]:
                found.append(center_idx)
    return tuple(found)


def alternating_chain(
    highs: Sequence[float | None],
    lows: Sequence[float | None],
    *,
    window: int,
    valid_indices: Sequence[int],
) -> tuple[Pivot, ...]:
    """两个方向的局部极值合并后**同向折叠**成严格交替的链。

    折叠规则：连续同向的一段里只留极值（高点取最高、低点取最低），**同价时留靠后那一根**。
    上游 `swing_highs_lows` 也折叠，但它在同价时留靠前的那一根（两边的形状差里）——这里不是等价实现的巧合，而是有意的取向：一座等高的平台，
    把结构记在"最后一个仍然持有这个极值的那根 K 线"上，比记在它第一次出现的那一刻更贴近
    "这个高点还在不在"。除此之外，本函数一趟扫完，也没有上游在首尾两行写反号合成标记的副作用。

    刻意**不截断**：这条链是全部几何检测器的共同输入，截断位置是"最近几个"这种呈现需求，
    属于消费者。

    同一根 K 线同时是高点与低点时（只有整窗横盘才成立）**只留 high**：上游 `np.where` 的嵌套顺序
    给出同一个取向，而两个同下标的标记会让 `_swing_frame` 那种类字典的列写入静默丢掉后一个。
    于是链的下标严格递增，方向严格交替。
    """
    marked: list[tuple[int, PivotDirection, float | None]] = [
        (index, "high", highs[index])
        for index in local_extremes(highs, valid_indices, window=window, direction="high")
    ] + [
        (index, "low", lows[index])
        for index in local_extremes(lows, valid_indices, window=window, direction="low")
    ]
    ordered = sorted(marked, key=lambda item: (item[0], item[1] != "high"))

    collapsed: list[Pivot] = []
    prices: list[float] = []
    for index, direction, value in ordered:
        if value is None:  # `local_extremes` 已排除，这里只让类型成立。
            continue
        if collapsed and collapsed[-1].index == index:
            continue  # 同一行的第二个标记（低点）：留先排到的那个高点。
        if collapsed and collapsed[-1].direction == direction:
            if _wins(direction, value, prices[-1]):
                collapsed[-1] = Pivot(direction=direction, index=index)
                prices[-1] = value
            continue
        collapsed.append(Pivot(direction=direction, index=index))
        prices.append(value)
    return tuple(collapsed)


def _wins(direction: PivotDirection, candidate: float, kept: float) -> bool:
    """同向并列时谁留下：高点取更高、低点取更低，相等取靠后的那一根。"""
    if direction == "high":
        return candidate >= kept
    return candidate <= kept
