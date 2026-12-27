/** 每个页签自己的输入草稿与待引用报告。
 *
 * 键是**页签 ID**：草稿页签从出生起就持有未来会话 ID，晋升为服务端会话时 ID 不变，
 * 因此不需要“草稿键迁移”。没有活动页签时（加载/错误）用哨兵键暂存，首张页签出现后
 * 整条迁移过去（正文 + 引用一起）。
 */

import { useCallback } from "react";

import type { ChatDraftAttachment } from "./chat-draft-types";
import { useChatDraftAttachments } from "./use-chat-draft-attachments";
import { useChatDraftText } from "./use-chat-draft-text";

export const NO_SESSION_DRAFT_KEY = "__no_session__";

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

export function useChatDrafts(activeTabId: string | null): ChatDrafts {
  const activeKey = activeTabId ?? NO_SESSION_DRAFT_KEY;
  const text = useChatDraftText(activeKey);
  const attachments = useChatDraftAttachments(activeKey);
  const { moveTextAndRefs, clearTextAndRefs, clearSent } = text;
  const { moveAttachments, clearAttachments, clearSentAttachments } = attachments;

  const moveEntry = useCallback(
    (fromKey: string, toKey: string) => {
      if (fromKey === toKey) return;
      moveTextAndRefs(fromKey, toKey);
      moveAttachments(fromKey, toKey);
    },
    [moveAttachments, moveTextAndRefs],
  );

  const clearEntry = useCallback(
    (key: string) => {
      clearTextAndRefs(key);
      clearAttachments(key);
    },
    [clearAttachments, clearTextAndRefs],
  );

  const clearSentEntry = useCallback(
    (
      key: string,
      expectedTextVersion: number,
      sentReportIds: readonly string[],
      sentAttachmentLocalIds: readonly string[],
    ) => {
      clearSent(key, expectedTextVersion, sentReportIds);
      clearSentAttachments(key, sentAttachmentLocalIds);
    },
    [clearSent, clearSentAttachments],
  );

  return {
    draft: text.draft,
    pendingReferences: text.pendingReferences,
    attachments: attachments.attachments,
    setDraft: text.setDraft,
    setPendingReferences: text.setPendingReferences,
    addPendingReference: text.addPendingReference,
    removePendingReference: text.removePendingReference,
    addAttachments: attachments.addAttachments,
    updateAttachment: attachments.updateAttachment,
    removeAttachment: attachments.removeAttachment,
    moveEntry,
    resetUploadedAttachments: attachments.resetUploadedAttachments,
    clearEntry,
    getDraftVersion: text.getDraftVersion,
    clearSentEntry,
  };
}
