"""Chat 助手的对外形状。

这里只放**跨层共享**的名字：事件类型与 SSE 事件类型的字面量、HTTP 请求/响应模型、
UI 投影模型。事件 payload 的组装与解读在 `services/chat/session_store.py`；turn 生命
周期在 `services/chat/agent_loop.py`——两边都从这里取同一份字面量，不各写各的字符串。
"""

from __future__ import annotations

from typing import Annotated, Literal, Union, cast, get_args

from pydantic import BaseModel, ConfigDict, Field, field_validator

# --- 事件日志类型（`chat_events.type` 的全部取值）---

ChatEventType = Literal[
    "turn/start",
    "step/start",
    "user/message",
    "reference/report",
    "assistant/thinking",
    "assistant/step",
    "tool/call",
    "tool/result",
    "tool/result_pruned",
    "assistant/message",
    "step/end",
    "compaction/summary",
    "turn/end",
    "session/error",
]

#: 事件日志格式版本。写侧永远写当前版本；读侧遇到更高版本必须失败关闭，
#: 不能把不认识的 payload 当成空事件静默跳过（那会把"未来写的历史"伪装成不存在）。
CHAT_EVENT_FORMAT_VERSION = 1

#: turn 的终态（`turn/end.status`）。
ChatTurnStatus = Literal["completed", "cancelled", "failed", "interrupted"]
ChatCompactionKind = Literal["compaction"]
ChatErrorKind = Literal["error"]
ChatTurnNoticeStatus = Literal["cancelled", "interrupted"]


def parse_turn_status(value: object) -> ChatTurnStatus:
    """持久化载荷里的 turn 终态：认得的收窄成 `ChatTurnStatus`，缺格或认不得的归到 failed。"""
    status = str(value or "failed")
    return cast(ChatTurnStatus, status) if status in get_args(ChatTurnStatus) else "failed"


# --- SSE 事件类型（流式 `data:` JSON 的 `type` 字段）---

ChatSseType = Literal[
    "turn_start",
    "live_snapshot",
    "thinking_delta",
    "text_delta",
    "tool_start",
    "tool_result",
    "step_notice",
    "compaction",
    "turn_end",
    "error",
]

# --- HTTP 请求/响应 ---


class ChatSessionCreateRequest(BaseModel):
    """创建会话：服务端生成 ID，或由客户端预分配（草稿页签的首条消息）。

    `session_id` 与生成格式相同（`chat_` + 12 位 hex）；同一 ID 重复创建是幂等重试，
    不新增行。`model` 可省略，服务端填 Chat 全局模型；模型始终是具体值。
    """

    model_config = ConfigDict(extra="forbid")

    session_id: str | None = Field(default=None, pattern=r"^chat_[0-9a-f]{12}$")
    title: str | None = None
    model: str | None = None
    web_enabled: bool | None = None


class ChatSessionPatchRequest(BaseModel):
    """PATCH 语义：三个字段都可选；`model=null` 现在明确拒绝——会话必须有具体模型。"""

    model_config = ConfigDict(extra="forbid")

    title: str | None = None
    model: str | None = None
    web_enabled: bool | None = None


class ChatSessionModel(BaseModel):
    session_id: str
    title: str
    #: 具体模型；省略时由服务端填 Chat 全局模型，库内不保留 None。
    model: str
    web_enabled: bool = False
    #: 进程内是否仍有进行中的 turn；由路由从 `ChatTurnRegistry` 实时注入。
    has_active_turn: bool = False
    created_at: str
    updated_at: str

    @field_validator("model")
    @classmethod
    def _validate_model(cls, value: str) -> str:
        normalized = value.strip()
        if not normalized:
            raise ValueError("chat session model must not be empty")
        return normalized


class ChatMessagePostRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    content: str
    referenced_report_ids: list[str] = Field(default_factory=list)
    #: 随消息发送的图片附件；先经 `POST /chat/sessions/{id}/attachments` 上传。
    attachment_ids: list[str] = Field(default_factory=list)
    # 前端界面的语言标签（信息性字段；回答语言由模型跟随消息本身，投影不读它）。
    language: str | None = None
    #: 用户发问时所在的工作台图表视图（可选上下文，不写入持久化的用户消息正文）。
    workspace_symbol: str | None = None
    workspace_timeframe: str | None = None


class ChatMessageEditRequest(BaseModel):
    """编辑最后一条用户消息并重发；引用沿用原消息，不重复装载。"""

    model_config = ConfigDict(extra="forbid")

    content: str
    workspace_symbol: str | None = None
    workspace_timeframe: str | None = None


# --- SSE 事件载荷（每条 `data:` JSON 一个）---


