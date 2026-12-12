/** 每个页签自己的输入草稿与待引用报告。
 *
 * 键是**页签 ID**：草稿页签从出生起就持有未来会话 ID，晋升为服务端会话时 ID 不变，
 * 因此不需要“草稿键迁移”。没有活动页签时（加载/错误）用哨兵键暂存，首张页签出现后
 * 整条迁移过去（正文 + 引用一起）。
 */

import { useCallback, useRef, useState } from "react";

import type { ChatAttachment } from "./chat-types";

export const NO_SESSION_DRAFT_KEY = "__no_session__";

type ChatDraftAttachmentStatus = "local" | "uploading" | "ready" | "error";

/** 一张待发送图片：本地 File + 预览 URL；已有会话时上传成功后才带 attachment 元数据。 */
export interface ChatDraftAttachment {
  localId: string;
  file: File;
  previewUrl: string;
  attachment: ChatAttachment | null;
  status: ChatDraftAttachmentStatus;
  error: string | null;
}

interface ChatDrafts {
  draft: string;
  pendingReferences: string[];
  attachments: ChatDraftAttachment[];
  setDraft: (value: string, key?: string) => void;
  setPendingReferences: (reportIds: string[]) => void;
  addPendingReference: (reportId: string, key?: string) => void;
  removePendingReference: (reportId: string) => void;
  addAttachments: (files: File[], key?: string) => ChatDraftAttachment[];
  /** `key` 用于异步上传完成时写回发起上传的那张页签，而不是当前活动页签。 */
  updateAttachment: (localId: string, patch: Partial<ChatDraftAttachment>, key?: string) => void;
  removeAttachment: (localId: string, key?: string) => void;
  /** 哨兵 → 首张页签：正文、引用与附件一起迁移；目标已有正文时保留目标。 */
  moveEntry: (fromKey: string, toKey: string) => void;
  /** 草稿首条消息回滚删除临时会话后，将已绑定临时会话的附件恢复为本地待上传状态并保留预览 URL。 */
  resetUploadedAttachments: (key: string) => void;
  /** 按页签键清空正文、引用与附件：关闭草稿丢弃 / 首条消息发送成功后清理。 */
  clearEntry: (key: string) => void;
  /** 当前活动草稿正文版本号：异步发送完成时比对，防止清空用户在等待期间新输入的文本。 */
  getDraftVersion: (key: string) => number;
  /** 发送成功后按快照安全清理：仅当正文版本未变时清空正文，并仅移除本次随发出的引用与附件。 */
  clearSentEntry: (
    key: string,
    expectedTextVersion: number,
    sentReportIds: readonly string[],
    sentAttachmentLocalIds: readonly string[],
  ) => void;
}

function unique(values: string[]): string[] {
  return [...new Set(values)];
}

function previewUrl(file: File): string {
  return typeof URL.createObjectURL === "function" ? URL.createObjectURL(file) : "";
}

function revokePreview(url: string): void {
  if (url && typeof URL.revokeObjectURL === "function") URL.revokeObjectURL(url);
}

