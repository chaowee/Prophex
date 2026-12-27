import { useCallback } from "react";

import type { ChatSessionModel } from "@/generated/gateway-response-contracts";
import { createDraftSessionId } from "./chat-session-id";
import type { DraftTabPatch } from "./chat-tab-types";
import type { ChatTabStore } from "./use-chat-tab-store";

/** 关闭当前页签后落到右邻，没有右邻再落到左邻。 */
function neighborId(openIds: string[], removedId: string): string | null {
  const index = openIds.indexOf(removedId);
  if (index < 0) return null;
  return openIds[index + 1] ?? openIds[index - 1] ?? null;
}

export function useChatTabOperations(store: ChatTabStore) {
  const { openTabsRef, activeTabIdRef, onTabsPrunedRef, sessionMeta, setSessionMeta, setTabs } = store;

  const openSession = useCallback(
    (sessionId: string) => {
      const existing = openTabsRef.current.find((tab) => tab.id === sessionId);
      if (existing !== undefined) {
        setTabs(openTabsRef.current, sessionId, { userInitiated: true });
        return;
      }
      setTabs([...openTabsRef.current, { id: sessionId, kind: "session" }], sessionId, { userInitiated: true });
    },
    [openTabsRef, setTabs],
  );

  const activate = useCallback(
    (tabId: string) => {
      if (!openTabsRef.current.some((tab) => tab.id === tabId)) return;
      setTabs(openTabsRef.current, tabId, { userInitiated: true });
    },
    [openTabsRef, setTabs],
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
  }, [openTabsRef, setTabs]);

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
    [activeTabIdRef, openTabsRef, setTabs],
  );

  const promoteDraft = useCallback(
    (sessionId: string) => {
      const tabs = openTabsRef.current;
      const index = tabs.findIndex((tab) => tab.id === sessionId && tab.kind === "draft");
      if (index < 0) return;
      const next = tabs.map((tab, tabIndex) => (tabIndex === index ? { id: tab.id, kind: "session" as const } : tab));
      setTabs(next, activeTabIdRef.current, { userInitiated: true });
    },
    [activeTabIdRef, openTabsRef, setTabs],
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
    [activeTabIdRef, openTabsRef, setTabs],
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
    [activeTabIdRef, openTabsRef, setTabs],
  );

  const close = useCallback(
    (tabId: string) => {
      closeTabInternal(tabId, { userInitiated: true });
    },
    [closeTabInternal],
  );

  const rememberSession = useCallback(
    (session: ChatSessionModel) => {
      setSessionMeta((current) =>
        current[session.session_id] === session ? current : { ...current, [session.session_id]: session },
      );
    },
    [setSessionMeta],
  );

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
    [closeTabInternal, onTabsPrunedRef, openTabsRef, setSessionMeta],
  );

  return {
    sessionMeta,
    openSession,
    activate,
    openDraft,
    updateDraftConfig,
    promoteDraft,
    demoteDraft,
    close,
    rememberSession,
    dropMissingSession,
  };
}
