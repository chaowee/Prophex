"""指标核对端点：离线可用、锚定本地库最新 K 线时刻，并支持流派预设与自定义方案动态规格核对。"""

from __future__ import annotations

import json
import math
from types import SimpleNamespace
from typing import Any, cast

import pytest
from fastapi import HTTPException

from prophex_gateway.api.routers.debug import debug_indicators
from prophex_gateway.models.market_store import CoverageRecord
from prophex_gateway.models.technical import IndicatorMode, IndicatorPresetId
from prophex_gateway.runtime import GatewayRuntime
from prophex_gateway.services.market_store.time_utils import epoch_ms_to_iso, iso_to_epoch_ms
from prophex_gateway.services.technical.indicator_debug_service import (
    DEFAULT_AUDIT_LINE_KEYS,
    MIN_DEBUG_BARS,
    WARMUP_BARS,
    compute_indicator_series,
)

_INTERVAL_MS = 60 * 60 * 1000  # 1h
_NEWEST_EPOCH_MS = 1_760_000_000_000
_UPDATED_AT = "2026-09-17T00:00:00+00:00"


def _alternating_candles(count: int) -> list[dict[str, Any]]:
    first = _NEWEST_EPOCH_MS - (count - 1) * _INTERVAL_MS
    rows: list[dict[str, Any]] = []
    for index in range(count):
        middle = 100.0 + index * 0.05 + math.sin(index / 7.0) * 1.2 + math.sin(index / 2.3) * 0.4
        spread = 0.6 + 0.3 * ((index % 5) - 2)
        close = middle + (spread if index % 2 else -spread) * 0.2
        vol = 1000.0 + index
        rows.append(
            {
                "ts": epoch_ms_to_iso(first + index * _INTERVAL_MS),
                "open": close - 0.2,
                "high": round(middle + abs(spread), 4),
                "low": round(middle - abs(spread) * 0.8, 4),
                "close": round(close, 4),
                "volume": vol,
                "taker_buy_base_volume": round(vol * (0.58 if index % 2 == 0 else 0.42), 4),
            }
        )
    return rows


def _coverage_of(rows: list[dict[str, Any]]) -> CoverageRecord:
    return CoverageRecord(
        timeframe="1h",
        covered_from=iso_to_epoch_ms(str(rows[0]["ts"])),
        covered_to=iso_to_epoch_ms(str(rows[-1]["ts"])),
        holes=(),
        updated_at=_UPDATED_AT,
    )


class _FakeStore:
    def __init__(
        self,
        rows: list[dict[str, Any]],
        *,
        coverage: CoverageRecord | None = None,
        coverage_error: Exception | None = None,
    ) -> None:
        self.rows = rows
        self._coverage = coverage
        self._coverage_error = coverage_error
        self.read_calls: list[tuple[str, str, int, int]] = []

    def coverage(self, symbol: str, timeframe: str) -> CoverageRecord | None:
        if self._coverage_error is not None:
            raise self._coverage_error
        return self._coverage

    def read_window(
        self, symbol: str, timeframe: str, start_epoch: int, end_epoch: int
    ) -> list[dict[str, Any]]:
        self.read_calls.append((symbol, timeframe, start_epoch, end_epoch))
        return [
            row for row in self.rows if start_epoch <= iso_to_epoch_ms(str(row["ts"])) <= end_epoch
        ]


def _runtime(store: _FakeStore) -> GatewayRuntime:
    return cast(GatewayRuntime, SimpleNamespace(market_data_store=store))


def _call(
    store: _FakeStore,
    *,
    limit: int = 300,
    mode: IndicatorMode = "preset",
    preset: IndicatorPresetId = "balanced",
    specs: str | None = None,
) -> dict[str, Any]:
    return debug_indicators(
        symbol="BTCUSDT",
        timeframe="1h",
        limit=limit,
        mode=mode,
        preset=preset,
        specs=specs,
        runtime=_runtime(store),
    ).data


def _assert_data_unavailable(exc: HTTPException) -> dict[str, Any]:
    assert exc.status_code == 503
    detail = exc.detail
    assert isinstance(detail, dict)
    assert detail["error"] == "debug_data_unavailable"
    return cast(dict[str, Any], detail)


def test_the_check_audits_the_newest_stored_bar_and_reports_partial_warmup_honestly() -> None:
    """150 根窗口上，预设中的 `ema169` 与 `ema200` 如实报为 `warming_up`，其余序列报 `ready`。"""
    rows = _alternating_candles(150)
    store = _FakeStore(rows, coverage=_coverage_of(rows))

    data = _call(store, limit=150)

    assert data["symbol"] == "BTCUSDT"
    assert data["timeframe"] == "1h"
    assert data["indicator_mode"] == "preset"
    assert data["candle_count"] == 150
    assert data["last_bar_ts"] == rows[-1]["ts"]
    assert set(data["indicators"]) == set(DEFAULT_AUDIT_LINE_KEYS)
    assert data["warming_up_count"] == 2
    assert store.read_calls == [
        ("BTCUSDT", "1h", _NEWEST_EPOCH_MS - 150 * _INTERVAL_MS, _NEWEST_EPOCH_MS)
    ]

    for name in ("ema169", "ema200"):
        entry = data["indicators"][name]
        assert entry["status"] == "warming_up"
        assert entry["value"] is None
        assert entry["valid_bars"] == 0


