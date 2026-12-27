"""人工斐波那契图层的**比例读数**。

一件事要说清楚：**这不是结构识别**。这里回答"你画的这一段按斐波那契档位分别在哪里、
基准价离最近的那档有多远"——输入是人的动作（图上的锚点），不是市场。

**为什么要算好再送**：画布上每一档本来就标着 `61.8% 12345.67`
（`chart-overlay-definitions.ts` 的 `fibonacciRetracementFigures` / `fibonacciExtensionFigures`），
而模型只拿到裸锚点（`canvas_context.py` 的 `chart_content` 恰好四个键）。让它自己判断"价离
0.618 多远"= 让它做浮点减法，那正是最容易产出"自信但错"的数字的地方。

**跨端一致点**：档位表前后端各有一份（前端决定"线画在哪"，这一份决定"话怎么说"），锚点数量也各有
一份（`TOOL_META[*].requiredAnchors` ↔ `REQUIRED_ANCHOR_COUNTS`）。两对都由
`scripts/gates/gate-contract.node-test.mjs` 逐值钉相等——不一致的表现是静默的：模型报一个图上不存在的档，
或者一端把缺锚点的图层收下来、另一端把它当完整图层算出数来。**两条式子本身仍是两份实现**（这里与画布各写一遍），
没有门禁守着：改一端而不动另一端，读数就会指着一条画在别处的线说话。收拢成一份真源是待决项，
不是已成立的事实。

全程 `Decimal`：这里没有浮点输入，走 `float` 会把本模块想消除的噪声自己带进来。

**读不出不静默消失**：每条 fib 资产都有一条读数；锚点坏形状、两价相等、没有基准价
时给 `readout_status="unavailable"` + `unavailable_reason`，与几何读数的失败条目同一形状。
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation, Overflow
from typing import Any, Final

from prophex_gateway.contracts import SHARED_CONSTANTS, decimal_tuple
from prophex_gateway.contracts.generated import PriceScale
from prophex_gateway.models.chart_objects import (
    NO_BASIS_PRICE,
    REQUIRED_ASSET_ANCHOR_COUNTS,
)
from prophex_gateway.services.infra.price_decimal import (
    decimal_quantum,
    finite_decimal,
    pct_value,
    plain_decimal_str,
)

_MIN_FIB_QUANTUM: Final = Decimal("1e-12")

RETRACEMENT_LEVELS: Final[tuple[Decimal, ...]] = decimal_tuple(
    SHARED_CONSTANTS["fibonacci"]["retracement_levels"]
)
"""与前端画布回撤档位同源（来自 `contracts/shared_constants.json`）。"""

EXTENSION_LEVELS: Final[tuple[Decimal, ...]] = decimal_tuple(
    SHARED_CONSTANTS["fibonacci"]["extension_levels"]
)
"""与前端画布扩展档位同源（来自 `contracts/shared_constants.json`）。"""

BASIS_SOURCE: Final = "live_price"
"""基准价的**出处**写进数据里，不让读提示词的人猜"这个价是哪一刻的"。

