import sqlite3
from collections.abc import Callable, Mapping, Sequence
from contextlib import AbstractContextManager
from datetime import datetime
from typing import Protocol

from prophex_gateway.json_types import JSONObject
from prophex_gateway.models.market import MarketSymbolListItem
from prophex_gateway.models.market_store import (
    CoverageRecord,
    ShortfallReport,
    StoreFileUsage,
    WindowGap,
)
from prophex_gateway.models.research import ReportUserDecision, StrategicAnchorCard
from prophex_gateway.models.system import MigrationState, StreamDelivery
from prophex_gateway.models.tasks import Task, TaskCreateRequest


class ReportConclusionSnapshot(Protocol):
    """品种列表叠加结论时读取的最小报告投影。"""

    @property
    def updated_at(self) -> datetime: ...

    @property
    def summary(self) -> object: ...


class LatestReportReader(Protocol):
    """行情品种列表消费的窄契约：按交易对查最新完成报告。"""

    def latest_for_symbol(
        self,
        symbol: str,
        *,
        statuses: set[str] | None = None,
    ) -> ReportConclusionSnapshot | None: ...


class SymbolStatusProvider(Protocol):
    """行情侧消费的最小契约：查询某 symbol 的分析状态。

    接口隔离——MarketService / MarketSymbolService 只需要这一个方法，
    不应挂到 orchestrator 边的 TaskServiceProtocol（12 方法）上。
    返回 str | None：running / ready（有已完成报告）之外的形状都给 None——
    包括"从没分析过"，也包括"分析过但失败或已取消"（实现见 `TaskService.get_symbol_status`）。
    """

    def get_symbol_status(self, symbol: str) -> str | None: ...


class TaskServiceProtocol(Protocol):
    """task_service 暴露给编排层的最小契约（orchestrator -> task_service 边）。

    仅包含 orchestrator / task_state 实际调用的方法，用于替代裸类型注解，
    避免为破环而引入具体 TaskService 导入。
    """

    def get_task(self, task_id: str) -> Task: ...

    def get_task_request(self, task_id: str) -> TaskCreateRequest: ...

    def record_workflow_started(self, task_id: str, *, total_stages: int) -> None: ...

    def record_stage_event(
        self,
        task_id: str,
        active_stage: str,
        event_type: str,
        payload: JSONObject,
        *,
        completed_stages: int | None = None,
        total_stages: int | None = None,
        current_index: int | None = None,
        current_label: str | None = None,
        current_note: str | None = None,
        concurrent: bool = False,
    ) -> None: ...

    def record_report_updated(self, task_id: str, report_id: str, report_status: str) -> None: ...

    def should_cancel(self, task_id: str) -> bool: ...

    def is_shutting_down(self) -> bool: ...

    @property
    def completion_interval_seconds(self) -> float: ...

    def finish_cancelled_without_report(self, task_id: str) -> None: ...

    def complete_cancelled_execution(self, task_id: str, report_id: str) -> None: ...

    def complete_execution(self, task_id: str, report_id: str) -> None: ...

    def cancel_task(self, task_id: str) -> Task: ...

    def emit_event(
        self, task_id: str, event_type: str, payload: JSONObject | None = None
    ) -> None: ...


class AnalysisOrchestratorProtocol(Protocol):
    """The single execution entry point required by the task service.

    唯一真正破环必需的协议：``task_service -> orchestrator`` 边是 3 节点环
    （``orchestrator -> market_service -> task_service -> orchestrator``，经
    ``market_service.py`` 的具体 ``TaskService`` 导入）的断点。删除该协议会因
    具体导入重组循环依赖，故保留。
    """

    def execute(self, task_service: TaskServiceProtocol, task_id: str) -> None: ...


class StorageConnections(Protocol):
    """共享连接出口：直接执行 SQL 的仓储只依赖这两个上下文管理器。"""

    def read_connection(self) -> AbstractContextManager[sqlite3.Connection]: ...

    def write_connection(self) -> AbstractContextManager[sqlite3.Connection]: ...


