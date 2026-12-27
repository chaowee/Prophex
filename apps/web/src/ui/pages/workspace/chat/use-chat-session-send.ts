import { useCallback, useRef, type Dispatch, type MutableRefObject, type SetStateAction } from "react";

import { useT } from "@/ui/lib/i18n/ui-language";
import { gatewayErrorFact, type ErrorFact } from "@/ui/lib/gateway-client";
import { ChatAttachmentUploadError } from "@/ui/domains/chat/chat-attachment-client";
import type { ChatTurnContext } from "@/ui/domains/chat/chat-types";
import type { ChatAttachmentModel, ChatSessionModel } from "@/generated/gateway-response-contracts";
import type { ChatSessionActions } from "./chat-session-actions";
import type { ChatTab } from "./chat-tab-types";
import { NO_SESSION_DRAFT_KEY } from "./use-chat-drafts";

export function useChatSessionSend({
  activeTab,
  draftModel,
  draftWebEnabled,
  actions,
  promoteDraft,
  armDraftBinding,
  sendToSession,
  clearDraftConfig,
  onResetDraftAttachmentsRef,
  discardFirstSend,
  demoteDraft,
  setActionError,
  sendMessage,
}: {
  activeTab: ChatTab | null;
  draftModel: string | null;
  draftWebEnabled: boolean;
  actions: ChatSessionActions;
  promoteDraft: (sessionId: string) => void;
  armDraftBinding: (sessionId: string) => void;
  sendToSession: (
    sessionId: string,
    content: string,
    referencedReportIds: string[],
    attachments: ChatAttachmentModel[],
    turnContext?: ChatTurnContext,
  ) => Promise<void>;
  clearDraftConfig: (tabKey: string) => void;
  onResetDraftAttachmentsRef: MutableRefObject<((tabId: string) => void) | undefined>;
  discardFirstSend: (sessionId: string) => void;
  demoteDraft: (sessionId: string, restoredConfig?: { model?: string | null; webEnabled?: boolean }) => void;
  setActionError: Dispatch<SetStateAction<ErrorFact | null>>;
  sendMessage: (
    content: string,
    referencedReportIds: string[],
    attachments: ChatAttachmentModel[],
    targetSessionId?: string,
    turnContext?: ChatTurnContext,
  ) => Promise<void>;
}) {
  const t = useT();
  const creatingSessionRef = useRef(false);

  /**
   * 发送入口：
   * - 会话页签：原路径；
   * - 草稿页签：创建服务端会话（客户端预分配 ID）→ 原地晋升 → 用显式 ID 发送。
   * 发送失败时若会话尚未开始 turn，回滚刚建的空会话并退回草稿；回滚无法确认
   * （409 turn_active / 网络）则保留会话页签，如实显示错误。
   *
   * `prepareAttachments` 在会话就绪后、消息发出前执行（草稿的本地图片在这里上传）；
   * 抛错按发送失败处理，不会发出只带一半附件的消息。
   */
  const send = useCallback(
    async (
      content: string,
      referencedReportIds: string[],
      prepareAttachments?: (sessionId: string) => Promise<ChatAttachmentModel[]>,
      turnContext?: ChatTurnContext,
    ) => {
      const targetTab = activeTab;
      if (targetTab === null) throw new Error(t("请先新建会话"));
      if (targetTab.kind === "session") {
        const targetSessionId = targetTab.id;
        const attachments = prepareAttachments ? await prepareAttachments(targetSessionId) : [];
        await sendMessage(content, referencedReportIds, attachments, targetSessionId, turnContext);
        return;
      }
      if (creatingSessionRef.current) throw new Error(t("正在创建会话，请稍候"));
      creatingSessionRef.current = true;
      let created: ChatSessionModel | null = null;
      const targetModel = draftModel;
      const targetWebEnabled = draftWebEnabled;
      try {
        created = await actions.createSessionForDraft({
          sessionId: targetTab.id,
          model: targetModel,
          webEnabled: targetWebEnabled,
        });
        promoteDraft(created.session_id);
        armDraftBinding(created.session_id);
        const attachments = prepareAttachments ? await prepareAttachments(created.session_id) : [];
        await sendToSession(created.session_id, content, referencedReportIds, attachments, turnContext);
        clearDraftConfig(targetTab.id);
        clearDraftConfig(NO_SESSION_DRAFT_KEY);
      } catch (err) {
        if (created !== null) {
          try {
            await actions.deleteCreatedSession(created.session_id);
            demoteDraft(created.session_id, { model: targetModel, webEnabled: targetWebEnabled });
            discardFirstSend(created.session_id);
            onResetDraftAttachmentsRef.current?.(created.session_id);
            // 上传失败留在输入区的附件汇总里；再弹全局 banner 会重复同一件事。
            if (!(err instanceof ChatAttachmentUploadError)) {
              setActionError(gatewayErrorFact(err, "会话"));
            }
          } catch {
            // 会话仍在服务端（例如 turn 已开始 / 网络无法确认）：保持会话页签，
            // 由 openTurnStream 的 streamError 如实呈现；不假装它已被删除。
          }
        }
        throw err;
      } finally {
        creatingSessionRef.current = false;
      }
    },
    [
      actions,
      activeTab,
      armDraftBinding,
      clearDraftConfig,
      demoteDraft,
      discardFirstSend,
      draftModel,
      draftWebEnabled,
      onResetDraftAttachmentsRef,
      promoteDraft,
      sendMessage,
      sendToSession,
      setActionError,
      t,
    ],
  );

  return send;
}
