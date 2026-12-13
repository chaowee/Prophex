import { useCallback, useMemo, useState, type ReactNode } from "react";

import type { ErrorFact } from "@/ui/lib/gateway-client";

import {
  NotificationApiContext,
  NotificationStateContext,
  type NotificationApi,
  type NotificationItem,
  type NotificationOptions,
  type NotificationScope,
  type NotificationState,
  type NotificationTone,
} from "./notification-contract";

const MAX_VISIBLE = 3;
const SUCCESS_DURATION_MS = 4_000;

let nextNotificationId = 0;

function newId() {
  nextNotificationId += 1;
  return `notification-${nextNotificationId}`;
}

function trimToVisible(items: NotificationItem[]) {
  if (items.length <= MAX_VISIBLE) return items;
  const next = [...items];
  while (next.length > MAX_VISIBLE) {
    // 最新一条永远保留：否则错误堆满时，刚发生的成功动作会被立刻丢掉。
    const newestIndex = next.length - 1;
    const oldestSuccess = next.findIndex((item, index) => index !== newestIndex && item.tone === "success");
    next.splice(oldestSuccess >= 0 ? oldestSuccess : 0, 1);
  }
  return next;
}

export function NotificationProvider({ children }: { children: ReactNode }) {
  const [state, setState] = useState<NotificationState>({ items: [], announcement: null });

  const push = useCallback((tone: NotificationTone, message: string | ErrorFact, options?: NotificationOptions) => {
    setState((current) => {
      const key = options?.key;
      const scope = options?.scope ?? "global";
      const existingIndex = key ? current.items.findIndex((item) => item.key === key && item.scope === scope) : -1;

      if (existingIndex >= 0) {
        const existing = current.items[existingIndex];
        if (!existing) return current;
        const updated: NotificationItem = {
          ...existing,
          message,
          title: options?.title,
          tone,
          revision: (existing.revision ?? 0) + 1,
          dismissAfterMs: tone === "success" ? (options?.dismissAfterMs ?? SUCCESS_DURATION_MS) : null,
        };
        const items = [...current.items];
        items[existingIndex] = updated;
        return {
          items,
          announcement: { id: updated.id, tone: updated.tone, message: updated.message },
        };
      }

      const item: NotificationItem = {
        id: newId(),
        key,
        scope,
        tone,
        message,
        title: options?.title,
        createdAt: Date.now(),
        dismissAfterMs: tone === "success" ? (options?.dismissAfterMs ?? SUCCESS_DURATION_MS) : null,
      };
      const items = trimToVisible([...current.items, item]);
      return {
        items,
        announcement: items.some((entry) => entry.id === item.id)
          ? { id: item.id, tone: item.tone, message: item.message }
          : current.announcement,
      };
    });
  }, []);

  const dismiss = useCallback((id: string) => {
    setState((current) => ({
      items: current.items.filter((item) => item.id !== id),
      announcement: current.announcement?.id === id ? null : current.announcement,
    }));
  }, []);

  const dismissByKey = useCallback((key: string) => {
    setState((current) => {
      const items = current.items.filter((item) => item.key !== key);
      return {
        items,
        announcement:
          current.announcement && !items.some((item) => item.id === current.announcement?.id)
            ? null
            : current.announcement,
      };
    });
  }, []);

  const dismissByScope = useCallback((scope: NotificationScope) => {
    setState((current) => {
      const items = current.items.filter((item) => item.scope !== scope);
      return {
        items,
        announcement:
          current.announcement && !items.some((item) => item.id === current.announcement?.id)
            ? null
            : current.announcement,
      };
    });
  }, []);

  const api = useMemo<NotificationApi>(
    () => ({
      success: (message, options) => push("success", message, options),
      error: (message, options) => push("error", message, options),
      dismiss,
      dismissByKey,
      dismissByScope,
    }),
    [dismiss, dismissByKey, dismissByScope, push],
  );

  return (
    <NotificationApiContext.Provider value={api}>
      <NotificationStateContext.Provider value={state}>{children}</NotificationStateContext.Provider>
    </NotificationApiContext.Provider>
  );
}
