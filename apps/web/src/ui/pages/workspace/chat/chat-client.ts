/**
 * Chat 会话的网关客户端。
 *
 * JSON 走 `fetchGatewayJson`（带本地 token 与错误分类）；SSE 走裸 `fetch` +
 * `ReadableStream`（EventSource 不能带自定义头），按行解析 `id:`/`data:`——
 * `id:` 是落库事件的 seq，重连时作 `after_seq`（delta 不带 id，不参与续传）。
 * 契约细节
 */

import { fetchGatewayJson, GatewayRequestError, KeyedError } from "@/ui/lib/gateway-client";
import { getGatewayOrigin, getLocalToken } from "@/ui/lib/runtime-config";
import { loadReports, type ReportRecordResponse } from "../report-client";
import type { ChatContextUsage } from "./chat-context-types";
import { readChatSseStream, sseHeaders } from "./chat-sse-reader";

// --- 类型（与网关 models/chat.py 一致，字段名逐个照抄）---

export interface ChatSession {
  session_id: string;
  title: string;
  /** 具体模型；后端拒绝空值，不再用 null 表示“跟随”。 */
  model: string;
  web_enabled: boolean;
  has_active_turn?: boolean;
  created_at: string;
  updated_at: string;
}

/** 引用选择器的候选：跨交易对、只列可引用的完成/部分报告。 */
export interface ChatReferenceCandidate {
  report_id: string;
  symbol: string;
  updated_at: string;
  status: ReportRecordResponse["status"] | string;
  summary?: ReportRecordResponse["summary"];
  ruling_state?: ReportRecordResponse["ruling_state"];
  selected_plan_setup?: ReportRecordResponse["selected_plan_setup"];
  selected_plan_grade?: ReportRecordResponse["selected_plan_grade"];
}

export interface ChatReferenceCandidatePage {
  items: ChatReferenceCandidate[];
  total: number;
  hasMore: boolean;
  nextOffset: number;
}

interface ChatToolTraceItem {
  call_id: string;
  name: string;
  arguments_summary: string;
  is_error: boolean;
  as_of: string | null;
  source: string | null;
  truncated: boolean;
  result_preview: string | null;
}

export interface ChatAttachment {
  attachment_id: string;
  mime: string;
  width: number;
  height: number;
  bytes: number;
  name: string;
}

export interface ChatUiUserMessage {
  kind: "user";
  seq: number;
  message_id: string;
  /** 所属 turn；编辑重发产生的新消息属于新 turn。 */
  turn_id?: string;
  content: string;
  referenced_report_ids: string[];
  /** 随消息发送的原图元数据；旧网关没有这个字段时按空数组处理。 */
  attachments?: ChatAttachment[];
  /** 这条消息是编辑重发产生的新版本（旧版本不再显示）。 */
  edited?: boolean;
}

export interface ChatUiAssistantMessage {
  kind: "assistant";
  seq: number;
  message_id: string;
  turn_id: string;
  text: string;
  thinking: string | null;
  tool_trace: ChatToolTraceItem[];
  finish_reason: string | null;
  /** 停止/失败时留下的已流出前缀；正文真实，但这一轮没有完成。 */
  partial?: boolean;
}

export interface ChatUiCompactionSeparator {
  kind: "compaction";
  seq: number;
  summary: string;
  shadowed_count: number;
}

export interface ChatUiGenerating {
  kind: "generating";
  seq: number;
  turn_id: string;
  model: string | null;
  /** 已 flush 的 live 基线；重连时用来替换草稿，而不是等 turn_end。 */
  text: string;
  thinking: string;
  text_revision: number;
  thinking_revision: number;
}

export interface ChatUiErrorItem {
  kind: "error";
  seq: number;
  turn_id?: string | null;
  code: string;
  message: string;
}

export interface ChatUiTurnNotice {
  kind: "turn_notice";
  seq: number;
  turn_id: string;
  status: "cancelled" | "interrupted";
  message: string;
}

export type ChatUiItem =
  | ChatUiUserMessage
  | ChatUiAssistantMessage
  | ChatUiCompactionSeparator
  | ChatUiGenerating
  | ChatUiErrorItem
  | ChatUiTurnNotice;

