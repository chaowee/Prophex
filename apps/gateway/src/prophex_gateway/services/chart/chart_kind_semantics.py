"""手画工具 kind 的**模型语义表**。

这张表回答的是"锚点在这个工具里意味着什么"：哪个 index 是起点/终点/枢轴、domain 是线段还是
射线、哪些字段只是点击位置的副产物。它不复制前端的图标、颜色或绘制指引——那些是给人看的；
这里只写模型读 anchor 时需要知道的事。

语义表的 kind 集合由 `REQUIRED_ASSET_ANCHOR_COUNTS` 钉住（测试断言），锚点数也从那张表取，
不在这里再抄一遍。提示词只渲染**本次图上出现的 kind**，所以这张表不会整表塞进每次请求。
"""

from __future__ import annotations

from collections.abc import Iterable
from typing import Final, get_args

from prophex_gateway.contracts.generated import (
    ChartAssetKind,
)
from prophex_gateway.models.chart_objects import REQUIRED_ASSET_ANCHOR_COUNTS

#: 每种工具一句英文、一句中文。句子只写几何语义，不写 UI 绘制指引。
CHART_KIND_SEMANTICS: Final[dict[str, dict[str, str]]] = {
    "horizontal_line": {
        "en": "domain=horizontal; anchor 0 price is the level; anchor 0 time only records where it was clicked.",
        "zh": "domain=horizontal；锚点 0 的 price 是价位；锚点 0 的 time 只记录点击位置。",
    },
    "vertical_line": {
        "en": "domain=vertical; anchor 0 time is the line; anchor 0 price only records where it was clicked.",
        "zh": "domain=vertical；锚点 0 的 time 是这条线；锚点 0 的 price 只记录点击位置。",
    },
    "trend_line": {
        "en": "domain=segment; anchor 0 is the start, anchor 1 the end; bounded between them. A future endpoint beyond the last closed bar may be projected and is marked projected=true; the segment itself is not extrapolated.",
        "zh": "domain=segment；锚点 0 是起点、锚点 1 是终点；只画两点之间的线段。终点在最后一根已收盘 K 之后时可投影读取，标 projected=true；线段本身不延长。",
    },
    "ray": {
        "en": "domain=ray; anchor 0 is the origin, anchor 1 the direction point; extends forward through anchor 1.",
        "zh": "domain=ray；锚点 0 是原点、锚点 1 是方向点；从原点穿过方向点向前延长。",
    },
    "parallel_channel": {
        "en": "domain=channel; anchors 0→1 define the baseline, anchor 2 fixes the parallel boundary/width; anchor 2's position along the baseline does not change the width.",
        "zh": "domain=channel；锚点 0→1 定基线，锚点 2 定平行边界与宽度；锚点 2 沿基线移动不改变宽度。",
    },
    "anchored_vwap": {
        "en": "domain=anchored_vwap; anchor 0 time fixes the starting bar from which cumulative volume-weighted typical price ∑(TP·V)/∑V extends through as_of; anchor 0 price only records where it was clicked.",
        "zh": "domain=anchored_vwap；锚点 0 的 time 定起始 K 线，从该根累计典型价成交量加权均价 ∑(TP·V)/∑V 延伸至 as_of；锚点 0 的 price 只记录点击位置。",
    },
    "rectangle": {
        "en": "domain=box; anchors 0 and 1 are opposite corners; the renderer uses min/max, so their order is not geometric; readout position is relative to the price bounds only, not time containment.",
        "zh": "domain=box；锚点 0 与 1 是一对对角点；渲染取 min/max，先后顺序不带几何含义；读数里的 position 只表示现价相对价格上下界的位置，不是时间包含关系。",
    },
    "fibonacci_retracement": {
        "en": "domain=levels; anchor 0 is the 100% end, anchor 1 the 0% end; levels span between their times.",
        "zh": "domain=levels；锚点 0 是 100% 端、锚点 1 是 0% 端；各档落在两点时间之间。",
    },
    "fibonacci_extension": {
        "en": "domain=levels; anchor 0 start, anchor 1 end, anchor 2 pivot; levels use anchor 2 price as origin; anchor 2 time is not geometric.",
        "zh": "domain=levels；锚点 0 起点、1 终点、2 枢轴；各档以锚点 2 的 price 为原点；锚点 2 的 time 不带几何含义。",
    },
    "text": {
        "en": "domain=point; anchor 0 is the text position; note is the visible text content.",
        "zh": "domain=point；锚点 0 是文字位置；note 就是可见文字内容。",
    },
    "arrow": {
        "en": "domain=segment; anchor 0 is the tail, anchor 1 the head; bounded arrow.",
        "zh": "domain=segment；锚点 0 是起点、锚点 1 是箭头终点；有界箭头。",
    },
    "marker": {
        "en": "domain=point; anchor 0 is the marker position; note is an optional label.",
        "zh": "domain=point；锚点 0 是标记位置；note 是可选标签。",
    },
    "measure": {
        "en": "domain=segment; anchor 0 start, anchor 1 end; prices give delta/percent; time readout needs both timestamps in the window.",
        "zh": "domain=segment；锚点 0 起点、1 终点；价格给差值与百分比；时间读数要求两端都在窗口里。",
    },
    "risk_reward": {
        "en": "domain=box; anchor 0 entry, anchor 1 target, anchor 2 stop; stop time is not geometric; reward/risk use prices.",
        "zh": "domain=box；锚点 0 入场、1 目标、2 止损；止损的 time 不带几何含义；盈亏比由价格算。",
    },
    "harmonic": {
        "en": "domain=polyline; anchors 0-4 are X, A, B, C, D in chronological order; ratios (ab_xa, bc_ab, cd_bc, ad_xa, cd_xc) use prices, the polyline uses both coordinates; a ratio is a measured value, not a family verdict; bullish is true/false only for a strict chronological XABCD alternation, otherwise null; a ratio is null when its denominator leg is zero.",
        "zh": "domain=polyline；锚点 0-4 按时间先后依次是 X、A、B、C、D；比例（ab_xa、bc_ab、cd_bc、ad_xa、cd_xc）看价格，折线看两个坐标；比例是实测值，不是族判定；bullish 只在严格时间顺序的 XABCD 交替时给 true/false，否则 null；分母腿为 0 时该比例为 null。",
    },
    "pattern_outline": {
        "en": "domain=polyline; anchors 0→1 are the upper boundary, 2→3 the lower boundary; order is load-bearing; the readout projects both boundary lines to as_of.",
        "zh": "domain=polyline；锚点 0→1 是上线、2→3 是下线；顺序承载语义；读数把两条边界各自投影到 as_of。",
    },
    "gann_fan": {
        "en": "domain=fan; anchor 0 origin, anchor 1 scale point; the 1×1 ray passes through both; screen angle is not meaningful.",
        "zh": "domain=fan；锚点 0 原点、1 尺度点；1×1 射线穿过两点；屏幕上的视觉角度没有意义。",
    },
    "fibonacci_fan": {
        "en": "domain=fan; anchor 0 origin, anchor 1 trend point; the 100% ray passes through both; levels are ratios of the vertical rise.",
        "zh": "domain=fan；锚点 0 原点、1 趋势点；100% 射线穿过两点；各档是竖直高度的比例。",
    },
    "elliott_impulse": {
        "en": "domain=polyline; anchors 0-4 are points 1-2-3-4-5 in order; order is load-bearing.",
        "zh": "domain=polyline；锚点 0-4 依次是 1、2、3、4、5 点；顺序承载语义。",
    },
    "elliott_correction": {
        "en": "domain=polyline; anchors 0-2 are A, B, C in order; order is load-bearing.",
        "zh": "domain=polyline；锚点 0-2 依次是 A、B、C；顺序承载语义。",
    },
}


def render_kind_semantics(kinds: Iterable[str], language: str) -> list[str]:
    """只渲染本次出现的 kind，按 `ChartAssetKind` 的声明顺序稳定排列。"""
    order = {kind: index for index, kind in enumerate(get_args(ChartAssetKind))}
    present = {kind for kind in kinds if kind in CHART_KIND_SEMANTICS}
    zh = language.lower().startswith("zh")
    lines: list[str] = []
    for kind in sorted(present, key=lambda item: order[item]):
        count = REQUIRED_ASSET_ANCHOR_COUNTS[kind]
        text = CHART_KIND_SEMANTICS[kind]["zh" if zh else "en"]
        if zh:
            lines.append(f"- {kind}（{count} 个锚点）：{text}")
        else:
            lines.append(f"- {kind} ({count} anchor{'s' if count != 1 else ''}): {text}")
    return lines