class StorageLifecycle(Protocol):
    """存储初始化、关闭、连接可用性与运行库 schema 迁移状态。"""

    def initialize(self) -> None: ...

    def close(self) -> None: ...

    def is_connected(self) -> bool: ...

    def get_migration_state(self) -> MigrationState: ...


class SettingsStorage(Protocol):
    """设置载荷的持久化契约。"""

    def get_settings_payload(self, settings_key: str) -> str | None: ...

    def upsert_settings_payload(self, settings_key: str, payload_json: str) -> None: ...


class ReportStorage(StorageConnections, Protocol):
    """报告、输入快照与事后核验缓存的持久化契约。"""

    def upsert_report_payload(
        self,
        *,
        report_id: str,
        task_id: str,
        symbol: str,
        status: str,
        payload_json: str,
        inputs_json: str | None = None,
        summary_json: str | None = None,
        reference_report_id: str | None = None,
    ) -> None: ...

    def get_report_payload(self, report_id: str) -> str | None: ...

    def get_report_with_neighbors(
        self, report_id: str
    ) -> tuple[str, str | None, str | None] | None: ...

    def get_report_input(self, report_id: str) -> str | None: ...

    def list_report_page(
        self,
        *,
        limit: int,
        offset: int,
        symbol: str | None = None,
    ) -> tuple[list[tuple[str, str]], int]: ...

    def latest_report_payload(
        self, *, symbol: str, statuses: set[str] | None = None
    ) -> str | None: ...

    def latest_report_conclusions(
        self, *, symbols: Sequence[str], statuses: set[str] | None = None
    ) -> dict[str, tuple[str | None, datetime]]: ...

    def get_report_plan_outcomes(
        self, report_ids: Sequence[str]
    ) -> dict[tuple[str, str, str], str]: ...

    def upsert_report_plan_outcomes(self, entries: Sequence[tuple[str, str, str, str]]) -> None: ...

    def delete_report_plan_outcomes_for_symbol(self, symbol: str) -> int: ...

    def is_report_referenced(self, report_id: str) -> bool: ...

    def delete_report_and_history(self, report_id: str, *, strict: bool = False) -> bool: ...


class WatchlistStorage(SettingsStorage, Protocol):
    """自选交易对列表与初始化标记的持久化契约。"""

    def list_watchlist_rows(self) -> list[sqlite3.Row]: ...

    def seed_watchlist_defaults(
        self,
        symbols: Sequence[str],
        *,
        marker_key: str,
        marker_payload: str,
    ) -> None: ...

    def upsert_watchlist_symbol(self, symbol: str, *, max_entries: int | None = None) -> bool: ...

    def delete_watchlist_symbol(self, symbol: str) -> None: ...

    def reorder_watchlist_symbols(self, symbols: Sequence[str]) -> bool: ...


class RuntimeTaskStorage(Protocol):
    """运行期任务持久化契约；任务恢复前先以 ``is_connected`` 判断库是否可用。"""

    def is_connected(self) -> bool: ...

    def upsert_runtime_task(
        self,
        *,
        task_id: str,
        request_json: str,
        task_json: str,
        session_json: str,
        queue_order: int,
    ) -> None: ...

    def list_runtime_tasks(self) -> list[sqlite3.Row]: ...

    def list_recent_runtime_tasks(self, *, limit: int) -> list[sqlite3.Row]: ...

    def prune_expired_runtime_tasks(
        self, cutoff_iso: str, *, terminal_queue_order: int = 9999
    ) -> int: ...

    def delete_runtime_task(self, task_id: str) -> None: ...


class TaskEventStorage(Protocol):
    """运行期任务事件日志的追加与读取契约。"""

    def append_runtime_task_event(
        self, task_id: str, seq: int, payload_json: str, created_at: str
    ) -> None: ...

    def list_runtime_task_events(self, task_id: str, after_seq: int = 0) -> list[str]: ...

    def max_runtime_task_event_seq(self, task_id: str) -> int: ...


