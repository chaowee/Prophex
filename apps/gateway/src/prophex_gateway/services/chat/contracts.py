"""chat 子包的内部接缝：agent loop 与它的协作者之间的最小契约。

跨域的边（storage、task 等）走 `services/infra/protocols.py`；这里只聚 chat 包内的接缝，
好处是一眼看清 loop 依赖什么、实现方（`tools.py` / `compaction.py` / runtime 装配）
要对上什么。全部是结构化协议，实现方不需要继承——对得上形状就算实现。
"""

from __future__ import annotations

import threading
from collections.abc import Callable, Sequence
from datetime import datetime
from typing import Protocol

from prophex_gateway.contracts.generated import (
    AnalogPresetId,
    IndicatorMode,
    PositionActionKind,
    PriceAlertStatus,
    PriceScale,
    RecognitionScale,
    TradeDirection,
)
from prophex_gateway.json_types import JSONObject
from prophex_gateway.models.alerts import PriceAlertResponse
from prophex_gateway.models.chart_objects import ChartAssetResponse
from prophex_gateway.models.chat import (
    ChatCompactionSse,
    ChatRunParams,
    ChatToolCallPlan,
    ChatToolOutcome,
)
from prophex_gateway.models.recognition import RecognitionScanResponse
from prophex_gateway.models.report_inputs import ReportInputsResponse
from prophex_gateway.models.report_outcome import ReportPlanOutcome
from prophex_gateway.models.reports import AnalysisReport, PositionResult, ReportListItem
from prophex_gateway.models.research import (
    DeribitOptionWallSnapshot,
    HistoricalAnalogSummary,
    MacroRegimeSnapshot,
    MarketBreadthSummary,
    PositionActionSimulation,
    ReportOutcomeAggregate,
    ReportToNowDiff,
    ResearchDocument,
    SessionFlowSummary,
    VolumeProfileSummary,
)
from prophex_gateway.models.technical import (
    IndicatorSpec,
    MarketAnalysisSnapshot,
    MarketSnapshotCandle,
    TechnicalFacts,
)
from prophex_gateway.services.chat.provider import ChatStreamResult
from prophex_gateway.services.market.fact_window import FactSnapshot
from prophex_gateway.services.market.market_sentiment_collector import DerivativesSnapshot
from prophex_gateway.services.technical.objective_facts_service import ObjectiveFacts


class ChatStreamClient(Protocol):
    """流式 provider（实现在 `provider.py`）。取消走异常（`ChatStreamCancelled`），
    失败走异常（`ChatProviderError`）；增量经回调交付，返回值是要落库的成品。"""

    def stream_chat(
        self,
        *,
        base_url: str,
        api_key: str | None,
        model: str,
        messages: list[dict[str, object]],
        tools: list[dict[str, object]] | None,
        max_tokens: int,
        thinking_enabled: bool,
        reasoning_effort: str | None,
        stream_idle_timeout_seconds: float,
        should_stop: Callable[[], bool],
        on_thinking_delta: Callable[[str], None],
        on_text_delta: Callable[[str], None],
    ) -> ChatStreamResult: ...


class ToolRunBudget:
    """一次 turn 的工具预算与 turn 上下文（设计 §7.4：每轮最多 Fetch 3 页）。

    由 loop 在 turn 开始时创建（并带上用户原问题，供 `web_search` 的 `ori_question`）、
    随每个工具批传入；账目跟着 turn 走，registry 不持 turn 状态（也就没有清理问题）。
    锁是给并行工具线程的。"""

    def __init__(
        self,
        *,
        max_fetch_pages: int = 3,
        turn_question: str = "",
        should_stop: Callable[[], bool] | None = None,
    ) -> None:
        self._lock = threading.Lock()
        self._max_fetch_pages = max_fetch_pages
        self._fetch_pages = 0
        self.turn_question = turn_question
        self.should_stop = should_stop

    def is_stopped(self) -> bool:
        return bool(self.should_stop and self.should_stop())

    def try_take_fetch(self) -> bool:
        """尝试占用一次 Fetch 页配额；超预算返回 False。"""
        with self._lock:
            if self._fetch_pages >= self._max_fetch_pages:
                return False
            self._fetch_pages += 1
            return True

    def release_fetch(self) -> None:
        """这次 Fetch 没拿到正文（校验/网络/形状失败）：把配额还回去。

        配额表达的是“本轮允许读几页网页”，不是“允许发几次请求”；失败不应该
        让用户少读一页。
        """
        with self._lock:
            if self._fetch_pages > 0:
                self._fetch_pages -= 1


