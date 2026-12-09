"""方案评级上的**结构扣分**（三条判据）与"最近一条背离反对这个方向"的那句提示。

评级只看 rr 与四个开关（`grade_for_rr`）的话，"这个方案自己的结构站不站得住"
没有任何落点。实测那一跑的形状：长方案按观察区上沿算 rr 2.75 拿 A，而它自述的触发条件是
"日线收盘重新站回 82282.80 上方"——按触发价成交 rr 只有 1.38（见 `execution_plan_trigger_gap`）。
那条账说的是"参考价不成立"，这一条说的是"结构本身不清楚"。两者都不是任何角色的观点，
只属于账，所以都算在确定性这边。

**三条判据各自独立，各自只降档**：

- 失效位距离 `|entry − stop| / ATR` 落在 `STOP_DISTANCE_ATR_BAND` 之外。太近：亚 ATR 的
  止损落在噪声里，任何一次正常波动都能把它扫掉；太远：那说明入场与失效不是同一段结构，
  "止损"只是个远得不会被触及的数字，而它同时把 rr 撑得很好看。
- 目标**严格落**在阻挡带（做多）/ 支撑带（做空）**内部**：这样的目标在到达之前先撞上带内
  的抛压，而"带的下沿"与"带内部"是两回事——贴着下沿是第一个结构目标（不扣），带内是
  穿过抵抗的目标（扣）。测量点就是这条方案自己的目标位，不改任何档位。
- 最近一条背离与这个方案的方向相反（时效 `DIVERGENCE_OPPOSITION_MAX_AGE_BARS`）。

**降档的底线是 C，永远不降到 watch**：`watch` 是"这一跑没有可执行方案"这个结论，
不是一次评级修正。保住 C 就保住了"哪些方案可执行"这个集合——方向选择读的正是它，
于是结构票不可能自己去指定方向。
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Final, cast

from prophex_gateway.localization import normalize_output_language
from prophex_gateway.models.reports import TRADE_SIDES, ExecutionPlanGrade, TradeSide
from prophex_gateway.models.technical import DivergenceReading
from prophex_gateway.services.deterministic.constants import (
    DIVERGENCE_OPPOSITION_MAX_AGE_BARS,
    GRADE_RANK,
)
from prophex_gateway.services.deterministic.values import fmt_price
from prophex_gateway.services.market_store.coverage import TIMEFRAME_MS

#: `|entry − stop| / ATR` 的合理带。两个端点都是**判断**，不是事实：0.3 ATR 以下落在
#: 噪声里，3 ATR 以上那段距离已经不再是"刚破就要认错"的结构距离。要调就调这里一处。
STOP_DISTANCE_ATR_BAND: Final[tuple[float, float]] = (0.3, 3.0)
#: 突出主筹码峰（POC）横亘在入场与 TP1 之间的结构阻挡门槛（×ATR）。
POC_BLOCK_ENTRY_ATR: Final[float] = 0.3
POC_BLOCK_TARGET_ATR: Final[float] = 0.5

#: 可执行的三个档位，由低到高。`watch` **不在**这条梯子上——见模块说明的最后一段。
#: 顺序**从 `GRADE_RANK` 派生**：那份表是"哪个档更高"的唯一声明（`TriggerGap.downgraded`
#: 也读它），在这里再抄一遍，两处一旦不一致就会出现"报告说没降级、而评级确实低了一档"。
_GRADE_LADDER: Final[tuple[ExecutionPlanGrade, ...]] = tuple(
    sorted(
        (cast(ExecutionPlanGrade, grade) for grade in GRADE_RANK if grade != "watch"),
        key=lambda grade: GRADE_RANK[grade],
        reverse=True,
    )
)


def _wall_clock_note(bars: int, timeframe: str | None, *, output_language: str = "zh-CN") -> str:
    """把"多少根之前"换算成"大约多久之前"的墙钟标注（同课：绝对数不跨周期说事）。

    周期认不出或 `bars <= 0` → 空串（不加标注，不编数）。换算只是**呈现**——
    判定阈值（`DIVERGENCE_OPPOSITION_MAX_AGE_BARS`）仍是 bar 口径，不在这里改。
    """
    if not timeframe or bars <= 0:
        return ""
    period_ms = TIMEFRAME_MS.get(timeframe)
    if period_ms is None:
        return ""
    english = normalize_output_language(output_language) == "en-US"
    total_minutes = bars * period_ms / 60000
    if total_minutes < 60:
        mins = round(total_minutes)
        return f" (approx. {mins}m)" if english else f"（约 {mins} 分钟）"
    hours = total_minutes / 60
    if hours < 48:
        hrs = round(hours)
        return f" (approx. {hrs}h)" if english else f"（约 {hrs} 小时）"
    days = hours / 24
    if days < 60:
        d = round(days)
        return f" (approx. {d}d)" if english else f"（约 {d} 天）"
    months = round(days / 30)
    return f" (approx. {months}mo)" if english else f"（约 {months} 个月）"


def divergence_opposition(
    readings: list[DivergenceReading],
    selected_direction: str,
    timeframe: str | None = None,
    *,
    output_language: str = "zh-CN",
) -> str | None:
    """最近的背离与所选方案方向相反时，返回一条分歧提示；否则 `None`。

    三条判据都在这里说清：

    - **方向**：`bearish_regular` 反对做多，`bullish_regular` 反对做空。传进来的 `direction`
      是**方案自己的**方向（调用点就是这么传的，不传 `selected_direction`）；两者都不是
      long/short 时不可判，返回 `None`。
    - **时效**：只有右端距最后一根不超过 `DIVERGENCE_OPPOSITION_MAX_AGE_BARS` 的读数才算
      "当下的提示"。再往前的那些是历史背景——它们由读数自带的 `bars_since_right` 说出来，
      不该在这里冒充当下。窗口是 **bar 口径**（裁定）：它衡量的是"最近一条反向背离
      是否还落在当前结构段内"，bar 数天然随周期缩放；跨周期的呈现缺口由墙钟标注补——
      周线主周期上"21 根前"读者以为是近期，括号里的"约 5 个月"才是它的真实分量。
    - **取最新的一条**：两种口径都会给读数，所以同一个右端可能有两份；按 `right_index`
      最大（最靠右）挑，`kind` 与 `indicator` 一起写进提示里，读者能回去核对。
    """
    if selected_direction not in TRADE_SIDES:
        return None
    opposed_kind = "bearish_regular" if selected_direction == "long" else "bullish_regular"
    candidates = [
        reading
        for reading in readings
        if reading.kind == opposed_kind
        and reading.bars_since_right <= DIVERGENCE_OPPOSITION_MAX_AGE_BARS
    ]
    if not candidates:
        return None
    latest = max(candidates, key=lambda reading: reading.right_index)
    return (
        f"technical.divergence_opposes_plan_direction:"
        f"{opposed_kind}/{latest.indicator}/{latest.pairing_mode}"
        f"@{latest.bars_since_right}bars"
        + _wall_clock_note(latest.bars_since_right, timeframe, output_language=output_language)
    )


def stop_distance_reason(
    *, entry: float | None, stop: float | None, atr: float | None
) -> str | None:
    """失效位距离不清晰时的理由；落在带内（或任一项取不到）→ `None`。

    取不到 ATR 就**不判**：没有振幅基准时"0.8 倍 ATR"是个编出来的数（`to_float` 对
    缺失值给 None，不是 0）。
    """
    if entry is None or stop is None or atr is None or atr <= 0:
        return None
    multiple = abs(entry - stop) / atr
    low, high = STOP_DISTANCE_ATR_BAND
    if low <= multiple <= high:
        return None
    side = "too_tight" if multiple < low else "too_wide"
    return f"plan.structure.stop_distance:{side}:{multiple:.2f}atr"


def target_inside_band_reason(
    *,
    direction: TradeSide,
    target: float | None,
    band_lower: float | None,
    band_upper: float | None,
) -> str | None:
    """目标严格落在阻挡/支撑带内部时的理由；贴边、越带或取不到档位 → `None`。"""
    if target is None or band_lower is None or band_upper is None:
        return None
    if not band_lower < target < band_upper:
        return None
    band = "resistance" if direction == "long" else "support"
    return (
        f"plan.structure.target_inside_{band}_band:"
        f"{fmt_price(target)}({fmt_price(band_lower)}..{fmt_price(band_upper)})"
    )


def target_blocked_by_poc_reason(
    *,
    direction: TradeSide,
    entry: float | None,
    target: float | None,
    poc: float | None,
    atr: float | None,
) -> str | None:
    """入场位于突出 POC 一侧（≥0.3 ATR）而 TP1 须硬穿 POC 至另一侧（≥0.5 ATR）时的摩擦扣分理由。"""
    if entry is None or target is None or poc is None or atr is None or atr <= 0:
        return None
    if direction == "long":
        if (poc - entry) >= POC_BLOCK_ENTRY_ATR * atr and (
            target - poc
        ) >= POC_BLOCK_TARGET_ATR * atr:
            return f"plan.structure.target_crosses_poc:{fmt_price(poc)}"
        return None
    if (entry - poc) >= POC_BLOCK_ENTRY_ATR * atr and (poc - target) >= POC_BLOCK_TARGET_ATR * atr:
        return f"plan.structure.target_crosses_poc:{fmt_price(poc)}"
    return None


def downgrade_grade(grade: ExecutionPlanGrade, steps: int) -> ExecutionPlanGrade:
    """沿 `A→B→C` 降档，**在 C 处停住**（`watch` 不在梯子上，见模块说明）。"""
    if steps <= 0 or grade not in _GRADE_LADDER:
        return grade
    return _GRADE_LADDER[max(_GRADE_LADDER.index(grade) - steps, 0)]


@dataclass(frozen=True)
class PlanStructurePenalty:
    """一个方案的结构扣分：`reasons` 是判据说出的原话，`steps` 就是要降的档数。

    步数不另设上限：梯子只有三级，`downgrade_grade` 在 C 处停住，所以三条判据全中
    最多也只降两档——"0–2 分"是这个梯子的长度，不是又一个要维护的阈值。
    """

    reasons: tuple[str, ...] = ()

    @property
    def steps(self) -> int:
        return len(self.reasons)


def plan_structure_penalty(
    *,
    direction: TradeSide,
    entry: float | None,
    stop: float | None,
    atr: float | None,
    target: float | None,
    band_lower: float | None,
    band_upper: float | None,
    opposition: str | None,
    poc: float | None = None,
) -> PlanStructurePenalty:
    """结构判据各出一条理由（`None` 的不进列表）。"""
    reasons = [
        reason
        for reason in (
            stop_distance_reason(entry=entry, stop=stop, atr=atr),
            target_inside_band_reason(
                direction=direction, target=target, band_lower=band_lower, band_upper=band_upper
            ),
            target_blocked_by_poc_reason(
                direction=direction, entry=entry, target=target, poc=poc, atr=atr
            ),
            opposition,
        )
        if reason
    ]
    return PlanStructurePenalty(reasons=tuple(reasons))
