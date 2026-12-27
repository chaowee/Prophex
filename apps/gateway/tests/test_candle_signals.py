"""末根形态的判据（迭代 3 识别域「K 线形态」里**零自造阈值**的那一半）。

这一族刻意只收"两条 OHLC 比大小就能定"的形状：吞没问的是**当前实体整块盖住前一根实体**并且两根
反色，十字问的是**开收相等**。放宽版（"实体不超过振幅某个比例也算十字"）需要一个没人核对过的
比例，那正是 挡掉的东西——少报一个形状不算错，给模型一个看着像结论的阈值才算错。

另一条同等要紧的判据在下面第一条用例里：词表（`models/technical.CandleSignalName`）里每个名字
都必须有生产者。只加名字不加判据的表现是那个形状永远 `active=False`，报告里那一格从此只会说
"没有"，而没有任何一处会红。
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import get_args

from prophex_gateway.contracts.generated import (
    CandleSignalName,
)
from prophex_gateway.models.technical import (
    MarketAnalysisSnapshot,
    MarketSnapshotCandle,
)
from prophex_gateway.services.technical.technical_analysis_service import TechnicalAnalysisService

BASE = datetime(2026, 1, 1, tzinfo=timezone.utc)


def _snapshot(rows: list[tuple[str, str, str, str]]) -> MarketAnalysisSnapshot:
    """`(open, high, low, close)` → 一份只关心末两根的快照。"""
    return MarketAnalysisSnapshot(
        symbol="BTCUSDT",
        timeframe="1h",
        candles=[
            MarketSnapshotCandle(
                ts=BASE + timedelta(hours=index),
                open=open_,
                high=high,
                low=low,
                close=close,
                volume="1000",
            )
            for index, (open_, high, low, close) in enumerate(rows)
        ],
    )


def _active(snapshot: MarketAnalysisSnapshot) -> set[str]:
    signals = TechnicalAnalysisService._candle_signals(snapshot)
    assert len(signals) == len({signal.name for signal in signals}), "同一个名字被发了两遍"
    return {signal.name for signal in signals if signal.active}


def test_every_name_in_the_vocabulary_has_a_producer() -> None:
    """词表加一个名字却忘了写判据 ⇒ 那个形状恒 `False`，报告里永远"没有"。这条把它变成红的。"""
    snapshot = _snapshot(
        [
            ("100.00", "101.00", "99.00", "99.50"),
            ("99.00", "103.00", "98.50", "102.50"),
        ]
    )
    produced = {signal.name for signal in TechnicalAnalysisService._candle_signals(snapshot)}

    assert produced == set(get_args(CandleSignalName))


def test_a_zero_body_does_not_make_both_wicks_long() -> None:
    """`upper_wick >= body * 1.5` 在实体为 0 时对任何影线都成立。

    平头一根（开=高=低=收）影线长度是 0，旧判据却把"长上影"和"长下影"同时发出去；
    普通十字也一样——两根互斥的形状一起亮，等于什么也没说。
    """
    flat = _active(
        _snapshot(
            [("100.00", "101.00", "99.00", "100.00"), ("100.00", "100.00", "100.00", "100.00")]
        )
    )
    assert "long_upper_wick" not in flat
    assert "long_lower_wick" not in flat

    # 墓碑十字仍然算长上影，而且只算上影：上影吃下整根范围的一半以上，下影几乎为零。
    gravestone = _active(
        _snapshot(
            [("100.00", "101.00", "99.00", "100.00"), ("100.00", "103.00", "99.90", "100.00")]
        )
    )
    assert "long_upper_wick" in gravestone
    assert "long_lower_wick" not in gravestone


def test_bullish_engulfing_is_a_bearish_bar_covered_by_the_next_bullish_body() -> None:
    # 前一根收在开之下（阴线 100→99），后一根收在开之上（阳线 98.5→102），实体 98.5-102 盖住 99-100。
    assert "bullish_engulfing" in _active(
        _snapshot([("100.00", "101.00", "99.00", "99.50"), ("98.50", "102.00", "98.00", "102.00")])
    )


def test_bearish_engulfing_is_the_mirror() -> None:
    # 前一根阳线 99→100，后一根阴线 101.5→98 的实体整块盖住它。
    active = _active(
        _snapshot([("99.00", "100.50", "98.50", "100.00"), ("101.50", "101.60", "97.50", "98.00")])
    )

    assert "bearish_engulfing" in active
    assert "bullish_engulfing" not in active


def test_identical_bodies_are_a_copy_not_an_engulfing() -> None:
    """两根实体分毫不差时没有任何东西被"吞"：这里要的是严格的一侧更大，不是 `>=` 两条都成立。"""
    assert _active(
        _snapshot([("100.00", "101.00", "99.00", "99.00"), ("100.00", "101.50", "98.50", "101.00")])
    ).isdisjoint({"bullish_engulfing", "bearish_engulfing"})


def test_same_colour_pair_cannot_engulf() -> None:
    """实体再大，只要两根同色就不是吞没形态——颜色这一半判据得单独钉住。

    这里当前实体 [98, 102] 确实整块盖住前一根的 [99, 100]，两根却都是阳线：盖得住，不叫吞。
    """
    active = _active(
        _snapshot([("99.00", "100.50", "98.50", "100.00"), ("98.00", "102.50", "97.50", "102.00")])
    )

    assert active.isdisjoint({"bullish_engulfing", "bearish_engulfing"})


def test_inside_and_outside_bars_stay_pure_comparisons() -> None:
    inside = _active(
        _snapshot(
            [("100.00", "110.00", "90.00", "105.00"), ("101.00", "105.00", "95.00", "102.00")]
        )
    )
    outside = _active(
        _snapshot(
            [("101.00", "105.00", "95.00", "102.00"), ("100.00", "110.00", "90.00", "105.00")]
        )
    )

    assert "inside_bar" in inside and "outside_bar" not in inside
    assert "outside_bar" in outside and "inside_bar" not in outside


def test_doji_accepts_micro_body_within_three_percent_of_range_and_rejects_flat_bar() -> None:
    """十字星要求真实振幅 > 0 且实体 <= 振幅 3%，消除高价合约最小跳动导致的恒假，同时拒绝零振幅一字线。"""
    assert "doji" in _active(_snapshot([("100.00", "103.00", "97.00", "100.00")]))
    assert "doji" in _active(_snapshot([("100.00", "103.00", "97.00", "100.15")]))
    assert "doji" not in _active(_snapshot([("100.00", "103.00", "97.00", "100.25")]))
    assert "doji" not in _active(_snapshot([("100.00", "100.00", "100.00", "100.00")]))


def test_two_identical_bars_are_neither_inside_nor_outside() -> None:
    """`<=` / `>=` 的写法会让同一根既"在里面"又"包住前一根"——两个互斥标签同时为真。"""
    active = _active(
        _snapshot(
            [("100.00", "104.00", "96.00", "102.00"), ("100.00", "104.00", "96.00", "102.00")]
        )
    )

    assert active.isdisjoint({"inside_bar", "outside_bar"})


def test_a_single_candle_snapshot_says_nothing_about_pairs() -> None:
    """只有一根时 `previous` 回落到同一根：所有"两根比出来"的判断都该沉默，而不是抛，也不该自指。"""
    active = _active(_snapshot([("100.00", "104.00", "96.00", "102.00")]))

    assert active == {"long_lower_wick"}