class ChatToolExecutor(Protocol):
    """工具面（实现在 `tools.py`）：schema 供给与成批执行。

    并行上限、60 秒超时、按调用顺序回收都是**实现方**的事（设计 §7.1）——loop 只管
    把调用与结局写进事件日志。`budget` 是本轮的工具预算（见 `ToolRunBudget`）；
    `should_stop` 是本轮的取消旗标：**未派发**的工具以 `cancelled` 错误结局弃收
    （对齐 dsh 的 `ABORTED_BEFORE_DISPATCH`），已在飞的按其自然结局回收。"""

    def tool_schemas(self, *, web_enabled: bool) -> list[dict[str, object]]: ...

    def execute_batch(
        self,
        calls: list[ChatToolCallPlan],
        *,
        web_enabled: bool,
        budget: ToolRunBudget,
        should_stop: Callable[[], bool],
    ) -> list[ChatToolOutcome]:
        """与 `calls` 等长、按同一顺序的结局列表；失败也是结局（`is_error=True`）。"""
        ...


class ChatSummarizer(Protocol):
    """压缩摘要的模型调用（实现见 `compaction.py` 的 `ChatModelSummarizer`）：
    一次无工具的补全，返回摘要文本。失败如实抛（调用方不假装压缩成功）。
    `should_stop` 与 turn 的取消旗标同源：摘要期间点停止也要能中断。"""

    def summarize(
        self,
        prompt: str,
        *,
        model: str,
        should_stop: Callable[[], bool] | None = None,
    ) -> str: ...


class ChatCompactionStep(Protocol):
    """压缩接缝（实现在 `compaction.py`）：每次 provider 请求前调用（含首步）。

    `messages` 是当前投影（含 system）；`extra_input_tokens` 是未进 messages 的
    工具 schema 等固定输入。实现方需要动作时自己读写事件（裁剪/摘要），并返回
    **仍然含 system** 的重投影消息。`reserved_output_tokens` 是本轮请求的
    `max_tokens`——阈值要给它留位（设计 §8）。`web_enabled` 与 `should_stop`
    分别供摘要保留会话状态、响应停止。
    返回值：`(按需裁剪/摘要后的消息, 压缩事件发生时的 SSE 广播或 None)`。
    压缩事件的落库（`compaction/summary`）由实现方完成，`summary_seq` 是它的 seq。"""

    def prepare_messages(
        self,
        session_id: str,
        messages: list[dict[str, object]],
        *,
        model: str,
        reserved_output_tokens: int,
        web_enabled: bool = False,
        extra_input_tokens: int = 0,
        should_stop: Callable[[], bool] | None = None,
        language: str | None = None,
        thinking_enabled: bool = False,
    ) -> tuple[list[dict[str, object]], ChatCompactionSse | None]: ...


class ChatReferenceLoader(Protocol):
    """引用报告装载（实现在 `tools.py`）：`reference/report` 事件的 payload。

    返回 dict 至少含 `report_id`；有快照带 `report` + `inputs`，没有带
    `unavailable_reason`（`not_captured` / `unreadable` / 报告已不存在 `missing`）。
    `loaded_at` 由 loop 盖戳。"""

    def load_reference(self, report_id: str) -> dict[str, object]: ...


class ChatSettingsSource(Protocol):
    """运行参数解析（实runtime 装配）：把"会话模型覆盖 + chat 全局默认 +
    分析模型现值"的跟随规则收在一处，loop 拿到的是**已经解析好**的参数。"""

    def resolve_run_params(self, session_model: str | None) -> ChatRunParams: ...


class ChatSystemPromptSource(Protocol):
    """system prompt 供给（实现在 `prompt.py`）。联网开关影响其中一段措辞；
    `language` 选语言面（zh 定稿 / en 对齐面），缺省中文。"""

    def system_prompt(self, *, web_enabled: bool, language: str | None = None) -> str: ...


# --- 工具面消费的服务协议（实现在各自域里，tools.py 只对着这些形状编程）---
# 全部刻意收窄成 chat 用到的那几个只读方法：行情读路径不发上游，报告三读、
# 画布一读、技术事实一算、客观背景一批读。


class ChatMarketReader(Protocol):
    """行情服务的只读面。四个方法都**不发上游**：ticker 读缓存、快照只读本地
    （`fill=False` 路径）、衍生品只读已采集缓存。"""

    def live_symbol_ticker(self, symbol: str) -> dict[str, str]: ...

    def live_symbol_ticker_times(self, symbol: str) -> tuple[datetime | None, datetime | None]:
        """`(价格时刻, 24h 统计快照时刻)`：流式覆盖时价格比 REST 统计新，分开给。"""
        ...

    def build_fact_snapshot(
        self, symbol: str, timeframe: str = "1h", *, limit: int | None = None
    ) -> FactSnapshot: ...

    def cached_derivatives_context(self, symbol: str) -> DerivativesSnapshot | None: ...


class ChatKlineReader(Protocol):
    """K 线库的纯本地区间读（闭区间升序、不发上游）。"""

    def read_window(
        self, symbol: str, timeframe: str, start_epoch: int, end_epoch: int
    ) -> list[dict[str, object]]: ...


class ChatReportReader(Protocol):
    """报告服务的三读：详情、输入快照、分页列表。"""

    def get(self, report_id: str) -> AnalysisReport: ...

    def get_inputs(self, report_id: str) -> ReportInputsResponse: ...

    def list(
        self, *, limit: int = 20, offset: int = 0, symbol: str | None = None
    ) -> tuple[list[ReportListItem], int]: ...


