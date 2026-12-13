import { createContext, useContext } from "react";

import type { ErrorFact } from "@/ui/lib/gateway-client";

export type NotificationTone = "success" | "error";
export type NotificationScope = "global" | "workspace" | "research" | "settings";

export type NotificationOptions = {
  /** 同一个 key 的提示互相替换，不叠加。 */
  key?: string;
  /** 换交易对时只清 workspace 作用域的提示。 */
  scope?: NotificationScope;
  /** 只作用于成功提示；默认 4000ms。错误始终常驻。 */
  dismissAfterMs?: number;
  /** 悬停完整提示（用于过长文件路径中间省略时保留原文）。 */
  title?: string;
};

export type NotificationItem = {
  id: string;
  key?: string;
  scope: NotificationScope;
  tone: NotificationTone;
  /** zh 词典键或错误事实：视口渲染时按当前界面语言组装，语言切换后通知跟着换面。 */
  message: string | ErrorFact;
  title?: string;
  createdAt: number;
  revision?: number;
  dismissAfterMs: number | null;
};

type NotificationAnnouncement = {
  id: string;
  tone: NotificationTone;
  message: string | ErrorFact;
};

export type NotificationApi = {
  success: (message: string | ErrorFact, options?: NotificationOptions) => void;
  error: (message: string | ErrorFact, options?: NotificationOptions) => void;
  dismiss: (id: string) => void;
  dismissByKey: (key: string) => void;
  dismissByScope: (scope: NotificationScope) => void;
};

export type NotificationState = {
  items: NotificationItem[];
  announcement: NotificationAnnouncement | null;
};

export const NotificationApiContext = createContext<NotificationApi | null>(null);
export const NotificationStateContext = createContext<NotificationState | null>(null);

export function useNotify(): NotificationApi {
  const api = useContext(NotificationApiContext);
  if (!api) throw new Error("useNotify must be used inside NotificationProvider");
  return api;
}

export function useOptionalNotify(): NotificationApi | null {
  return useContext(NotificationApiContext);
}

export function useNotificationState(): NotificationState {
  const state = useContext(NotificationStateContext);
  if (!state) throw new Error("useNotificationState must be used inside NotificationProvider");
  return state;
}
