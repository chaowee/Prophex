"""35 项统一指标目录、双模式请求契约、会话指标解析与手绘画布关键位方案的集成契约测试。"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import cast

from _golden_candles import golden_candles
from fastapi import FastAPI
from fastapi.testclient import TestClient

from prophex_gateway.contracts import SHARED_CONSTANTS
from prophex_gateway.contracts.generated import (
    IndicatorId,
)
from prophex_gateway.models.tasks import TaskCreateRequest, WorkflowConfig
from prophex_gateway.models.technical import (
    PRESET_INDICATOR_SPECS,
    PRESET_SPECS_BY_ID,
    DerivativeMarketContext,
    IndicatorSpec,
    MarketAnalysisSnapshot,
    MarketSnapshotCandle,
)
from prophex_gateway.runtime import GatewayRuntime
from prophex_gateway.services.analysis.deterministic_analysis_service import (
    DeterministicAnalysisService,
)
from prophex_gateway.services.technical.technical_analysis_service import TechnicalAnalysisService


def test_all_thirty_five_catalog_indicators_compute_cleanly_on_golden_candles() -> None:
    catalog = SHARED_CONSTANTS["indicators"]["catalog"]
    assert len(catalog) == 35
    specs = [
        IndicatorSpec(
            type=cast(IndicatorId, entry["id"]),
            params=list(entry["default_params"]),
        )
        for entry in catalog
    ]
    seed = golden_candles()
    start_ts = seed[0].ts
    candles = [
        seed[idx % len(seed)].model_copy(
            update={
                "ts": start_ts + timedelta(hours=idx * 4),
                "taker_buy_base_volume": str(float(seed[idx % len(seed)].volume) * 0.54),
            }
        )
        for idx in range(250)
    ]
    snapshot = MarketAnalysisSnapshot(symbol="BTCUSDT", timeframe="4h", candles=candles)
    facts = TechnicalAnalysisService().compute(snapshot, indicators=specs, indicator_mode="custom")
    assert len(facts.indicator_readings) == 35
    assert [item.type for item in facts.indicator_readings] == [entry["id"] for entry in catalog]
    assert all(item.available for item in facts.indicator_readings)
    assert all(item.summary for item in facts.indicator_readings)
    # 同时启用 BOLL 与 KC 时必须携带 TTM Squeeze 布尔审计字段
    boll_reading = facts.find_reading("boll")
    assert boll_reading is not None
    assert isinstance(boll_reading.extra.get("ttm_squeeze"), bool)


def test_task_create_request_resolves_school_presets_and_allows_naked_k_custom_mode() -> None:
    wf = WorkflowConfig(core_steps=["technical", "sentiment", "debate", "judge"])
    assert set(PRESET_SPECS_BY_ID) == {
        "balanced",
        "trend_breakout",
        "range_reversion",
        "orderflow_pa",
    }
    preset_req = TaskCreateRequest(
        symbol="BTCUSDT",
        timeframe="4h",
        workflow=wf,
        indicator_mode="preset",
        indicator_preset="trend_breakout",
        custom_indicators=[IndicatorSpec(type="rsi", params=[14])],
    )
    assert preset_req.indicator_preset == "trend_breakout"
    assert preset_req.custom_indicators is None
    assert preset_req.effective_indicators() == list(PRESET_SPECS_BY_ID["trend_breakout"])

    preset_null_req = TaskCreateRequest.model_validate(
        {
            "symbol": "BTCUSDT",
            "timeframe": "4h",
            "workflow": wf.model_dump(),
            "indicator_mode": "preset",
            "indicator_preset": None,
        }
    )
    assert preset_null_req.indicator_preset == "balanced"
    assert preset_null_req.custom_indicators is None

    custom_req = TaskCreateRequest.model_validate(
        {
            "symbol": "BTCUSDT",
            "timeframe": "4h",
            "workflow": wf.model_dump(),
            "indicator_mode": "custom",
            "indicator_preset": None,
            "custom_indicators": [
                {"type": "ema", "params": [21, 55]},
                {"type": "ema", "params": [10, 30]},
                {"type": "vwap", "params": [20, 2]},
            ],
        }
    )
    assert custom_req.indicator_preset is None
    assert custom_req.custom_indicators == [
        IndicatorSpec(type="ema", params=[21, 55]),
        IndicatorSpec(type="vwap", params=[20, 2]),
    ]

    custom_with_stale_preset = TaskCreateRequest(
        symbol="ETHUSDT",
        timeframe="1d",
        workflow=wf,
        indicator_mode="custom",
        indicator_preset="trend_breakout",
        custom_indicators=None,
    )
    assert custom_with_stale_preset.indicator_preset is None
    assert custom_with_stale_preset.custom_indicators == []
    assert custom_with_stale_preset.effective_indicators() == []


def test_create_task_route_accepts_custom_mode_with_null_indicator_preset(
    client: TestClient, auth_headers: dict[str, str]
) -> None:
    for custom_specs in (
        [{"type": "ema", "params": [20, 50, 144, 169, 200]}, {"type": "vwap", "params": [20, 2]}],
        [],
    ):
        resp = client.post(
            "/api/v1/tasks",
            headers=auth_headers,
            json={
                "symbol": "BTCUSDT",
                "output_language": "zh-CN",
                "timeframe": "1d",
                "reference_timeframes": ["1w", "4h", "1h"],
                "objective_timeframe": "1w",
                "workflow": {
                    "core_steps": ["technical", "sentiment", "debate", "judge"],
                    "role_profile_id": "long_short_split",
                    "debate_rounds": 1,
                    "include_evaluator": True,
                },
                "indicator_mode": "custom",
                "indicator_preset": None,
                "custom_indicators": custom_specs,
                "reference_report_id": None,
                "position_inputs": None,
                "risk_per_trade": 5,
            },
        )
        assert resp.status_code != 422
        assert "indicator_preset" not in resp.text


def test_runtime_exposes_chat_indicator_resolver_across_school_presets_custom_and_naked_k(
    client: TestClient, auth_headers: dict[str, str]
) -> None:
    runtime = cast(GatewayRuntime, cast(FastAPI, client.app).state.runtime)
    mode_default, specs_default = runtime.chat_indicator_resolver()
    assert mode_default == "preset"
    assert specs_default == list(PRESET_INDICATOR_SPECS)

    resp_preset = client.put(
        "/api/v1/ui-preferences/analysis_indicator_preset",
        headers=auth_headers,
        json={"payload": "range_reversion"},
    )
    assert resp_preset.status_code == 200
    mode_preset, specs_preset = runtime.chat_indicator_resolver()
    assert mode_preset == "preset"
    assert specs_preset == list(PRESET_SPECS_BY_ID["range_reversion"])

    resp_mode = client.put(
        "/api/v1/ui-preferences/analysis_indicator_mode",
        headers=auth_headers,
        json={"payload": "custom"},
    )
    assert resp_mode.status_code == 200
    resp_custom = client.put(
        "/api/v1/ui-preferences/analysis_custom_indicators",
        headers=auth_headers,
        json={
            "payload": [
                {"type": "kc", "params": [20, 1.5]},
                {"type": "cvd", "params": [20]},
            ]
        },
    )
    assert resp_custom.status_code == 200
    mode_custom, specs_custom = runtime.chat_indicator_resolver()
    assert mode_custom == "custom"
    assert specs_custom == [
        IndicatorSpec(type="kc", params=[20, 1.5]),
        IndicatorSpec(type="cvd", params=[20]),
    ]

    # 清空自定义方案指标时，如实返回纯裸 K 空列表
    client.put(
        "/api/v1/ui-preferences/analysis_custom_indicators",
        headers=auth_headers,
        json={"payload": []},
    )
    mode_naked, specs_naked = runtime.chat_indicator_resolver()
    assert mode_naked == "custom"
    assert specs_naked == []


def test_canvas_assets_produce_ranked_long_and_short_canvas_candidates_and_reject_wide_stops() -> (
    None
):
    base_ts = datetime(2026, 9, 1, tzinfo=UTC)
    candles = [
        MarketSnapshotCandle(
            ts=base_ts + timedelta(hours=idx),
            open="100.0",
            high="102.0",
            low="98.0",
            close="100.5",
            volume="500",
            taker_buy_base_volume="280",
        )
        for idx in range(60)
    ]
    snapshot = MarketAnalysisSnapshot(
        symbol="BTCUSDT", timeframe="1h", candles=candles, live_price="100.5", live_price_at=base_ts
    )
    facts = TechnicalAnalysisService().compute(snapshot, indicators=[], indicator_mode="custom")
    derivatives = DerivativeMarketContext(symbol="BTCUSDT", collected_at=base_ts)

    chart_content = [
        {"asset_id": "rr-long", "kind": "risk_reward"},
        {"asset_id": "rect-short", "kind": "rectangle"},
        {"asset_id": "hline-tp", "kind": "horizontal_line"},
        {"asset_id": "rr-invalid-stop", "kind": "risk_reward"},
    ]
    geometry_readouts = [
        {
            "asset_id": "rr-long",
            "kind": "risk_reward",
            "readout_status": "ok",
            "values": {
                "direction": "long",
                "entry_price": "100.0",
                "stop_price": "96.0",
                "target_price": "110.0",
            },
        },
        {
            "asset_id": "rect-short",
            "kind": "rectangle",
            "readout_status": "ok",
            "values": {"lower_price": "101.0", "upper_price": "103.0"},
        },
        {
            "asset_id": "hline-tp",
            "kind": "horizontal_line",
            "readout_status": "ok",
            "values": {"price": "92.0"},
        },
        # 止损距离 40 >> 3.5 × ATR(4.0)，必须被风控带拦截而绝不冒充候选
        {
            "asset_id": "rr-invalid-stop",
            "kind": "risk_reward",
            "readout_status": "ok",
            "values": {
                "direction": "short",
                "entry_price": "100.0",
                "stop_price": "140.0",
                "target_price": "20.0",
            },
        },
    ]
    bundle = DeterministicAnalysisService().compute(
        snapshot=snapshot,
        technical_facts=facts,
        derivatives_context=derivatives,
        chart_content=chart_content,
        geometry_readouts=geometry_readouts,
    )
    by_id = {plan.plan_id: plan for plan in bundle.execution_plans.candidates}
    assert "long_canvas" in by_id
    assert "short_canvas" in by_id
    assert by_id["long_canvas"].setup == "canvas_level"
    assert by_id["long_canvas"].target_refs[0].source == "canvas_asset"
    assert by_id["short_canvas"].setup == "canvas_level"
    assert by_id["short_canvas"].stop_loss != "140.0000"
    assert "rr-long" not in (by_id["long_canvas"].rationale or "")
    assert "做多画布锚定方案" in (by_id["long_canvas"].rationale or "")
