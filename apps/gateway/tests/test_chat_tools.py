"""Chat 只读工具面（§7 / /）。

钉：只读边界（无数据时如实报错、绝不现场拉取）、K 线 5000 根/1MB/未收盘标注、
报告单跳（get_report 去引用边、缺快照如实报）、Fetch 每轮预算、web_search 的
ori_question 取用户原问题、并行回收顺序、超时是错误结局。服务全部用假件；
技术事实走真实 `TechnicalAnalysisService.compute` + 金样本 K 线。
"""

from __future__ import annotations

import json
import threading
import time
from collections.abc import Sequence
from datetime import UTC, datetime, timedelta
from typing import Any

from _golden_candles import golden_candles

from prophex_gateway.json_types import JSONObject
from prophex_gateway.localization import current_output_language, output_language_context
from prophex_gateway.models.chart_objects import ChartAssetResponse
from prophex_gateway.models.chat import ChatToolCallPlan, ChatToolOutcome
from prophex_gateway.models.report_inputs import ReportInputSnapshot, ReportInputsResponse
from prophex_gateway.models.reports import (
    AnalysisReport,
    ReportListItem,
    ReportReference,
    ReportSummary,
)
from prophex_gateway.models.technical import DerivativeMarketContext, MarketAnalysisSnapshot
from prophex_gateway.services.chat.contracts import ToolRunBudget
from prophex_gateway.services.chat.tools import ChatToolRegistry
from prophex_gateway.services.infra.time_utils import epoch_ms_to_iso, iso_to_epoch_ms
from prophex_gateway.services.market.fact_window import FactSnapshot
from prophex_gateway.services.market.market_sentiment_collector import (
    DerivativesSnapshot,
    DerivativesSnapshotSource,
)
from prophex_gateway.services.technical.objective_facts_service import ObjectiveFacts
from prophex_gateway.services.technical.technical_analysis_service import TechnicalAnalysisService

JsonDict = dict[str, Any]


class FakeMarketService:
    def __init__(
        self,
        *,
        ticker: dict[str, str] | None = None,
        snapshot: MarketAnalysisSnapshot | None = None,
        derivatives: DerivativeMarketContext | None = None,
        derivatives_source: DerivativesSnapshotSource = "sentiment_cache",
        ticker_sleep: float = 0.0,
        ticker_observed_at: datetime | None = None,
        snapshot_observed_at: datetime | None = None,
    ) -> None:
        self.ticker = ticker
        self.snapshot = snapshot
        self.derivatives = derivatives
        self.derivatives_source: DerivativesSnapshotSource = derivatives_source
        self.ticker_sleep = ticker_sleep
        self.ticker_observed_at = ticker_observed_at
        self.snapshot_observed_at = snapshot_observed_at

    def live_symbol_ticker(self, symbol: str) -> dict[str, str]:
        if self.ticker_sleep:
            time.sleep(self.ticker_sleep)
        if self.ticker is None:
            raise KeyError(symbol)
        return self.ticker

    def live_symbol_ticker_times(self, symbol: str) -> tuple[datetime | None, datetime | None]:
        return self.ticker_observed_at, self.snapshot_observed_at

    def build_fact_snapshot(
        self, symbol: str, timeframe: str = "1h", *, limit: int | None = None
    ) -> FactSnapshot:
        if self.snapshot is None:
            raise ValueError("market_unavailable")
        return FactSnapshot(snapshot=self.snapshot, data_source="cached", refreshed_at=None)

    def cached_derivatives_context(self, symbol: str) -> DerivativesSnapshot | None:
        if self.derivatives is None:
            return None
        return DerivativesSnapshot(context=self.derivatives, data_source=self.derivatives_source)


class FakeKlineStore:
    def __init__(self, rows: list[dict[str, object]] | None = None) -> None:
        self.rows = rows or []
        self.last_start: int | None = None
        self.last_end: int | None = None
        self.last_limit: int | None = None

    def read_window(
        self, symbol: str, timeframe: str, start_epoch: int, end_epoch: int
    ) -> list[dict[str, object]]:
        self.last_start = start_epoch
        self.last_end = end_epoch
        return self.rows

    def read_range_local(
        self, symbol: str, timeframe: str, start_epoch: int, end_epoch: int, limit: int
    ) -> list[dict[str, object]]:
        self.last_start = start_epoch
        self.last_end = end_epoch
        self.last_limit = limit
        matched = [
            row for row in self.rows if start_epoch <= iso_to_epoch_ms(str(row["ts"])) <= end_epoch
        ]
        return matched[-limit:] if limit > 0 and len(matched) > limit else matched


