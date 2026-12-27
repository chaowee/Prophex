import { useEffect, useRef } from "react";

import { GatewayRequestError } from "@/ui/lib/gateway-client";

import { getChatSession } from "@/ui/domains/chat/chat-client";
import type { ChatSessionModel } from "@/generated/gateway-response-contracts";

/**
 * 校验恢复页签里不在当前分页中的会话。
 *
 * - 200：把标题/model/web 交给页签层做展示回退，不插入分页数组；
 * - 404：服务端已删除，移除页签并持久化；
 * - 其他失败：保留页签——网络抖动不是删除结论。
 */
export function useChatTabRestore({
  restoredSessionIds,
  loadedSessions,
  enabled,
  onFound,
  onMissing,
}: {
  restoredSessionIds: readonly string[];
  loadedSessions: readonly ChatSessionModel[];
  enabled: boolean;
  onFound: (session: ChatSessionModel) => void;
  onMissing: (sessionId: string) => void;
}): void {
  const attemptedRef = useRef(new Set<string>());

  useEffect(() => {
    if (!enabled || restoredSessionIds.length === 0) return;
    const loaded = new Set(loadedSessions.map((session) => session.session_id));
    const pending = restoredSessionIds.filter(
      (sessionId) => !loaded.has(sessionId) && !attemptedRef.current.has(sessionId),
    );
    if (pending.length === 0) return;
    pending.forEach((sessionId) => attemptedRef.current.add(sessionId));

    let cancelled = false;
    void Promise.allSettled(
      pending.map(async (sessionId) => {
        try {
          const session = await getChatSession(sessionId);
          if (!cancelled) onFound(session);
        } catch (error) {
          if (!cancelled && error instanceof GatewayRequestError && error.status === 404) {
            onMissing(sessionId);
          }
        }
      }),
    );
    return () => {
      cancelled = true;
    };
  }, [enabled, loadedSessions, onFound, onMissing, restoredSessionIds]);
}