class ChatStorage(Protocol):
    """Chat 会话与只追加事件日志的持久化契约。"""

    def upsert_chat_session(
        self,
        *,
        session_id: str,
        title: str,
        model: str | None,
        web_enabled: bool,
        created_at: str,
        updated_at: str,
    ) -> None: ...

    def get_chat_session(self, session_id: str) -> sqlite3.Row | None: ...

    def list_chat_sessions(self, *, limit: int, offset: int) -> list[sqlite3.Row]: ...

    def count_chat_sessions(self) -> int: ...

    def delete_chat_session(self, session_id: str) -> None: ...

    def append_chat_event(
        self,
        *,
        session_id: str,
        seq: int,
        event_id: str,
        event_type: str,
        payload_json: str,
        created_at: str,
        format_version: int = 1,
        ignorable: int = 0,
    ) -> None: ...

    def list_chat_events(self, session_id: str, after_seq: int = 0) -> list[sqlite3.Row]: ...

    def max_chat_event_seq(self, session_id: str) -> int: ...

    def list_chat_event_types(self, session_id: str) -> list[sqlite3.Row]: ...

    def get_chat_event(self, session_id: str, seq: int) -> sqlite3.Row | None: ...

    def max_chat_event_format_version(self, session_id: str | None = None) -> int: ...

    def list_open_turn_session_ids(self) -> list[str]: ...

    def find_unknown_chat_event(
        self, known_types: Sequence[str]
    ) -> tuple[str, int, str] | None: ...


class ChatEventView(Protocol):
    """投影/恢复代码只读事件日志的最小事实；`ChatEventRecord` 结构上满足。"""

    @property
    def seq(self) -> int: ...

    @property
    def type(self) -> str: ...

    @property
    def payload(self) -> dict[str, object]: ...

    @property
    def payload_ok(self) -> bool: ...


class ChatEventReader(Protocol):
    """`turn_recovery` 消费的最小日志契约。

    不复用 `ChatStorage`：恢复只需要读事件与补写两条，接口隔离也避免
    `session_store`（它调用恢复）与恢复模块之间出现具体类型的循环导入。
    """

    def list_events(self, session_id: str) -> Sequence[ChatEventView]: ...

    def append_event(self, session_id: str, event_type: str, payload: dict[str, object]) -> int: ...


class WatchlistSymbolsProvider(Protocol):
    """显式下载消费的最小契约：列出当前自选（下载只允许针对自选交易对）。

    接口隔离——这里只需要"当前有哪些交易对"这一件事；把整个 `WatchlistService` 挂上来会
    让下载服务另外多依赖三个它根本不用的方法（增删与解析）。
    """

    def list_items(self) -> list[MarketSymbolListItem]: ...

    def list_symbols(self) -> list[str]: ...