class FakeReportService:
    def __init__(
        self,
        *,
        reports: dict[str, AnalysisReport] | None = None,
        inputs: dict[str, ReportInputsResponse] | None = None,
        listing: tuple[list[ReportListItem], int] | None = None,
    ) -> None:
        self.reports = reports or {}
        self.inputs = inputs or {}
        self.listing = listing or ([], 0)

    def get(self, report_id: str) -> AnalysisReport:
        if report_id not in self.reports:
            raise KeyError(report_id)
        return self.reports[report_id]

    def get_inputs(self, report_id: str) -> ReportInputsResponse:
        return self.inputs.get(
            report_id,
            ReportInputsResponse(
                report_id=report_id, available=False, unavailable_reason="not_captured"
            ),
        )

    def list(
        self, *, limit: int = 20, offset: int = 0, symbol: str | None = None
    ) -> tuple[list[ReportListItem], int]:
        return self.listing


class FakeAssetService:
    def __init__(self, *, globally_hidden: bool = False) -> None:
        self.globally_hidden = globally_hidden

    def list_assets(
        self, symbol: str, *, include_deleted: bool = False
    ) -> list[ChartAssetResponse]:
        return []

    def is_layers_globally_hidden(self) -> bool:
        return self.globally_hidden


class FakeObjectiveFacts:
    def read_many(
        self, symbol: str, timeframes: Sequence[str]
    ) -> tuple[list[ObjectiveFacts], list[str]]:
        return [], list(timeframes)


class FakeWebClient:
    def __init__(self) -> None:
        self.search_calls: list[dict[str, object]] = []
        self.fetch_calls: list[dict[str, object]] = []
        self.search_response: JSONObject = {"results": []}
        self.fetch_response: JSONObject = {"content": "正文"}

    def search(
        self,
        *,
        base_url: str,
        api_key: str,
        query: str,
        count: int | None,
        ori_question: str | None,
    ) -> JSONObject:
        self.search_calls.append(
            {
                "base_url": base_url,
                "api_key": api_key,
                "query": query,
                "count": count,
                "ori_question": ori_question,
            }
        )
        return self.search_response

    def fetch(self, *, base_url: str, api_key: str, url: str) -> JSONObject:
        self.fetch_calls.append({"base_url": base_url, "api_key": api_key, "url": url})
        return self.fetch_response


def _report(report_id: str, symbol: str = "BTCUSDT") -> AnalysisReport:
    """带 `reference` 边的最小真报告：单跳测试要验证它被剥掉。"""
    return AnalysisReport(
        report_id=report_id,
        task_id="task-1",
        symbol=symbol,
        status="completed",
        reference=ReportReference(report_id="rpt_prev"),
    )


def _snapshot() -> MarketAnalysisSnapshot:
    return MarketAnalysisSnapshot(symbol="BTCUSDT", timeframe="1h", candles=golden_candles())


def _registry(
    *,
    market: FakeMarketService | None = None,
    klines: FakeKlineStore | None = None,
    reports: FakeReportService | None = None,
    assets: FakeAssetService | None = None,
    web: FakeWebClient | None = None,
    tool_timeout_seconds: float = 60.0,
    max_parallel: int = 10,
) -> ChatToolRegistry:
    return ChatToolRegistry(
        market_service=market or FakeMarketService(),
        market_data_store=klines or FakeKlineStore(),
        chart_asset_service=assets or FakeAssetService(),
        report_service=reports or FakeReportService(),
        objective_facts_service=FakeObjectiveFacts(),
        technical_analysis_service=TechnicalAnalysisService(),
        web_client=web or FakeWebClient(),
        web_credential_resolver=lambda: ("https://api.deepseek.com", "sk-test"),
        tool_timeout_seconds=tool_timeout_seconds,
        max_parallel=max_parallel,
    )


def _call(
    registry: ChatToolRegistry, name: str, args: dict[str, object], *, web_enabled: bool = False
) -> ChatToolOutcome:
    outcome = registry.execute_batch(
        [ChatToolCallPlan(call_id="c1", name=name, arguments=json.dumps(args))],
        web_enabled=web_enabled,
        budget=ToolRunBudget(turn_question="用户原问题"),
        should_stop=lambda: False,
    )
    assert len(outcome) == 1
    return outcome[0]


