import { useCallback, useRef, useState } from "react";

import type { ChatDraftAttachment } from "./chat-draft-types";

function previewUrl(file: File): string {
  return typeof URL.createObjectURL === "function" ? URL.createObjectURL(file) : "";
}

function revokePreview(url: string): void {
  if (url && typeof URL.revokeObjectURL === "function") URL.revokeObjectURL(url);
}

export function useChatDraftAttachments(activeKey: string) {
  const [attachmentDrafts, setAttachmentDrafts] = useState<Record<string, ChatDraftAttachment[]>>({});
  const localIdRef = useRef(0);

  const addAttachments = useCallback(
    (files: File[], key: string = activeKey) => {
      const created = files.map((file) => {
        localIdRef.current += 1;
        return {
          localId: `attachment_${localIdRef.current}`,
          file,
          previewUrl: previewUrl(file),
          attachment: null,
          status: "local" as const,
          error: null,
        };
      });
      if (created.length === 0) return created;
      setAttachmentDrafts((current) => ({
        ...current,
        [key]: [...(current[key] ?? []), ...created],
      }));
      return created;
    },
    [activeKey],
  );

  const updateAttachment = useCallback(
    (localId: string, patch: Partial<ChatDraftAttachment>, key: string = activeKey) => {
      setAttachmentDrafts((current) => {
        const entries = current[key];
        if (!entries) return current;
        const index = entries.findIndex((entry) => entry.localId === localId);
        if (index === -1) return current;
        const currentEntry = entries[index];
        if (!currentEntry) return current;
        const next = [...entries];
        next[index] = { ...currentEntry, ...patch };
        return { ...current, [key]: next };
      });
    },
    [activeKey],
  );

  const removeAttachment = useCallback(
    (localId: string, key: string = activeKey) => {
      setAttachmentDrafts((current) => {
        const entries = current[key];
        const removed = entries?.find((entry) => entry.localId === localId);
        if (!entries || !removed) return current;
        revokePreview(removed.previewUrl);
        const next = entries.filter((entry) => entry.localId !== localId);
        const nextState = { ...current };
        if (next.length === 0) delete nextState[key];
        else nextState[key] = next;
        return nextState;
      });
    },
    [activeKey],
  );

  const moveAttachments = useCallback((fromKey: string, toKey: string) => {
    setAttachmentDrafts((current) => {
      const moving = current[fromKey] ?? [];
      if (moving.length === 0) return current;
      const next = { ...current, [toKey]: [...(current[toKey] ?? []), ...moving] };
      delete next[fromKey];
      return next;
    });
  }, []);

  const resetUploadedAttachments = useCallback((key: string) => {
    setAttachmentDrafts((current) => {
      const entries = current[key];
      if (!entries || entries.length === 0) return current;
      let changed = false;
      const next = entries.map((entry) => {
        if (entry.attachment === null && entry.status === "local" && entry.error === null) {
          return entry;
        }
        changed = true;
        return {
          ...entry,
          attachment: null,
          status: "local" as const,
          error: null,
        };
      });
      return changed ? { ...current, [key]: next } : current;
    });
  }, []);

  const clearAttachments = useCallback((key: string) => {
    setAttachmentDrafts((current) => {
      if (!(key in current)) return current;
      for (const entry of current[key] ?? []) revokePreview(entry.previewUrl);
      const next = { ...current };
      delete next[key];
      return next;
    });
  }, []);

  const clearSentAttachments = useCallback((key: string, sentAttachmentLocalIds: readonly string[]) => {
    if (sentAttachmentLocalIds.length === 0) return;
    const sentAttSet = new Set(sentAttachmentLocalIds);
    setAttachmentDrafts((current) => {
      const existing = current[key];
      if (!existing) return current;
      const remaining: ChatDraftAttachment[] = [];
      for (const entry of existing) {
        if (sentAttSet.has(entry.localId)) revokePreview(entry.previewUrl);
        else remaining.push(entry);
      }
      const next = { ...current };
      if (remaining.length === 0) delete next[key];
      else next[key] = remaining;
      return next;
    });
  }, []);

  return {
    attachments: attachmentDrafts[activeKey] ?? [],
    addAttachments,
    updateAttachment,
    removeAttachment,
    moveAttachments,
    resetUploadedAttachments,
    clearAttachments,
    clearSentAttachments,
  };
}
