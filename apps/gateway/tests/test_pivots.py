"""`deterministic/pivots.py`：仓里"什么算摆动点"的唯一一处定义（迭代 3.2）。

样本全部**手写**，每个只承载一个语义点——金样本那份 61 根的序列在这里反而是负担：这里要钉的是
"平台怎么标、相邻同向怎么折、边界在哪"，一根 K 线的粒度就够了。

**不依赖上游是否可用**：这个模块是第一方代码，它的正确性不该系在一家外部库装没装上。上游与它的
形状差里，当前测试树不引用上游实现。
"""

from __future__ import annotations

from collections.abc import Sequence

import pytest

from prophex_gateway.services.deterministic.constants import SWING_POINT_LIMIT
from prophex_gateway.services.deterministic.pivots import (
    Pivot,
    alternating_chain,
    local_extremes,
    swing_direction,
)


def _highs(values: Sequence[float | None], window: int = 1) -> tuple[int, ...]:
    return local_extremes(values, range(len(values)), window=window, direction="high")


def _lows(values: Sequence[float | None], window: int = 1) -> tuple[int, ...]:
    return local_extremes(values, range(len(values)), window=window, direction="low")


def _chain(
    highs: Sequence[float | None], lows: Sequence[float | None], window: int = 1
) -> tuple[Pivot, ...]:
    return alternating_chain(highs, lows, window=window, valid_indices=range(len(highs)))


# --- `swing_direction`：宽签名收成 `Literal` 的那一步 ---------------------------


def test_only_the_two_direction_words_survive() -> None:
    """`mode: str` 的旧签名要在这一步收窄；大小写敏感的，写错就是"没有摆动点"而不是崩。"""
    assert swing_direction("high") == "high"
    assert swing_direction("low") == "low"
    assert swing_direction("HIGH") is None
    assert swing_direction("") is None
    assert swing_direction("swing_high") is None


# --- `local_extremes`：窗口内的局部极值，不折叠 --------------------------------


def test_an_interior_peak_is_a_high_and_a_monotone_ramp_has_no_low() -> None:
    assert _highs([1.0, 2.0, 3.0, 2.0, 1.0]) == (2,)
    # 一路上升：最低的邻居里总有更低的，所以内部低点不存在。
    assert _lows([1.0, 2.0, 3.0, 4.0, 5.0]) == ()


def test_a_plateau_marks_every_equal_row_and_leaves_the_choice_to_the_caller() -> None:
    """`>=` / `<=`（不是 `>`）：与邻居等高的那一根两边都算极值。

    这是 `find_swing_points` 原有的语义，也是 `market_facts` 的输出形状的一部分——留哪个是折叠
    （`alternating_chain`）或上限（消费者）的账，这里不替它们决定。
    """
    assert _highs([1.0, 3.0, 3.0, 1.0]) == (1, 2)


def test_the_boundary_rows_cannot_be_extremes() -> None:
    """首尾各 `window` 根**不当候选**：它们没有完整的一侧邻居。

    左边的邻居不够就不判定——这与上游"最后一根附近标不出来"是同一件事，但这里是显式的边界，
    不是 `rolling` 的副作用（上游那条的实测形状）。
    """
    assert _highs([5.0, 1.0, 2.0]) == ()
    assert _highs([1.0, 2.0, 3.0, 2.0, 1.0], window=2) == (2,)
    assert _highs([1.0, 2.0, 3.0, 2.0, 1.0, 0.0, 1.0], window=2) == (2,)


def test_too_short_a_series_or_a_degenerate_window_gives_nothing() -> None:
    assert _highs([1.0, 2.0, 3.0], window=2) == ()  # 2 * 2 + 1 > 3
    assert _highs([1.0, 5.0, 1.0], window=0) == ()
    assert _highs([], window=1) == ()


def test_a_row_with_no_price_is_neither_a_candidate_nor_a_neighbour() -> None:
    """`None`（解析不出价格的 K 线）两侧都不看：有别的邻居就照判，一个邻居都不剩就不判。"""
    assert _highs([1.0, None, 3.0, 2.0, 1.0]) == (2,)
    assert _highs([None, 3.0, None]) == ()


def test_valid_indices_decide_which_positions_count_and_the_answer_is_absolute() -> None:
    """`valid_indices` 由调用方给，返回的是**序列的绝对下标**。

    为什么不自己过滤：`build_price_action` 的 `valid` 是"五个字段都能解析"的那一组，比"`high`
    非空"更严；引擎自算会让极少数脏数据下的 `market_facts` 输出静默改变。
    为什么给绝对下标：`market_facts` 的账是"距最新几根"（消费者自己换算），几何检测器的账是
    "哪根 K 线"（`candles[index]`），一个算法两处用就只能给后者。
    """
    values = [1.0, 100.0, 3.0, 2.0, 1.0]

    # 下标 1 那根（"脏数据"）既不算候选也不作邻居，所以 3.0 是它窗口里的最高。
    assert local_extremes(values, [0, 2, 3, 4], window=1, direction="high") == (2,)
    # 同一份数据、承认下标 1，则它才是高点：脏与不脏的差别由调用方说了算。
    assert _highs(values) == (1,)


def test_indices_come_back_left_to_right() -> None:
    assert _highs([1.0, 5.0, 1.0, 5.0, 1.0]) == (1, 3)
    assert _lows([5.0, 1.0, 5.0, 1.0, 5.0]) == (1, 3)


