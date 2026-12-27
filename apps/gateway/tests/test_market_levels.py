"""量分布位的判据（逐条值）。

这一层算的是**读数不是候选**，所以这里没有 id、没有决定流，只有两件事：桶宽与价值区按既定
口径走、以及"算不出来"有没有跟"算出来是某个值"分开。日历位已移除。
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

from prophex_gateway.models.technical import MarketSnapshotCandle
from prophex_gateway.services.market.market_levels import volume_profile_levels
from prophex_gateway.services.market.volume_profile_core import (
    BUCKET_WIDTH_DIVISOR,
    VALUE_AREA_SHARE,
)

BASE = datetime(2026, 1, 1, tzinfo=timezone.utc)


def _candle(
    index: int, *, low: str, high: str, close: str | None = None, volume: str = "1"
) -> MarketSnapshotCandle:
    return MarketSnapshotCandle(
        ts=BASE + timedelta(days=index),
        open=low,
        high=high,
        low=low,
        close=close if close is not None else high,
        volume=volume,
    )


# --- 量分布位（POC / VAH / VAL）------------------------------------------------


def _profile_candles() -> list[MarketSnapshotCandle]:
    """五根各占一个桶（桶宽 = 5/5 = 1）：量集中在第三根上，其余各 1。"""
    return [
        _candle(0, low="100", high="100.9", close="100.5", volume="1"),
        _candle(1, low="101", high="101.9", close="101.5", volume="1"),
        _candle(2, low="102", high="102.9", close="102.5", volume="10"),
        _candle(3, low="103", high="103.9", close="103.5", volume="1"),
        _candle(4, low="104", high="104.9", close="105.5", volume="1"),
    ]


def test_poc_is_the_midpoint_of_the_heaviest_bucket() -> None:
    """POC = 最大量桶的**桶中值**（§11.7）：第三根那 10 手把 POC 钉在 102–103 的正中。"""
    found = volume_profile_levels(_profile_candles(), reference_range=5.0)

    poc = next(item for item in found if item.kind == "poc")
    assert poc.price == "102.5"
    assert poc.window_bars == 5
    # POC 是轴心读数：不设失效，也没有迁移状态。
    assert poc.state is None


def test_the_value_area_takes_seventy_percent_and_reports_the_measured_share() -> None:
    """价值区 = 70% 成交量（CME 经典定值）：那一桶就吃了 10/14 = 71%，所以带就是它自己。

    VAH/VAL 取纳入桶的**上/下边界**（不是桶中值）：量分布是连续事实，桶中值是离散化假象。
    """
    found = {item.kind: item for item in volume_profile_levels(_profile_candles(), 5.0)}

    assert found["vah"].price == "103.0"
    assert found["val"].price == "102.0"
    assert found["vah"].value_area_pct == round(10 / 14, 4)
    assert found["vah"].value_area_pct is not None
    assert found["vah"].value_area_pct >= VALUE_AREA_SHARE
    # 收盘 105.5 站上了 VAH ⇒ 价值区迁移（§11.7）；POC 不设这个状态。
    assert found["vah"].state == "migrated"
    assert found["val"].state == "migrated"


def test_a_close_inside_the_band_leaves_the_value_area_where_it_is() -> None:
    candles = [
        *_profile_candles()[:4],
        _candle(4, low="104", high="104.9", close="102.5", volume="1"),
    ]

    found = {item.kind: item for item in volume_profile_levels(candles, 5.0)}

    assert found["vah"].state == "inside"


def test_the_value_area_expands_outward_until_it_reaches_the_share() -> None:
    """从 POC 桶起上下相邻桶**大者并入**：一个桶不够就继续吃，直到累计 ≥70%。"""
    candles = [
        # 两根分摊到相邻两个桶（各 2）：量不够 70%，必须往外扩
        _candle(0, low="100", high="102", close="101", volume="4"),
        _candle(1, low="102", high="102.5", close="102.2", volume="2"),
    ]

    found = {item.kind: item for item in volume_profile_levels(candles, 5.0)}

    # 三个桶各 2 手（4 手按区间比例分摊成 2+2，第三根 2 手独占一桶）：全吃下才是 100%。
    assert (found["val"].price, found["vah"].price) == ("100.0", "103.0")
    assert found["vah"].value_area_pct == 1.0


def test_a_tie_for_the_heaviest_bucket_takes_the_lower_one() -> None:
    """并列最重取**下方**桶：取向写下来，不让它取决于遍历顺序（同类的先例在别处也有）。"""
    candles = [
        _candle(0, low="100", high="100.9", close="100.5", volume="5"),
        _candle(1, low="101", high="101.9", close="101.5", volume="5"),
    ]

    found = {item.kind: item for item in volume_profile_levels(candles, 5.0)}

    assert found["poc"].price == "100.5"


def test_an_unmeasurable_bucket_width_yields_nothing() -> None:
    """桶宽量不出（中位振幅为 0）⇒ 一族都不产出，而不是回一个"0 到 0"的带。"""
    assert volume_profile_levels(_profile_candles(), reference_range=0.0) == []
    assert volume_profile_levels([], reference_range=5.0) == []


def test_a_window_without_volume_yields_nothing() -> None:
    """量全为 0 就没有分布可言：这一族记 `unavailable`，不假装价值区是某一段。"""
    candles = [_candle(0, low="100", high="101", volume="0")]

    assert volume_profile_levels(candles, 5.0) == []


def test_the_bucket_width_is_a_fifth_of_the_median_bar_range() -> None:
    """桶宽 = `reference_range / 5`（§11.7 定稿值）：它就是改这条判据的那一个数。"""
    assert BUCKET_WIDTH_DIVISOR == 5
    assert VALUE_AREA_SHARE == 0.70

    narrow = volume_profile_levels(_profile_candles(), reference_range=1.0)
    assert narrow != volume_profile_levels(_profile_candles(), reference_range=5.0)
