import { useCallback, useState, type Dispatch, type SetStateAction } from "react";

import type { ChatTab } from "./chat-tab-types";

type DraftSessionSettings = {
  model: string | null;
  webEnabled: boolean;
};

export function useChatDraftConfigStore() {
  const [draftConfigs, setDraftConfigs] = useState<Record<string, DraftSessionSettings>>({});

  const clearDraftConfig = useCallback((tabKey: string) => {
    setDraftConfigs((current) => {
      if (!(tabKey in current)) return current;
      const next = { ...current };
      delete next[tabKey];
      return next;
    });
  }, []);

  return { draftConfigs, setDraftConfigs, clearDraftConfig };
}

export function useChatDraftConfigBinding({
  draftConfigs,
  setDraftConfigs,
  activeDraftKey,
  activeTabId,
  activeTab,
  activeTabIsDraft,
  updateDraftTabConfig,
}: {
  draftConfigs: Record<string, DraftSessionSettings>;
  setDraftConfigs: Dispatch<SetStateAction<Record<string, DraftSessionSettings>>>;
  activeDraftKey: string;
  activeTabId: string | null;
  activeTab: ChatTab | null;
  activeTabIsDraft: boolean;
  updateDraftTabConfig: (tabId: string, patch: { model?: string | null; webEnabled?: boolean }) => void;
}) {
  const draftModel = activeTabIsDraft
    ? (activeTab?.model ?? draftConfigs[activeDraftKey]?.model ?? null)
    : (draftConfigs[activeDraftKey]?.model ?? null);
  const draftWebEnabled = activeTabIsDraft
    ? (activeTab?.webEnabled ?? draftConfigs[activeDraftKey]?.webEnabled ?? false)
    : (draftConfigs[activeDraftKey]?.webEnabled ?? false);

  const setDraftModel = useCallback(
    (model: string | null) => {
      if (activeTabIsDraft && activeTabId !== null) {
        updateDraftTabConfig(activeTabId, { model });
      }
      setDraftConfigs((current) => ({
        ...current,
        [activeDraftKey]: { model, webEnabled: current[activeDraftKey]?.webEnabled ?? draftWebEnabled },
      }));
    },
    [activeDraftKey, activeTabId, activeTabIsDraft, draftWebEnabled, setDraftConfigs, updateDraftTabConfig],
  );

  const setDraftWebEnabled = useCallback(
    (webEnabled: boolean) => {
      if (activeTabIsDraft && activeTabId !== null) {
        updateDraftTabConfig(activeTabId, { webEnabled });
      }
      setDraftConfigs((current) => ({
        ...current,
        [activeDraftKey]: { model: current[activeDraftKey]?.model ?? draftModel, webEnabled },
      }));
    },
    [activeDraftKey, activeTabId, activeTabIsDraft, draftModel, setDraftConfigs, updateDraftTabConfig],
  );

  return { draftModel, draftWebEnabled, setDraftModel, setDraftWebEnabled };
}
