"""价格—指标背离读数：判据窄、算不出就不产出、且读数到得了模型。

`services/technical/divergence.py` 的模块 docstring 写了五条判据；这个文件逐条钉住它们，
外加一件容易漏掉的形状：**装配、计算、渲染各有测试，只有"透传那一行"的测试抓得住它被删掉**。

期望值不靠推算：金样本那 3 对相邻高点（6→18→30→45）与手工样本那条 `3→5` 的低点对，都是探针
在这两份序列上实测出来的。指标序列在这里是**故意造的对照量**（`1000 − close` 与"下标本身"），
因为这一层要判的是"价格与指标反向时给不给读数、不反向时忍不忍住"，而不是 RSI 算得对不对
（那件事住在 `tests/test_technical_indicators.py`）。
"""

from __future__ import annotations

import re
from collections.abc import Sequence
from datetime import datetime, timedelta, timezone

from _canvas_prompt_sample import _derivatives, _deterministic, _snapshot, _technical_facts
from _golden_candles import golden_candles

from prophex_gateway.contracts.generated import (
    DivergenceKind,
)
from prophex_gateway.models.prompting import PromptBuildRequest
from prophex_gateway.models.tasks import TaskCreateRequest, WorkflowConfig
from prophex_gateway.models.technical import (
    DivergenceReading,
    MarketSnapshotCandle,
)
from prophex_gateway.services.deterministic.constants import (
    DIVERGENCE_OPPOSITION_MAX_AGE_BARS,
)
from prophex_gateway.services.deterministic.plan_quality import divergence_opposition
from prophex_gateway.services.prompt_builder.prompt_builder_service import PromptBuilderService
from prophex_gateway.services.technical.divergence import (
    MAX_SPAN_BARS,
    SWING_WINDOW,
    divergence_readings,
)
from prophex_gateway.services.technical.swing_window import DEFAULT_WINDOW
from prophex_gateway.services.technical.technical_analysis_service import TechnicalAnalysisService

BASE = datetime(2026, 5, 1, tzinfo=timezone.utc)
Series = dict[str, list[float | None]]

# 一条下行的锯齿：低点 7 → 8 → 6，`alternating_chain(window=1)` 实测给出 6 个点、严格交替
# (low,1) (high,2) (low,3) (high,4) (low,5) (high,6)。指标取"下标本身"，于是唯一满足
# "价格严格更低而指标严格更高"的相邻同类对是 3 → 5。
SAW_V = [10.0, 8.0, 11.0, 9.0, 12.0, 7.0, 13.0, 6.0]


def _candles_from(values: Sequence[float]) -> list[MarketSnapshotCandle]:
    return [
        MarketSnapshotCandle(
            ts=BASE + timedelta(hours=row),
            open=f"{value - 1:.2f}",
            high=f"{value + 1:.2f}",
            low=f"{value - 1:.2f}",
            close=f"{value:.2f}",
            volume="1000",
        )
        for row, value in enumerate(values)
    ]


def _ohlc(candles: Sequence[MarketSnapshotCandle]) -> tuple[list[float], list[float]]:
    return (
        [float(candle.high) for candle in candles],
        [float(candle.low) for candle in candles],
    )


def _saw(
    values: Sequence[float] | None = None,
) -> tuple[list[MarketSnapshotCandle], list[float], list[float], Series]:
    """手工锯齿 + 一条"随下标上升"的指标：只有真正创新低的那对能出读数。"""
    candles = _candles_from(values or SAW_V)
    highs, lows = _ohlc(candles)
    series: list[float | None] = [float(row) for row in range(len(candles))]
    return candles, highs, lows, {"rsi": series, "macd_histogram": series}