基准价是按下分析（或 chat 读图）那一刻的实时价，由调用方冻结后传入；这里不自己取价。
"""

_LEVELS_BY_KIND: Final[dict[str, tuple[Decimal, ...]]] = {
    "fibonacci_retracement": RETRACEMENT_LEVELS,
    "fibonacci_extension": EXTENSION_LEVELS,
}
FIBONACCI_READOUT_KINDS: Final[tuple[str, ...]] = tuple(_LEVELS_BY_KIND)


def fibonacci_readouts_for(
    chart_assets: Sequence[Mapping[str, Any]],
    *,
    basis_price: str | None,
    price_scale: PriceScale = "linear",
) -> list[dict[str, Any]]:
    """图上的斐波那契资产 → 读数列表（顺序跟着输入不变）。

    输入刻意用 `chart_content` 的产物而不是 `ChartAssetResponse`：图上的内容已经全部是
    人确认过的（手画或识别后保留），这里不再判来源。
    """
    basis = finite_decimal(basis_price)
    readouts: list[dict[str, Any]] = []
    for obj in chart_assets:
        kind = obj.get("kind")
        if kind not in _LEVELS_BY_KIND:
            continue
        asset_id = str(obj.get("asset_id") or "")
        anchors = obj.get("anchors")
        if not isinstance(anchors, Sequence) or isinstance(anchors, (str, bytes)):
            readouts.append(_unavailable(asset_id, str(kind), "unreadable_anchor", basis))
            continue
        readout, reason = _readout(
            asset_id=asset_id,
            kind=str(kind),
            anchors=anchors,
            basis=basis,
            price_scale=price_scale,
        )
        if readout is None:
            readouts.append(_unavailable(asset_id, str(kind), reason or "unreadable_anchor", basis))
        else:
            readouts.append(readout)
    return readouts


def _unavailable(
    asset_id: str,
    kind: str,
    reason: str,
    basis: Decimal | None,
) -> dict[str, Any]:
    """一条 fib 资产的失败条目：保留身份与原因，不让它从读数块里消失。"""
    return {
        "asset_id": asset_id,
        "kind": kind,
        "readout_status": "unavailable",
        "unavailable_reason": reason,
        "projected": False,
        "time_span_collapsed": False,
        "basis": None if basis is None else {"price": str(basis), "source": BASIS_SOURCE},
    }


def _fib_quantum(prices: Sequence[Decimal], span: Decimal) -> Decimal:
    """防止小跨度整数锚点（如 100→102）因 `quantum=1` 将相邻斐波档位（最小间距 0.118）坍塌到同一值。"""
    quantum = decimal_quantum(prices)
    abs_span = abs(span)
    if abs_span > 0:
        min_step = abs_span * Decimal("0.1")
        while quantum > _MIN_FIB_QUANTUM and min_step < quantum:
            quantum /= Decimal(10)
    return quantum


def _readout(
    *,
    asset_id: str,
    kind: str,
    anchors: Sequence[Any],
    basis: Decimal | None,
    price_scale: PriceScale = "linear",
) -> tuple[dict[str, Any] | None, str | None]:
    """一条图层 → 一份读数；形状不对就是**没有读数**，不是"算出一个看着像的数"。

    新写入的图层不会有坏形状（`models/chart_objects.py` 的 `_validate_drawable_anchors` 把数量、
    非 `None`、有限三件事都验了，前端也不让半张图落库），但**读路径没有这道校验**：
    `ChartObjectPayload` 不验锚点。下面那两道判据（锚点数、价格可解析成有限 `Decimal`）防的就是
    历史脏行——它们不合格就不会往下走到算术。
    """
    if len(anchors) != REQUIRED_ASSET_ANCHOR_COUNTS[kind]:
        return None, "not_enough_anchors"
    parsed = [
        finite_decimal(anchor.get("price") if isinstance(anchor, Mapping) else None)
        for anchor in anchors
    ]
    # 过滤一次而不是逐位判：`[p for p in … if p is not None]` 让后面的算术都是 `Decimal`。
    prices = [price for price in parsed if price is not None]
    if len(prices) != len(parsed) or not prices:
        return None, "unreadable_anchor"
    first, second = prices[0], prices[1]
    pivot = prices[2] if kind == "fibonacci_extension" else None
    if first == second:
        # 区间长度为 0 时比例没有定义（硬算就是 0÷0）：这不是"退化到 0 档"，这是没有这一段。
        return None, "zero_span"
    if basis is None:
        # 没有现价基准就没有 nearest；档位本身可算，但这份读数的用途不完整，不硬造一个结论。
        return None, NO_BASIS_PRICE

    # 式子与画布同形：回撤 `second + (first − second) × level`（`fibonacciRetracementFigures`），
    # 扩展 `pivot + (end − start) × level`（`fibonacciExtensionFigures`，锚点顺序即 0=起点、1=终点、2=枢轴）。
    # 哪头是高哪头是低不用管——两项都带符号。
    # 回撤那一支用不到 `pivot`，于是它的类型带 None——数量与可解析性上面两道判据已经管完了。
    origin, span = (
        (second, first - second) if kind == "fibonacci_retracement" else (pivot, second - first)
    )
    if origin is None or span is None:
        return None, "unreadable_anchor"
    quantum = _fib_quantum(prices, span)
    try:
        if price_scale == "log":
            if any(price <= 0 for price in prices):
                return None, "non_positive_log_anchor"
            ln_origin = origin.ln()
            ln_span = (
                (first.ln() - second.ln())
                if kind == "fibonacci_retracement"
                else (second.ln() - first.ln())
            )
            computed = []
            for level in _LEVELS_BY_KIND[kind]:
                ln_val = ln_origin + ln_span * level
                if not ln_val.is_finite() or abs(ln_val) > Decimal("40"):
                    return None, "numeric_overflow"
                computed.append((level, ln_val.exp().quantize(quantum, ROUND_HALF_UP)))
        else:
            computed = [
                (level, (origin + span * level).quantize(quantum, ROUND_HALF_UP))
                for level in _LEVELS_BY_KIND[kind]
            ]
        # 起点在 0 上就没有"变化百分比"这回事（`Decimal` 除 0 直接抛）。报 null，不报 0。
        change_pct = None if first == 0 else pct_value((second - first) / abs(first) * 100)
        nearest = _nearest(computed, basis, quantum)
    except (InvalidOperation, Overflow):
        return None, "numeric_overflow"
    basis_block: dict[str, Any] = {"price": plain_decimal_str(basis), "source": BASIS_SOURCE}
    if price_scale == "log":
        basis_block["price_scale"] = "log"
    return {
        "asset_id": asset_id,
        "kind": kind,
        "readout_status": "ok",
        "projected": False,
        "time_span_collapsed": False,
        "leg": {
            "from": plain_decimal_str(first),
            "to": plain_decimal_str(second),
            "change_pct": change_pct,
        },
        # 回撤没有第三个输入，所以这里是 null——"没有"与"没算出来"必须长得不一样。
        "origin": None if pivot is None else plain_decimal_str(pivot),
        "levels": [
            {"ratio": float(level), "price": plain_decimal_str(price)} for level, price in computed
        ],
        "nearest": nearest,
        "basis": basis_block,
    }, None


def _nearest(
    computed: Sequence[tuple[Decimal, Decimal]], basis: Decimal, quantum: Decimal
) -> dict[str, Any]:
    """离基准价最近的那一档。

    平局（基准价正好落在两档正中间）**取比例小的那一档**并在这里定死：与 3.3 的通道顶点平局同一条
    理由——`nearest` 会进报告原文，不确定就是同一份输入两次跑出两句话。
    """
    distance, ratio, price = min(
        (
            (abs(basis - level_price), level_ratio, level_price)
            for level_ratio, level_price in computed
        ),
        key=lambda item: (item[0], item[1]),
    )
    price_text = plain_decimal_str(price)
    difference = basis - price
    if abs(difference) < quantum / 2:
        return {"ratio": float(ratio), "price": price_text, "distance_pct": 0.0, "direction": "at"}
    if price == 0:
        return {
            "ratio": float(ratio),
            "price": price_text,
            "distance_pct": None,
            "direction": "above" if difference > 0 else "below",
        }
    return {
        "ratio": float(ratio),
        "price": price_text,
        "distance_pct": pct_value(distance / abs(price) * 100),
        "direction": "above" if difference > 0 else "below",
    }
