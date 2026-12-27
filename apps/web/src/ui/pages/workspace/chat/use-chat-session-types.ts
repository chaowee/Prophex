/** `useChatSession` 的对外形状。单独放一处，避免 hook 文件继续膨胀。 */

import type { ErrorFact } from "@/ui/lib/gateway-client";
import type { ChatTurnContext, ChatUiItem } from "@/ui/domains/chat/chat-types";
import type { ChatAttachmentModel, ChatSessionModel } from "@/generated/gateway-response-contracts";
import type { ChatContextUsage } from "@/ui/domains/chat/chat-context-types";
import type { ChatTab } from "./chat-tab-types";
import type { ChatStreamStatus, ChatStreamingDraft } from "./chat-stream";

export interface UseChatSessionResult {
  sessions: ChatSessionModel[];
  /** 网关给的真总数；会话库用它说「已载入 N / total」。 */
  sessionsTotal: number;
  /** 列表至少成功读过一次；false 时空态不能宣称「还没有会话」。 */
  sessionsLoaded: boolean;
  activeTabId: string | null;
  activeTab: ChatTab | null;
  /** 只有服务端会话页签有值；草稿页签为 null。 */
  activeSessionId: string | null;
  activeSession: ChatSessionModel | null;
  /** 运行中的页签工作集（稳定打开顺序）。 */
  tabs: ChatTab[];
  /** 首次列表成功后的工作集初始化已完成；在此之前面板不能自己补草稿。 */
  tabsInitialized: boolean;
  openSessionIds: string[];
  hasMoreSessions: boolean;
  isLoadingMoreSessions: boolean;
  items: ChatUiItem[];
  referencedReports: Record<string, string>;
  /** 可重试的 turn（投影给出：最后一条 turn 且有可复用用户消息）。 */
  retryableTurnId: string | null;
  /** 输入框旁的上下文容量；没有 usage 时为 null。 */
  context: ChatContextUsage | null;
  streaming: ChatStreamingDraft | null;
  streamStatus: ChatStreamStatus;
  isStopping: boolean;
  listError: ErrorFact | null;
  loadMoreError: ErrorFact | null;
  streamError: ErrorFact | null;
  streamNotice: string | null;
  projectionError: ErrorFact | null;
  actionError: ErrorFact | null;
  isLoadingSessions: boolean;
  isLoadingMessages: boolean;
  /** 草稿页签上的本地模型/联网设置；创建会话时随首条消息写入。 */
  draftModel: string | null;
  draftWebEnabled: boolean;
  setDraftModel: (model: string | null) => void;
  setDraftWebEnabled: (webEnabled: boolean) => void;
  /** 打开会话：未在页签里就新增页签，然后激活。 */
  selectSession: (sessionId: string) => void;
  /** 打开/激活唯一的一张空白草稿页签；纯本地，不建服务端会话。 */
  openDraftTab: () => string;
  /** 关闭页签：只移出工作集，不删服务端会话。参数是页签 ID。 */
  closeSession: (tabId: string) => void;
  loadMoreSessions: () => Promise<void>;
  /** 列表读取失败后的显式重试；返回 null 仍表示没读到。 */
  retrySessions: () => Promise<ChatSessionModel[] | null>;
  clearListError: () => void;
  clearLoadMoreError: () => void;
  clearStreamError: () => void;
  clearStreamNotice: () => void;
  retryProjection: () => void;
  clearActionError: () => void;
  renameSession: (sessionId: string, title: string) => Promise<void>;
  removeSession: (sessionId: string) => Promise<void>;
  setSessionModel: (sessionId: string, model: string) => Promise<void>;
  setSessionWebEnabled: (sessionId: string, webEnabled: boolean) => Promise<void>;
  send: (
    content: string,
    referencedReportIds: string[],
    prepareAttachments?: (sessionId: string) => Promise<ChatAttachmentModel[]>,
    turnContext?: ChatTurnContext,
  ) => Promise<void>;
  retryLastTurn: () => Promise<void>;
  editLastTurn: (content: string, turnContext?: ChatTurnContext) => Promise<void>;
  stop: () => Promise<void>;
  retryConnection: () => void;
}
