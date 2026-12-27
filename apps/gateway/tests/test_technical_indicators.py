from datetime import datetime, timedelta, timezone
from inspect import signature

import pytest

from prophex_gateway.models.technical import (
    IndicatorSpec,
    MarketAnalysisSnapshot,
    MarketSnapshotCandle,
)
from prophex_gateway.services.infra.price_metrics import atr_to_price_ratio
from prophex_gateway.services.technical.indicators import (
    RSI_PERIOD,
    _adx,
    _atr,
    _bollinger_bandwidth_state,
    _macd_cross_signal,
    _macd_histogram_state,
    _macd_zero_axis,
    _numeric_indicator,
    _rsi,
    _rsi_zone,
)
from prophex_gateway.services.technical.technical_analysis_service import TechnicalAnalysisService


def test_the_rsi_prose_names_the_period_the_math_actually_uses() -> None:
    """文案里那个 "RSI(14)" 必须就是 `_rsi` 的默认周期。

    图上那条 RSI 是用户配置的 6/12/24，与报告里这个数**不是同一条线**；句子不带周期时，
    "RSI 72" 在两端各说一件事，而报告会引用报告里那个数。这里比的是常量与算法默认值同源，
    所以改周期不会让这句话悄悄说谎。
    """
    default = signature(_rsi).parameters["period"].default

    assert default == RSI_PERIOD
    assert _rsi_zone(72.0)[1].startswith(f"RSI({RSI_PERIOD}) 72 ")
    assert _rsi_zone(72.0, period=6)[1].startswith("RSI(6) 72 ")
    assert _rsi_zone(15.0)[1].startswith(f"RSI({RSI_PERIOD}) 15 ")


def test_indicator_helpers_preserve_empty_and_latest_value_semantics() -> None:
    indicator = _numeric_indicator([1.0, None, 3.141592], digits=2)

    assert indicator.value == "3.14"
    assert indicator.previous is None
    assert _adx([], [], []) == ([], [], [])


def test_macd_helper_classifies_crosses_and_histogram_changes() -> None:
    assert _macd_zero_axis(None) == "unknown"
    assert _macd_zero_axis(0.0) == "at_zero"
    assert _macd_cross_signal(2.0, 0.5, 1.0, 1.0) == "bullish_cross"
    assert _macd_cross_signal(0.5, 2.0, 1.0, 1.0) == "bearish_cross"
    assert _macd_histogram_state(3.0, 1.0) == "expanding"
    assert _macd_histogram_state(1.0, 3.0) == "contracting"


def test_the_structure_context_zones_are_the_window_20_ones_verbatim() -> None:
    """`structure_context` 的两个区间与多窗口里 `window==20` 那条**逐字相同**。

    两者同窗、同极值、同带宽公式地各算一遍——同一份 JSON 里那一对数字有两个来源。前者
    派生自后者。这里连**格式**一起比（`_format_number` 的四位小数）：两边各自格式化也会漂，
    而模型读到的是格式化之后的那两个串。

    不足 20 根时多窗口那条整条不产出，兜底仍要给出区间（同一个公式的第二次调用是**刻意的**，
    唯一一份在 `_range_zone`）。
    """
    highs = [100.0 + index * 0.7 + (index % 5) for index in range(40)]
    lows = [value - 3.0 for value in highs]
    closes = [value - 1.0 for value in highs]
    atr_values = _atr(highs, lows, closes)

    windows = TechnicalAnalysisService._multi_window_structure(highs, lows, closes, atr_values)
    primary = next(item for item in windows if item.window == 20)
    context = TechnicalAnalysisService._structure_context(highs, lows, closes, atr_values, primary)

    assert context.support_zone == primary.support_zone
    assert context.resistance_zone == primary.resistance_zone

    # 短序列：多窗口一条都没有，兜底照样给出一对方向正确的区间。
    short = TechnicalAnalysisService._structure_context(
        highs[:8], lows[:8], closes[:8], atr_values[:8], None
    )
    assert float(short.support_zone.upper) >= float(short.support_zone.lower)
    assert float(short.resistance_zone.upper) >= float(short.resistance_zone.lower)


def test_bollinger_helper_returns_code_display_and_width_together() -> None:
    """口径与文案**成对**产出：下游按口径判定、模型按文案理解，二者不许各改各的。

    `contracting` 这一档是本轮补的——文案里早就有"收缩"，枚举里却没有它，于是
    `volatility_regime` 读带宽时永远读不到"扩张"以外的任何状态。
    """
    assert _bollinger_bandwidth_state(None, 1.0, 1.0, 1.0, 1.0, 1.0) == ("unknown", "unknown", None)

    code, summary, width = _bollinger_bandwidth_state(101.0, 99.0, 100.0, 102.0, 98.0, 100.0)

    assert code == "squeeze"
    assert summary.startswith("布林带带宽极窄")
    assert width == (101.0 - 99.0) / 100.0

    # `squeeze` 是绝对阈值（带宽 < 0.04）且**先判**，所以后两档要拿带宽 0.04 以上的输入来验。
    assert _bollinger_bandwidth_state(105.0, 95.0, 100.0, 120.0, 80.0, 100.0)[0] == "contracting"
    assert _bollinger_bandwidth_state(110.0, 90.0, 100.0, 102.0, 98.0, 100.0)[0] == "expanding"
    assert _bollinger_bandwidth_state(105.0, 95.0, 100.0, 105.0, 95.0, 100.0)[0] == "normal"


