import type { ChatSessionModel } from "@/generated/gateway-response-contracts";

type ChatTabKind = "draft" | "session";

export interface ChatTab {
  id: string;
  kind: ChatTabKind;
  title: string;
  model?: string | null;
  webEnabled?: boolean;
}

export interface OpenTab {
  id: string;
  kind: ChatTabKind;
  model?: string | null;
  webEnabled?: boolean;
}

export interface DraftTabPatch {
  model?: string | null;
  webEnabled?: boolean;
}

export interface ChatTabs {
  tabs: ChatTab[];
  /** 只有服务端会话页签；会话库的“已打开”标记不把草稿算进去。 */
  openSessionIds: string[];
  /** DOM id / 草稿键 / 焦点用页签 ID。 */
  activeTabId: string | null;
  activeTab: ChatTab | null;
  /** 数据 hook 用：草稿页签时为 null。 */
  activeSessionId: string | null;
  /** 首次列表成功后的工作集初始化是否已完成（面板据此决定要不要补草稿）。 */
  tabsInitialized: boolean;
  /** 从旧工作集恢复、但可能不在当前分页里的会话 ID；由上层逐个校验。 */
  restoredSessionIds: string[];
  /** 单会话校验拿回的元数据；不插入分页列表，避免 loadMore 的 offset 错位。 */
  sessionMeta: Record<string, ChatSessionModel>;
  openSession: (sessionId: string) => void;
  activate: (tabId: string) => void;
  /** 打开或激活唯一的一张空白草稿页签，返回它的 ID。 */
  openDraft: () => string;
  /** 更新草稿页签上的模型/联网偏好并随工作集持久化。 */
  updateDraftConfig: (tabId: string, patch: DraftTabPatch) => void;
  /** 首条发送成功后原地晋升；ID 不变。 */
  promoteDraft: (sessionId: string) => void;
  /** 首条发送失败且服务端行已回滚时，退回草稿并保留草稿上的模型/联网选择。 */
  demoteDraft: (sessionId: string, restoredConfig?: DraftTabPatch) => void;
  close: (tabId: string) => void;
  removeDeleted: (sessionId: string) => void;
  rememberSession: (session: ChatSessionModel) => void;
  dropMissingSession: (sessionId: string) => void;
  initialize: (sessions: ChatSessionModel[], options: { complete: boolean }) => void;
  reconcile: (sessions: ChatSessionModel[], options: { complete: boolean }) => void;
}
