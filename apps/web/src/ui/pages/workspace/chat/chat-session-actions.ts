/**
 * Chat 会话 CRUD。
 *
 * 错误按动作归属：模型/联网写 `actionError`（面板顶部可见）；rename/remove
 * 失败只重新抛出，由会话库在行内显示，避免把行内失败甩到一个可能被别的错误覆盖的
 * 全局 banner。列表/消息错误分别由各自 hook 持有。
 *
 * 空白草稿页签不在这里建服务端会话；`createSessionForDraft` 只由首条消息的发送
 * 编排调用，`deleteCreatedSession` 是首条发送失败后的回滚。
 */

import type { RefObject } from "react";

import { gatewayErrorFact, GatewayRequestError, type ErrorFact } from "@/ui/lib/gateway-client";

import { createChatSession, deleteChatSession, patchChatSession } from "@/ui/domains/chat/chat-client";
import type { ChatSessionModel } from "@/generated/gateway-response-contracts";

export interface ChatSessionActions {
  createSessionForDraft: (input: {
    sessionId: string;
    model: string | null;
    webEnabled: boolean;
  }) => Promise<ChatSessionModel>;
  deleteCreatedSession: (sessionId: string) => Promise<void>;
  renameSession: (sessionId: string, title: string) => Promise<void>;
  removeSession: (sessionId: string) => Promise<void>;
  setSessionModel: (sessionId: string, model: string) => Promise<void>;
  setSessionWebEnabled: (sessionId: string, webEnabled: boolean) => Promise<void>;
}

export function createChatSessionActions({
  sessionsRef,
  setSessions,
  adjustSessionTotal,
  setActionError,
  onRemoved,
}: {
  sessionsRef: RefObject<ChatSessionModel[]>;
  setSessions: (next: ChatSessionModel[]) => void;
  adjustSessionTotal: (delta: number) => void;
  setActionError: (fact: ErrorFact | null) => void;
  onRemoved: (sessionId: string) => void;
}): ChatSessionActions {
  const replace = (sessionId: string, updated: ChatSessionModel) => {
    setSessions(sessionsRef.current.map((item) => (item.session_id === sessionId ? updated : item)));
  };

  const createSessionForDraft = async (input: {
    sessionId: string;
    model: string | null;
    webEnabled: boolean;
  }): Promise<ChatSessionModel> => {
    try {
      const session = await createChatSession({
        sessionId: input.sessionId,
        model: input.model,
        webEnabled: input.webEnabled,
      });
      const exists = sessionsRef.current.some((item) => item.session_id === session.session_id);
      setSessions(
        exists
          ? sessionsRef.current.map((item) => (item.session_id === session.session_id ? session : item))
          : [session, ...sessionsRef.current],
      );
      if (!exists) adjustSessionTotal(1);
      return session;
    } catch (err) {
      setActionError(gatewayErrorFact(err, "会话"));
      throw err;
    }
  };

  const deleteCreatedSession = async (sessionId: string): Promise<void> => {
    try {
      await deleteChatSession(sessionId);
    } catch (err) {
      // 已经不存在 = 回滚目标已达成；409 turn_active / 网络失败必须让编排层决定保留。
      if (!(err instanceof GatewayRequestError && err.status === 404)) throw err;
    }
    const existed = sessionsRef.current.some((item) => item.session_id === sessionId);
    if (!existed) return;
    setSessions(sessionsRef.current.filter((item) => item.session_id !== sessionId));
    adjustSessionTotal(-1);
  };

  const renameSession = async (sessionId: string, title: string) => {
    replace(sessionId, await patchChatSession(sessionId, { title }));
  };

  const removeSession = async (sessionId: string) => {
    await deleteChatSession(sessionId);
    setSessions(sessionsRef.current.filter((item) => item.session_id !== sessionId));
    adjustSessionTotal(-1);
    onRemoved(sessionId);
  };

  const setSessionModel = async (sessionId: string, model: string) => {
    try {
      replace(sessionId, await patchChatSession(sessionId, { model }));
    } catch (err) {
      setActionError(gatewayErrorFact(err, "会话"));
      throw err;
    }
  };

  const setSessionWebEnabled = async (sessionId: string, webEnabled: boolean) => {
    try {
      replace(sessionId, await patchChatSession(sessionId, { web_enabled: webEnabled }));
    } catch (err) {
      setActionError(gatewayErrorFact(err, "会话"));
      throw err;
    }
  };

  return {
    createSessionForDraft,
    deleteCreatedSession,
    renameSession,
    removeSession,
    setSessionModel,
    setSessionWebEnabled,
  };
}
