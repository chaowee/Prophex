/** 会话页签的工作集。
 *
 * 页签是**运行时工作集**，不是会话库：顺序按打开顺序稳定，`×` 只移出工作集、不删服务端
 * 会话。页签有两种身份：
 *
 * - `session`：`id` 就是服务端 `session_id`；
 * - `draft`：空白页签，`id` 是客户端预分配的未来 `session_id`（格式与服务端一致）。
 * 首条消息发送时才创建服务端会话；晋升只把 `kind` 采用`session`，`id` 不变，因此
 * 草稿键、DOM id、SSE 目标都不迁移。
 *
 * 本层允许空工作集；“面板可见且为 0 时补一张草稿页签”是面板策略，
 * 由 `use-chat-session`/`ChatPanel` 负责，不在这里偷偷建服务端会话。
 *
 * 工作集本身跨重启保留（`chat-tab-storage`）：草稿页签在服务端没有行，若不落本地，
 * 关掉旧会话再开一张空会话、重启后就只剩旧会话——重启会按 updated_at 取列表第一条。
 * 恢复发生在首次列表成功之后，会话页签按列表过滤，草稿原样保留。
 */

import { useMemo } from "react";

import { useT } from "@/ui/lib/i18n/ui-language";
import type { ChatSessionModel } from "@/generated/gateway-response-contracts";
import type { ChatTabs } from "./chat-tab-types";
import { useChatTabInitialize } from "./use-chat-tab-initialize";
import { useChatTabOperations } from "./use-chat-tab-operations";
import { useChatTabStore } from "./use-chat-tab-store";

export function useChatTabs(
  sessions: ChatSessionModel[],
  options?: { onTabsPruned?: (tabIds: string[]) => void },
): ChatTabs {
  const t = useT();
  const store = useChatTabStore(options);
  const operations = useChatTabOperations(store);
  const { reconcile, initialize } = useChatTabInitialize(store);
  const { openTabs, activeTabId, sessionMeta, initialRestored, externalRestoredIds } = store;

  const tabs = useMemo(() => {
    // 分页列表优先（改名后的真值）；单会话校验的元数据只补列表里还没有的页签。
    const byId = new Map(Object.values(sessionMeta).map((session) => [session.session_id, session]));
    for (const session of sessions) byId.set(session.session_id, session);
    return openTabs.map((tab) => ({
      id: tab.id,
      kind: tab.kind,
      ...(tab.kind === "draft"
        ? {
            model: tab.model ?? null,
            webEnabled: tab.webEnabled ?? false,
          }
        : {}),
      // 未命名会话的标题是空串（网关不落合成文案），展示面按语言渲染默认名；
      // 元数据还没读到的页签既不是"未命名"也不是任何名字，按未知出「会话」。
      title:
        tab.kind === "draft"
          ? t("新会话")
          : byId.get(tab.id) === undefined
            ? t("会话")
            : byId.get(tab.id)?.title || t("新会话"),
    }));
  }, [openTabs, sessionMeta, sessions, t]);

  const activeTab = useMemo(() => tabs.find((tab) => tab.id === activeTabId) ?? null, [activeTabId, tabs]);
  const openSessionIds = useMemo(
    () => openTabs.filter((tab) => tab.kind === "session").map((tab) => tab.id),
    [openTabs],
  );
  const restoredSessionIds = useMemo(() => {
    const initialIds = initialRestored?.tabs.filter((tab) => tab.kind === "session").map((tab) => tab.id) ?? [];
    if (externalRestoredIds.length === 0) return initialIds;
    return [...new Set([...initialIds, ...externalRestoredIds])];
  }, [externalRestoredIds, initialRestored]);

  return {
    tabs,
    openSessionIds,
    activeTabId,
    activeTab,
    activeSessionId: activeTab?.kind === "session" ? activeTab.id : null,
    tabsInitialized: store.tabsInitialized,
    restoredSessionIds,
    sessionMeta,
    openSession: operations.openSession,
    activate: operations.activate,
    openDraft: operations.openDraft,
    updateDraftConfig: operations.updateDraftConfig,
    promoteDraft: operations.promoteDraft,
    demoteDraft: operations.demoteDraft,
    close: operations.close,
    removeDeleted: operations.close,
    rememberSession: operations.rememberSession,
    dropMissingSession: operations.dropMissingSession,
    initialize,
    reconcile,
  };
}
