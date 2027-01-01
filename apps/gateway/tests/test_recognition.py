"""确定性图表结构与经典形态识别服务测试。"""

from __future__ import annotations

import json
import math
from datetime import UTC, datetime, timedelta

from fastapi.testclient import TestClient

from prophex_gateway.models.technical import MarketAnalysisSnapshot, MarketSnapshotCandle
from prophex_gateway.services.chat.tool_recognition import scan_chart_recognition_tool
from prophex_gateway.services.market.fact_window import FactSnapshot
from prophex_gateway.services.recognition.recognition_service import RecognitionService


def _make_candles_from_ohlc(
    rows: list[tuple[float, float, float, float]],
    *,
    start: datetime | None = None,
    step_hours: int = 4,
) -> list[MarketSnapshotCandle]:
    origin = start or datetime(2026, 5, 1, 0, 0, tzinfo=UTC)
    candles: list[MarketSnapshotCandle] = []
    for idx, (o, h, low_v, c) in enumerate(rows):
        candles.append(
            MarketSnapshotCandle(
                ts=origin + timedelta(hours=idx * step_hours),
                open=f"{o:.2f}",
                high=f"{h:.2f}",
                low=f"{low_v:.2f}",
                close=f"{c:.2f}",
                volume="1200.00",
                taker_buy_base_volume="620.00",
            )
        )
    return candles


def _rising_trendline_series(
    broken_at_tail: bool = False,
) -> list[tuple[float, float, float, float]]:
    """构造 3 次摆动低点精确贴合 y = 100 + 0.5 * i、高点形成平行通道的序列。"""
    rows: list[tuple[float, float, float, float]] = []
    # 摆动波峰波谷序列：谷在 i=6, 22, 38；峰在 i=14, 30, 46；总长 52 根
    anchors = [
        (0, 106.0),
        (6, 103.0),  # low 1: baseline = 103.0
        (14, 115.0),  # high 1: baseline = 107.0, offset = +8.0
        (22, 111.0),  # low 2: baseline = 111.0
        (30, 123.0),  # high 2: baseline = 115.0, offset = +8.0
        (38, 119.0),  # low 3: baseline = 119.0
        (46, 131.0),  # high 3: baseline = 123.0, offset = +8.0
        (51, 126.2),  # 接近上升趋势线 100 + 0.5*51 = 125.5 测试
    ]
    closes: list[float] = [106.0] * 52
    for seg in range(len(anchors) - 1):
        i_start, v_start = anchors[seg]
        i_end, v_end = anchors[seg + 1]
        for idx in range(i_start, i_end + 1):
            t = (idx - i_start) / max(1, i_end - i_start)
            closes[idx] = v_start + (v_end - v_start) * t

    for idx, c in enumerate(closes):
        base_line = 100.0 + 0.5 * idx
        prev_c = closes[idx - 1] if idx > 0 else c
        if idx in (6, 22, 38):
            low_v = base_line
            c_adj = base_line + 0.6
            h_v = c_adj + 1.2
            o_v = c_adj + 0.5
        elif idx in (14, 30, 46):
            h_v = base_line + 8.0
            c_adj = h_v - 0.6
            low_v = max(base_line + 0.4, c_adj - 1.2)
            o_v = c_adj - 0.5
        else:
            c_adj = max(c, base_line + 1.2)
            o_v = max(prev_c, base_line + 1.2)
            low_v = max(base_line + 0.7, min(o_v, c_adj) - 0.4)
            h_v = min(base_line + 7.3, max(o_v, c_adj) + 0.6)
        rows.append((o_v, h_v, low_v, c_adj))

    if broken_at_tail:
        # 末根有效放量跌破上升趋势线（投影 125.5，收盘砸至 122.0）
        rows[-1] = (126.0, 126.2, 121.5, 122.0)
    return rows


