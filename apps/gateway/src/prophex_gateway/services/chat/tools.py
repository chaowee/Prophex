"""Chat 的只读工具面：ToolRegistry + 十六个工具（十四个本地只读已存数据工具 + 两个按需启用的联网工具）。

只读边界在这里执行：没有 SQL、没有文件读取、没有写方法；行情只走**本地读路径**
（`read_window` / `build_fact_snapshot` 一族从不发上游），衍生品只读已采集缓存
（`MarketService.cached_derivatives_context`），联网工具只在会话开关打开时进 schema，
Fetch 受每轮预算（`ToolRunBudget`）约束。

错误也是结局：任何工具的任何失败都翻成 `is_error=True` 的 `ChatToolOutcome`
（`content` 是模型可读的 `{code, message}` JSON），不抛进 loop。
"""

from __future__ import annotations

import json
import threading
from collections.abc import Callable
from concurrent.futures import Future, ThreadPoolExecutor
from concurrent.futures import TimeoutError as FutureTimeoutError
from contextvars import copy_context
from datetime import datetime
from typing import Any, cast

from prophex_gateway.contracts.generated import (
    TIMEFRAME_MS,
    IndicatorMode,
    PriceScale,
)
from prophex_gateway.models.chart_objects import normalize_chart_symbol
from prophex_gateway.models.chat import ChatToolCallPlan, ChatToolOutcome
from prophex_gateway.models.technical import (
    PRESET_INDICATOR_SPECS,
    IndicatorSpec,
    required_analysis_bars_for_specs,
)
from prophex_gateway.services.chart.fibonacci_readout import fibonacci_readouts_for
from prophex_gateway.services.chat import tool_limits
from prophex_gateway.services.chat.contracts import (
    ChatAlertReader,
    ChatAssetReader,
    ChatKlineReader,
    ChatMarketReader,
    ChatObjectiveFactsReader,
    ChatPositionEstimator,
    ChatRecognitionScanner,
    ChatReportOutcomeReader,
    ChatReportReader,
    ChatResearchDocumentReader,
    ChatResearchFactsReader,
    ChatTechnicalFactsComputer,
    ChatWatchlistReader,
    ChatWebClient,
    ToolRunBudget,
)
from prophex_gateway.services.chat.formatting import bounded_str
from prophex_gateway.services.chat.search import WebSearchError, validate_fetch_url
from prophex_gateway.services.chat.tool_kline import (
    optional_strict_int,
    read_kline_range_outcome,
)
from prophex_gateway.services.chat.tool_kline import require_str as _require_str
from prophex_gateway.services.chat.tool_outcome import (
    error_outcome,
    ok_outcome,
    web_error_outcome,
)
from prophex_gateway.services.chat.tool_recognition import scan_chart_recognition_tool
from prophex_gateway.services.chat.tool_report_outcome import read_report_outcome_tool
from prophex_gateway.services.chat.tool_research import (
    build_research_tool_handlers,
    get_strategic_research_report_tool,
    load_strategic_research_reference,
)
from prophex_gateway.services.chat.tool_schemas import chat_tool_schemas
from prophex_gateway.services.chat.tool_trading import (
    estimate_position_tool,
    get_watchlist_tool,
    list_alerts_tool,
)
from prophex_gateway.services.evidence.payloads import technical_appendix
from prophex_gateway.services.geometry_readout import geometry_readouts_for
from prophex_gateway.services.infra.cancellable_pool import (
    CancellableWaitCancelled,
    wait_future_cancellable,
)
from prophex_gateway.services.infra.clock import SYSTEM_CLOCK, Clock
from prophex_gateway.services.market.market_formatting import usable_live_price
from prophex_gateway.services.prompt_builder.canvas_context import (
    chart_content_payloads,
    level_payloads,
)

JsonDict = dict[str, Any]


def _parse_arguments(call: ChatToolCallPlan) -> JsonDict:
    try:
        parsed = json.loads(call.arguments or "{}")
    except json.JSONDecodeError as exc:
        raise ValueError(f"arguments 不是合法 JSON：{exc}") from exc
    if not isinstance(parsed, dict):
        raise ValueError("arguments 必须是 JSON 对象")
    return parsed