def _golden() -> tuple[list[MarketSnapshotCandle], list[float], list[float], Series]:
    """金样本 + 一条"与价格反向"的指标：抬高的每个高点都该配出一条顶背离。"""
    candles = golden_candles()
    highs, lows = _ohlc(candles)
    series: list[float | None] = [1000.0 - float(candle.close) for candle in candles]
    return candles, highs, lows, {"rsi": series, "macd_histogram": series}


# --- 该出的时候 ---------------------------------------------------------------


def test_a_lower_low_against_a_rising_indicator_is_a_bullish_reading() -> None:
    """底背离：价格严格更低 + 指标严格更高 ⇒ `bullish_regular`，两条指标各一条（紧邻口径）。"""
    candles, highs, lows, series = _saw()
    found = divergence_readings(candles, highs, lows, series, window=1)
    adjacent = [item for item in found if item.pairing_mode == "adjacent"]

    assert [
        (item.kind, item.indicator, item.left_index, item.right_index) for item in adjacent
    ] == [
        ("bullish_regular", "macd_histogram", 3, 5),
        ("bullish_regular", "rsi", 3, 5),
    ]
    item = adjacent[0]
    # 价格取 K 线自己的字符串（不经浮点改写），指标按 `_format_number` 的四位。
    assert (item.left_price, item.right_price) == ("8.00", "6.00")
    assert (item.left_indicator, item.right_indicator) == ("3.0000", "5.0000")
    assert item.left_time == BASE + timedelta(hours=3)
    assert item.right_time == BASE + timedelta(hours=5)
    assert item.swing_window == 1
    # 右端距最后一根：8 根序列、右端在下标 5 ⇒ 还剩 2 根在它之后。
    assert item.bars_since_right == 2


def test_a_higher_high_against_a_falling_indicator_is_a_bearish_reading() -> None:
    """顶背离：金样本的高点在抬升，配上"与价格反向"的指标序列就该出读数。

    实测 3 对相邻高点（6→18、18→30、30→45）各出两条（两条指标），共 6 条；那 4 个低点也在抬升，
    所以底背离一条都不出——**没有**就是没有，不为了"两边都亮"而放宽判据。
    """
    candles, highs, lows, series = _golden()
    found = divergence_readings(candles, highs, lows, series)
    adjacent = [item for item in found if item.pairing_mode == "adjacent"]

    assert [item.kind for item in adjacent] == ["bearish_regular"] * 6
    assert sorted({(item.left_index, item.right_index) for item in adjacent}) == [
        (6, 18),
        (18, 30),
        (30, 45),
    ]
    assert {item.indicator for item in adjacent} == {"macd_histogram", "rsi"}
    # 都在抬升的高点之间**只有顶背离**——就近匹配那条更宽，但它不会把底背离制出来。
    assert {item.kind for item in found} == {"bearish_regular"}


def test_the_nearest_match_mode_only_adds_the_pairs_the_adjacent_rule_missed() -> None:
    """两种口径**互补**，不是两遍扫描。

    同一对报两遍只会让"有 30 条背离"这种数字虚高，而读者看不出其中一半是重复。所以
    就近匹配只补紧邻漏掉的：它的左端一定更早（跨过了中间那些不满足反向的极值）。
    """
    candles, highs, lows, series = _golden()
    found = divergence_readings(candles, highs, lows, series)
    adjacent = {
        (item.left_index, item.right_index) for item in found if item.pairing_mode == "adjacent"
    }
    nearest = [item for item in found if item.pairing_mode == "nearest_match"]

    assert nearest, "就近匹配一条都没出，那这条断言是空的"
    for item in nearest:
        assert (item.left_index, item.right_index) not in adjacent
    # 每条右端上：紧邻那条的左端更近（更晚），就近匹配那条伸得更远——**后半句是这条用例的要点**。
    for right in {item.right_index for item in nearest}:
        nearest_left = min(item.left_index for item in nearest if item.right_index == right)
        adjacent_left = max(
            (left for left, pair_right in adjacent if pair_right == right), default=None
        )
        assert adjacent_left is not None, "就近匹配应与某条相邻口径落在同一个右端上"
        assert nearest_left < adjacent_left