def test_intact_rising_trendline_adopts_as_ray_and_broken_adopts_as_segment() -> None:
    svc = RecognitionService()

    intact_candles = _make_candles_from_ohlc(_rising_trendline_series(broken_at_tail=False))
    res_intact = svc.scan(symbol="BTCUSDT", timeframe="4h", candles=intact_candles)
    assert res_intact.status == "ok"
    rising = next((item for item in res_intact.items if item.family == "rising_trendline"), None)
    assert rising is not None
    assert rising.direction == "bullish"
    assert rising.state in {"testing", "active"}
    assert rising.adopt_draft.kind == "ray"
    assert rising.adopt_draft.visibility_mode == "all"

    channel = next((item for item in res_intact.items if item.family == "parallel_channel"), None)
    assert channel is not None
    assert channel.adopt_draft.kind == "parallel_channel"

    broken_candles = _make_candles_from_ohlc(_rising_trendline_series(broken_at_tail=True))
    res_broken = svc.scan(symbol="BTCUSDT", timeframe="4h", candles=broken_candles)
    broken_line = next(
        (item for item in res_broken.items if item.family == "rising_trendline"),
        None,
    )
    assert broken_line is not None
    assert broken_line.state == "breakout"
    assert broken_line.direction == "bearish"
    assert broken_line.adopt_draft.kind == "trend_line"


def test_mid_span_body_violation_rejects_invalid_trendline() -> None:
    rows = _rising_trendline_series(broken_at_tail=False)
    # 在中段第 25 根插入一根大幅实体击穿趋势线再拉回的 K 线，破坏外切无贯穿条件
    rows[25] = (114.0, 114.5, 104.0, 105.0)
    svc = RecognitionService()
    res = svc.scan(symbol="BTCUSDT", timeframe="4h", candles=_make_candles_from_ohlc(rows))
    # 跨越第 6 根到末根的长趋势线因第 25 根实体贯穿被剔除
    long_intact = [
        item
        for item in res.items
        if item.family == "rising_trendline"
        and item.focus_start_time == _make_candles_from_ohlc(rows)[6].ts
    ]
    assert long_intact == []


def test_unclosed_live_candle_is_stripped_preventing_repaint() -> None:
    rows = _rising_trendline_series(broken_at_tail=False)
    origin = datetime(2026, 5, 1, 0, 0, tzinfo=UTC)
    closed_candles = _make_candles_from_ohlc(rows, start=origin, step_hours=4)
    last_closed_ts = closed_candles[-1].ts
    # 当前时刻处在下一根 4h K 线形成后 90 分钟：尾根尚未收盘
    forming_ts = last_closed_ts + timedelta(hours=4)
    now_ms = int((forming_ts + timedelta(minutes=90)).timestamp() * 1000)

    wild_forming_bar = MarketSnapshotCandle(
        ts=forming_ts,
        open="126.00",
        high="199.00",
        low="60.00",
        close="75.00",
        volume="99999.00",
    )
    svc = RecognitionService(now_ms=lambda: now_ms)
    res_clean = svc.scan(symbol="BTCUSDT", timeframe="4h", candles=closed_candles)
    res_with_forming = svc.scan(
        symbol="BTCUSDT",
        timeframe="4h",
        candles=[*closed_candles, wild_forming_bar],
    )
    assert res_with_forming.as_of == last_closed_ts
    assert [i.item_id for i in res_with_forming.items] == [i.item_id for i in res_clean.items]


def test_a_break_before_the_second_pivot_is_confirmed_is_not_reported_as_a_trendline_break() -> (
    None
):
    """22 号低点按 window=5 要到 27 号才确认；25 号的跌破当时不可知，不得补报。"""
    rows = _rising_trendline_series(broken_at_tail=False)[:28]
    rows[23] = (111.6, 112.4, 111.2, 112.0)
    rows[24] = (112.0, 112.8, 111.6, 112.5)
    rows[25] = (112.4, 112.6, 111.4, 111.8)
    rows[26] = (111.8, 112.4, 111.4, 111.9)
    rows[27] = (111.9, 112.6, 111.5, 112.2)
    rows.append((112.2, 112.9, 111.8, 112.4))
    rows.append((112.4, 113.1, 112.0, 112.6))

    result = RecognitionService().scan(
        symbol="ETHUSDT", timeframe="4h", candles=_make_candles_from_ohlc(rows)
    )

    assert "rising_trendline" not in {item.family for item in result.items}


