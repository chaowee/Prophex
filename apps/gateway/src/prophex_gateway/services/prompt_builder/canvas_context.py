"""画布上下文汇编器：把此刻图上的 **ChartAsset** 收进这一次分析的输入。

架构基线是 **落在图上的就是人的**：图上只有手画资产，分析不跑检测。
三处刻意的形状决定：

- **定形而不是 `model_dump(exclude=...)`**：载荷形状是契约，显式列键才不会静默多带一个
  `style` 出去。颜色与线宽是显示，不是证据。
- **当前几何是分析事实**：`anchors` 来自资产当前的几何。
- **派生值不塞进 `chart_content`**：比例与几何读数是系统按图上几何算出来的，住在
  `fibonacci_readouts` / `geometry_readouts` 两个兄弟块。
"""

from __future__ import annotations

from collections.abc import Sequence
from datetime import datetime
from typing import Any

from prophex_gateway.models.chart_objects import ChartAssetResponse
from prophex_gateway.services.market.market_levels import LevelReadout


def filter_visible_assets(
    assets: Sequence[ChartAssetResponse],
    *,
    timeframe: str | None = None,
    window_start: datetime | None = None,
    window_end: datetime | None = None,
) -> list[ChartAssetResponse]:
    """与前端画布可见性规则保持同构：过滤隐藏图层、非当前周期受限图层及窗口外图层。"""
    visible: list[ChartAssetResponse] = []
    for asset in assets:
        if asset.style.get("hidden") is True:
            continue
        if (
            timeframe is not None
            and asset.visibility_mode != "all"
            and timeframe not in asset.visibility_timeframes
        ):
            continue
        if (
            window_end is not None
            and asset.visibility_start_at is not None
            and asset.visibility_start_at > window_end
        ):
            continue
        if (
            window_start is not None
            and asset.visibility_end_at is not None
            and asset.visibility_end_at < window_start
        ):
            continue
        visible.append(asset)
    return visible


def chart_content_payloads(
    assets: Sequence[ChartAssetResponse],
    *,
    timeframe: str | None = None,
    window_start: datetime | None = None,
    window_end: datetime | None = None,
) -> list[dict[str, Any]]:
    """图上的可见资产 → `chart_content` 的条目：平铺、一条一个资产、按目标周期可见性过滤。"""
    filtered = filter_visible_assets(
        assets, timeframe=timeframe, window_start=window_start, window_end=window_end
    )
    return [_payload(index, asset) for index, asset in enumerate(filtered, start=1)]


def _display_label(index: int, asset: ChartAssetResponse) -> str:
    anchor_part = f" @ {asset.anchors[0].price}" if asset.anchors else ""
    note_part = f" ({asset.note.strip()})" if asset.note and asset.note.strip() else ""
    return f"#{index} {asset.kind}{anchor_part}{note_part}"


def _payload(index: int, asset: ChartAssetResponse) -> dict[str, Any]:
    return {
        "asset_id": asset.asset_id,
        "display_label": _display_label(index, asset),
        "kind": asset.kind,
        "anchors": [anchor.model_dump(mode="json") for anchor in asset.anchors],
        "note": asset.note,
    }


#: 量分布位读数 → `backgrounds[timeframe].levels` 的条目：**平铺、一条一个位、原样**。
def level_payloads(readouts: Sequence[LevelReadout]) -> list[dict[str, Any]]:
    """与 `chart_content` 同一条定形口径：显式列键，不做 `model_dump`。

    这里刻意**不带** `unavailable`——载荷是给模型的阅读材料，不是界面账本；算不出的族就是
    不出条目（"这里没有"不等于"它不存在"，那句话写在注解里）。
    """
    return [
        {
            "kind": item.kind,
            "price": item.price,
            "window_bars": item.window_bars,
            "value_area_pct": item.value_area_pct,
            "state": item.state,
        }
        for item in readouts
    ]


def chart_context_section(
    chart_content: Sequence[dict[str, Any]],
    fibonacci_readouts: Sequence[dict[str, Any]],
    geometry_readouts: Sequence[dict[str, Any]],
) -> dict[str, Any]:
    """这一次分析的画布上下文那一格：**一个 section、三个键，恒在**。

    三个键都恒在，即使其中一个是空数组：显式送出空格，模型才知道"这一格存在且没有东西"，
    而不是自己去想象一份。`chart_content` 为空就是图上没有资产——那是一条事实，不是缺席。
    """
    return {
        "chart_content": list(chart_content),
        "fibonacci_readouts": list(fibonacci_readouts),
        "geometry_readouts": list(geometry_readouts),
    }
