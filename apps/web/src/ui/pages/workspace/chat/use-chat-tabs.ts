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

import { useCallback, useEffect, useMemo, useRef, useState } from "react";

import { useT } from "@/ui/lib/i18n/ui-language";
import type { ChatSession } from "./chat-client";
import { createDraftSessionId } from "./chat-session-id";
import { loadChatTabs, saveChatTabs, useStoredChatTabs } from "./chat-tab-storage";

type ChatTabKind = "draft" | "session";

export interface ChatTab {
  id: string;
  kind: ChatTabKind;
  title: string;
  model?: string | null;
  webEnabled?: boolean;
}

interface OpenTab {
  id: string;
  kind: ChatTabKind;
  model?: string | null;
  webEnabled?: boolean;
}

interface DraftTabPatch {
  model?: string | null;
  webEnabled?: boolean;
}

interface ChatTabs {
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
  sessionMeta: Record<string, ChatSession>;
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
  rememberSession: (session: ChatSession) => void;
  dropMissingSession: (sessionId: string) => void;
  initialize: (sessions: ChatSession[], options: { complete: boolean }) => void;
  reconcile: (sessions: ChatSession[], options: { complete: boolean }) => void;
}

/** 关闭当前页签后落到右邻，没有右邻再落到左邻。 */
function neighborId(openIds: string[], removedId: string): string | null {
  const index = openIds.indexOf(removedId);
  if (index < 0) return null;
  return openIds[index + 1] ?? openIds[index - 1] ?? null;
}

function chatTabsSignature(tabs: readonly OpenTab[], active: string | null): string {
  return `${active ?? ""}|${tabs
    .map((tab) =>
      tab.kind === "draft"
        ? `${tab.kind}:${tab.id}:${tab.model ?? ""}:${tab.webEnabled ? "1" : "0"}`
        : `${tab.kind}:${tab.id}`,
    )
    .join(",")}`;
}