export interface ChatTurnContext {
  workspaceSymbol?: string | null;
  workspaceTimeframe?: string | null;
}

export type ChatSend = (
  content: string,
  referencedReportIds: string[],
  attachments?: ChatAttachment[],
  targetSessionId?: string,
  turnContext?: ChatTurnContext,
) => Promise<void>;
export type ChatSendToSession = (
  sessionId: string,
  content: string,
  referencedReportIds: string[],
  attachments?: ChatAttachment[],
  turnContext?: ChatTurnContext,
) => Promise<void>;

export interface ChatMessagesResponse {
  items: ChatUiItem[];
  referenced_reports: Record<string, string>;
  retryable_turn_id: string | null;
  context?: ChatContextUsage | null;
}

/** 与网关 `services/chat/attachments.py` 的常量同值；客户端先挡一层，服务端仍是权威。 */
export const MAX_CHAT_ATTACHMENT_BYTES = 8 * 1024 * 1024;
export const MAX_CHAT_ATTACHMENTS = 4;
export const MAX_CHAT_ATTACHMENTS_TOTAL_BYTES = 20 * 1024 * 1024;
export const CHAT_ATTACHMENT_MIME_TYPES = ["image/png", "image/jpeg", "image/webp"] as const;

// --- SSE 事件（`data:` JSON 的形状）---

interface ChatTurnStartEvent {
  type: "turn_start";
  turn_id: string;
  model: string;
}

interface ChatLiveSnapshotEvent {
  type: "live_snapshot";
  turn_id: string;
  text: string;
  thinking: string;
  text_revision: number;
  thinking_revision: number;
}

interface ChatThinkingDeltaEvent {
  type: "thinking_delta";
  text: string;
  /** 该 kind 的累计 chunk 序号；旧网关没有这个字段时按 0 处理。 */
  revision?: number;
}

interface ChatTextDeltaEvent {
  type: "text_delta";
  text: string;
  /** 该 kind 的累计 chunk 序号；旧网关没有这个字段时按 0 处理。 */
  revision?: number;
}

interface ChatToolStartEvent {
  type: "tool_start";
  call_id: string;
  name: string;
  args_summary: string;
}

interface ChatToolResultEvent {
  type: "tool_result";
  call_id: string;
  name: string;
  status: "ok" | "error";
  as_of: string | null;
  source: string | null;
  truncated: boolean;
}

interface ChatStepNoticeEvent {
  type: "step_notice";
  step: number;
}

interface ChatCompactionEvent {
  type: "compaction";
  summary_seq: number;
  shadowed_count: number;
}

interface ChatContextEvent extends ChatContextUsage {
  type: "context";
}

interface ChatTurnEndEvent {
  type: "turn_end";
  turn_id: string;
  status: "completed" | "cancelled" | "failed" | "interrupted";
}

interface ChatErrorEvent {
  type: "error";
  code: string;
  message: string;
  recoverable: boolean;
}

/** 瞬态提示（重试/重复工具）：不落库，客户端进 streamNotice，不进失败错误位。 */
interface ChatNoticeEvent {
  type: "notice";
  kind: "retry" | "repeat_tool" | "budget";
  message: string;
}

type ChatSseEvent =
  | ChatTurnStartEvent
  | ChatLiveSnapshotEvent
  | ChatThinkingDeltaEvent
  | ChatTextDeltaEvent
  | ChatToolStartEvent
  | ChatToolResultEvent
  | ChatStepNoticeEvent
  | ChatCompactionEvent
  | ChatContextEvent
  | ChatTurnEndEvent
  | ChatErrorEvent
  | ChatNoticeEvent;

/** SSE 流里的一条：`seq` 只有落库事件才有（delta 是 null），续传锚点用。 */
export interface ChatSseLine {
  seq: number | null;
  event: ChatSseEvent;
}

// --- JSON 端点 ---

interface ChatSessionPage {
  items: ChatSession[];
  total: number;
}

export async function listChatSessions(limit = 50, offset = 0): Promise<ChatSessionPage> {
  return fetchGatewayJson<ChatSessionPage>(`/api/v1/chat/sessions?limit=${limit}&offset=${offset}`);
}