def _payload(outcome: ChatToolOutcome) -> JsonDict:
    parsed = json.loads(outcome.content)
    assert isinstance(parsed, dict)
    return parsed


# --- schema 与只读边界 ---


def test_unknown_tool_and_bad_arguments_are_error_outcomes() -> None:
    registry = _registry()
    unknown = _call(registry, "delete_everything", {})
    assert unknown.is_error and _payload(unknown)["code"] == "unknown_tool"

    bad_args = _call(registry, "get_market_snapshot", {"symbol": 123}, web_enabled=False)
    assert bad_args.is_error
    assert _payload(bad_args)["code"] == "invalid_arguments"


def test_tool_error_outcome_keeps_code_params_and_renders_in_bound_worker_language() -> None:
    registry = _registry()
    call = ChatToolCallPlan(call_id="c1", name="delete_everything", arguments="{}")
    with output_language_context("en-US"):
        outcomes = registry.execute_batch(
            [call],
            web_enabled=False,
            budget=ToolRunBudget(turn_question="q"),
            should_stop=lambda: False,
        )
        assert current_output_language() == "en-US"
    outcome = outcomes[0]
    assert outcome.is_error is True
    assert outcome.meta == {
        "code": "unknown_tool",
        "params": {"tool": "delete_everything"},
    }
    assert _payload(outcome) == {
        "code": "unknown_tool",
        "message": "No tool named delete_everything exists.",
    }
    assert current_output_language() == "zh-CN"

    zh = _call(registry, "delete_everything", {})
    assert zh.meta == {
        "code": "unknown_tool",
        "params": {"tool": "delete_everything"},
    }
    assert _payload(zh) == {
        "code": "unknown_tool",
        "message": "没有名为 delete_everything 的工具",
    }


# --- 行情与画布 ---


def test_market_snapshot_maps_ticker_and_reports_missing_honestly() -> None:
    price_at = datetime(2026, 11, 8, 1, 0, tzinfo=UTC)
    stats_at = datetime(2026, 11, 8, 0, 55, tzinfo=UTC)
    registry = _registry(
        market=FakeMarketService(
            ticker={
                "price": "68000",
                "change_pct": "1.2",
                "quote_volume": "9e8",
                "trade_count": "123456",
            },
            ticker_observed_at=price_at,
            snapshot_observed_at=stats_at,
        )
    )
    outcome = _call(registry, "get_market_snapshot", {"symbol": " btcusdt "})
    assert outcome.is_error is False
    payload = _payload(outcome)
    assert (payload["symbol"], payload["price"]) == ("BTCUSDT", "68000")
    assert payload["data_at"] == price_at.isoformat(), "价格时刻来自流式覆盖"
    assert payload["snapshot_at"] == stats_at.isoformat(), "24h 统计另有快照时刻"
    assert outcome.meta["as_of"] == price_at.isoformat(), "meta 不拿查询时刻冒充数据时刻"
    assert outcome.meta["source"] == "live"

    untimed = _registry(market=FakeMarketService(ticker={"price": "1"}))
    untimed_outcome = _call(untimed, "get_market_snapshot", {"symbol": "BTCUSDT"})
    untimed_payload = _payload(untimed_outcome)
    assert (untimed_payload["data_at"], untimed_payload["snapshot_at"]) == (None, None)
    assert untimed_outcome.meta["as_of"] is None, "没有数据时刻就是 None，不编"

    empty = _registry(market=FakeMarketService())
    missing = _call(empty, "get_market_snapshot", {"symbol": "ETHUSDT"})
    assert missing.is_error is True
    assert _payload(missing)["code"] == "no_data"