class ChatTurnStartSse(BaseModel):
    type: Literal["turn_start"] = "turn_start"
    turn_id: str
    model: str


class ChatLiveSnapshotSse(BaseModel):
    """订阅建立后立即采样的已 flush 实时基线，消除 GET /messages 与 GET /stream 之间的窗口缺口。"""

    type: Literal["live_snapshot"] = "live_snapshot"
    turn_id: str
    text: str = ""
    thinking: str = ""
    text_revision: int = 0
    thinking_revision: int = 0


class ChatThinkingDeltaSse(BaseModel):
    type: Literal["thinking_delta"] = "thinking_delta"
    text: str
    #: 该 kind 的累计 chunk 序号；重连基线用同一口径去重。
    revision: int = 0


class ChatTextDeltaSse(BaseModel):
    type: Literal["text_delta"] = "text_delta"
    text: str
    #: 该 kind 的累计 chunk 序号；重连基线用同一口径去重。
    revision: int = 0


class ChatToolStartSse(BaseModel):
    type: Literal["tool_start"] = "tool_start"
    call_id: str
    name: str
    args_summary: str


class ChatToolResultSse(BaseModel):
    type: Literal["tool_result"] = "tool_result"
    call_id: str
    name: str
    status: Literal["ok", "error"]
    as_of: str | None = None
    source: str | None = None
    truncated: bool = False


class ChatStepNoticeSse(BaseModel):
    type: Literal["step_notice"] = "step_notice"
    step: int


class ChatCompactionSse(BaseModel):
    type: ChatCompactionKind = "compaction"
    summary_seq: int
    shadowed_count: int


class ChatTurnEndSse(BaseModel):
    type: Literal["turn_end"] = "turn_end"
    turn_id: str
    status: ChatTurnStatus


class ChatErrorSse(BaseModel):
    type: ChatErrorKind = "error"
    code: str
    message: str
    recoverable: bool


class ChatNoticeSse(BaseModel):
    """瞬态提示（重试/重复工具），不进事件日志；客户端归到 `streamNotice`。"""

    type: Literal["notice"] = "notice"
    kind: Literal["retry", "repeat_tool", "budget"] = "retry"
    message: str


class ChatContextBreakdown(BaseModel):
    """上下文容量的启发式构成；数字加起来不一定等于 provider 的 prompt_tokens。"""

    system_tokens: int = 0
    tools_tokens: int = 0
    message_tokens: int = 0
    other_tokens: int = 0


class ChatContextMeasured(BaseModel):
    """最近一次 provider 报的 prompt 用量；prompt_tokens 已含 cache hit/miss。"""

    seq: int | None = None
    turn_id: str | None = None
    step: int | None = None
    prompt_tokens: int
    cache_hit_tokens: int | None = None
    cache_miss_tokens: int | None = None
    completion_tokens: int | None = None
    total_tokens: int | None = None


class ChatContextUsage(BaseModel):
    """Chat 输入框旁的上下文容量；没有 provider usage 时调用方不返回这一格。"""

    model: str
    context_window: int
    max_output_tokens: int
    projection_threshold_tokens: int | None = None
    projected_tokens: int
    percent: int
    basis: Literal["provider+delta"] = "provider+delta"
    breakdown: ChatContextBreakdown = Field(default_factory=ChatContextBreakdown)
    cache_hit_pct: float | None = None
    measured: ChatContextMeasured


class ChatContextSse(ChatContextUsage):
    type: Literal["context"] = "context"


ChatSseEvent = Annotated[
    Union[
        ChatTurnStartSse,
        ChatLiveSnapshotSse,
        ChatThinkingDeltaSse,
        ChatTextDeltaSse,
        ChatToolStartSse,
        ChatToolResultSse,
        ChatStepNoticeSse,
        ChatCompactionSse,
        ChatContextSse,
        ChatTurnEndSse,
        ChatErrorSse,
        ChatNoticeSse,
    ],
    Field(discriminator="type"),
]

# --- UI 投影（GET /messages 的 items）---


class ChatToolTraceItem(BaseModel):
    """一条回答「…」菜单里的一行工具轨迹。"""

    call_id: str
    name: str
    arguments_summary: str
    is_error: bool
    as_of: str | None = None
    source: str | None = None
    truncated: bool = False
    # 摘要读的是投影时的**原文结果**（裁剪只影响模型历史，不影响轨迹菜单）。
    result_preview: str | None = None


class ChatAttachmentModel(BaseModel):
    """一张随用户消息发送的原图；字节不进事件载荷，只留元数据。"""

    attachment_id: str
    mime: str
    width: int
    height: int
    bytes: int
    name: str