def test_readings_are_newest_first_so_the_recent_one_is_read_first() -> None:
    """**最近优先**，且每条自带"距现在多少根"。

    旧顺序是按 `right_index` 升序——最近的一条落在十七条的末尾，而"这一条离现在多少根"
    恰恰是它最重要的属性。实测里模型对那条离现在 35 根的读数一个字都没提。
    """
    candles, highs, lows, series = _golden()
    found = divergence_readings(candles, highs, lows, series)

    bars = [item.bars_since_right for item in found]
    assert bars == sorted(bars)
    assert all(item.bars_since_right == len(candles) - 1 - item.right_index for item in found)
    # 同一右端上紧邻口径排在前面：两种口径都报同一件事时，先读到的该是更严格的那个。
    first = found[0]
    same_right = [item for item in found if item.right_index == first.right_index]
    assert same_right[0].pairing_mode == "adjacent"


def test_only_the_indicators_actually_supplied_are_compared() -> None:
    """一条指标缺席时另一条照算：给出 3 条，而不是改口说"没有背离"。"""
    candles, highs, lows, series = _golden()
    only_rsi: Series = {"rsi": series["rsi"]}
    found = divergence_readings(candles, highs, lows, only_rsi)
    adjacent = [item for item in found if item.pairing_mode == "adjacent"]

    assert len(adjacent) == 3
    assert {item.indicator for item in found} == {"rsi"}


# --- 不该出的时候 -------------------------------------------------------------


def test_a_flat_indicator_is_not_a_divergence() -> None:
    """指标端一模一样（常数）时不构成"反向"：价格动而指标不动 ⇒ 一条都不出。"""
    candles, highs, lows, _ = _saw()
    flat: list[float | None] = [50.0] * len(candles)
    found = divergence_readings(
        candles, highs, lows, {"rsi": flat, "macd_histogram": flat}, window=1
    )

    assert found == []


def test_equal_extremes_are_not_a_divergence() -> None:
    """两个同类极值**同价**时也没有背离：判据要的是严格更低 / 严格更高。

    这里把两个高点造成等价（13 与 13），指标仍随下标上升，于是低点对仍出、等价高点对不出顶背离。
    """
    candles, highs, lows, series = _saw([10.0, 8.0, 12.0, 9.0, 12.0, 7.0, 13.0, 6.0])
    found = divergence_readings(candles, highs, lows, series, window=1)

    assert {item.kind for item in found} == {"bullish_regular"}
    assert all(item.left_price != item.right_price for item in found)


def test_an_indicator_still_warming_up_at_an_end_skips_that_pair() -> None:
    """预热不足（`None`）时跳过这一对，不猜一个数进来（更不把右端写成 `0.0000`）。"""
    candles, highs, lows, series = _saw()
    holed: list[float | None] = list(series["rsi"])
    holed[5] = None
    found = divergence_readings(
        candles, highs, lows, {"rsi": holed, "macd_histogram": holed}, window=1
    )

    assert found == []


def test_inputs_that_do_not_line_up_yield_nothing_rather_than_a_guess() -> None:
    """序列长度不齐 = 调用方把两份账拼错了：给空，不索引越界、也不产出。"""
    candles, highs, lows, series = _saw()

    assert divergence_readings([], [], [], series) == []
    assert divergence_readings(candles, highs, lows[:3], series, window=1) == []
    assert divergence_readings(candles, highs, lows, {}) == []
    mismatched: Series = {"rsi": series["rsi"][:4], "macd_histogram": series["macd_histogram"]}
    found = divergence_readings(candles, highs, lows, mismatched, window=1)

    # 对不上长度的那条指标整条缺席（不猜），另一条照算。
    assert {item.indicator for item in found} == {"macd_histogram"}