def test_kline_range_filters_forming_bars_and_marks_is_closed() -> None:
    now = datetime.now(tz=UTC)
    closed_ts = now - timedelta(hours=10)
    forming_ts = now - timedelta(minutes=30)
    rows: list[dict[str, object]] = [
        {
            "ts": closed_ts.isoformat(),
            "open": "1",
            "high": "2",
            "low": "0.5",
            "close": "1.5",
            "volume": "10",
            "quote_volume": None,
            "trade_count": 3,
        },
        {
            "ts": forming_ts.isoformat(),
            "open": "1.5",
            "high": "2",
            "low": "1",
            "close": "1.8",
            "volume": "5",
            "quote_volume": None,
            "trade_count": 1,
        },
    ]
    registry = _registry(klines=FakeKlineStore(rows))

    default_outcome = _call(registry, "get_kline_range", {"symbol": "BTCUSDT", "timeframe": "1h"})
    payload = _payload(default_outcome)
    assert [row["ts"] for row in payload["rows"]] == [closed_ts.isoformat()], "默认只含已收盘"
    assert all(row["is_closed"] for row in payload["rows"])

    with_forming = _call(
        registry,
        "get_kline_range",
        {"symbol": "BTCUSDT", "timeframe": "1h", "include_unclosed": True},
    )
    forming_payload = _payload(with_forming)
    assert len(forming_payload["rows"]) == 2
    assert forming_payload["rows"][-1]["is_closed"] is False, "未收盘那根如实标注"


def _closed_rows(count: int, *, volume: str = "1") -> list[dict[str, object]]:
    """`count` 根**已收盘**的 1h K 线，**升序**（ oldest → newest，与真库同一顺序）。

    整点对齐是刻意的：收盘边界按"现在"算，分钟抖动会把最近一两根判成 forming，
    让断言依赖当前时间；从 2 小时前往回数，全部落在边界之内。"""
    hour_floor = datetime.now(tz=UTC).replace(minute=0, second=0, microsecond=0)
    return [
        {
            "ts": (hour_floor - timedelta(hours=2 + (count - 1 - offset))).isoformat(),
            "open": "1",
            "high": "1",
            "low": "1",
            "close": "1",
            "volume": volume,
            "quote_volume": None,
            "trade_count": 1,
        }
        for offset in range(count)
    ]


def test_kline_range_caps_at_5000_rows_and_reports_next_end() -> None:
    rows = _closed_rows(6000)
    registry = _registry(klines=FakeKlineStore(rows))
    outcome = _call(registry, "get_kline_range", {"symbol": "BTCUSDT", "timeframe": "1h"})
    payload = _payload(outcome)
    assert payload["count"] <= 5000, "行数上限"
    assert payload["count"] >= 1
    assert payload["truncated"] is True
    assert payload["next_end"] == epoch_ms_to_iso(
        iso_to_epoch_ms(str(rows[6000 - payload["count"]]["ts"])) - 1
    ), "next_end 是下一段的 end 上界（ISO）；闭区间读取要减 1ms，翻页才不会重复边界那根"
    # 保留的是**最近**一段（升序列表的末尾）：最后一根就是最新那根。
    assert payload["rows"][-1]["ts"] == rows[-1]["ts"]


def test_kline_range_caps_at_one_megabyte_by_dropping_oldest() -> None:
    rows = _closed_rows(3, volume="9" * 700_000)
    registry = _registry(klines=FakeKlineStore(rows))
    outcome = _call(registry, "get_kline_range", {"symbol": "BTCUSDT", "timeframe": "1h"})
    payload = _payload(outcome)
    assert payload["count"] == 1, "两根就超 1MB：只留最近一根"
    assert payload["truncated"] is True
    assert payload["rows"][-1]["ts"] == rows[-1]["ts"], "留下的必须是最近那根"
    assert payload["next_end"] == epoch_ms_to_iso(iso_to_epoch_ms(str(rows[-1]["ts"])) - 1)


def test_kline_range_empty_and_bad_timeframe_are_honest() -> None:
    registry = _registry(klines=FakeKlineStore([]))
    empty = _call(registry, "get_kline_range", {"symbol": "BTCUSDT", "timeframe": "1h"})
    # 设计 §7.3：本地没有的区间返回**错误结果**，模型不能把“没读到”读成“这里没有行情”。
    assert empty.is_error is True
    payload = _payload(empty)
    assert payload["code"] == "no_data"
    assert "没有数据" in payload["message"]

    bad_tf = _call(registry, "get_kline_range", {"symbol": "BTCUSDT", "timeframe": "7h"})
    assert bad_tf.is_error is True
    assert _payload(bad_tf)["code"] == "invalid_arguments"


