/**
 * Chat 会话与 SSE 流的跨层数据结构（与网关 `models/chat.py` 字段一一对应）。
 */

import type { ReportRecordResponse } from "../report-client";
import type { ChatContextUsage } from "./chat-context-types";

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