class MarketDataStoreBackend(Protocol):
    """行情库对服务层暴露的最小契约：取窗口、纯读那个窗口、吃实时流、按区间补齐、读台账、算占用、关机。

    接口隔离——服务层不该挂到具体实现上：库文件布局、分页预算、自动填充上限都属于
    `services/market_store` 的内部形状，所以文件占用只能经 `store_file_bytes` 问它，
    而不是由调用方拼 `<symbol>.db` 这个路径。

    `read_window_local` 与 `get_window` 是两个不同的契约，别混：`get_window` 会**按台账缺口去
    上游补数**（联网、会抛 `BinanceClientError`），`read_window_local` **只看库里此刻有什么**
    （不联网、不补洞、不并实时热尾），而且读的是**同一个窗口**（端点在库内共用同一个算式——
    差一格就会把"库里有"读成"库里没有"）。图表那条路两者都要用：正常走 `get_window`，取数失败
    时改读 `read_window_local` 把手头的数据交出去（见 `services/market/chart_windows.read_chart_window`）。

    补齐入口 `ensure_range` 只有一个，但它服务三类消费者：**显式下载与分析窗口的自动补数**都传
    `max_pages=None`（不限页——两者的规模都被自己限住：一个是用户选的深度，一个是 600 根的窗口），
    图表自动补数（经 `get_window` 到达）传 `max_pages_per_request`——`candle_auto_fill_limit`
    只约束后者。

    `should_stop` 只有**显式下载**传（取消旗标）：它让一次不限页的取数能在页与页之间收工。另外
    两类消费者不传（`None`）——它们的取数步长被页数预算拧得很紧，没有中途叫停的需求，行为与
    没有这个参数时逐字节相同。
    """

    def get_window(
        self,
        symbol: str,
        timeframe: str,
        limit: int,
        end_time: datetime | None = None,
        *,
        refresh_newest: bool = False,
        include_forming: bool = True,
        fill: bool = True,
    ) -> list[dict[str, object]]:
        """`include_forming=False` 只交已收盘的那几根（分析那一屏），默认含形成中的那根（画布）。
        `fill=False` 只读本地、不触发自动补数（图表首帧）。"""
        ...

    def window_gaps(
        self,
        symbol: str,
        timeframe: str,
        limit: int,
        end_time: datetime | None = None,
        *,
        bar_opens: Sequence[int] | None = None,
        apply_auto_fill_limit: bool = True,
    ) -> list[WindowGap]:
        """这一个窗口里**实际**缺的那几段、每段为什么缺。

        缺口从本屏实际 K 线派生（台账只给上游边界与已核实空段）；`bar_opens` 可由调用方传入
        本屏行以避免二次读库。`apply_auto_fill_limit=False` 给分析/显式补数路径用。
        """
        ...

    def window_gaps_for_span(
        self,
        symbol: str,
        timeframe: str,
        start_epoch: int,
        end_epoch: int,
    ) -> list[WindowGap]:
        """指定闭区间内的实测缺口（分析窗口重判与补数用，不受图表 auto-fill 上限约束）。"""
        ...

    def read_window_local(
        self,
        symbol: str,
        timeframe: str,
        limit: int,
        end_time: datetime | None = None,
        *,
        include_forming: bool = True,
    ) -> list[dict[str, object]]:
        """`get_window` 那个窗口的纯本地读数（闭区间，升序；含两端所以一般比 `limit` 多一格）。

        不联网、不补洞、不并实时热尾；未知周期抛 `ValueError` 而不是返回空数组——空数组读起来
        是"这一段没有数据"，而真相是"这个周期不支持"，那是两个结论。
        """
        ...

    def apply_realtime_kline(
        self, symbol: str, timeframe: str, point: Mapping[str, object], closed: bool
    ) -> None: ...

    def ensure_range(
        self,
        symbol: str,
        timeframe: str,
        start_epoch: int,
        end_epoch: int,
        *,
        max_pages: int | None = None,
        should_stop: Callable[[], bool] | None = None,
        gaps: Sequence[tuple[int, int]] | None = None,
    ) -> bool:
        """补齐指定缺口；`gaps` 给了只取这些段（图表/分析传实测 pending），`None` 用台账缓存。"""
        ...

    def coverage(self, symbol: str, timeframe: str) -> CoverageRecord | None: ...

    def all_coverage(self, symbol: str) -> dict[str, CoverageRecord]: ...

    def shortfall_for_record(
        self,
        record: CoverageRecord | None,
        timeframe: str,
        limit: int,
        end_time: datetime | None = None,
    ) -> ShortfallReport: ...

    def probe_earliest_known(self, symbol: str, timeframe: str) -> int | None:
        """问上游"这个周期最早的一根是哪根"，学到就落库；问不出来时返回 `None`。

        它是 `coverage` 里 `beyond_upstream` 理由的来源：没有它，上游历史比窗口短的周期
        每次读窗口都会把"上游没有更旧的"误判成待补。
        **它必须能被反复调用**，并且只在真的不知道时才联网——所有调用点都当它是一次性的
        （每个键一辈子一次）。
        """
        ...

    def reprobe_earliest_known(self, symbol: str, timeframe: str) -> int | None:
        """**每次都问**一次上游"这个周期最早的一根是哪根"（台账非空也问），返回这次问到的值。

        与 `probe_earliest_known` 的差别只有"不短路"：台账里的边界可能是某次截短的副产品，
        而写库只往更早写、取数也绝不越过它，那个错只能靠再问一次纠正。
        写库规则不变，所以重探不会把已有的更早事实改坏；问不出来（报错/空）时返回 `None`，
        台账一个字都不动。
        """
        ...

    def coverage_shortfall(
        self, symbol: str, timeframe: str, limit: int, end_time: datetime | None = None
    ) -> ShortfallReport: ...

    def store_file_bytes(self, symbol: str) -> int | None: ...

    def list_stores(self) -> list[StoreFileUsage]:
        """本机全部行情库的实际占用（含孤儿库与 WAL/SHM 旁文件）。"""
        ...

    def free_bytes(self) -> int | None:
        """行情库所在卷的剩余字节数；读不出来时返回 `None`（不是 0）。"""
        ...

    def delete_store(self, symbol: str) -> int:
        """删除一个交易对的行情库文件，返回释放的字节数。"""
        ...

    def upstream_page_count(self) -> int:
        """**本线程**累计向上游取过的 K 线页数（诊断口径，只读、不重置）。

        它不是数据契约的一部分，存在的理由只有一个：`get_chart_window` 那条日志要说清
        "这一屏是不是本地直接作答的"。取两次之差即可（`after - before`）——逐线程计数是
        有意的，进程级计数会把并发的另一个请求算进来，让诊断替别人的流量背书。
        """
        ...

    def close(self) -> None: ...