export function useChatDrafts(activeTabId: string | null): ChatDrafts {
  const [drafts, setDrafts] = useState<Record<string, string>>({});
  const [references, setReferences] = useState<Record<string, string[]>>({});
  const [attachmentDrafts, setAttachmentDrafts] = useState<Record<string, ChatDraftAttachment[]>>({});
  const localIdRef = useRef(0);
  const draftVersionRef = useRef<Record<string, number>>({});
  const activeKey = activeTabId ?? NO_SESSION_DRAFT_KEY;

  const bumpDraftVersion = useCallback((key: string) => {
    draftVersionRef.current[key] = (draftVersionRef.current[key] ?? 0) + 1;
  }, []);

  const getDraftVersion = useCallback((key: string) => draftVersionRef.current[key] ?? 0, []);

  const setDraft = useCallback(
    (value: string, key?: string) => {
      const targetKey = key ?? activeKey;
      bumpDraftVersion(targetKey);
      setDrafts((current) => {
        if (value === "") {
          if (!(targetKey in current)) return current;
          const next = { ...current };
          delete next[targetKey];
          return next;
        }
        if (current[targetKey] === value) return current;
        return { ...current, [targetKey]: value };
      });
    },
    [activeKey, bumpDraftVersion],
  );

  const setPendingReferences = useCallback(
    (reportIds: string[]) => {
      setReferences((current) => {
        const nextIds = unique(reportIds);
        if (nextIds.length === 0) {
          if (!(activeKey in current)) return current;
          const next = { ...current };
          delete next[activeKey];
          return next;
        }
        return { ...current, [activeKey]: nextIds };
      });
    },
    [activeKey],
  );

  const addPendingReference = useCallback(
    (reportId: string, key: string = activeKey) => {
      setReferences((current) => {
        const existing = current[key] ?? [];
        if (existing.includes(reportId)) return current;
        return { ...current, [key]: [...existing, reportId] };
      });
    },
    [activeKey],
  );

  const removePendingReference = useCallback(
    (reportId: string) => {
      setReferences((current) => {
        const existing = current[activeKey] ?? [];
        if (!existing.includes(reportId)) return current;
        const nextIds = existing.filter((id) => id !== reportId);
        const next = { ...current };
        if (nextIds.length === 0) delete next[activeKey];
        else next[activeKey] = nextIds;
        return next;
      });
    },
    [activeKey],
  );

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

  const moveEntry = useCallback((fromKey: string, toKey: string) => {
    if (fromKey === toKey) return;
    setDrafts((current) => {
      const moving = current[fromKey];
      if (moving === undefined) return current;
      const next = { ...current };
      if (!(toKey in next)) next[toKey] = moving;
      delete next[fromKey];
      return next;
    });
    setReferences((current) => {
      const moving = current[fromKey] ?? [];
      if (moving.length === 0) return current;
      const next = { ...current, [toKey]: unique([...(current[toKey] ?? []), ...moving]) };
      delete next[fromKey];
      return next;
    });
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

  const clearEntry = useCallback(
    (key: string) => {
      bumpDraftVersion(key);
      setDrafts((current) => {
        if (!(key in current)) return current;
        const next = { ...current };
        delete next[key];
        return next;
      });
      setReferences((current) => {
        if (!(key in current)) return current;
        const next = { ...current };
        delete next[key];
        return next;
      });
      setAttachmentDrafts((current) => {
        if (!(key in current)) return current;
        for (const entry of current[key] ?? []) revokePreview(entry.previewUrl);
        const next = { ...current };
        delete next[key];
        return next;
      });
    },
    [bumpDraftVersion],
  );

  const clearSentEntry = useCallback(
    (
      key: string,
      expectedTextVersion: number,
      sentReportIds: readonly string[],
      sentAttachmentLocalIds: readonly string[],
    ) => {
      if ((draftVersionRef.current[key] ?? 0) === expectedTextVersion) {
        bumpDraftVersion(key);
        setDrafts((current) => {
          if (!(key in current)) return current;
          const next = { ...current };
          delete next[key];
          return next;
        });
      }
      if (sentReportIds.length > 0) {
        const sentSet = new Set(sentReportIds);
        setReferences((current) => {
          const existing = current[key];
          if (!existing) return current;
          const remaining = existing.filter((id) => !sentSet.has(id));
          const next = { ...current };
          if (remaining.length === 0) delete next[key];
          else next[key] = remaining;
          return next;
        });
      }
      if (sentAttachmentLocalIds.length > 0) {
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
      }
    },
    [bumpDraftVersion],
  );

  return {
    draft: drafts[activeKey] ?? "",
    pendingReferences: references[activeKey] ?? [],
    attachments: attachmentDrafts[activeKey] ?? [],
    setDraft,
    setPendingReferences,
    addPendingReference,
    removePendingReference,
    addAttachments,
    updateAttachment,
    removeAttachment,
    moveEntry,
    resetUploadedAttachments,
    clearEntry,
    getDraftVersion,
    clearSentEntry,
  };
}
