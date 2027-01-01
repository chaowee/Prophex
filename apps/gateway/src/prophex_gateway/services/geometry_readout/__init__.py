"""手画资产的**几何读数**：图上那条线/框/扇形在末根已收盘 K（as_of）落在哪、离现价多远。

两条基准并存：**线价投影、锚点时间映射**是结构语义，锚在末根已收盘 K；**距现价**
（distance_pct/side/position）是现价观察，锚在按下分析那一刻冻结的实时价
（`current_price` 参数，来自快照 `live_price`）——取不到时这些字段省略并带
`NO_BASIS_PRICE`，不拿收盘价补位。

这不是结构识别，也不是用户写的判断：输入是 `chart_content` 里的锚点，输出是系统按锚点与
本次 `analysis_main` 快照算出的算术结果。`chart_content` 保持四键不动，读数住在兄弟块
`geometry_readouts`。

按族分文件：

- `line_family`：水平线 / 射线 / 趋势线 / 平行通道；
- `box_family`：矩形 / 测量 / 风险收益比；
- `pattern_family`：谐波 / 形态轮廓 / 艾略特推动与修正；
- `fan_family`：江恩角度线 / 斐波那契扇形；
- `primitives`：锚点、快照 bar、bar index 映射与共用算术。

三条口径：

- **价格全程 `Decimal`**：锚点价格、斜率、线价都不走浮点；百分比只在 JSON 边界取两位。
- **时间用 bar index**：锚点时间是 K 线开盘时刻，映射到"不晚于它的最后一根"；缺根/跨周期时
  不拿墙钟时间插值。15 分钟上画的点映射到包含它的 1 天 bar，是这条口径的直接结果。
- **未来锚点投影、同 bar 时间空间**：只投最后一根已收盘 K 之后的锚点，要求快照连续
  且不超过一个分析窗口；同 bar 两锚点按时间空间算斜率。两者都在条目上标记。
- **读不出就说读不出**：锚点数不对、价格不可读、时间在窗口外、线段/射线域不成立，都保留
  一条带 `unavailable_reason` 的条目；省略会被读成"图上没有这个资产"。
- **统一信封**：每条都有 `readout_status` / `projected` / `time_span_collapsed`；`values` 的
  键保持各族原样，状态字段不塞进 values。
"""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from datetime import datetime
from decimal import InvalidOperation, Overflow
from typing import Any, Final, get_args

from prophex_gateway.contracts.generated import (
    ChartAssetKind,
    PriceScale,
)
from prophex_gateway.models.technical import MarketAnalysisSnapshot

from . import box_family, fan_family, line_family, pattern_family
from .primitives import Reader, ReaderFlags, bars_from_snapshot, parse_anchors

BASIS_SOURCE: Final = "analysis_main"

READERS: Final[dict[str, Reader]] = {
    **line_family.READERS,
    **box_family.READERS,
    **pattern_family.READERS,
    **fan_family.READERS,
}

READOUT_KINDS: Final[tuple[str, ...]] = tuple(
    kind for kind in get_args(ChartAssetKind) if kind in READERS
)
"""有几何读数的 kind，按 `ChartAssetKind` 的声明顺序排列；斐波那契读数住兄弟块。"""

TIME_BASED_KINDS: Final[frozenset[str]] = frozenset(
    {
        "trend_line",
        "ray",
        "parallel_channel",
        "anchored_vwap",
        "pattern_outline",
        "gann_fan",
        "fibonacci_fan",
        "measure",
    }
)
"""读数依赖锚点时间的 kind；其余几何读数只读价格，未来锚点不影响 values。"""


def geometry_readouts_for(
    chart_assets: Sequence[Mapping[str, Any]],
    *,
    snapshot: MarketAnalysisSnapshot | None,
    current_price: str | None = None,
    price_scale: PriceScale = "linear",
    anchored_snapshot_reader: Callable[[datetime], MarketAnalysisSnapshot | None] | None = None,
) -> list[dict[str, Any]]:
    """图上的手画资产 → 读数列表（顺序跟着 `chart_content` 不变）。

    `current_price` 是按下分析那一刻冻结的实时价（快照 `live_price`），喂距现价类
    字段；线价投影保持末根已收盘 K 基准。`price_scale="log"` 时与图表对数坐标对齐。
    """
    bars = bars_from_snapshot(snapshot, current_price=current_price, price_scale=price_scale)
    if bars is None:
        return []
    basis_block: dict[str, Any] = {
        "timeframe": bars.timeframe,
        "source": BASIS_SOURCE,
    }
    if bars.current_price is not None:
        basis_block["price"] = str(bars.current_price)
    if price_scale == "log":
        basis_block["price_scale"] = "log"
    readouts: list[dict[str, Any]] = []
    for obj in chart_assets:
        kind = obj.get("kind")
        if not isinstance(kind, str) or kind not in READERS:
            continue
        asset_id = obj.get("asset_id")
        entry: dict[str, Any] = {
            "asset_id": str(asset_id) if asset_id is not None else "",
            "kind": kind,
            "as_of": bars.as_of,
            "basis": dict(basis_block),
        }
        eval_bars = bars
        anchors, reason = parse_anchors(
            obj,
            kind,
            eval_bars,
            allow_projection=kind in TIME_BASED_KINDS,
        )
        # Anchored VWAP 锚点早于主分析窗口首根时，从本地行情库按 [anchor_time, last_closed] 重读完整区间。
        if (
            kind == "anchored_vwap"
            and anchors is not None
            and anchors[0].index is None
            and anchors[0].time is not None
            and anchors[0].time < eval_bars.times[0]
            and anchored_snapshot_reader is not None
        ):
            ext_snapshot = anchored_snapshot_reader(anchors[0].time)
            ext_bars = bars_from_snapshot(
                ext_snapshot, current_price=current_price, price_scale=price_scale
            )
            if ext_bars is not None:
                ext_anchors, ext_reason = parse_anchors(obj, kind, ext_bars, allow_projection=True)
                if ext_anchors is not None and ext_anchors[0].index is not None:
                    eval_bars = ext_bars
                    anchors = ext_anchors
                    reason = ext_reason
        if anchors is None:
            assert reason is not None
            entry.update(
                values={},
                readout_status="unavailable",
                projected=False,
                time_span_collapsed=False,
                unavailable_reason=reason,
            )
            readouts.append(entry)
            continue
        try:
            values, reason, flags = READERS[kind](anchors, eval_bars)
        except (InvalidOperation, Overflow):
            values, reason, flags = {}, "numeric_overflow", ReaderFlags()
        entry.update(
            values=values,
            readout_status=_readout_status(values, reason),
            projected=kind in TIME_BASED_KINDS and any(anchor.projected for anchor in anchors),
            time_span_collapsed=flags.time_span_collapsed,
        )
        if reason is not None:
            entry["unavailable_reason"] = reason
        readouts.append(entry)
    return readouts


def _readout_status(values: Mapping[str, Any], reason: str | None) -> str:
    """有原因但仍有可用值 → partial；没有 values → unavailable；否则 ok。"""
    if not values:
        return "unavailable"
    return "partial" if reason is not None else "ok"