class ChatToolRegistry:
    """只读工具的注册与成批执行（`ChatToolExecutor` 的实现）。

    并行上限 10、每工具 60 秒超时、结果按调用顺序回收（设计 §7.1）。超时是**错误
    结果**不是 turn 失败；已启动的工具线程会自然跑完（HTTP 超时本身有界），不中断。"""

    def __init__(
        self,
        *,
        market_service: ChatMarketReader,
        market_data_store: ChatKlineReader,
        chart_asset_service: ChatAssetReader,
        report_service: ChatReportReader,
        objective_facts_service: ChatObjectiveFactsReader,
        technical_analysis_service: ChatTechnicalFactsComputer,
        web_client: ChatWebClient,
        web_credential_resolver: Callable[[], tuple[str, str] | None],
        report_outcome_service: ChatReportOutcomeReader | None = None,
        recognition_service: ChatRecognitionScanner | None = None,
        alert_service: ChatAlertReader | None = None,
        watchlist_service: ChatWatchlistReader | None = None,
        position_service: ChatPositionEstimator | None = None,
        research_facts_service: ChatResearchFactsReader | None = None,
        research_document_reader: ChatResearchDocumentReader | None = None,
        chart_indicators_resolver: Callable[[], tuple[IndicatorMode, list[IndicatorSpec]]]
        | None = None,
        language_resolver: Callable[[], str] | None = None,
        max_parallel: int = 10,
        tool_timeout_seconds: float = 60.0,
        clock: Clock = SYSTEM_CLOCK,
    ) -> None:
        self._market_service = market_service
        self._market_data_store = market_data_store
        self._chart_asset_service = chart_asset_service
        self._report_service = report_service
        self._report_outcome_service = report_outcome_service
        self._recognition_service = recognition_service
        self._alert_service = alert_service
        self._watchlist_service = watchlist_service
        self._position_service = position_service
        self._objective_facts_service = objective_facts_service
        self._technical_analysis_service = technical_analysis_service
        self._research_document_reader = research_document_reader
        self._web_client = web_client
        self._web_credential_resolver = web_credential_resolver
        self._chart_indicators_resolver = chart_indicators_resolver
        self._language_resolver = language_resolver
        self._max_parallel = max_parallel
        self._tool_timeout_seconds = tool_timeout_seconds
        self._clock = clock
        # Search 有账号级 5 QPS 限制：用 200ms 时间槽预约起点间隔，网络请求在锁外并行。
        self._search_lock = threading.Lock()
        self._next_search_slot = 0.0
        self._handlers: dict[str, Callable[[JsonDict, ToolRunBudget], ChatToolOutcome]] = {
            "get_chart_assets": self._get_chart_assets,
            "get_market_snapshot": self._get_market_snapshot,
            "get_kline_range": self._get_kline_range,
            "get_technical_facts": self._get_technical_facts,
            "get_objective_backgrounds": self._get_objective_backgrounds,
            "get_derivatives": self._get_derivatives,
            "list_reports": self._list_reports,
            "get_report": self._get_report,
            "get_report_inputs": self._get_report_inputs,
            "get_report_outcome": lambda args, _b: read_report_outcome_tool(
                args,
                report_service=self._report_service,
                report_outcome_service=self._report_outcome_service,
            ),
            "scan_chart_recognition": lambda args, _b: scan_chart_recognition_tool(
                args,
                market_service=self._market_service,
                recognition_service=self._recognition_service,
                chart_indicators_resolver=self._chart_indicators_resolver,
                price_scale_resolver=getattr(
                    self._chart_asset_service, "current_price_scale", None
                ),
                language=self._language_resolver() if self._language_resolver else "zh-CN",
            ),
            "list_alerts": lambda args, _b: list_alerts_tool(
                args,
                alert_service=self._alert_service,
                market_service=self._market_service,
                clock=self._clock,
            ),
            "get_watchlist": lambda args, _b: get_watchlist_tool(
                args,
                watchlist_service=self._watchlist_service,
                market_service=self._market_service,
                clock=self._clock,
            ),
            "estimate_position": lambda args, _b: estimate_position_tool(
                args,
                position_service=self._position_service,
                market_service=self._market_service,
                output_language=self._language_resolver() if self._language_resolver else "zh-CN",
            ),
            "web_search": self._web_search,
            "web_fetch": self._web_fetch,
            **build_research_tool_handlers(
                facts=research_facts_service,
                language_resolver=self._language_resolver,
            ),
        }

    # --- schema 与执行 ---

    def tool_schemas(self, *, web_enabled: bool) -> list[dict[str, object]]:
        return chat_tool_schemas(web_enabled=web_enabled)

    def execute_batch(
        self,
        calls: list[ChatToolCallPlan],
        *,
        web_enabled: bool,
        budget: ToolRunBudget,
        should_stop: Callable[[], bool],
    ) -> list[ChatToolOutcome]:
        if not calls:
            return []
        budget.should_stop = should_stop
        pool = ThreadPoolExecutor(max_workers=self._max_parallel)
        try:
            deadline = self._clock.monotonic() + self._tool_timeout_seconds
            futures: dict[Future[ChatToolOutcome], ChatToolCallPlan] = {}
            for call in calls:
                context = copy_context()
                future = pool.submit(
                    context.run,
                    self._execute_one,
                    call,
                    web_enabled,
                    budget,
                    should_stop,
                )
                futures[future] = call
            outcomes: list[ChatToolOutcome] = []
            for future, call in futures.items():
                try:
                    outcomes.append(
                        wait_future_cancellable(
                            future, cancel_check=should_stop, deadline=deadline, clock=self._clock
                        )
                    )
                except CancellableWaitCancelled:
                    outcomes.append(error_outcome("cancelled", params={}))
                except (FutureTimeoutError, TimeoutError):
                    future.cancel()
                    outcomes.append(
                        error_outcome(
                            "tool_timeout",
                            params={"tool": call.name, "seconds": self._tool_timeout_seconds},
                        )
                    )
            return outcomes
        finally:
            pool.shutdown(wait=False, cancel_futures=True)

    def _execute_one(
        self,
        call: ChatToolCallPlan,
        web_enabled: bool,
        budget: ToolRunBudget,
        should_stop: Callable[[], bool],
    ) -> ChatToolOutcome:
        if should_stop():
            # 派发前的取消（对齐 dsh 的 ABORTED_BEFORE_DISPATCH）：同批尚未开始的
            # 工具以错误结局弃收，事件日志如实记「已取消」，不假装跑过。
            return error_outcome("cancelled", params={})
        handler = self._handlers.get(call.name)
        if handler is None:
            return error_outcome("unknown_tool", params={"tool": call.name})
        try:
            args = _parse_arguments(call)
            if call.name in ("web_search", "web_fetch") and not web_enabled:
                return error_outcome("web_disabled", params={})
            return handler(args, budget)
        except ValueError as exc:
            return error_outcome("invalid_arguments", params={"reason": str(exc)})
        except WebSearchError as exc:
            # Search/Fetch 的本地校验与端点失败都带着自己的码，如实交给模型。
            return web_error_outcome(exc)
        except Exception as exc:  # 工具失败是结局不是异常：模型需要读得到失败。
            return error_outcome("tool_failed", params={"reason": str(exc)})

    # --- 行情与画布 ---

    def _get_chart_assets(
        self, args: JsonDict, _budget: ToolRunBudget | None = None
    ) -> ChatToolOutcome:
        symbol = normalize_chart_symbol(_require_str(args, "symbol"))
        raw_tf = args.get("timeframe")
        timeframe = raw_tf.strip() if isinstance(raw_tf, str) and raw_tf.strip() else None
        if timeframe is not None and timeframe not in TIMEFRAME_MS:
            raise ValueError(f"不支持的周期：{timeframe}")
        resolved_tf = timeframe or "1h"
        layers_hidden = self._chart_asset_service.is_layers_globally_hidden()
        assets = [] if layers_hidden else self._chart_asset_service.list_assets(symbol)
        as_of: str | None = None
        source = "market_store"
        fact_snapshot = None
        window_start: datetime | None = None
        window_end: datetime | None = None
        try:
            fact = self._market_service.build_fact_snapshot(symbol, resolved_tf)
            fact_snapshot = fact.snapshot
            candles = fact.snapshot.candles
            if candles:
                window_start = candles[0].ts
                window_end = candles[-1].ts
                as_of = candles[-1].ts.isoformat()
        except ValueError:
            # 本地没有这个交易对的行情：资产照给，读数如实说算不了。
            source = "none"
        chart_content = chart_content_payloads(
            assets,
            timeframe=resolved_tf,
            window_start=window_start,
            window_end=window_end,
        )
        # 距现价读数以 chat 这一时刻的实时价为基准（与 `_get_market_snapshot` 同源同判据）；
        # 行情源没给就带 `no_basis_price` 省略距离字段，不拿收盘价补位。
        live_price: str | None = None
        price_at: datetime | None = None
        try:
            live_price = usable_live_price(
                self._market_service.live_symbol_ticker(symbol).get("price")
            )
            price_at, _snapshot_at = self._market_service.live_symbol_ticker_times(symbol)
        except (KeyError, ValueError):
            live_price = None
        raw_scale = args.get("price_scale")
        if raw_scale in {"linear", "log"}:
            price_scale = cast(PriceScale, raw_scale)
        else:
            scale_reader = getattr(self._chart_asset_service, "current_price_scale", None)
            price_scale = scale_reader() if callable(scale_reader) else "linear"
        if source == "none":
            basis_payload: JsonDict = {"fibonacci_readouts": [], "geometry_readouts": []}
        else:
            anchored_fn = getattr(self._market_service, "build_anchored_snapshot", None)
            basis_payload = {
                "fibonacci_readouts": fibonacci_readouts_for(
                    chart_content, basis_price=live_price, price_scale=price_scale
                ),
                "geometry_readouts": geometry_readouts_for(
                    chart_content,
                    snapshot=fact_snapshot,
                    current_price=live_price,
                    price_scale=price_scale,
                    anchored_snapshot_reader=(
                        (lambda ts: anchored_fn(symbol, resolved_tf, ts, end_time=window_end))
                        if callable(anchored_fn)
                        else None
                    ),
                ),
            }
        payload: JsonDict = {"symbol": symbol, "chart_content": chart_content, **basis_payload}
        if layers_hidden:
            payload["layers_globally_hidden"] = True
        if live_price is not None and price_at is not None:
            payload["readouts_price_at"] = price_at.isoformat()
        if source == "none":
            payload["readouts_unavailable_reason"] = "no_market_data"
        return ok_outcome(payload, {"as_of": as_of, "source": source})

    def _get_market_snapshot(
        self, args: JsonDict, _budget: ToolRunBudget | None = None
    ) -> ChatToolOutcome:
        symbol = normalize_chart_symbol(_require_str(args, "symbol"))
        try:
            ticker = self._market_service.live_symbol_ticker(symbol)
        except (KeyError, ValueError) as exc:
            return error_outcome(
                "no_data",
                params={"symbol": symbol, "reason": str(exc)},
                message_key="chat.tool.outcome.no_data.market_reason",
            )
        if not isinstance(ticker, dict) or not ticker.get("price"):
            return error_outcome(
                "no_data",
                params={"symbol": symbol},
                message_key="chat.tool.outcome.no_data.market_missing",
            )
        price_at, snapshot_at = self._market_service.live_symbol_ticker_times(symbol)
        return ok_outcome(
            {
                "symbol": symbol,
                "price": ticker.get("price"),
                "change_pct": ticker.get("change_pct"),
                "volume_24h": ticker.get("volume"),
                "quote_volume_24h": ticker.get("quote_volume"),
                "trade_count_24h": ticker.get("trade_count"),
                "data_at": price_at.isoformat() if price_at is not None else None,
                "snapshot_at": snapshot_at.isoformat() if snapshot_at is not None else None,
            },
            {
                "as_of": price_at.isoformat() if price_at is not None else None,
                "source": "live",
            },
        )

    def _get_kline_range(
        self, args: JsonDict, _budget: ToolRunBudget | None = None
    ) -> ChatToolOutcome:
        return read_kline_range_outcome(
            self._market_data_store,
            args,
            ok_outcome=ok_outcome,
            error_outcome=error_outcome,
            clock=self._clock,
        )

    def _get_technical_facts(
        self, args: JsonDict, _budget: ToolRunBudget | None = None
    ) -> ChatToolOutcome:
        symbol = normalize_chart_symbol(_require_str(args, "symbol"))
        timeframe = _require_str(args, "timeframe")
        if timeframe not in TIMEFRAME_MS:
            raise ValueError(f"不支持的周期：{timeframe}")
        raw_indicators = args.get("indicators")
        if raw_indicators is not None:
            if not isinstance(raw_indicators, list):
                raise ValueError("indicators 必须是数组")
            specs = [IndicatorSpec.model_validate(item) for item in raw_indicators]
            mode: IndicatorMode = "custom"
        elif self._chart_indicators_resolver is not None:
            mode, specs = self._chart_indicators_resolver()
        else:
            mode = "preset"
            specs = list(PRESET_INDICATOR_SPECS)
        try:
            fact = self._market_service.build_fact_snapshot(
                symbol, timeframe, limit=required_analysis_bars_for_specs(specs)
            )
        except ValueError as exc:
            return error_outcome(
                "no_data",
                params={"symbol": symbol, "timeframe": timeframe, "reason": str(exc)},
                message_key="chat.tool.outcome.no_data.technical_facts",
            )
        facts = self._technical_analysis_service.compute(
            fact.snapshot, indicators=specs, indicator_mode=mode
        )
        candles = fact.snapshot.candles
        as_of = candles[-1].ts.isoformat() if candles else None
        return ok_outcome(
            {
                "symbol": symbol,
                "timeframe": timeframe,
                "as_of": as_of,
                "source": fact.data_source,
                "facts": technical_appendix(facts).model_dump(mode="json"),
            },
            {"as_of": as_of, "source": str(fact.data_source)},
        )

    def _get_objective_backgrounds(
        self, args: JsonDict, _budget: ToolRunBudget | None = None
    ) -> ChatToolOutcome:
        symbol = normalize_chart_symbol(_require_str(args, "symbol"))
        timeframes = args.get("timeframes")
        if not isinstance(timeframes, list) or not timeframes:
            raise ValueError("缺少参数 timeframes")
        for timeframe in timeframes:
            if timeframe not in TIMEFRAME_MS:
                raise ValueError(f"不支持的周期：{timeframe}")
        facts, unavailable = self._objective_facts_service.read_many(
            symbol, [str(item) for item in timeframes]
        )
        return ok_outcome(
            {
                "symbol": symbol,
                "backgrounds": [
                    {
                        "timeframe": fact.timeframe,
                        "as_of": fact.as_of,
                        "source": fact.data_source,
                        "levels": level_payloads(fact.levels),
                        "candle_signals": list(fact.candle_signals),
                    }
                    for fact in facts
                ],
                "unavailable_timeframes": unavailable,
            },
            {"source": "market_store"},
        )

    def _get_derivatives(
        self, args: JsonDict, _budget: ToolRunBudget | None = None
    ) -> ChatToolOutcome:
        symbol = normalize_chart_symbol(_require_str(args, "symbol"))
        snapshot = self._market_service.cached_derivatives_context(symbol)
        if snapshot is None:
            return error_outcome("not_collected", params={"symbol": symbol})
        as_of = snapshot.context.collected_at.isoformat()
        return ok_outcome(
            {
                "symbol": symbol,
                "source": snapshot.data_source,
                "context": snapshot.context.model_dump(mode="json"),
            },
            {"as_of": as_of, "source": snapshot.data_source},
        )

    # --- 报告 ---

    def load_reference(self, report_id: str) -> dict[str, object]:
        """`ChatReferenceLoader` 的实现：`reference/report` 事件的 payload（设计 §4.2/§4.3）。

        - `report` 是引用时刻的成品，**去掉 `reference` 边**（单跳）；
        - `inputs` 是 快照；没有快照带 `unavailable_reason`
          （`not_captured` / `unreadable`），报告整个不存在是 `missing`。"""
        if report_id.startswith("res_") and self._research_document_reader is not None:
            return load_strategic_research_reference(self._research_document_reader, report_id)
        try:
            report = self._report_service.get(report_id)
        except KeyError:
            return {
                "report_id": report_id,
                "report": None,
                "inputs": None,
                "unavailable_reason": "missing",
            }
        payload = report.model_dump(mode="json")
        payload.pop("reference", None)
        inputs_payload: object = None
        reason: str | None = "not_captured"
        response = self._report_service.get_inputs(report_id)
        if response.available and response.snapshot is not None:
            inputs_payload = response.snapshot.model_dump(mode="json")
            reason = None
        else:
            reason = str(response.unavailable_reason or "not_captured")
        return {
            "report_id": report_id,
            "report": payload,
            "inputs": inputs_payload,
            "unavailable_reason": reason,
        }

    def _list_reports(
        self, args: JsonDict, _budget: ToolRunBudget | None = None
    ) -> ChatToolOutcome:
        limit = optional_strict_int(args, "limit", default=20)
        offset = optional_strict_int(args, "offset", default=0)
        if limit is None or not 1 <= limit <= 100:
            raise ValueError("limit 必须是 1..100")
        if offset is None or offset < 0:
            raise ValueError("offset 必须是非负整数")
        symbol = args.get("symbol")
        symbol_filter = (
            normalize_chart_symbol(symbol) if isinstance(symbol, str) and symbol.strip() else None
        )
        items, total = self._report_service.list(limit=limit, offset=offset, symbol=symbol_filter)
        return ok_outcome(
            {
                "total": total,
                "limit": limit,
                "offset": offset,
                "reports": [
                    {
                        "report_id": item.report_id,
                        "symbol": item.symbol,
                        "status": item.status,
                        "created_at": item.created_at,
                        "updated_at": item.updated_at,
                        "primary_timeframe": (
                            item.summary.primary_timeframe if item.summary else None
                        ),
                        "direction": item.summary.direction if item.summary else None,
                        "confidence": item.summary.confidence if item.summary else None,
                        "ruling_state": item.ruling_state,
                        "selected_plan_setup": item.selected_plan_setup,
                        "selected_plan_grade": item.selected_plan_grade,
                        "reference_report_id": item.reference_report_id,
                    }
                    for item in items
                ],
            },
            {"source": "reports"},
        )

    def _get_report(self, args: JsonDict, _budget: ToolRunBudget | None = None) -> ChatToolOutcome:
        report_id = _require_str(args, "report_id")
        if report_id.startswith("res_") and self._research_document_reader is not None:
            return get_strategic_research_report_tool(self._research_document_reader, report_id)
        try:
            report = self._report_service.get(report_id)
        except KeyError:
            return error_outcome("report_not_found", params={"report_id": report_id})
        payload = report.model_dump(mode="json")
        # 单跳：B 的引用边不跟过来；B 当时看到的 A 卡片在 get_report_inputs(B) 里。
        payload.pop("reference", None)
        return ok_outcome(
            {"report_id": report.report_id, "report": payload},
            {
                "symbol": report.symbol,
                "updated_at": report.updated_at.isoformat(),
                "source": "reports",
            },
        )

    def _get_report_inputs(
        self, args: JsonDict, _budget: ToolRunBudget | None = None
    ) -> ChatToolOutcome:
        report_id = _require_str(args, "report_id")
        # 报告不存在与“旧报告没有快照”是两件事：先判存在，避免把 missing 说成 not_captured。
        try:
            self._report_service.get(report_id)
        except KeyError:
            return error_outcome("report_not_found", params={"report_id": report_id})
        response = self._report_service.get_inputs(report_id)
        if response.available and response.snapshot is not None:
            return ok_outcome(
                {
                    "report_id": report_id,
                    "snapshot": response.snapshot.model_dump(mode="json"),
                },
                {"source": "report_inputs"},
            )
        reason = response.unavailable_reason or "not_captured"
        return ok_outcome(
            {"report_id": report_id, "available": False, "unavailable_reason": reason},
            {"source": "report_inputs", "unavailable_reason": reason},
        )

    # --- 联网 ---

    def _web_credentials(self) -> tuple[str, str] | None:
        return self._web_credential_resolver()

    def _web_search(self, args: JsonDict, budget: ToolRunBudget) -> ChatToolOutcome:
        query = _require_str(args, "query")
        count = optional_strict_int(args, "count")
        if count is not None and not 1 <= count <= 10:
            raise ValueError("count 必须是 1..10")
        credentials = self._web_credentials()
        if credentials is None:
            return error_outcome("web_not_configured", params={})
        base_url, api_key = credentials
        limit = count if isinstance(count, int) else 10
        with self._search_lock:
            now = self._clock.monotonic()
            scheduled_at = max(now, self._next_search_slot)
            self._next_search_slot = scheduled_at + tool_limits.SEARCH_MIN_INTERVAL_SECONDS
        while (remaining := scheduled_at - self._clock.monotonic()) > 1e-6:
            if budget.is_stopped():
                return error_outcome("cancelled", params={})
            self._clock.sleep(min(tool_limits.SEARCH_MIN_INTERVAL_SECONDS, remaining))
        if budget.is_stopped():
            return error_outcome("cancelled", params={})
        try:
            response = self._web_client.search(
                base_url=base_url,
                api_key=api_key,
                query=query,
                count=limit,
                ori_question=budget.turn_question or None,
            )
        except WebSearchError as exc:
            return web_error_outcome(exc)
        results = response.get("results")
        shaped: list[JsonDict] = []
        truncated = False
        text_chars = 0
        if isinstance(results, list):
            for item in results:
                if len(shaped) >= limit:
                    truncated = True
                    break
                if not isinstance(item, dict):
                    truncated = True
                    continue
                url, url_cut = bounded_str(item.get("url"), tool_limits.SEARCH_URL_MAX_CHARS)
                title, title_cut = bounded_str(
                    item.get("title"), tool_limits.SEARCH_TITLE_MAX_CHARS
                )
                snippet, snippet_cut = bounded_str(
                    item.get("snippet"), tool_limits.SEARCH_SNIPPET_MAX_CHARS
                )
                summary, summary_cut = bounded_str(
                    item.get("summary"), tool_limits.SEARCH_SUMMARY_MAX_CHARS
                )
                truncated = truncated or url_cut or title_cut or snippet_cut or summary_cut
                entry_chars = len(summary or "") + len(snippet or "")
                if text_chars + entry_chars > tool_limits.SEARCH_TOTAL_MAX_CHARS:
                    remaining = max(0, tool_limits.SEARCH_TOTAL_MAX_CHARS - text_chars)
                    if remaining > 0 and isinstance(summary, str):
                        summary = summary[:remaining] + "…"
                        entry_chars = len(summary) + len(snippet or "")
                    if text_chars + entry_chars > tool_limits.SEARCH_TOTAL_MAX_CHARS:
                        truncated = True
                        break
                shaped.append(
                    {
                        "url": url,
                        "title": title,
                        "snippet": snippet,
                        "summary": summary,
                        "date": item.get("date"),
                    }
                )
                text_chars += entry_chars
                if text_chars >= tool_limits.SEARCH_TOTAL_MAX_CHARS:
                    truncated = True
                    break
        return ok_outcome(
            {
                "query": query,
                "results": shaped,
                "truncated": truncated,
                "retrieved_at": self._clock.now_iso(),
            },
            {"source": "deepseek_search", "truncated": truncated},
        )

    def _web_fetch(self, args: JsonDict, budget: ToolRunBudget) -> ChatToolOutcome:
        url = validate_fetch_url(_require_str(args, "url"))
        credentials = self._web_credentials()
        if credentials is None:
            return error_outcome("web_not_configured", params={})
        if not budget.try_take_fetch():
            return error_outcome("fetch_budget_exhausted", params={})
        base_url, api_key = credentials
        try:
            response = self._web_client.fetch(base_url=base_url, api_key=api_key, url=url)
        except WebSearchError as exc:
            budget.release_fetch()
            return web_error_outcome(exc)
        content = response.get("content")
        if not isinstance(content, str):
            budget.release_fetch()
            return error_outcome("invalid_response_shape", params={})
        truncated = len(content) > tool_limits.FETCH_MAX_CHARS
        return ok_outcome(
            {
                "url": url,
                "content": content[: tool_limits.FETCH_MAX_CHARS],
                "truncated": truncated,
                "retrieved_at": self._clock.now_iso(),
            },
            {"source": "deepseek_fetch", "truncated": truncated},
        )