# --- ATR% 与长端均线扇形 -----------------------------------------------------


def _snapshot(count: int) -> MarketAnalysisSnapshot:
    return MarketAnalysisSnapshot(
        symbol="BTCUSDT",
        timeframe="1h",
        candles=[
            MarketSnapshotCandle(
                ts=datetime(2026, 1, 1, tzinfo=timezone.utc) + timedelta(hours=index),
                open=f"{100 + index * 0.5:.1f}",
                high=f"{100 + index * 0.5 + 1:.1f}",
                low=f"{100 + index * 0.5 - 1:.1f}",
                close=f"{100 + index * 0.5 + 0.2:.1f}",
                volume="1000",
            )
            for index in range(count)
        ],
    )


def test_atr_to_price_ratio_is_the_shared_formula_and_never_fakes_zero() -> None:
    assert atr_to_price_ratio(2.0, 100.0) == pytest.approx(0.02)
    assert atr_to_price_ratio(None, 100.0) is None
    assert atr_to_price_ratio(2.0, None) is None
    assert atr_to_price_ratio(2.0, 0.0) is None
    assert atr_to_price_ratio(float("nan"), 100.0) is None


def test_atr_pct_is_the_same_ratio_the_volatility_regime_reads() -> None:
    facts = TechnicalAnalysisService().compute(_snapshot(30))

    atr = float(facts.atr.value or "nan")
    price = float(facts.price)
    assert float(facts.atr_pct.value or "nan") == pytest.approx(atr / price, abs=1e-4)


def test_ma_positions_and_the_long_fan_use_the_sma_series() -> None:
    """600 根单调上行：MA 位置在上方，扇形为 stacked_up，间距在趋势里不扩不缩。"""
    facts = TechnicalAnalysisService().compute(
        _snapshot(600),
        indicators=[IndicatorSpec(type="ma", params=[20, 60, 120, 200, 360, 540])],
    )
    ma_r = facts.find_reading("ma")
    assert ma_r is not None
    assert ma_r.lines[0].price_vs_line == "above"
    assert ma_r.lines[-1].price_vs_line == "above"
    fan = ma_r.fan
    assert fan is not None
    assert fan.available is True
    assert fan.order == "stacked_up"
    assert fan.spread_atr is not None
    assert float(fan.spread_change_atr or "nan") == pytest.approx(0.0, abs=0.01)


def test_the_long_fan_is_unavailable_without_540_bars_but_near_ma_still_reads() -> None:
    """周线上 540 根不可得：全组扇形如实不可用，但已预热的 MA120 位置仍可读。"""
    facts = TechnicalAnalysisService().compute(
        _snapshot(300),
        indicators=[IndicatorSpec(type="ma", params=[120, 360, 540])],
    )
    ma_r = facts.find_reading("ma")
    assert ma_r is not None
    assert ma_r.fan is not None
    assert ma_r.fan.available is False
    assert ma_r.fan.order == "unknown"
    assert ma_r.fan.spread_atr is None
    assert ma_r.lines[0].price_vs_line == "above"


def test_sliding_window_indicators_recover_exact_precision_after_massive_spike_exits() -> None:
    """巨量异常 K 线滑出滚动窗口后，后续零量/平稳窗口不得残留浮点抵消漂移或极端爆炸值。"""
    from prophex_gateway.services.technical.indicator_spec_series import _cvd, _mfi, _vwap
    from prophex_gateway.services.technical.indicators import _sma
    from prophex_gateway.services.technical.indicators_oscillators import _brar, _cr, _vr

    length = 45
    opens = [100.0] * length
    highs = [100.0] * length
    lows = [100.0] * length
    closes = [100.0] * length
    volumes = [0.0] * length
    taker_buys: list[float | None] = [0.0] * length

    # 第 2 根放巨量下行尖刺（1e14），滑出窗口后全为平稳或零量 K 线
    opens[1] = highs[1] = lows[1] = closes[1] = 110.0
    opens[2] = 100.0
    highs[2] = 100.0
    lows[2] = 90.0
    closes[2] = 90.0
    volumes[2] = 1e14
    taker_buys[2] = 2e13

    mfi = _mfi(highs, lows, closes, volumes, period=14)
    assert mfi[-1] == 50.0

    vr, _ = _vr(closes, volumes, period=14, signal=6)
    assert vr[-1] == 0.0

    br, ar = _brar(opens, highs, lows, closes, period=14)
    assert br[-1] == 0.0
    assert ar[-1] == 0.0

    cr, _ = _cr(opens, highs, lows, closes, period=14)
    assert cr[-1] == 100.0

    mid, upper, lower = _vwap(highs, lows, closes, volumes, period=14)
    assert mid[-1] == pytest.approx(100.0, abs=1e-9)
    assert upper[-1] == pytest.approx(100.0, abs=1e-9)
    assert lower[-1] == pytest.approx(100.0, abs=1e-9)

    _, _, _, delta_ratio = _cvd(volumes, taker_buys, ma_period=14)
    assert delta_ratio[-1] is None

    spike_prices = [1e15] + [1.0] * 30
    sma = _sma(spike_prices, 10)
    assert sma[-1] == pytest.approx(1.0, abs=1e-9)