def test_only_adjacent_same_kind_extremes_are_compared() -> None:
    """紧邻口径：**不跨点挑最极端的那一对**。

    这条判据的存在理由是"事后选点"：任何序列都能找到一对满足反向条件的极值，那样一条读数既不可
    复现也不预测任何东西。`(3, 5)` 是相邻的两个低点；`(1, 5)` 中间隔着下标 3 那个低点——
    它由**就近匹配**那条口径产出（单独标着 `pairing_mode`），两条必须在读数里分得开。
    """
    candles, highs, lows, series = _saw()
    found = divergence_readings(candles, highs, lows, series, window=1)
    adjacent = [item for item in found if item.pairing_mode == "adjacent"]
    nearest = {item.left_index for item in found if item.pairing_mode == "nearest_match"}

    assert {(item.left_index, item.right_index) for item in adjacent} == {(3, 5)}
    assert nearest == {1}


# --- 形状与口径 ---------------------------------------------------------------


def test_the_swing_window_is_recorded_on_every_reading() -> None:
    """窗口写在每条读数里：分析层这份宽度与检测层被用户调过的那份可以不是同一个数。"""
    candles, highs, lows, series = _golden()

    assert SWING_WINDOW == DEFAULT_WINDOW
    for window in (3, 5, 7):
        found = divergence_readings(candles, highs, lows, series, window=window)
        assert found, f"window={window} 上一条读数都没有，那这两条断言是空的"
        assert all(item.swing_window == window for item in found)
        assert all(item.left_index < item.right_index for item in found)


def test_pairs_wider_than_the_span_cap_are_not_emitted() -> None:
    """跨度上限 100 根：右端新不代表两端近。

    两低点 5 与 125 相隔 120 根，满足"价格更低、指标更高"，但比较基准跨了 120 根——
    这种对是历史背景，不是当期动能证据，不产出。
    """
    values = [200.0 - index * 0.5 for index in range(6)]
    values[5] = 190.0
    values += [190.0 + 30.0 * index / 60 for index in range(1, 61)]
    values += [220.0 - 40.0 * index / 60 for index in range(1, 61)]
    values += [180.0 + index for index in range(1, 11)]
    candles = _candles_from(values)
    highs, lows = _ohlc(candles)
    series: Series = {"rsi": [float(index) for index in range(len(values))]}

    found = divergence_readings(candles, highs, lows, series)

    assert 125 - 5 > MAX_SPAN_BARS
    assert found == []


def test_two_calls_on_the_same_inputs_are_identical() -> None:
    """纯函数：不读库、不读时钟，所以同输入必同输出（顺序也稳定）。"""
    candles, highs, lows, series = _golden()
    first = divergence_readings(candles, highs, lows, series)
    second = divergence_readings(candles, highs, lows, series)

    assert [item.model_dump() for item in first] == [item.model_dump() for item in second]