# --- `alternating_chain`：合并后同向折叠成严格交替的链 -------------------------


def test_an_already_alternating_set_passes_through_in_index_order() -> None:
    highs = [10.0, 20.0, 10.0, 20.0, 10.0]
    lows = [5.0, 15.0, 5.0, 15.0, 5.0]

    assert _chain(highs, lows) == (
        Pivot(direction="high", index=1),
        Pivot(direction="low", index=2),
        Pivot(direction="high", index=3),
    )


def test_consecutive_highs_collapse_to_the_highest_one() -> None:
    """连续同向只留极值：高点取最高。这一段是从上游 `swing_highs_lows` 的反复扫描学来的。

    `bos_choch` 的判据写死在"最近四个标记是 -1,1,-1,1"上，喂它非交替序列的表现是**一条 BOS
    都不出、不报错**。所以折叠必须是引擎的一步，不能留给消费者。
    """
    highs = [1.0, 5.0, 4.0, 6.0, 3.0]  # 两个高点：下标 1 与 3
    lows = [0.0, 1.0, 2.0, 3.0, 4.0]  # 单调上升：一个低点都不标

    assert _chain(highs, lows) == (Pivot(direction="high", index=3),)


def test_consecutive_lows_collapse_to_the_lowest_one() -> None:
    highs = [1.0, 2.0, 3.0, 4.0, 5.0]
    lows = [9.0, 5.0, 7.0, 3.0, 8.0]

    assert _chain(highs, lows) == (Pivot(direction="low", index=3),)


def test_a_tie_keeps_the_later_row() -> None:
    """同价时留靠后那一根（高低点同一条规则）。

    上游那段反复扫描在同价时留**靠前**的那一根——这一条钉的是我们**有意选**的取向，不是两边
    的一致结果；实测的分歧形状。
    """
    highs = [1.0, 5.0, 4.0, 5.0, 3.0]
    lows = [0.0, 1.0, 2.0, 3.0, 4.0]
    assert _chain(highs, lows) == (Pivot(direction="high", index=3),)

    mirrored_highs = [5.0, 4.0, 3.0, 2.0, 1.0]
    mirrored_lows = [9.0, 5.0, 7.0, 5.0, 8.0]
    assert _chain(mirrored_highs, mirrored_lows) == (Pivot(direction="low", index=3),)


def test_a_row_that_is_both_high_and_low_yields_one_pivot() -> None:
    """整窗横盘时同一根既是最高的 `high` 又是最低的 `low`：只留 high，**一行一个标记**。

    不是省字：`_swing_frame` 往 `HighLow` 列按行写符号，两个同下标的标记会让后写那个静默覆盖
    前一个——链里不留这种行，适配层就没有"悄悄丢一个结构"的余地。上游 `np.where` 的嵌套顺序
    给出同一个取向。
    """
    assert _chain([1.0, 5.0, 1.0], [0.0, 0.0, 0.0]) == (Pivot(direction="high", index=1),)


@pytest.mark.parametrize("window", [1, 2, 3])
def test_the_chain_never_repeats_a_direction(window: int) -> None:
    """交替性是**结构不变量**，不是某个样本上的巧合：几何检测器整个建立在它上面。

    同一条不变量的另一半是"一行只留一个标记"——下标严格递增，适配层才不会在同一行上写两次符号。
    """
    highs = [10.0, 20.0, 10.0, 20.0, 10.0, 20.0, 10.0, 20.0, 10.0, 20.0, 10.0]
    lows = [5.0, 15.0, 5.0, 15.0, 5.0, 15.0, 5.0, 15.0, 5.0, 15.0, 5.0]

    chain = _chain(highs, lows, window=window)

    assert chain
    directions = [pivot.direction for pivot in chain]
    assert all(first != second for first, second in zip(directions, directions[1:], strict=False))
    indices = [pivot.index for pivot in chain]
    assert all(first < second for first, second in zip(indices, indices[1:], strict=False))


def test_a_fully_flat_series_collapses_to_one_mark() -> None:
    """整条序列横盘：每一根同时是两个方向的极值，链收成**一个**高点，而不是 2N 个标记。

    这是"平台包容的极值判定"与"同向折叠"凑在一起的最坏情况；它不收敛的话，几何检测器会看到
    一座平台上排着一串假结构。
    """
    assert _chain([7.0] * 11, [7.0] * 11) == (Pivot(direction="high", index=9),)


def test_the_chain_is_not_truncated() -> None:
    """这里**没有** `[-5:]`：整条链是全部几何检测器的共同输入。

    "最近 5 个"是 `market_facts` 的呈现需求，住在 `deterministic/constants.SWING_POINT_LIMIT`
    与两处消费者那侧。把它写进算法会让检测层看到的是被裁过的结构——那正是本轮要防的第二次定义。
    """
    highs = [10.0, 20.0, 10.0, 20.0, 10.0, 20.0, 10.0, 20.0, 10.0, 20.0, 10.0]
    lows = [5.0, 15.0, 5.0, 15.0, 5.0, 15.0, 5.0, 15.0, 5.0, 15.0, 5.0]

    chain = _chain(highs, lows)

    assert len(chain) > SWING_POINT_LIMIT
    assert len(chain) == 9


def test_no_extremes_no_chain() -> None:
    assert _chain([1.0, 2.0], [0.5, 1.5]) == ()
    assert _chain([], []) == ()