class ChatReportOutcomeReader(Protocol):
    """报告事后确定性 K 线回放核验只读接口。"""

    def evaluate(self, report: AnalysisReport) -> ReportPlanOutcome: ...


class ChatRecognitionScanner(Protocol):
    """图表确定性结构与形态识别扫描只读接口。"""

    def scan(
        self,
        *,
        symbol: str,
        timeframe: str,
        candles: Sequence[MarketSnapshotCandle],
        scale: RecognitionScale = "standard",
        price_scale: PriceScale = "linear",
        language: str = "zh-CN",
        extra_indicators: Sequence[IndicatorSpec] = (),
        now_ms: int | None = None,
    ) -> RecognitionScanResponse: ...


class ChatAssetReader(Protocol):
    """画布资产的只读面：某交易对全部已保存资产与全局隐藏偏好。"""

    def list_assets(
        self, symbol: str, *, include_deleted: bool = False
    ) -> list[ChartAssetResponse]: ...

    def is_layers_globally_hidden(self) -> bool: ...


class ChatTechnicalFactsComputer(Protocol):
    def compute(
        self,
        snapshot: MarketAnalysisSnapshot,
        swing_window: int | None = None,
        *,
        indicators: Sequence[IndicatorSpec] | None = None,
        indicator_mode: IndicatorMode = "preset",
    ) -> TechnicalFacts: ...


class ChatObjectiveFactsReader(Protocol):
    def read_many(
        self, symbol: str, timeframes: Sequence[str]
    ) -> tuple[list[ObjectiveFacts], list[str]]: ...


class ChatAlertReader(Protocol):
    """本机触价提醒的只读面。"""

    def list_alerts(
        self, *, symbol: str | None = None, status: PriceAlertStatus | None = None
    ) -> list[PriceAlertResponse]: ...


class ChatWatchlistReader(Protocol):
    """自选交易对列表的纯本地只读面（不发上游请求）。"""

    def list_symbols(self) -> list[str]: ...


class ChatPositionEstimator(Protocol):
    """确定性仓位测算接口（与报告/执行票据同源 `Decimal` 算法）。"""

    def estimate(
        self,
        *,
        symbol: str,
        price: str,
        direction: str,
        account_capital: str | None,
        risk_per_trade: str | None,
        entry_price_hint: str | None,
        stop_loss_hint: str | None,
        target_price_hint: str | None = None,
        min_rr: str = ...,
        output_language: str = "zh-CN",
    ) -> PositionResult | None: ...


class ChatWebClient(Protocol):
    """DeepSeek Search/Fetch 客户端（实现在 `search.py`）的两读。"""

    def search(
        self,
        *,
        base_url: str,
        api_key: str,
        query: str,
        count: int | None,
        ori_question: str | None,
    ) -> JSONObject: ...

    def fetch(self, *, base_url: str, api_key: str, url: str) -> JSONObject: ...


class ChatResearchFactsReader(Protocol):
    """研究确定性算子与持仓推演只读面（纯计算/本地缓存，绝不写业务库或行情库）。"""

    def diff_report_to_now(self, report_id: str, *, language: str = "zh-CN") -> ReportToNowDiff: ...

    def simulate_position_action(
        self,
        *,
        symbol: str,
        direction: TradeDirection,
        action: PositionActionKind,
        entry_price: object,
        position_size: object,
        new_stop_loss: object,
        current_price: object = None,
        initial_stop_loss: object = None,
        target_price: object = None,
        reduce_pct: object = None,
        reduce_price: object = None,
        add_size: object = None,
        add_price: object = None,
        account_capital: object = None,
        max_risk_pct: object = None,
        language: str = "zh-CN",
    ) -> PositionActionSimulation: ...

    def volume_profile(
        self, symbol: str, *, lookback_days: int = 180, bucket_count: int = 32
    ) -> VolumeProfileSummary: ...

    def session_flow(
        self, symbol: str, *, lookback_days: int = 30, language: str = "zh-CN"
    ) -> SessionFlowSummary: ...

    def historical_analogs(
        self,
        symbol: str,
        *,
        preset: AnalogPresetId = "extreme_oversold_volume",
        threshold: float | None = None,
        language: str = "zh-CN",
    ) -> HistoricalAnalogSummary: ...

    def market_breadth(
        self, *, top_n: int = 50, force: bool = False, language: str = "zh-CN"
    ) -> MarketBreadthSummary: ...

    def macro_regime(self, *, language: str = "zh-CN") -> MacroRegimeSnapshot: ...

    def option_wall(self, symbol_or_currency: str = "BTC") -> DeribitOptionWallSnapshot: ...

    def report_review_aggregate(
        self, *, symbol: str | None = None, limit: int = 40
    ) -> ReportOutcomeAggregate: ...


class ChatResearchDocumentReader(Protocol):
    """战略研究备忘录只读面（供会话引用 `res_...` 研报时加载正文与精简物证）。"""

    def get_document(self, research_id: str) -> ResearchDocument: ...