def test_compute_fills_the_field_and_the_appendix_carries_it() -> None:
    """`compute` 真的填了这个字段，且技术附录的 `core` 带着它到模型眼前。

    金样本（61 根）上实测 1 条，落在 18→30 那对相邻高点：价格 105.10→106.30 抬高，而 RSI
    70.11→67.80 回落。**这条用例必须建在真有读数的样本上**：8 根的锯齿样本 RSI 全在预热期、
    清单为空，那时 `isinstance` 与 `all(...)` 恒成立，删掉装配那一行也不会红——这条用例
    钉的就是这个形状。

    **同一样本上只剩 RSI 这一条**：MACD 柱采用参照侧的种子约定之后，它要到第 34 根
    （26 + 9 − 1）才有值——参照侧（pandas-ta 的 `MACDs_9`）同样是第 33 根起。那一条
    MACD 柱背离读的是"从第 0 根就带着种子推出来"的序列，是本仓自己的口径带来的读数，
    不是参照侧口径下存在的东西。样本足够长时（分析窗口 600 根）它照旧会出现。
    """
    # 4h 周期下 `window_for_timeframe(DEFAULT_WINDOW, "4h") == SWING_WINDOW (5)`，对应金样本的 5 根半宽基线。
    snapshot = _snapshot().model_copy(update={"timeframe": "4h", "candles": golden_candles()})
    facts = TechnicalAnalysisService().compute(snapshot)

    # 只钉**紧邻口径**那些条：就近匹配是同期加进来的更宽的一层，它的对由它自己的用例钉
    # （`test_the_nearest_match_mode_only_adds_the_pairs_the_adjacent_rule_missed`）。
    adjacent = [item for item in facts.divergence_readings if item.pairing_mode == "adjacent"]
    assert [
        (item.kind, item.indicator, item.left_index, item.right_index) for item in adjacent
    ] == [
        ("bearish_regular", "rsi", 18, 30),
    ]
    rsi_reading = next(item for item in adjacent if item.indicator == "rsi")
    assert (rsi_reading.left_price, rsi_reading.right_price) == ("105.10", "106.30")
    assert (rsi_reading.left_indicator, rsi_reading.right_indicator) == ("70.1099", "67.7986")
    assert rsi_reading.swing_window == SWING_WINDOW
    # 跨度从左右下标派生：右端新不代表两端近，LLM 需要这一格才读得准。
    assert rsi_reading.span_bars == rsi_reading.right_index - rsi_reading.left_index
    assert rsi_reading.model_dump(mode="json")["span_bars"] == 12

    request = PromptBuildRequest(
        persona="Technical",
        output_language="zh-CN",
        task=TaskCreateRequest(symbol="BTCUSDT", workflow=WorkflowConfig(core_steps=["technical"])),
        snapshot=snapshot,
        technical_facts=_technical_facts().model_copy(
            update={"divergence_readings": facts.divergence_readings}
        ),
        deterministic_analysis=_deterministic(),
        derivatives_context=_derivatives(),
    )
    block = PromptBuilderService()._build_technical_appendix(request)

    assert block.divergence_readings == [
        item.model_dump(mode="json") for item in facts.divergence_readings
    ]


# --- 与方案方向相反时的分歧提示 -------------------------------------------------


def _reading(
    kind: DivergenceKind = "bearish_regular", *, bars_since_right: int = 1, right_index: int = 10
) -> DivergenceReading:
    return DivergenceReading(
        kind=kind,
        indicator="rsi",
        pairing_mode="adjacent",
        swing_window=SWING_WINDOW,
        left_index=right_index - 5,
        right_index=right_index,
        left_time=BASE,
        right_time=BASE,
        left_price="1",
        right_price="2",
        left_indicator="1",
        right_indicator="0",
        bars_since_right=bars_since_right,
    )