export async function getChatSession(sessionId: string): Promise<ChatSession> {
  const envelope = await fetchGatewayJson<{ data: ChatSession }>(
    `/api/v1/chat/sessions/${encodeURIComponent(sessionId)}`,
  );
  return envelope.data;
}

/** 跨交易对的引用候选：复用报告列表路由（不带 symbol），只留 completed/partial 并返回真实分页状态。 */
export async function listChatReferenceCandidates(offset = 0, limit = 100): Promise<ChatReferenceCandidatePage> {
  const page = await loadReports({ limit, offset });
  const items = page.items
    .filter((item) => item.status === "completed" || item.status === "partial")
    .map((item) => ({
      report_id: item.report_id,
      symbol: item.symbol,
      updated_at: item.updated_at,
      status: item.status,
      summary: item.summary,
      ruling_state: item.ruling_state,
      selected_plan_setup: item.selected_plan_setup,
      selected_plan_grade: item.selected_plan_grade,
    }));
  const nextOffset = offset + page.items.length;
  const hasMore = page.items.length > 0 && nextOffset < page.total;
  const total = hasMore
    ? Math.max(page.total, items.length)
    : offset === 0
      ? items.length
      : Math.max(page.total, items.length);
  return { items, total, hasMore, nextOffset };
}

interface CreateChatSessionInput {
  /** 客户端预分配的未来会话 ID；同一 ID 重复创建是幂等重试。 */
  sessionId?: string;
  title?: string;
  /** `null` 与省略同义：不发该字段，服务端填 Chat 全局模型。 */
  model?: string | null;
  webEnabled?: boolean;
}

export async function createChatSession(input: CreateChatSessionInput = {}): Promise<ChatSession> {
  const body: Record<string, unknown> = {};
  if (input.sessionId !== undefined) body.session_id = input.sessionId;
  if (input.title !== undefined) body.title = input.title;
  if (input.model !== undefined && input.model !== null) body.model = input.model;
  if (input.webEnabled !== undefined) body.web_enabled = input.webEnabled;
  const envelope = await fetchGatewayJson<{ data: ChatSession }>("/api/v1/chat/sessions", {
    method: "POST",
    body: JSON.stringify(body),
  });
  return envelope.data;
}

export async function patchChatSession(
  sessionId: string,
  patch: { title?: string; model?: string; web_enabled?: boolean },
): Promise<ChatSession> {
  const envelope = await fetchGatewayJson<{ data: ChatSession }>(`/api/v1/chat/sessions/${sessionId}`, {
    method: "PATCH",
    body: JSON.stringify(patch),
  });
  return envelope.data;
}

export async function deleteChatSession(sessionId: string): Promise<void> {
  await fetchGatewayJson(`/api/v1/chat/sessions/${sessionId}`, { method: "DELETE" });
}

export async function fetchChatMessages(sessionId: string): Promise<ChatMessagesResponse> {
  const envelope = await fetchGatewayJson<{ data: ChatMessagesResponse }>(
    `/api/v1/chat/sessions/${sessionId}/messages`,
  );
  return envelope.data;
}

export function localTokenHeaders(): Record<string, string> {
  const token = getLocalToken();
  return token ? { "X-Prophex-Token": token } : {};
}

export async function stopChatTurn(sessionId: string): Promise<void> {
  await fetchGatewayJson(`/api/v1/chat/sessions/${sessionId}/stop`, { method: "POST", body: "{}" });
}

// --- SSE 流打开 ---

/** 打开发消息的 SSE 流（服务器在同一个响应里启动 turn）。 */
export async function openChatMessageStream(
  sessionId: string,
  body: {
    content: string;
    referenced_report_ids: string[];
    attachment_ids?: string[];
    language?: string | null;
    workspace_symbol?: string | null;
    workspace_timeframe?: string | null;
  },
  onEvent: (line: ChatSseLine) => void,
  signal?: AbortSignal,
): Promise<number | null> {
  const response = await fetch(`${getGatewayOrigin()}/api/v1/chat/sessions/${sessionId}/messages`, {
    method: "POST",
    headers: { ...sseHeaders(), "Content-Type": "application/json" },
    body: JSON.stringify(body),
    signal,
  });
  if (!response.ok) {
    const errorBody: unknown = await response.json().catch(() => ({}));
    if (typeof (errorBody as { message?: unknown }).message === "string") {
      throw new Error((errorBody as { message: string }).message);
    }
    throw new KeyedError("发送失败");
  }
  return readChatSseStream(response, onEvent, signal);
}