def test_sr_flip_and_fibonacci_golden_zone_and_confluence() -> None:
    """构造前高 120 两次受阻 → 突破冲至 140 → 回调至 120（恰好接近 100→140 的 0.5 回撤位）并收锤子线。"""
    anchors = [
        (0, 102.0),
        (6, 100.0),  # 主波段起点 100
        (13, 120.0),  # 第一次受阻 120
        (20, 108.0),
        (27, 120.1),  # 第二次受阻 120
        (34, 110.0),
        (42, 140.0),  # 突破冲高至 140（波段振幅 40）
        (49, 120.2),  # 回踩 120（支阻互换位 + 0.5 斐波那契回撤 120）
        (54, 121.5),
    ]
    closes = [102.0] * 55
    for seg in range(len(anchors) - 1):
        i_s, v_s = anchors[seg]
        i_e, v_e = anchors[seg + 1]
        for idx in range(i_s, i_e + 1):
            t = (idx - i_s) / max(1, i_e - i_s)
            closes[idx] = v_s + (v_e - v_s) * t

    rows: list[tuple[float, float, float, float]] = []
    for idx, c in enumerate(closes):
        prev_c = closes[idx - 1] if idx > 0 else c
        if idx in (13, 27, 42):
            rows.append((c - 0.8, c, c - 1.5, c - 0.5))
        elif idx in (6, 20, 34, 49):
            rows.append((c + 0.6, c + 1.4, c, c + 0.5))
        else:
            lo = min(prev_c, c) - 0.8
            hi = max(prev_c, c) + 0.8
            rows.append((prev_c, hi, lo, c))

    # 回踩后的几根不破 49 号低点，使它成为可确认的摆动低点；末根再收锤子线。
    for idx in range(50, 54):
        rows[idx] = (121.0, 122.5, 120.4, 121.5)
    rows[-1] = (121.2, 122.0, 120.3, 121.8)

    svc = RecognitionService()
    res = svc.scan(symbol="ETHUSDT", timeframe="4h", candles=_make_candles_from_ohlc(rows))
    families = {item.family for item in res.items}
    assert "sr_flip" in families
    assert "fib_retracement" in families
    assert "key_candle" in families
    # 支阻互换位 120 与波段斐波 0.5 (120) 价格带重合，必须产出客观共振说明
    sr_item = next(item for item in res.items if item.family == "sr_flip")
    assert sr_item.confluence_note is not None
    assert "重合" in sr_item.confluence_note


def test_a_stale_impulse_is_not_reported_as_the_current_fibonacci_swing() -> None:
    """推动段只走了 22 根、回调却磨了 99 根：现价落在 0.5 档也只是历史波段，不报当前斐波那契。"""
    closes: list[float] = []
    for idx in range(130):
        if idx <= 8:
            closes.append(104.0 - 0.5 * idx)
        elif idx <= 30:
            closes.append(100.0 + (140.0 - 100.0) * (idx - 8) / 22)
        else:
            closes.append(140.0 + (120.0 - 140.0) * (idx - 30) / 99)

    rows: list[tuple[float, float, float, float]] = []
    for idx, close in enumerate(closes):
        prev = closes[idx - 1] if idx > 0 else close
        rows.append((prev, max(prev, close) + 0.8, min(prev, close) - 0.8, close))

    result = RecognitionService().scan(
        symbol="ETHUSDT", timeframe="4h", candles=_make_candles_from_ohlc(rows)
    )

    assert "fib_retracement" not in {item.family for item in result.items}


def test_a_quiet_range_with_co_located_highs_and_lows_is_not_a_role_flip() -> None:
    """横盘里高低点落在同一 ATR 带内，但没有有序突破与回踩，不得判成支阻互换。"""
    rows: list[tuple[float, float, float, float]] = []
    for index in range(82):
        close = 100.0 + 0.10 * math.sin(2 * math.pi * index / 12)
        high = close + 0.05
        low = close - 0.05
        if 70 <= index <= 74:
            # 大振幅只用于抬高 ATR，让安静的高点与低点落进同一价格带。
            high, low = 100.2, 93.0
        rows.append((close, high, low, close))

    result = RecognitionService().scan(
        symbol="ETHUSDT", timeframe="4h", candles=_make_candles_from_ohlc(rows)
    )

    assert "sr_flip" not in {item.family for item in result.items}


