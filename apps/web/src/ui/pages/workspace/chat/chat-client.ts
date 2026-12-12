/**
 * Chat 会话的网关客户端。
 *
 * JSON 走 `fetchGatewayJson`（带本地 token 与错误分类）；SSE 走裸 `fetch` +
 * `ReadableStream`（EventSource 不能带自定义头），按行解析 `id:`/`data:`——
 * `id:` 是落库事件的 seq，重连时作 `after_seq`（delta 不带 id，不参与续传）。
 * 数据结构与事件形状定义在 `chat-types.ts`。
 */

import { fetchGatewayJson, GatewayRequestError, KeyedError } from "@/ui/lib/gateway-client";
import { getGatewayOrigin, getLocalToken } from "@/ui/lib/runtime-config";
import { listResearchDocuments } from "../../research/research-client";
import { loadReports } from "../report-client";
import { readChatSseStream, sseHeaders } from "./chat-sse-reader";
import type {
  ChatMessagesResponse,
  ChatReferenceCandidatePage,
  ChatSession,
  ChatSseLine,
  ChatTurnContext,
} from "./chat-types";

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

/** 跨交易对的引用候选：复用战术报告列表路由，并在首页温和合并已落库战略研报。 */
export async function listChatReferenceCandidates(offset = 0, limit = 100): Promise<ChatReferenceCandidatePage> {
  let strategicLoadFailed = false;
  const [page, researchDocs] = await Promise.all([
    loadReports({ limit, offset }),
    offset === 0
      ? listResearchDocuments().catch(() => {
          strategicLoadFailed = true;
          return [];
        })
      : Promise.resolve([]),
  ]);
  const tacticalItems = page.items
    .filter((item) => item.status === "completed" || item.status === "partial")
    .map((item) => ({
      report_id: item.report_id,
      kind: "tactical_report" as const,
      symbol: item.symbol,
      updated_at: item.updated_at,
      status: item.status,
      summary: item.summary,
      ruling_state: item.ruling_state,
      selected_plan_setup: item.selected_plan_setup,
      selected_plan_grade: item.selected_plan_grade,
    }));
  const strategicItems = (Array.isArray(researchDocs) ? researchDocs : [])
    .filter((doc) => doc.status === "finalized")
    .map((doc) => ({
      report_id: doc.research_id,
      kind: "strategic_research" as const,
      title: doc.title,
      symbol: doc.symbol ?? "",
      updated_at: doc.updated_at,
      status: doc.status,
    }));
  const items = [...strategicItems, ...tacticalItems].sort((a, b) => b.updated_at.localeCompare(a.updated_at));
  const nextOffset = offset + page.items.length;
  const hasMore = page.items.length > 0 && nextOffset < page.total;
  const total = hasMore
    ? Math.max(page.total + strategicItems.length, items.length)
    : offset === 0
      ? items.length
      : Math.max(page.total + strategicItems.length, items.length);
  return {
    items,
    total,
    hasMore,
    nextOffset,
    strategicCount: strategicItems.length,
    strategicLoadFailed,
  };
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
