/** 输入区图片的编排：选择、上传、发送前准备与失败重试。
 *
 * 这里是一组与渲染无关的异步状态机。附件字节仍由 `chat-attachment-client` 负责；
 * 本 hook 只持有“哪张图正在传、失败后怎样重试”的映射。
 */

import { useCallback, useEffect, useRef, useState } from "react";

import { useT, useUiLanguage } from "@/ui/lib/i18n/ui-language";
import { logger } from "@/ui/lib/logger";

import { uploadChatAttachment } from "@/ui/domains/chat/chat-attachment-client";
import { validateAttachmentFiles } from "./chat-attachment-files";
import type { ChatAttachmentModel } from "@/generated/gateway-response-contracts";
import type { ChatDraftAttachment } from "./chat-draft-types";
import { NO_SESSION_DRAFT_KEY } from "./use-chat-drafts";

interface UseChatAttachmentsInput {
  activeTabId: string | null;
  isDraft: boolean;
  activeSessionId: string | null;
  sessionModel: string | null;
  defaultModel: string;
  availableModels: string[];
  visionModels: string[];
  attachments: ChatDraftAttachment[];
  addAttachments: (files: File[], key?: string) => ChatDraftAttachment[];
  updateAttachment: (localId: string, patch: Partial<ChatDraftAttachment>, key?: string) => void;
  removeAttachment: (localId: string, key?: string) => void;
}

export function useChatAttachments({
  activeTabId,
  isDraft,
  activeSessionId,
  sessionModel,
  defaultModel,
  availableModels,
  visionModels,
  attachments,
  addAttachments,
  updateAttachment,
  removeAttachment,
}: UseChatAttachmentsInput) {
  const t = useT();
  const language = useUiLanguage();
  const uploadPromisesRef = useRef<Map<string, Promise<ChatAttachmentModel>>>(new Map());
  const [pickerError, setPickerError] = useState<string | null>(null);
  const effectiveModel = sessionModel ?? defaultModel;
  const modelAvailable = effectiveModel.length > 0 && availableModels.includes(effectiveModel);
  const visionKnown = visionModels.length > 0 && effectiveModel.length > 0;
  const canAttach = modelAvailable && visionKnown && visionModels.includes(effectiveModel);
  const attachmentHint =
    effectiveModel.length === 0
      ? t("尚未选择模型；暂不能添加图片。")
      : !modelAvailable
        ? availableModels.length === 0
          ? t("网关尚未报告可用模型；暂不能添加图片。")
          : t("当前模型（{model}）未在 /models 返回；请先在设置里重选。", { model: effectiveModel })
        : !visionKnown
          ? t("当前网关没有报告图片能力；暂不能添加图片。")
          : !canAttach
            ? attachments.length > 0
              ? t("当前模型（{model}）不能读图；请切换模型或移除已添加的图片。", { model: effectiveModel })
              : t("当前模型（{model}）不能读图；切换模型后再添加图片。", { model: effectiveModel })
            : null;

  useEffect(() => {
    setPickerError(null);
  }, [activeTabId]);

  const uploadEntry = useCallback(
    (sessionId: string, entry: ChatDraftAttachment, tabKey: string) => {
      const pending = uploadPromisesRef.current.get(entry.localId);
      if (pending) return pending;
      updateAttachment(entry.localId, { status: "uploading", error: null }, tabKey);
      const promise = uploadChatAttachment(sessionId, entry.file)
        .then((attachment) => {
          updateAttachment(entry.localId, { status: "ready", attachment, error: null }, tabKey);
          return attachment;
        })
        .catch((error: unknown) => {
          const message = error instanceof Error ? error.message : t("图片上传失败。");
          updateAttachment(entry.localId, { status: "error", error: message }, tabKey);
          throw error;
        })
        .finally(() => uploadPromisesRef.current.delete(entry.localId));
      uploadPromisesRef.current.set(entry.localId, promise);
      return promise;
    },
    [t, updateAttachment],
  );

  const handleAddFiles = useCallback(
    (files: File[]) => {
      const targetTabKey = activeTabId ?? NO_SESSION_DRAFT_KEY;
      const targetSessionId = activeSessionId;
      const targetIsDraft = isDraft;
      const error = validateAttachmentFiles(
        files,
        attachments.map((entry) => entry.file),
        language,
      );
      if (error !== null) {
        setPickerError(error);
        return;
      }
      setPickerError(null);
      const created = addAttachments(files, targetTabKey);
      if (!targetIsDraft && targetSessionId !== null) {
        for (const entry of created) {
          void uploadEntry(targetSessionId, entry, targetTabKey).catch((err: unknown) => {
            logger.debug("chat attachment eager upload failed", { error: String(err) });
          });
        }
      }
    },
    [activeSessionId, activeTabId, addAttachments, attachments, isDraft, language, uploadEntry],
  );

  /** 发送前把快照中的本地/失败图片传成 attachment 元数据；按发起发送时的页签与列表绑定，不因中途切页签串台。 */
  const prepareAttachments = useCallback(
    async (sessionId: string, bound?: { tabKey?: string; entries?: readonly ChatDraftAttachment[] }) => {
      const tabKey = bound?.tabKey ?? activeTabId ?? NO_SESSION_DRAFT_KEY;
      const targetEntries = bound?.entries ?? attachments;
      const prepared: ChatAttachmentModel[] = [];
      for (const entry of targetEntries) {
        if (entry.attachment !== null) {
          prepared.push(entry.attachment);
          continue;
        }
        prepared.push(await uploadEntry(sessionId, entry, tabKey));
      }
      return prepared;
    },
    [activeTabId, attachments, uploadEntry],
  );

  const retryFailed = useCallback(async () => {
    if (isDraft || activeSessionId === null) return;
    const tabKey = activeTabId ?? NO_SESSION_DRAFT_KEY;
    const failed = attachments.filter((entry) => entry.attachment === null && entry.status === "error");
    await Promise.all(
      failed.map((entry) =>
        uploadEntry(activeSessionId, entry, tabKey).catch((err: unknown) => {
          logger.debug("chat attachment retry upload failed", { error: String(err) });
        }),
      ),
    );
  }, [activeSessionId, activeTabId, attachments, isDraft, uploadEntry]);

  return {
    pickerError,
    canAttach,
    attachmentHint,
    canRetryFailed: !isDraft && activeSessionId !== null,
    handleAddFiles,
    prepareAttachments,
    retryFailed,
    removeAttachment,
  };
}