/** 重试/重新生成最后一条 turn：复用原用户消息与引用，不重复写 user/message。 */
export async function retryChatTurn(
  sessionId: string,
  turnId: string,
  onEvent: (line: ChatSseLine) => void,
  signal?: AbortSignal,
): Promise<number | null> {
  const response = await fetch(
    `${getGatewayOrigin()}/api/v1/chat/sessions/${sessionId}/turns/${encodeURIComponent(turnId)}/retry`,
    { method: "POST", headers: sseHeaders(), body: "{}", signal },
  );
  if (!response.ok) {
    const errorBody: unknown = await response.json().catch(() => ({}));
    if (typeof (errorBody as { message?: unknown }).message === "string") {
      throw new Error((errorBody as { message: string }).message);
    }
    throw new KeyedError("重试失败");
  }
  return readChatSseStream(response, onEvent, signal);
}

/** 编辑最后一条用户消息并重发；引用沿用原消息。 */
export async function editChatTurn(
  sessionId: string,
  turnId: string,
  content: string,
  onEvent: (line: ChatSseLine) => void,
  signal?: AbortSignal,
  turnContext?: ChatTurnContext,
): Promise<number | null> {
  const payload: Record<string, string> = { content };
  if (turnContext?.workspaceSymbol) payload.workspace_symbol = turnContext.workspaceSymbol;
  if (turnContext?.workspaceTimeframe) payload.workspace_timeframe = turnContext.workspaceTimeframe;
  const response = await fetch(
    `${getGatewayOrigin()}/api/v1/chat/sessions/${sessionId}/turns/${encodeURIComponent(turnId)}/edit`,
    {
      method: "POST",
      headers: { ...sseHeaders(), "Content-Type": "application/json" },
      body: JSON.stringify(payload),
      signal,
    },
  );
  if (!response.ok) {
    const errorBody: unknown = await response.json().catch(() => ({}));
    if (typeof (errorBody as { message?: unknown }).message === "string") {
      throw new Error((errorBody as { message: string }).message);
    }
    throw new KeyedError("编辑重发失败");
  }
  return readChatSseStream(response, onEvent, signal);
}

function unpackSseErrorMessage(errorBody: unknown): { message: string; detail?: unknown } {
  const outer = typeof errorBody === "object" && errorBody !== null ? (errorBody as Record<string, unknown>) : {};
  const nested =
    typeof outer.detail === "object" &&
    outer.detail !== null &&
    typeof (outer.detail as { message?: unknown }).message === "string"
      ? (outer.detail as Record<string, unknown>)
      : outer;
  return {
    message: typeof nested.message === "string" ? nested.message : "",
    detail: nested.detail ?? outer.detail,
  };
}

/** 打开重连/续传的 SSE 流（`after_seq` 之后的落库事件 + 实时流）。 */
export async function openChatReplayStream(
  sessionId: string,
  afterSeq: number,
  onEvent: (line: ChatSseLine) => void,
  signal?: AbortSignal,
): Promise<number | null> {
  const response = await fetch(`${getGatewayOrigin()}/api/v1/chat/sessions/${sessionId}/stream?after_seq=${afterSeq}`, {
    headers: sseHeaders(),
    signal,
  });
  if (!response.ok) {
    let errorBody: unknown = null;
    try {
      errorBody = await response.json();
    } catch (err) {
      errorBody = { detail: String(err) };
    }
    const { message, detail } = unpackSseErrorMessage(errorBody);
    const status = response.status;
    const kind =
      status === 401 || status === 403 ? "auth" : status === 404 ? "not_found" : status >= 500 ? "server" : "unknown";
    if (message || status === 401 || status === 403 || status === 404 || status === 409 || status === 422) {
      throw new GatewayRequestError(message || `HTTP ${status}`, { status, kind, detail });
    }
    throw new KeyedError("续传失败");
  }
  return readChatSseStream(response, onEvent, signal);
}