def test_the_appendix_note_names_only_keys_that_exist() -> None:
    """附录注解点名的标识符必须真的在那份载荷里。

    踩过的那次：注解写的是 `core.divergence_readings`，而附录是**平铺 JSON**——`core` 只是
    `TechnicalFactsPromptBlock` 的内部字段名，渲染时被 `{**core, "auxiliary": …, "candle_signals": …}`
    展开掉了。模型照着这个路径去找会找不到，而这类"字段名抄错"不红任何门禁。

    判据：注解里每个 snake_case 标识符必须是**附录载荷里真的存在的键**（任何深度——注解
    逐块讲读法，点点名到 `bandwidth_context` / `senkou_a` 这一层）、或是模型真能引用的名字
    （`persona_layers` 的表）、或是某条读数的键、或是 `pairing_mode` 的字面量。
    """
    from typing import get_args

    from prophex_gateway.contracts.generated import DivergencePairingMode, MaFanOrder
    from prophex_gateway.models.technical import DivergenceReading
    from prophex_gateway.services.prompt_builder.persona_layers import all_citable_sources
    from prophex_gateway.services.prompt_builder.sections import format_technical_appendix_note

    # 4h 周期下 `window_for_timeframe(DEFAULT_WINDOW, "4h") == SWING_WINDOW (5)`，对应金样本的 5 根半宽基线。
    snapshot = _snapshot().model_copy(update={"timeframe": "4h", "candles": golden_candles()})
    facts = TechnicalAnalysisService().compute(snapshot)
    request = PromptBuildRequest(
        persona="Technical",
        output_language="zh-CN",
        task=TaskCreateRequest(symbol="BTCUSDT", workflow=WorkflowConfig(core_steps=["technical"])),
        snapshot=snapshot,
        technical_facts=facts,
        deterministic_analysis=_deterministic(),
        derivatives_context=_derivatives(),
    )
    block = PromptBuilderService().build(request).technical_facts
    assert block is not None
    payload_keys = _all_keys(block.model_dump(mode="json"))
    # 注解说的是给模型读的东西，所以它点名"另一层里的块"（`backgrounds` 那种）也该认——
    # 那些名字在提示词里真实存在，判据是"点名的东西真的在"，不是"只能点这一层"。
    cross_layer_keys = set(all_citable_sources())
    reading_keys = (
        set(DivergenceReading.model_fields)
        | set(get_args(DivergencePairingMode))
        | set(get_args(MaFanOrder))
    )

    for language in ("zh-CN", "en-US"):
        note = format_technical_appendix_note(language)
        named = set(re.findall(r"[a-z][a-z0-9]*_[a-z0-9_]+", note))
        assert named, f"{language} 注解里一个字段名都没点到，那这条断言是空的"
        unknown = sorted(named - payload_keys - cross_layer_keys - reading_keys)
        assert not unknown, f"{language} 注解点名了附录里不存在的名字：{unknown}"
        # 两种口径的名字都要说清（它们决定读者怎么解释这一格）。
        assert "adjacent" in note and "nearest_match" in note


def _all_keys(payload: object) -> set[str]:
    """递归收集载荷里出现过的所有键（任何深度）。

    注解逐块讲读法，点到的名字落在子块里（`bandwidth_context`、`senkou_a`、`active`…），
    只收顶层键会让正确的注解红得没有道理。
    """
    keys: set[str] = set()
    if isinstance(payload, dict):
        for key, value in payload.items():
            keys.add(str(key))
            keys |= _all_keys(value)
    elif isinstance(payload, list):
        for item in payload:
            keys |= _all_keys(item)
    return keys


def test_a_recent_opposing_divergence_becomes_a_divergence_note() -> None:
    """顶背离反对做多、底背离反对做空；提示里带上口径、指标与年龄，读者能回去核对。"""
    long_note = divergence_opposition([_reading("bearish_regular")], "long")
    short_note = divergence_opposition([_reading("bullish_regular")], "short")

    assert long_note is not None and long_note.startswith(
        "technical.divergence_opposes_plan_direction:bearish_regular/rsi/adjacent"
    )
    assert "1bars" in long_note
    assert short_note is not None and "bullish_regular" in short_note


def test_a_divergence_pointing_the_same_way_is_not_a_note() -> None:
    """同向的背离不是分歧：做多时底背离是支持，不是提示。"""
    assert divergence_opposition([_reading("bullish_regular")], "long") is None
    # 中性没有可反对的方向，所以也不产出。
    assert divergence_opposition([_reading("bearish_regular")], "neutral") is None


def test_a_stale_divergence_is_not_a_note() -> None:
    """超过时效的读数只是历史背景——它由读数自带的 `bars_since_right` 说出来，
    不该在这里冒充"当下的提示"。"""
    fresh = DIVERGENCE_OPPOSITION_MAX_AGE_BARS
    assert divergence_opposition([_reading(bars_since_right=fresh)], "long") is not None
    assert divergence_opposition([_reading(bars_since_right=fresh + 1)], "long") is None