def test_completed_gartley_harmonic_and_english_localization() -> None:
    """构造标准五点看涨 Gartley：X=100, A=160, B=122.92(0.618), C=145.0, D=112.84(0.786)。"""
    anchors = [
        (0, 115.0),
        (6, 100.0),  # X
        (16, 160.0),  # A
        (25, 122.92),  # B (AB/XA = 37.08/60 = 0.618)
        (34, 145.0),  # C (BC/AB = 22.08/37.08 = 0.595)
        (44, 112.84),  # D (AD/XA = 47.16/60 = 0.786, CD/BC = 32.16/22.08 = 1.456)
        (49, 115.0),
    ]
    closes = [115.0] * 50
    for seg in range(len(anchors) - 1):
        i_s, v_s = anchors[seg]
        i_e, v_e = anchors[seg + 1]
        for idx in range(i_s, i_e + 1):
            t = (idx - i_s) / max(1, i_e - i_s)
            closes[idx] = v_s + (v_e - v_s) * t

    rows: list[tuple[float, float, float, float]] = []
    for idx, c in enumerate(closes):
        prev_c = closes[idx - 1] if idx > 0 else c
        if idx in (16, 34):
            rows.append((c - 1.0, c, c - 2.0, c - 0.8))
        elif idx in (6, 25, 44):
            rows.append((c + 1.0, c + 2.0, c, c + 0.8))
        else:
            rows.append((prev_c, max(prev_c, c) + 0.8, min(prev_c, c) - 0.8, c))

    svc = RecognitionService()
    res_zh = svc.scan(
        symbol="SOLUSDT",
        timeframe="4h",
        candles=_make_candles_from_ohlc(rows),
        language="zh-CN",
    )
    harm_zh = next((item for item in res_zh.items if item.family == "harmonic"), None)
    assert harm_zh is not None
    assert "加特利" in harm_zh.title
    assert "Gartley" not in harm_zh.title

    res_en = svc.scan(
        symbol="SOLUSDT",
        timeframe="4h",
        candles=_make_candles_from_ohlc(rows),
        language="en-US",
    )
    harm = next((item for item in res_en.items if item.family == "harmonic"), None)
    assert harm is not None
    assert "Gartley" in harm.title
    assert harm.adopt_draft.kind == "harmonic"
    assert len(harm.adopt_draft.anchors) == 5


def test_poc_squeeze_anchored_vwap_and_divergence_name_purification() -> None:
    from prophex_gateway.services.technical.indicator_names import (
        format_divergence_indicator_names,
    )

    assert format_divergence_indicator_names("macd_histogram(12, 26, 9)") == (
        "MACD 柱体",
        "MACD 柱(12,26,9)",
        "MACD Hist",
        "MACD Hist(12,26,9)",
    )

    # 构造 56 根窄幅横盘高换手后尾根向上突破的挤压 + 筹码峰窗口
    origin = datetime(2026, 6, 1, 0, 0, tzinfo=UTC)
    squeeze_candles: list[MarketSnapshotCandle] = []
    for idx in range(56):
        if idx < 18:
            # 前段宽幅波动：确立波段低点锚点在 idx=6 (low=90.0)
            c = 100.0 if idx != 6 else 92.0
            lo = 90.0 if idx == 6 else 96.0
            hi = 106.0 if idx != 6 else 95.0
            vol = "900.00"
        elif idx < 55:
            # 37 根极窄幅横盘集中在 100.0 附近（BOLL 完全收进 KC 内，且形成突出 POC）
            c = 100.0 + (0.08 if idx % 2 == 0 else -0.08)
            lo = 99.75
            hi = 100.25
            vol = "4500.00" if 25 <= idx <= 45 else "1200.00"
        else:
            # 末根收在 100.15（贴近 POC 与波段锚定 VWAP）
            c = 100.15
            lo = 99.80
            hi = 100.30
            vol = "1800.00"
        squeeze_candles.append(
            MarketSnapshotCandle(
                ts=origin + timedelta(hours=idx * 4),
                open=f"{c - 0.05:.2f}",
                high=f"{hi:.2f}",
                low=f"{lo:.2f}",
                close=f"{c:.2f}",
                volume=vol,
                taker_buy_base_volume="600.00",
            )
        )

    svc = RecognitionService()
    res = svc.scan(symbol="BTCUSDT", timeframe="4h", candles=squeeze_candles, language="zh-CN")
    families = {item.family for item in res.items}
    assert "volume_poc" in families
    assert "volume_value_area" in families
    assert "volume_hvn" in families
    assert "volatility_squeeze" in families
    assert "swing_anchored_vwap" in families
    for item in res.items:
        assert "MACD_HISTOGRAM" not in item.title
        assert "MACD_HISTOGRAM" not in item.evidence

    # 追加一根同区间新收盘 K 线后，核心结构 item_id 不得因右端展示锚点顺移而漂移
    next_candle = MarketSnapshotCandle(
        ts=origin + timedelta(hours=56 * 4),
        open="100.05",
        high="100.25",
        low="99.75",
        close="100.12",
        volume="1200.00",
        taker_buy_base_volume="600.00",
    )
    res_next = svc.scan(
        symbol="BTCUSDT",
        timeframe="4h",
        candles=[*squeeze_candles, next_candle],
        language="zh-CN",
    )
    by_family_first = {item.family: item.item_id for item in res.items}
    by_family_next = {item.family: item.item_id for item in res_next.items}
    for stable_family in (
        "volume_poc",
        "volume_value_area",
        "volume_hvn",
        "volatility_squeeze",
        "swing_anchored_vwap",
    ):
        assert by_family_first[stable_family] == by_family_next[stable_family]