def test_kline_range_honours_limit_and_clamps_the_query_window() -> None:
    rows = _closed_rows(100)
    klines = FakeKlineStore(rows)
    registry = _registry(klines=klines)
    outcome = _call(
        registry,
        "get_kline_range",
        {"symbol": "BTCUSDT", "timeframe": "1h", "limit": 10},
    )
    payload = _payload(outcome)
    assert payload["count"] == 10
    assert payload["truncated"] is True
    assert payload["next_end"] == epoch_ms_to_iso(iso_to_epoch_ms(str(rows[-10]["ts"])) - 1)
    assert klines.last_limit == 12, "查询层直接按 limit 上界倒序取数，不把整段历史读进内存"

    early = _call(
        registry,
        "get_kline_range",
        {"symbol": "BTCUSDT", "timeframe": "1h", "start": "2010-01-01T00:00:00Z"},
    )
    assert early.is_error is False
    assert klines.last_start == iso_to_epoch_ms("2010-01-01T00:00:00Z")
    assert klines.last_limit == 5002


def test_technical_facts_computed_from_local_candles_with_as_of() -> None:
    registry = _registry(market=FakeMarketService(snapshot=_snapshot()))
    outcome = _call(registry, "get_technical_facts", {"symbol": "BTCUSDT", "timeframe": "1h"})
    assert outcome.is_error is False
    payload = _payload(outcome)
    assert payload["source"] == "cached", "快照数据来源原样透传"
    assert payload["as_of"] == golden_candles()[-1].ts.isoformat()
    assert "price_structure" in payload["facts"] and "indicator_readings" in payload["facts"]
    assert payload["facts"]["price_structure"]["indicator_mode"] == "preset"

    empty = _registry(market=FakeMarketService())
    missing = _call(empty, "get_technical_facts", {"symbol": "ETHUSDT", "timeframe": "1h"})
    assert missing.is_error is True
    assert _payload(missing)["code"] == "no_data"


def test_objective_backgrounds_report_unavailable_timeframes() -> None:
    registry = _registry()
    outcome = _call(
        registry,
        "get_objective_backgrounds",
        {"symbol": "BTCUSDT", "timeframes": ["1h", "4h"]},
    )
    assert outcome.is_error is False
    payload = _payload(outcome)
    assert payload["backgrounds"] == []
    assert payload["unavailable_timeframes"] == ["1h", "4h"]


def test_derivatives_never_collect_on_miss() -> None:
    registry = _registry(market=FakeMarketService())
    missing = _call(registry, "get_derivatives", {"symbol": "BTCUSDT"})
    assert missing.is_error is True
    assert _payload(missing)["code"] == "not_collected"


def test_derivatives_reports_persisted_source_and_original_collected_at() -> None:
    collected_at = datetime(2026, 6, 1, 8, 30, tzinfo=UTC)
    context = DerivativeMarketContext(
        symbol="BTCUSDT",
        collected_at=collected_at,
        funding_rate="0.0002",
        open_interest="1500000",
    )
    registry = _registry(
        market=FakeMarketService(derivatives=context, derivatives_source="market_store")
    )
    outcome = _call(registry, "get_derivatives", {"symbol": "BTCUSDT"})
    assert outcome.is_error is False
    payload = _payload(outcome)
    assert payload["source"] == "market_store"
    assert datetime.fromisoformat(payload["context"]["collected_at"]) == collected_at
    assert outcome.meta["source"] == "market_store"
    assert outcome.meta["as_of"] == collected_at.isoformat()


# --- 报告与单跳 ---


def test_list_reports_maps_items_and_validates_paging() -> None:
    item = ReportListItem(
        report_id="rpt_1",
        task_id="task-1",
        symbol="BTCUSDT",
        status="completed",
        created_at=datetime(2026, 11, 1, tzinfo=UTC),
        updated_at=datetime(2026, 11, 2, tzinfo=UTC),
        summary=ReportSummary(direction="long", confidence="high", thesis="t"),
        reference_report_id="rpt_0",
    )
    registry = _registry(reports=FakeReportService(listing=([item], 7)))
    outcome = _call(registry, "list_reports", {"limit": 5})
    payload = _payload(outcome)
    assert (payload["total"], payload["limit"], payload["offset"]) == (7, 5, 0)
    reports = payload["reports"]
    assert isinstance(reports, list) and isinstance(reports[0], dict)
    assert reports[0]["direction"] == "long"
    assert reports[0]["reference_report_id"] == "rpt_0"

    bad = _call(registry, "list_reports", {"limit": 500})
    assert bad.is_error and _payload(bad)["code"] == "invalid_arguments"