def test_the_note_picks_the_most_recent_opposing_reading() -> None:
    """同一方向上有好几条时取**最靠右**的那条：提示说的是最近发生的事。"""
    older = _reading(right_index=8, bars_since_right=5)
    newer = _reading(right_index=20, bars_since_right=1)

    note = divergence_opposition([older, newer], "long")

    assert note is not None and note.endswith("@1bars")


def test_no_readings_means_no_note() -> None:
    """空清单是结论（"算了没测到"），不是"有背离但我不说"——不产出提示。"""
    assert divergence_opposition([], "long") is None


def test_the_tie_at_one_right_end_falls_to_the_adjacent_reading() -> None:
    """同一个右端上两种口径都成立时，提示说的是**紧邻**那条。

    平局规则没写在 docstring 里，而它是有后果的：`adjacent` 是更严格的口径，提示里报它
    更保守；读数清单本身也按"紧邻在前"排（`_order_key`），两处必须同向，否则同一件事
    在两个地方给不同答案。
    """
    adjacent_reading = _reading(right_index=20, bars_since_right=1).model_copy(
        update={"pairing_mode": "adjacent", "left_index": 15}
    )
    nearest_reading = _reading(right_index=20, bars_since_right=1).model_copy(
        update={"pairing_mode": "nearest_match", "left_index": 4}
    )

    note = divergence_opposition([adjacent_reading, nearest_reading], "long")

    assert note is not None and "/adjacent@" in note


def test_a_timeframe_aware_note_carries_the_wall_clock_annotation() -> None:
    """带周期时提示追加墙钟换算——"21 根前"在周线上是"约 5 个月"，
    读者不该自己去乘。换算用 `TIMEFRAME_MS`，阈值本身不动（仍是 bar 口径）。"""
    reading = _reading(bars_since_right=21)

    note = divergence_opposition([reading], "long", timeframe="1w")

    assert note is not None and note.endswith("@21bars（约 5 个月）")
    # 阈值仍按 bar 口径：同周期下 30 根仍在窗内，换算跟着 bar 数走（30 周 ≈ 7 个月）。
    fresh = divergence_opposition([_reading(bars_since_right=30)], "long", timeframe="1w")
    assert fresh is not None and fresh.endswith("@30bars（约 7 个月）")


def test_an_unknown_timeframe_omits_the_annotation() -> None:
    """周期认不出 → 不加标注，也不编数（沿 `_snapshot_coverage_boundary` 的先例）。"""
    note = divergence_opposition([_reading(bars_since_right=21)], "long", timeframe="5m")

    assert note is not None and note.endswith("@21bars")
    assert "（约" not in note


def test_nearest_match_never_swallows_earlier_divergence_across_indicators() -> None:
    """不同指标各自独立查找最近匹配背离，新增指标不得吞掉既有指标更早的 nearest_match。"""
    values = [12.0, 10.0, 13.0, 9.0, 13.0, 8.0, 13.0, 7.0, 12.0]
    candles = _candles_from(values)
    highs, lows = _ohlc(candles)
    rsi: list[float | None] = [50.0, 10.0, 50.0, 30.0, 50.0, 30.0, 50.0, 25.0, 50.0]
    obv: list[float | None] = [50.0, 40.0, 50.0, 20.0, 50.0, 30.0, 50.0, 25.0, 50.0]

    only_rsi = divergence_readings(candles, highs, lows, {"rsi": rsi}, window=1)
    with_obv = divergence_readings(candles, highs, lows, {"obv": obv, "rsi": rsi}, window=1)

    rsi_only_pairs = [(r.left_index, r.right_index) for r in only_rsi if r.indicator == "rsi"]
    rsi_with_obv_pairs = [(r.left_index, r.right_index) for r in with_obv if r.indicator == "rsi"]
    assert (1, 7) in rsi_only_pairs
    assert rsi_with_obv_pairs == rsi_only_pairs
