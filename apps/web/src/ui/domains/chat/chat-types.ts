/**
 * Chat 页面独有的请求/流式类型；HTTP 响应与 UI 条目直接消费自动生成的响应契约。
 */

import type { ChatAttachmentModel, ChatMessagesResponse } from "@/generated/gateway-response-contracts";
import type { ReportRecordResponse } from "@/ui/domains/report/report-client";
import type { ChatContextUsage } from "./chat-context-types";

/** 引用选择器的候选：跨交易对、列可引用的战术报告与战略研报。 */
export interface ChatReferenceCandidate {
  report_id: string;
  kind?: "tactical_report" | "strategic_research";
  title?: string | null;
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
  strategicCount?: number;
  strategicLoadFailed?: boolean;
}

export type ChatUiItem = ChatMessagesResponse["items"][number];

export interface ChatTurnContext {
  workspaceSymbol?: string | null;
  workspaceTimeframe?: string | null;
}

export type ChatSend = (
  content: string,
  referencedReportIds: string[],
  attachments?: ChatAttachmentModel[],
  targetSessionId?: string,
  turnContext?: ChatTurnContext,
) => Promise<void>;

export type ChatSendToSession = (
  sessionId: string,
  content: string,
  referencedReportIds: string[],
  attachments?: ChatAttachmentModel[],
  turnContext?: ChatTurnContext,
) => Promise<void>;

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