def test_full_analysis_window_marks_all_default_indicators_ready_with_consistent_bounds() -> None:
    rows = _alternating_candles(600)
    data = _call(_FakeStore(rows, coverage=_coverage_of(rows)), limit=600)

    assert data["warming_up_count"] == 0
    assert data["ready_count"] == len(DEFAULT_AUDIT_LINE_KEYS)
    for name, entry in data["indicators"].items():
        assert entry["status"] == "ready", f"{name} 在 600 根窗口上仍未就绪"
        assert entry["value"] is not None
        assert entry["previous_value"] is not None
        assert entry["min_value"] is not None and entry["max_value"] is not None
        assert entry["min_value"] <= entry["value"] <= entry["max_value"], name


def test_custom_mode_and_school_presets_audit_dynamic_specs_and_zero_indicator_naked_k() -> None:
    rows = _alternating_candles(200)
    store = _FakeStore(rows, coverage=_coverage_of(rows))

    orderflow = _call(store, limit=200, mode="preset", preset="orderflow_pa")
    assert orderflow["indicator_mode"] == "preset"
    assert "ema20" in orderflow["indicators"]
    assert "ema200" in orderflow["indicators"]
    assert "vwap_mid" in orderflow["indicators"]
    assert "cvd" in orderflow["indicators"]
    assert "obv" in orderflow["indicators"]
    assert "macd" not in orderflow["indicators"]
    assert "rsi" not in orderflow["indicators"]

    custom = _call(
        store,
        limit=200,
        mode="custom",
        specs=json.dumps(
            [
                {"type": "sma", "params": [12, 2]},
                {"type": "stochRsi", "params": [14, 14, 3, 3]},
                {"type": "cvd", "params": [20]},
            ]
        ),
    )
    assert custom["indicator_mode"] == "custom"
    assert set(custom["indicators"]) == {
        "atr",
        "sma(12,2)",
        "stoch_rsi_k",
        "stoch_rsi_d",
        "cvd_delta",
        "cvd",
        "ma_cvd20",
    }

    naked_k = _call(store, limit=200, mode="custom", specs="[]")
    assert set(naked_k["indicators"]) == {"atr"}
    ind_cov = next(item for item in naked_k["coverage"] if item["key"] == "indicator_readings")
    assert ind_cov["compared"] == []
    assert ind_cov["excluded_detail"]


def test_invalid_custom_specs_raise_422_validation_error() -> None:
    rows = _alternating_candles(200)
    store = _FakeStore(rows, coverage=_coverage_of(rows))

    with pytest.raises(HTTPException) as excinfo:
        _call(store, mode="custom", specs='[{"type":"unknown_ind","params":[14]}]')
    assert excinfo.value.status_code == 422


def test_every_declared_golden_warmup_bar_count_is_the_exact_threshold() -> None:
    sample = _alternating_candles(550)
    highs = [float(r["high"]) for r in sample]
    lows = [float(r["low"]) for r in sample]
    closes = [float(r["close"]) for r in sample]
    volumes = [float(r["volume"]) for r in sample]

    for name, needed in WARMUP_BARS.items():
        before = compute_indicator_series(
            highs[: needed - 1], lows[: needed - 1], closes[: needed - 1], volumes[: needed - 1]
        )[name]
        assert before == [] or before[-1] is None, f"{name} 在 {needed - 1} 根时已提前出值"
        at_threshold = compute_indicator_series(
            highs[:needed], lows[:needed], closes[:needed], volumes[:needed]
        )[name]
        assert at_threshold[-1] is not None, f"{name} 在 {needed} 根时仍未出值"


def test_the_coverage_table_only_names_series_this_response_carries() -> None:
    rows = _alternating_candles(300)
    data = _call(_FakeStore(rows, coverage=_coverage_of(rows)))

    coverage = data["coverage"]
    assert len(coverage) == 5
    compared = {key for item in coverage for key in item["compared"]}
    assert compared == set(data["indicators"])
    for item in coverage:
        assert item["compared"] or item["excluded_detail"]


@pytest.mark.parametrize(
    "coverage",
    [
        None,
        CoverageRecord(
            timeframe="1h",
            covered_from=None,
            covered_to=_NEWEST_EPOCH_MS,
            holes=(),
            updated_at=_UPDATED_AT,
        ),
        CoverageRecord(
            timeframe="1h",
            covered_from=_NEWEST_EPOCH_MS - 10 * _INTERVAL_MS,
            covered_to=None,
            holes=(),
            updated_at=_UPDATED_AT,
        ),
    ],
)
def test_a_library_without_a_usable_span_reports_unavailable_in_chinese(
    coverage: CoverageRecord | None,
) -> None:
    store = _FakeStore(_alternating_candles(300), coverage=coverage)

    with pytest.raises(HTTPException) as excinfo:
        _call(store)

    detail = _assert_data_unavailable(excinfo.value)
    assert "BTCUSDT" in detail["message"]
    assert "1h" in detail["message"]
    assert store.read_calls == []


def test_too_few_stored_bars_report_how_many_there_are() -> None:
    rows = _alternating_candles(5)
    store = _FakeStore(rows, coverage=_coverage_of(rows))

    with pytest.raises(HTTPException) as excinfo:
        _call(store)

    detail = _assert_data_unavailable(excinfo.value)
    assert "只有 5 根" in detail["message"]
    assert f"{MIN_DEBUG_BARS} 根" in detail["message"]


def test_a_malformed_symbol_is_a_symbol_not_found_not_a_data_gap() -> None:
    store = _FakeStore(_alternating_candles(300), coverage_error=ValueError("invalid symbol"))

    with pytest.raises(HTTPException) as excinfo:
        _call(store)

    assert excinfo.value.status_code == 404
    assert isinstance(excinfo.value.detail, dict)
    assert excinfo.value.detail["error"] == "symbol_not_found"
    assert store.read_calls == []