class StreamDeliveryProvider(Protocol):
    """上游帧送达情况的**窄**契约：运行时状态那一格与系统诊断那一格各读一次。

    接口隔离——两个消费方都不该看见这个服务的订阅表、连接与队列；它们需要的是同一个结论
    （"还在不在送帧"）与**同一句话**，所以判据、阈值与文案都只在实现里产出一处。
    """

    def delivery_report(self, language: str = "zh-CN") -> StreamDelivery: ...


class IndicatorDebugStoreReader(Protocol):
    """指标核对服务消费的只读行情库窄契约。"""

    def coverage(self, symbol: str, timeframe: str) -> CoverageRecord | None: ...

    def read_window(
        self, symbol: str, timeframe: str, start_epoch: int, end_epoch: int
    ) -> Sequence[Mapping[str, object]]: ...


class DerivativeStoreBackend(Protocol):
    """衍生品序列与最新采集快照的本地存储契约（驻留于 `<symbol>.db`）。"""

    def upsert_series_points(
        self,
        symbol: str,
        series: str,
        period: str,
        points: Sequence[tuple[int, JSONObject]],
    ) -> None: ...

    def read_series_tail(
        self,
        symbol: str,
        series: str,
        period: str,
        limit: int,
    ) -> list[tuple[int, JSONObject]]: ...

    def save_snapshot(
        self,
        symbol: str,
        payload: JSONObject,
        collected_at: str,
    ) -> None: ...

    def read_snapshot(self, symbol: str) -> tuple[JSONObject, str] | None: ...


class StrategicAnchorContextProvider(Protocol):
    """战略基线卡读取与机械红线实时核查契约（编排层消费，避免服务包循环依赖）。"""

    def get_effective_anchor(
        self, symbol: str | None = None
    ) -> tuple[StrategicAnchorCard | None, StrategicAnchorCard | None]: ...


class ReportDecisionReader(Protocol):
    """报告主观决定印章只读契约（报告列表与详情读路径注入，保持 AI 报告正文不可变）。"""

    def get_report_decision(self, report_id: str) -> ReportUserDecision | None: ...

    def list_report_decisions(
        self, report_ids: list[str] | None = None
    ) -> dict[str, ReportUserDecision]: ...


class ArchivePrefetchStoreBackend(Protocol):
    """静态历史归档预取消费的最小行情库契约：查台账与幂等写区间。"""

    def coverage(self, symbol: str, timeframe: str) -> CoverageRecord | None: ...

    def write_range(
        self,
        symbol: str,
        timeframe: str,
        start_epoch: int,
        end_epoch: int,
        klines: Sequence[Mapping[str, object]],
    ) -> None: ...


class MarketArchivePrefetcher(Protocol):
    """显式历史下载可选前置加速器（如 Binance Vision 月度归档）。"""

    def prefetch_range(
        self,
        symbol: str,
        timeframe: str,
        start_epoch: int,
        end_epoch: int,
        *,
        should_stop: Callable[[], bool] | None = None,
    ) -> int: ...

    def shutdown(self) -> None: ...
