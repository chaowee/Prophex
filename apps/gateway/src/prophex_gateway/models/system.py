from __future__ import annotations

from datetime import datetime
from typing import Final, Literal, get_args

from pydantic import BaseModel, ConfigDict, Field

from prophex_gateway.contracts.generated import (
    RuntimeMode,
    StatusCode,
)

CheckStatus = Literal["ok", "attention", "fail"]
"""就绪与诊断共用的三态。`"unknown"` 不属于任何一项检查的结论——它只表示"还没探测"。"""

CHECK_STATUSES: Final = frozenset(get_args(CheckStatus))
"""`CheckStatus` 的运行时视图：要判原始 JSON 的地方（CLI）读它，不另抄一份词表。"""

ReadinessStatus = CheckStatus | Literal["unknown"]
"""对外那一格就绪状态：三态之外多一个 `"unknown"`（诊断服务尚未装配时的回退值）。"""


class ShutdownResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    ok: bool
    accepted: bool


class DiscoveryRecord(BaseModel):
    model_config = ConfigDict(extra="forbid")

    host: str
    port: int
    base_url: str
    token: str | None = None
    version: str
    state_dir: str
    discovery_file: str
    pid: int
    process_marker: int | None = None
    started_at: datetime


class RuntimeStatus(BaseModel):
    app_name: str
    version: str
    environment: str
    # 扩展 Literal 包含 "unknown"，与 runtime._default_runtime_mode 的回退值兼容
    runtime_mode: RuntimeMode
    # 扩展 Literal 包含 "unknown"，与 runtime.status 的回退值兼容
    readiness_status: ReadinessStatus
    started_at: datetime
    state_dir: str
    discovery_file: str
    database_file: str
    schema_version: int
    migration_status: str
    token_required: bool
    status_code: StatusCode | None = None


class StreamDelivery(BaseModel):
    """上游那条行情流此刻**在不在送帧**（`MarketStreamService.delivery_report` 的产物）。

    它不是对外契约的一部分：消费方只有两处（运行时状态那一格、系统诊断那一格），两处都
    **不许自己再判一遍或再造一句**——判据、阈值与那句话都只在服务里产出一处。
    """

    ok: bool
    detail: str
    # 最后收到帧的时刻（`None` = 这条进程还没收到过）。诊断那一格把它当 `checked_at` 用：
    # 那条判决的时效就是这个数，而不是"刚才那次请求"。
    last_frame_at: datetime | None = None


class SystemLogEntry(BaseModel):
    model_config = ConfigDict(extra="forbid")

    ts: datetime
    level: str
    source: str
    message: str
    # 可选业务上下文字段，便于按 task_id/persona 等结构化查询
    task_id: str | None = None
    persona: str | None = None
    symbol: str | None = None
    report_id: str | None = None
    # 请求级 correlation ID，由 RequestLoggingMiddleware 写入 ContextVar 后注入
    request_id: str | None = None
    # 白名单之外的诊断上下文（如坏行的 column/field/reason）。日志层只收字符串；
    # 不再因为"模型没有这一格"就把它静默丢掉。
    context: dict[str, str] = Field(default_factory=dict)


class DiagnosticCheck(BaseModel):
    check_id: str
    status: CheckStatus
    detail: str
    # 该检查所依据的证据时刻。按需现算的检查可留空（即"现在"）；
    # 由缓存快照/记忆探测支撑的检查必须带上，否则读者无法判断结论的新鲜度。
    checked_at: datetime | None = None
    # 结构化原因（可选）：前端要靠它区分"没配密钥"与"连不上"，而不是去匹配 `detail` 的中文原文
    # （那是把展示文案当接口用——措辞一改，判断就静默失效）。
    reason: str | None = None


class MarketEgressSnapshot(BaseModel):
    """网关当前生效的行情网络出口快照（仅保留脱敏后的协议与主机端口）。"""

    mode: Literal["direct", "proxy"]
    proxy_url: str | None = None


class DiagnosticsSummary(BaseModel):
    overall_status: CheckStatus
    # 语义：整份摘要中最旧证据的时刻（min(各检查 checked_at)），而非"生成时刻"——
    # 填成"现在"会让整份摘要看起来都是刚检查过的。
    updated_at: datetime | None = None
    checks: list[DiagnosticCheck]
    market_egress: MarketEgressSnapshot | None = None


class MigrationState(BaseModel):
    schema_name: str
    version: int
    applied_at: datetime
    status: str


class MigrationsStatus(BaseModel):
    app_version: str
    schema_version: int
    status: Literal["up_to_date", "migration_failed"]
    last_migrated_at: datetime
    message: str


class NetworkReconnectResponse(BaseModel):
    """一次用户重连的结果：新出口 + 行情与模型两侧的当前结论。"""

    model_config = ConfigDict(extra="forbid")

    proxy: str
    proxy_generation: int
    egress_changed: bool
    market_status: CheckStatus
    market_detail: str
    market_retry_after_seconds: float | None = None
    model_status: str
    model_error: str | None = None


class DiagnosticsExportResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    ok: bool = True
    message: str
    file_path: str


class TrayUnreadAlertBrief(BaseModel):
    model_config = ConfigDict(extra="forbid")

    alert_id: str
    symbol: str
    label: str
    price: str


class TraySummaryMenuCopy(BaseModel):
    model_config = ConfigDict(extra="forbid")

    open: str
    sound_on: str
    sound_off: str
    open_data: str
    quit: str
    latest: str
    ack_all: str


class TraySummaryNotificationCopy(BaseModel):
    model_config = ConfigDict(extra="forbid")

    alert_title: str
    alert_offline_title: str
    alert_body: str
    offline_title: str
    offline_body: str
    tray_title: str
    tray_body: str
    watchdog_title: str
    watchdog_body: str


class TraySummaryCopy(BaseModel):
    model_config = ConfigDict(extra="forbid")

    tooltip_starting: str
    tooltip_idle: str
    tooltip_unread: str
    tooltip_armed: str
    status_starting: str
    status_unread: str
    status_no_armed: str
    status_monitoring: str
    status_waiting: str
    menu: TraySummaryMenuCopy
    notifications: TraySummaryNotificationCopy


class TraySummaryResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    language: str
    sound_muted: bool
    armed_count: int
    unread_count: int
    offline_unread_ids: list[str] = Field(default_factory=list)
    latest_unread: TrayUnreadAlertBrief | None = None
    tray_copy: TraySummaryCopy