export function useChatTabs(
  sessions: ChatSession[],
  options?: { onTabsPruned?: (tabIds: string[]) => void },
): ChatTabs {
  const t = useT();
  const onTabsPrunedRef = useRef(options?.onTabsPruned);
  onTabsPrunedRef.current = options?.onTabsPruned;
  const [openTabs, setOpenTabs] = useState<OpenTab[]>([]);
  const [activeTabId, setActiveTabId] = useState<string | null>(null);
  const openTabsRef = useRef<OpenTab[]>([]);
  const activeTabIdRef = useRef<string | null>(null);
  const initializedRef = useRef(false);
  const lastSavedSignatureRef = useRef<string | null>(null);
  const [tabsInitialized, setTabsInitialized] = useState(false);
  const storedTabs = useStoredChatTabs();
  const storedTabsRef = useRef(storedTabs);
  storedTabsRef.current = storedTabs;
  const [initialRestored] = useState(loadChatTabs);
  const [externalRestoredIds, setExternalRestoredIds] = useState<string[]>([]);
  // 恢复页签不一定落在第一页；单会话校验拿回的标题/model/web 留在这里，
  // 不塞进分页数组（否则 `loadMoreSessions` 的 offset 会跳过真实行）。
  const [sessionMeta, setSessionMeta] = useState<Record<string, ChatSession>>({});

  const setTabs = useCallback((tabs: OpenTab[], active: string | null, saveOptions?: { userInitiated?: boolean }) => {
    lastSavedSignatureRef.current = chatTabsSignature(tabs, active);
    openTabsRef.current = tabs;
    activeTabIdRef.current = active;
    setOpenTabs(tabs);
    setActiveTabId(active);
    saveChatTabs(tabs, active, saveOptions);
  }, []);

  useEffect(() => {
    if (!initializedRef.current || storedTabs === null) return;
    const incomingSignature = chatTabsSignature(storedTabs.tabs, storedTabs.activeId);
    if (incomingSignature === lastSavedSignatureRef.current) return;
    lastSavedSignatureRef.current = incomingSignature;
    openTabsRef.current = storedTabs.tabs;
    const preservedActive =
      activeTabIdRef.current !== null && storedTabs.tabs.some((tab) => tab.id === activeTabIdRef.current)
        ? activeTabIdRef.current
        : storedTabs.activeId;
    activeTabIdRef.current = preservedActive;
    setOpenTabs(storedTabs.tabs);
    setActiveTabId(preservedActive);
    setExternalRestoredIds(storedTabs.tabs.filter((tab) => tab.kind === "session").map((tab) => tab.id));
  }, [storedTabs]);

  const openSession = useCallback(
    (sessionId: string) => {
      const existing = openTabsRef.current.find((tab) => tab.id === sessionId);
      if (existing !== undefined) {
        setTabs(openTabsRef.current, sessionId, { userInitiated: true });
        return;
      }
      setTabs([...openTabsRef.current, { id: sessionId, kind: "session" }], sessionId, { userInitiated: true });
    },
    [setTabs],
  );

  const activate = useCallback(
    (tabId: string) => {
      if (!openTabsRef.current.some((tab) => tab.id === tabId)) return;
      setTabs(openTabsRef.current, tabId, { userInitiated: true });
    },
    [setTabs],
  );

  const openDraft = useCallback(() => {
    const existing = openTabsRef.current.find((tab) => tab.kind === "draft");
    if (existing !== undefined) {
      setTabs(openTabsRef.current, existing.id, { userInitiated: true });
      return existing.id;
    }
    const id = createDraftSessionId();
    setTabs([...openTabsRef.current, { id, kind: "draft" }], id, { userInitiated: true });
    return id;
  }, [setTabs]);

  const updateDraftConfig = useCallback(
    (tabId: string, patch: DraftTabPatch) => {
      const tabs = openTabsRef.current;
      const index = tabs.findIndex((tab) => tab.id === tabId && tab.kind === "draft");
      if (index < 0) return;
      const current = tabs[index];
      if (!current) return;
      const nextModel = "model" in patch ? patch.model : current.model;
      const nextWeb = "webEnabled" in patch ? patch.webEnabled : current.webEnabled;
      const next = tabs.map((tab, tabIndex) =>
        tabIndex === index
          ? {
              id: tab.id,
              kind: "draft" as const,
              ...(typeof nextModel === "string" && nextModel.length > 0 ? { model: nextModel } : {}),
              ...(nextWeb === true ? { webEnabled: true } : {}),
            }
          : tab,
      );
      setTabs(next, activeTabIdRef.current, { userInitiated: true });
    },
    [setTabs],
  );

  const promoteDraft = useCallback(
    (sessionId: string) => {
      const tabs = openTabsRef.current;
      const index = tabs.findIndex((tab) => tab.id === sessionId && tab.kind === "draft");
      if (index < 0) return;
      const next = tabs.map((tab, tabIndex) => (tabIndex === index ? { id: tab.id, kind: "session" as const } : tab));
      setTabs(next, activeTabIdRef.current, { userInitiated: true });
    },
    [setTabs],
  );

  const demoteDraft = useCallback(
    (sessionId: string, restoredConfig?: DraftTabPatch) => {
      const tabs = openTabsRef.current;
      const index = tabs.findIndex((tab) => tab.id === sessionId && tab.kind === "session");
      if (index < 0) return;
      const next = tabs.map((tab, tabIndex) =>
        tabIndex === index
          ? {
              id: tab.id,
              kind: "draft" as const,
              ...(typeof restoredConfig?.model === "string" && restoredConfig.model.length > 0
                ? { model: restoredConfig.model }
                : {}),
              ...(restoredConfig?.webEnabled === true ? { webEnabled: true } : {}),
            }
          : tab,
      );
      setTabs(next, activeTabIdRef.current, { userInitiated: true });
    },
    [setTabs],
  );

  const closeTabInternal = useCallback(
    (tabId: string, saveOptions?: { userInitiated?: boolean }) => {
      const tabs = openTabsRef.current;
      if (!tabs.some((tab) => tab.id === tabId)) return;
      const nextActive =
        activeTabIdRef.current === tabId
          ? neighborId(
              tabs.map((tab) => tab.id),
              tabId,
            )
          : activeTabIdRef.current;
      setTabs(
        tabs.filter((tab) => tab.id !== tabId),
        nextActive,
        saveOptions,
      );
    },
    [setTabs],
  );

  const close = useCallback(
    (tabId: string) => {
      closeTabInternal(tabId, { userInitiated: true });
    },
    [closeTabInternal],
  );

  const rememberSession = useCallback((session: ChatSession) => {
    setSessionMeta((current) =>
      current[session.session_id] === session ? current : { ...current, [session.session_id]: session },
    );
  }, []);

  const dropMissingSession = useCallback(
    (sessionId: string) => {
      setSessionMeta((current) => {
        if (!(sessionId in current)) return current;
        const next = { ...current };
        delete next[sessionId];
        return next;
      });
      if (openTabsRef.current.some((tab) => tab.id === sessionId)) {
        onTabsPrunedRef.current?.([sessionId]);
      }
      closeTabInternal(sessionId);
    },
    [closeTabInternal],
  );

  const reconcile = useCallback(
    (list: ChatSession[], reconcileOptions: { complete: boolean }) => {
      const tabs = openTabsRef.current;
      if (tabs.length === 0) return;
      // 只读到第一页时，“列表里没有”不等于“服务端已删除”；这时裁剪会永久丢掉
      // 本地工作集。等 `sessionsLoaded` 覆盖 `sessionsTotal` 再清理。
      if (!reconcileOptions.complete) return;
      const available = new Set(list.map((session) => session.session_id));
      const kept = tabs.filter((tab) => tab.kind === "draft" || available.has(tab.id));
      if (kept.length === tabs.length) return;
      const keptIds = new Set(kept.map((tab) => tab.id));
      const removedIds = tabs.filter((tab) => !keptIds.has(tab.id)).map((tab) => tab.id);
      if (removedIds.length > 0) {
        onTabsPrunedRef.current?.(removedIds);
      }
      const active = activeTabIdRef.current;
      const nextActive = active !== null && kept.some((tab) => tab.id === active) ? active : (kept[0]?.id ?? null);
      setTabs(kept, nextActive);
    },
    [setTabs],
  );

  const initialize = useCallback(
    (list: ChatSession[], initOptions: { complete: boolean }) => {
      if (initializedRef.current) {
        reconcile(list, initOptions);
        return;
      }
      initializedRef.current = true;
      setTabsInitialized(true);
      if (openTabsRef.current.length > 0) {
        reconcile(list, initOptions);
        return;
      }
      const restored = storedTabsRef.current ?? initialRestored;
      if (restored !== null) {
        const available = new Set(list.map((session) => session.session_id));
        // 列表完整时才按服务端过滤；分页未读完时保留全部恢复页签，交给单会话校验处置。
        const kept = initOptions.complete
          ? restored.tabs.filter((tab) => tab.kind === "draft" || available.has(tab.id))
          : restored.tabs;
        if (kept.length < restored.tabs.length) {
          const keptIds = new Set(kept.map((tab) => tab.id));
          onTabsPrunedRef.current?.(restored.tabs.filter((tab) => !keptIds.has(tab.id)).map((tab) => tab.id));
        }
        const active =
          restored.activeId !== null && kept.some((tab) => tab.id === restored.activeId)
            ? restored.activeId
            : (kept[0]?.id ?? null);
        // 存过就按存的来：空数组也是“用户把页签都关了”，不能被 list[0] 顶掉。
        setTabs(kept, active);
        return;
      }
      const first = list[0]?.session_id ?? null;
      if (first !== null) {
        setTabs([{ id: first, kind: "session" }], first);
        return;
      }
      // 列表成功且为空：首屏直接给一张空白草稿，不落库、不显示“还没有会话”。
      const draftId = createDraftSessionId();
      setTabs([{ id: draftId, kind: "draft" }], draftId);
    },
    [initialRestored, reconcile, setTabs],
  );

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
    tabsInitialized,
    restoredSessionIds,
    sessionMeta,
    openSession,
    activate,
    openDraft,
    updateDraftConfig,
    promoteDraft,
    demoteDraft,
    close,
    removeDeleted: close,
    rememberSession,
    dropMissingSession,
    initialize,
    reconcile,
  };
}