def test_get_report_strips_the_reference_edge() -> None:
    registry = _registry(reports=FakeReportService(reports={"rpt_b": _report("rpt_b")}))
    outcome = _call(registry, "get_report", {"report_id": "rpt_b"})
    assert outcome.is_error is False
    payload = _payload(outcome)
    report = payload["report"]
    assert isinstance(report, dict)
    assert "reference" not in report, " 单跳：B 的引用边不跟过来"
    assert report["report_id"] == "rpt_b"
    assert isinstance(outcome.meta["updated_at"], str)
    json.dumps({"meta": outcome.meta}, ensure_ascii=False)

    missing = _call(registry, "get_report", {"report_id": "rpt_x"})
    assert missing.is_error is True
    assert _payload(missing)["code"] == "report_not_found"


def test_get_report_inputs_reports_unavailable_reasons() -> None:
    # 映射测试只关心"工具把快照原样交给模型"：快照本体用 model_construct 造最小实例，
    # 它的完整性与读取语义由 ReportService 自己的测试（test_report_inputs）钉住。
    snapshot = ReportInputSnapshot.model_construct(report_id="rpt_ok", symbol="BTCUSDT")
    registry = _registry(
        reports=FakeReportService(
            reports={
                "rpt_ok": AnalysisReport.model_construct(report_id="rpt_ok", symbol="BTCUSDT"),
                "rpt_old": AnalysisReport.model_construct(report_id="rpt_old", symbol="BTCUSDT"),
            },
            inputs={
                "rpt_ok": ReportInputsResponse(
                    report_id="rpt_ok", available=True, snapshot=snapshot
                ),
                "rpt_old": ReportInputsResponse(
                    report_id="rpt_old", available=False, unavailable_reason="not_captured"
                ),
            },
        )
    )
    available = _call(registry, "get_report_inputs", {"report_id": "rpt_ok"})
    ok_payload = _payload(available)
    assert ok_payload["snapshot"]["report_id"] == "rpt_ok"

    not_captured = _call(registry, "get_report_inputs", {"report_id": "rpt_old"})
    payload = _payload(not_captured)
    assert (payload["available"], payload["unavailable_reason"]) == (False, "not_captured")
    assert not_captured.is_error is False, "旧报告没有快照是事实，不是错误"

    missing = _call(registry, "get_report_inputs", {"report_id": "rpt_missing"})
    assert missing.is_error is True
    assert _payload(missing)["code"] == "report_not_found"


def test_reference_loader_strips_reference_edge_and_reports_missing() -> None:
    registry = _registry(
        reports=FakeReportService(
            reports={"rpt_b": _report("rpt_b")},
            inputs={
                "rpt_b": ReportInputsResponse(
                    report_id="rpt_b", available=False, unavailable_reason="unreadable"
                )
            },
        )
    )
    loaded = registry.load_reference("rpt_b")
    report = loaded["report"]
    assert isinstance(report, dict)
    assert loaded["report_id"] == "rpt_b"
    assert "reference" not in report
    assert loaded["inputs"] is None
    assert loaded["unavailable_reason"] == "unreadable"

    missing = registry.load_reference("rpt_ghost")
    assert missing == {
        "report_id": "rpt_ghost",
        "report": None,
        "inputs": None,
        "unavailable_reason": "missing",
    }


# --- 执行机制 ---


def test_execute_batch_returns_outcomes_in_call_order() -> None:
    class SlowThenFastMarket(FakeMarketService):
        def live_symbol_ticker(self, symbol: str) -> dict[str, str]:
            if symbol == "SLOWUSDT":
                time.sleep(0.2)
                return {"price": "1"}
            return {"price": "2"}

    registry = _registry(market=SlowThenFastMarket(ticker_sleep=0.0))
    calls = [
        ChatToolCallPlan(
            call_id="c1", name="get_market_snapshot", arguments='{"symbol": "SLOWUSDT"}'
        ),
        ChatToolCallPlan(
            call_id="c2", name="get_market_snapshot", arguments='{"symbol": "FASTUSDT"}'
        ),
    ]
    started = time.monotonic()
    outcomes = registry.execute_batch(
        calls, web_enabled=False, budget=ToolRunBudget(), should_stop=lambda: False
    )
    elapsed = time.monotonic() - started
    assert [json.loads(outcome.content)["symbol"] for outcome in outcomes] == [
        "SLOWUSDT",
        "FASTUSDT",
    ], "结果按调用顺序回收"
    assert elapsed < 0.5, "两个工具并行执行（慢的不阻塞快的返回）"


