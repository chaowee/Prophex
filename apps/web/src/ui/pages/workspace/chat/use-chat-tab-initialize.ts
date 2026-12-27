import { useCallback } from "react";

import type { ChatSessionModel } from "@/generated/gateway-response-contracts";
import { createDraftSessionId } from "./chat-session-id";
import type { ChatTabStore } from "./use-chat-tab-store";

export function useChatTabInitialize(store: ChatTabStore) {
  const {
    openTabsRef,
    activeTabIdRef,
    initializedRef,
    storedTabsRef,
    initialRestored,
    onTabsPrunedRef,
    setTabsInitialized,
    setTabs,
  } = store;

  const reconcile = useCallback(
    (list: ChatSessionModel[], reconcileOptions: { complete: boolean }) => {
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
    [activeTabIdRef, onTabsPrunedRef, openTabsRef, setTabs],
  );

  const initialize = useCallback(
    (list: ChatSessionModel[], initOptions: { complete: boolean }) => {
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
    [
      initialRestored,
      initializedRef,
      onTabsPrunedRef,
      openTabsRef,
      reconcile,
      setTabs,
      setTabsInitialized,
      storedTabsRef,
    ],
  );

  return { reconcile, initialize };
}