def test_price_ladder_parses_unspaced_hyphen_hvn_ranges() -> None:
    from prophex_gateway.services.report.price_ladder import _parse_range

    mid, range_text = _parse_range("65000.0000-65500.0000")
    assert mid == 65250.0
    assert range_text == "65000.0000 - 65500.0000"


def test_insufficient_bars_and_router_validation(
    client: TestClient,
    auth_headers: dict[str, str],
) -> None:
    svc = RecognitionService()
    short = _make_candles_from_ohlc([(100.0, 101.0, 99.0, 100.5)] * 12)
    res_short = svc.scan(symbol="BTCUSDT", timeframe="1h", candles=short)
    assert res_short.status == "insufficient_bars"
    assert res_short.bars_scanned == 12
    assert res_short.items == []

    bad_tf = client.get(
        "/api/v1/recognition?symbol=BTCUSDT&timeframe=7m",
        headers=auth_headers,
    )
    assert bad_tf.status_code == 422

    ok_resp = client.get(
        "/api/v1/recognition?symbol=BTCUSDT&timeframe=4h&scale=standard",
        headers=auth_headers,
    )
    assert ok_resp.status_code == 200
    body = ok_resp.json()["data"]
    assert body["symbol"] == "BTCUSDT"
    assert body["timeframe"] == "4h"
    assert body["status"] in {"no_data", "insufficient_bars", "ok"}


def test_chat_scan_chart_recognition_tool_filters_by_category() -> None:
    candles = _make_candles_from_ohlc(_rising_trendline_series(broken_at_tail=False))
    snap = MarketAnalysisSnapshot(symbol="BTCUSDT", timeframe="4h", candles=candles)

    class _StubMarket:
        def live_symbol_ticker(self, symbol: str) -> dict[str, str]:
            return {"price": "126.20"}

        def live_symbol_ticker_times(self, symbol: str) -> tuple[datetime | None, datetime | None]:
            return None, None

        def build_fact_snapshot(
            self, symbol: str, timeframe: str = "4h", *, limit: int | None = None
        ) -> FactSnapshot:
            return FactSnapshot(snapshot=snap, data_source="cached", refreshed_at=None)

        def cached_derivatives_context(self, symbol: str) -> None:
            return None

    outcome = scan_chart_recognition_tool(
        {"symbol": "BTCUSDT", "timeframe": "4h", "category": "trend_channel"},
        market_service=_StubMarket(),
        recognition_service=RecognitionService(),
    )
    assert outcome.is_error is False
    parsed = json.loads(outcome.content)
    assert parsed["status"] == "ok"
    assert len(parsed["items"]) >= 1
    assert all(item["category"] == "trend_channel" for item in parsed["items"])