class ChatUiUserMessage(BaseModel):
    kind: Literal["user"] = "user"
    seq: int
    message_id: str
    #: 用户消息所属 turn；编辑重发时新消息属于新 turn，旧消息被遮蔽。
    turn_id: str = ""
    content: str
    referenced_report_ids: list[str] = Field(default_factory=list)
    attachments: list[ChatAttachmentModel] = Field(default_factory=list)
    #: 这条消息是编辑重发产生的新版本（仅当前版本投影，旧版本不进入上下文）。
    edited: bool = False


class ChatUiAssistantMessage(BaseModel):
    kind: Literal["assistant"] = "assistant"
    seq: int
    message_id: str
    #: 回答所属 turn；重试/重新生成时投影据此遮蔽旧回答。
    turn_id: str = ""
    text: str
    thinking: str | None = None
    tool_trace: list[ChatToolTraceItem] = Field(default_factory=list)
    finish_reason: str | None = None
    #: 停止/失败时落下的“已流出部分”：正文是真实的，但这一轮没有完成。
    partial: bool = False


class ChatUiCompactionSeparator(BaseModel):
    kind: ChatCompactionKind = "compaction"
    seq: int
    summary: str
    shadowed_count: int


class ChatUiGenerating(BaseModel):
    """进行中 turn 的占位：界面据此显示「生成中」并续订 stream。

    `text`/`thinking` 是已 flush 的 live 基线；客户端按 revision 决定
    是否用它替换现有草稿。没有活跃 turn 时它们为空。
    """

    kind: Literal["generating"] = "generating"
    seq: int
    turn_id: str
    model: str | None = None
    text: str = ""
    thinking: str = ""
    text_revision: int = 0
    thinking_revision: int = 0


class ChatUiErrorItem(BaseModel):
    kind: ChatErrorKind = "error"
    seq: int
    #: 产生该错误的 turn（旧事件没有这个字段）；重试成功后旧错误一并遮蔽。
    turn_id: str | None = None
    code: str
    message: str


class ChatUiTurnNotice(BaseModel):
    """非失败终态的持久提示：停止/中断没有正文时，用户仍能知道这一轮发生了什么。"""

    kind: Literal["turn_notice"] = "turn_notice"
    seq: int
    turn_id: str
    status: ChatTurnNoticeStatus
    message: str


ChatUiItem = Annotated[
    Union[
        ChatUiUserMessage,
        ChatUiAssistantMessage,
        ChatUiCompactionSeparator,
        ChatUiGenerating,
        ChatUiErrorItem,
        ChatUiTurnNotice,
    ],
    Field(discriminator="kind"),
]


class ChatDeleteResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    deleted: bool


class ChatStopResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    stopped: bool


class ChatMessagesResponse(BaseModel):
    """UI 投影：全部条目 + 引用报告的 chips 附件（id → 标题，取不到标题就只有 id）。"""

    items: list[ChatUiItem] = Field(default_factory=list)
    # 供前端把引用 chips 渲染成 id/标题：只含本轮投影里出现过的报告。
    referenced_reports: dict[str, str] = Field(default_factory=dict)
    #: 当前最后一条 turn，且它有可复用的用户消息；界面据此给出「重新生成」。
    #: 有进行中的 turn 时为 null（生成中不能重试）。
    retryable_turn_id: str | None = None
    #: 输入框旁的上下文容量；新会话/尚无 usage 时为 None，前端隐藏。
    context: ChatContextUsage | None = None


# --- turn 运行期共享形状（provider / agent loop / tools 三方）---


class ChatToolCallPlan(BaseModel):
    """provider 返回的一次工具调用（`tool_calls` 增量合并后的成品）。"""

    call_id: str
    name: str
    arguments: str  # JSON 文本，原样透传给工具与日志


class ChatToolOutcome(BaseModel):
    """一次工具执行的结局：模型可读的 `content` + 事实元数据；错误也是结局，不是异常。"""

    content: str
    meta: dict[str, object] = Field(default_factory=dict)
    is_error: bool = False


class ChatRunParams(BaseModel):
    """一次 turn 用的全部 provider 参数（由设置源解析好后传入，loop 不直接读设置）。

    `api_key` 只在网关进程内存在（进 Authorization 头），不进日志与任何事件载荷。
    温度/Top P 不发送；`max_tokens` 是固定 256000。"""

    model: str
    base_url: str
    api_key: str | None = None
    max_tokens: int
    thinking_enabled: bool
    reasoning_effort: str | None = None
    #: SSE 流空闲超时（读超时）：两个块之间超过它即视为流断了。
    stream_idle_timeout_seconds: float = 300.0
    #: 当前模型能不能读图；由 `provider_catalog.DEEPSEEK_VISION_MODELS` 判定。
    supports_vision: bool = False