def test_tool_timeout_is_an_error_outcome_not_a_crash() -> None:
    registry = _registry(
        market=FakeMarketService(ticker={"price": "1"}, ticker_sleep=0.5),
        tool_timeout_seconds=0.1,
    )
    outcome = _call(registry, "get_market_snapshot", {"symbol": "BTCUSDT"})
    assert outcome.is_error is True
    assert _payload(outcome)["code"] == "tool_timeout"


def test_cancelled_turn_skips_undispatched_tools_with_error_outcomes() -> None:
    """派发前的取消（对齐 dsh 的 `ABORTED_BEFORE_DISPATCH`）：同一批里尚未开始的
    工具以 `cancelled` 错误结局弃收；已在飞的自然完成、不误报取消。

    串行化（max_parallel=1）让顺序确定：c1 在飞时置旗标，c2/c3 派发前被弃收。"""
    cancel_flag = threading.Event()
    started: list[str] = []

    class HookedMarket(FakeMarketService):
        def live_symbol_ticker(self, symbol: str) -> dict[str, str]:
            started.append(symbol)
            if symbol == "BTCUSDT":
                cancel_flag.set()  # c1 在飞 → 取消旗标升起
            return {"price": "1"}

    registry = _registry(
        market=HookedMarket(ticker={"price": "1"}),
        max_parallel=1,  # 串行：c1 跑完前 c2/c3 不会开始
        tool_timeout_seconds=5.0,
    )
    calls = [
        ChatToolCallPlan(
            call_id="c1", name="get_market_snapshot", arguments='{"symbol": "BTCUSDT"}'
        ),
        ChatToolCallPlan(
            call_id="c2", name="get_market_snapshot", arguments='{"symbol": "ETHUSDT"}'
        ),
        ChatToolCallPlan(
            call_id="c3", name="get_market_snapshot", arguments='{"symbol": "SOLUSDT"}'
        ),
    ]

    outcomes = registry.execute_batch(
        calls, web_enabled=False, budget=ToolRunBudget(), should_stop=cancel_flag.is_set
    )

    assert len(outcomes) == 3, "结局仍与调用等长、按序回收"
    codes = [json.loads(outcome.content).get("code") for outcome in outcomes]
    assert codes[0] != "cancelled", "已在飞的工具自然完成，不误报取消"
    assert codes[1] == "cancelled" and codes[2] == "cancelled", "未派发的工具以 cancelled 弃收"
    assert started == ["BTCUSDT"], "c2/c3 从未真正执行（没有发出请求）"


_OFFLINE_TOOLS = {
    "get_chart_assets",
    "get_market_snapshot",
    "get_kline_range",
    "get_technical_facts",
    "get_objective_backgrounds",
    "get_derivatives",
    "list_reports",
    "get_report",
    "get_report_inputs",
    "get_report_outcome",
    "scan_chart_recognition",
    "list_alerts",
    "get_watchlist",
    "estimate_position",
    "diff_report_to_now",
    "simulate_position_action",
    "get_symbol_research_stats",
    "scan_market_breadth",
    "get_macro_and_review_summary",
}


def _schema_names(schemas: list[dict[str, object]]) -> set[str]:
    names: set[str] = set()
    for schema in schemas:
        function = schema.get("function")
        if isinstance(function, dict):
            names.add(str(function.get("name") or ""))
    return names


def test_tool_catalogue_is_exactly_the_read_only_set() -> None:
    registry = _registry()
    assert _schema_names(registry.tool_schemas(web_enabled=False)) == _OFFLINE_TOOLS
    assert _schema_names(registry.tool_schemas(web_enabled=True)) == (
        _OFFLINE_TOOLS | {"web_search", "web_fetch"}
    ), "联网只增加两个只读工具，不多不少"


def test_get_chart_assets_reports_assets_without_market_basis() -> None:
    registry = _registry()
    outcome = _call(registry, "get_chart_assets", {"symbol": "BTCUSDT"})
    assert outcome.is_error is False
    payload = _payload(outcome)
    assert payload["symbol"] == "BTCUSDT"
    assert payload["fibonacci_readouts"] == []
    assert payload["geometry_readouts"] == []
    assert payload["readouts_unavailable_reason"] == "no_market_data", "空读数要说明是算不了"
    assert outcome.meta.get("source") == "none", "没有本地行情时读数如实缺席"
