import {
  useCallback,
  useEffect,
  useRef,
  useState,
  type Dispatch,
  type MutableRefObject,
  type SetStateAction,
} from "react";

import type { ChatSessionModel } from "@/generated/gateway-response-contracts";
import { loadChatTabs, saveChatTabs, useStoredChatTabs } from "./chat-tab-storage";
import type { OpenTab } from "./chat-tab-types";

function chatTabsSignature(tabs: readonly OpenTab[], active: string | null): string {
  return `${active ?? ""}|${tabs
    .map((tab) =>
      tab.kind === "draft"
        ? `${tab.kind}:${tab.id}:${tab.model ?? ""}:${tab.webEnabled ? "1" : "0"}`
        : `${tab.kind}:${tab.id}`,
    )
    .join(",")}`;
}

export interface ChatTabStore {
  openTabs: OpenTab[];
  activeTabId: string | null;
  openTabsRef: MutableRefObject<OpenTab[]>;
  activeTabIdRef: MutableRefObject<string | null>;
  initializedRef: MutableRefObject<boolean>;
  lastSavedSignatureRef: MutableRefObject<string | null>;
  tabsInitialized: boolean;
  setTabsInitialized: Dispatch<SetStateAction<boolean>>;
  storedTabsRef: MutableRefObject<ReturnType<typeof useStoredChatTabs>>;
  initialRestored: ReturnType<typeof loadChatTabs>;
  externalRestoredIds: string[];
  sessionMeta: Record<string, ChatSessionModel>;
  setSessionMeta: Dispatch<SetStateAction<Record<string, ChatSessionModel>>>;
  onTabsPrunedRef: MutableRefObject<((tabIds: string[]) => void) | undefined>;
  setTabs: (tabs: OpenTab[], active: string | null, saveOptions?: { userInitiated?: boolean }) => void;
}

export function useChatTabStore(options?: { onTabsPruned?: (tabIds: string[]) => void }): ChatTabStore {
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
  const [sessionMeta, setSessionMeta] = useState<Record<string, ChatSessionModel>>({});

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

  return {
    openTabs,
    activeTabId,
    openTabsRef,
    activeTabIdRef,
    initializedRef,
    lastSavedSignatureRef,
    tabsInitialized,
    setTabsInitialized,
    storedTabsRef,
    initialRestored,
    externalRestoredIds,
    sessionMeta,
    setSessionMeta,
    onTabsPrunedRef,
    setTabs,
  };
}
