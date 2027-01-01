"""Chat 交易工作台只读工具（`list_alerts` / `get_watchlist` / `estimate_position`）与深度脱敏测试。"""

from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from prophex_gateway.models.alerts import PriceAlertCreateRequest
from prophex_gateway.models.chat import ChatToolCallPlan
from prophex_gateway.services.alerts.alert_service import AlertService
from prophex_gateway.services.chat.contracts import ToolRunBudget
from prophex_gateway.services.chat.tools import ChatToolRegistry
from prophex_gateway.services.infra.storage import SQLiteStorage
from prophex_gateway.services.system.diagnostics_export_service import _sanitize_jsonl_log
from prophex_gateway.services.technical.technical_analysis_service import TechnicalAnalysisService
from prophex_gateway.services.trading.position_service import PositionService


class _StubMarketReader:
    def __init__(self, tickers: dict[str, dict[str, str]]) -> None:
        self._tickers = tickers
        self.observed_at = datetime(2026, 8, 10, 12, 0, tzinfo=UTC)

    def live_symbol_ticker(self, symbol: str) -> dict[str, str]:
        return dict(self._tickers.get(symbol, {}))

    def live_symbol_ticker_times(self, _symbol: str) -> tuple[datetime | None, datetime | None]:
        return self.observed_at, self.observed_at

    def build_fact_snapshot(
        self, _symbol: str, _timeframe: str = "1h", *, limit: int | None = None
    ) -> Any:
        raise ValueError("market_unavailable")

    def cached_derivatives_context(self, _symbol: str) -> Any:
        return None


class _StubWatchlist:
    def __init__(self, symbols: list[str]) -> None:
        self._symbols = symbols

    def list_symbols(self) -> list[str]:
        return list(self._symbols)


class _EmptyKline:
    def read_window(
        self, _symbol: str, _timeframe: str, _start_epoch: int, _end_epoch: int
    ) -> list[dict[str, object]]:
        return []


class _EmptyAssets:
    def list_assets(self, _symbol: str, *, include_deleted: bool = False) -> list[Any]:
        return []

    def is_layers_globally_hidden(self) -> bool:
        return False


class _EmptyReports:
    def get(self, report_id: str) -> Any:
        raise KeyError(report_id)

    def get_inputs(self, report_id: str) -> Any:
        raise KeyError(report_id)

    def list(
        self, *, limit: int = 20, offset: int = 0, symbol: str | None = None
    ) -> tuple[list[Any], int]:
        return [], 0


class _EmptyObjective:
    def read_many(self, _symbol: str, timeframes: Any) -> tuple[list[Any], list[str]]:
        return [], list(timeframes)


class _UnusedWeb:
    def search(self, **_kwargs: Any) -> dict[str, Any]:
        raise AssertionError("offline tool should not hit web")

    def fetch(self, **_kwargs: Any) -> dict[str, Any]:
        raise AssertionError("offline tool should not hit web")


def _call_tool(registry: ChatToolRegistry, name: str, args: dict[str, Any]) -> tuple[bool, Any]:
    outcomes = registry.execute_batch(
        [ChatToolCallPlan(call_id="c1", name=name, arguments=json.dumps(args))],
        web_enabled=False,
        budget=ToolRunBudget(),
        should_stop=lambda: False,
    )
    return outcomes[0].is_error, json.loads(outcomes[0].content)


def test_chat_trading_readonly_tools_work_with_real_alerts_and_position_engine(
    tmp_path: Path,
) -> None:
    storage = SQLiteStorage(tmp_path / "prophex.db")
    storage.initialize()
    try:
        market = _StubMarketReader(
            {
                "BTCUSDT": {
                    "price": "100",
                    "change_24h_percent": "2.5",
                    "volume_24h": "1234",
                    "quote_volume_24h": "123400",
                },
                "ETHUSDT": {"price": "2000", "change_24h_percent": "-1.2"},
            }
        )
        alerts = AlertService(
            storage,
            live_price_reader=lambda sym: market.live_symbol_ticker(sym).get("price"),
        )
        alerts.create_alert(
            PriceAlertCreateRequest(
                symbol="BTCUSDT",
                timeframe="1h",
                source_kind="manual",
                label="突破 105",
                price_low="105",
            )
        )
        registry = ChatToolRegistry(
            market_service=market,
            market_data_store=_EmptyKline(),
            chart_asset_service=_EmptyAssets(),
            report_service=_EmptyReports(),
            objective_facts_service=_EmptyObjective(),
            technical_analysis_service=TechnicalAnalysisService(),
            web_client=_UnusedWeb(),
            web_credential_resolver=lambda: None,
            alert_service=alerts,
            watchlist_service=_StubWatchlist(["BTCUSDT", "ETHUSDT"]),
            position_service=PositionService(),
            language_resolver=lambda: "zh-CN",
        )

        # 1. list_alerts：附带缓存价与百分比距离
        is_err, alert_data = _call_tool(
            registry, "list_alerts", {"symbol": "btcusdt", "status": "armed"}
        )
        assert is_err is False
        assert alert_data["total"] == 1
        assert alert_data["alerts"][0]["cached_price"] == "100"
        assert alert_data["alerts"][0]["distance_pct"] == 5.0

        # 2. get_watchlist：纯本地读取自选与缓存行情
        is_err, watch_data = _call_tool(registry, "get_watchlist", {})
        assert is_err is False
        assert watch_data["total"] == 2
        assert [item["symbol"] for item in watch_data["symbols"]] == ["BTCUSDT", "ETHUSDT"]
        assert watch_data["symbols"][0]["price"] == "100"

        # 3. estimate_position：调用确定性 PositionService，省略 entry_price 自动取缓存价
        is_err, pos_data = _call_tool(
            registry,
            "estimate_position",
            {
                "symbol": "BTCUSDT",
                "direction": "long",
                "account_capital": 10000,
                "risk_per_trade": 1,
                "stop_loss_price": 95,
                "target_price": 115,
            },
        )
        assert is_err is False
        assert pos_data["basis_price"] == "100"
        assert pos_data["basis_price_source"] == "cached_live_price"
        assert pos_data["max_loss_amount"] == "100"
        assert pos_data["suggested_size"] == "20"
        assert pos_data["rr"] == "3"
        assert pos_data["watch_only_reason"] is None

        # 4. 缺失入场价且缓存无该标的报价时如实报错
        is_err, err_data = _call_tool(
            registry,
            "estimate_position",
            {
                "symbol": "SOLUSDT",
                "direction": "long",
                "account_capital": 10000,
                "risk_per_trade": 1,
                "stop_loss_price": 90,
            },
        )
        assert is_err is True
        assert err_data["code"] == "entry_price_unavailable"
    finally:
        storage.close()


def test_diagnostics_jsonl_sanitization_recursively_redacts_nested_dicts_and_lists(
    tmp_path: Path,
) -> None:
    secret_root = tmp_path / "prophex_state"
    line = json.dumps(
        {
            "ts": "2026-08-10T00:00:00Z",
            "level": "ERROR",
            "source": "gateway.chat",
            "message": f"failed at {secret_root}\\prophex.db via http://user:pass@127.0.0.1:7890",
            "context": {
                "token_count": 4200,
                "nested": {
                    "api_key": "raw-secret-value",
                    "headers": {"Authorization": "Bearer supersecret", "Cookie": "sid=abc"},
                    "trace": [
                        "sk-abcdef123456",
                        {"x-prophex-token": "local-tok", "host": "192.168.1.9"},
                    ],
                },
            },
        },
        ensure_ascii=False,
    )
    sanitized_line = _sanitize_jsonl_log(line + "\n", sensitive_roots=[secret_root])
    parsed = json.loads(sanitized_line)

    assert parsed["ts"] == "2026-08-10T00:00:00Z"
    assert parsed["context"]["token_count"] == 4200
    assert parsed["context"]["nested"]["api_key"] == "[redacted]"
    assert parsed["context"]["nested"]["headers"]["Authorization"] == "[redacted]"
    assert parsed["context"]["nested"]["headers"]["Cookie"] == "[redacted]"
    assert parsed["context"]["nested"]["trace"][0] == "[redacted]"
    assert parsed["context"]["nested"]["trace"][1]["x-prophex-token"] == "[redacted]"
    assert parsed["context"]["nested"]["trace"][1]["host"] == "[ip]"
    assert "raw-secret-value" not in sanitized_line
    assert "supersecret" not in sanitized_line
    assert "local-tok" not in sanitized_line
    assert "pass@" not in sanitized_line
    assert str(secret_root) not in sanitized_line
