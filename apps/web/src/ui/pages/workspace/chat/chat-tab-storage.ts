/**
 * 会话页签工作集的持久化。
 *
 * 服务端只存"发过消息的会话"：新建会话是纯本地草稿，关闭页签也只移出工作集。
 * 重启后前端需要恢复"我开着哪几个页签/停在哪一页"。工作集存在网关的界面偏好里，
 * 与业务库一起备份；`prophex:chat-tabs` 只作为旧版本迁移来源。
 *
 * 这里只存工作集本身（id + kind）与当前激活页签，不存消息、标题或草稿正文：
 * - 草稿页签没有服务端行，但它的**存在**必须跨重启保留；
 * - 会话页签恢复时先保留，等列表完整或单会话校验确认已删除才退场；
 * - 标题永远从服务端取，避免本地副本与改名后的真值分叉。
 */

import { writeUiPreference } from "@/ui/lib/ui-preferences";
import { readUiPreferenceRaw, useUiPreference } from "@/ui/lib/ui-preferences-store";

const CHAT_TABS_STORAGE_VERSION = 1;

export type StoredChatTab = {
  id: string;
  kind: "session" | "draft";
  model?: string | null;
  webEnabled?: boolean;
};

export type StoredChatTabs = {
  version: number;
  tabs: StoredChatTab[];
  activeId: string | null;
};

function isStoredTab(value: unknown): value is Record<string, unknown> & { id: string; kind: "session" | "draft" } {
  if (typeof value !== "object" || value === null) return false;
  const record = value as Record<string, unknown>;
  return (
    typeof record.id === "string" && record.id.length > 0 && (record.kind === "session" || record.kind === "draft")
  );
}

function parseChatTabs(value: unknown): StoredChatTabs | null {
  if (typeof value !== "object" || value === null) return null;
  const record = value as Record<string, unknown>;
  if (record.version !== CHAT_TABS_STORAGE_VERSION || !Array.isArray(record.tabs)) return null;

  const seen = new Set<string>();
  const tabs: StoredChatTab[] = [];
  for (const item of record.tabs) {
    if (!isStoredTab(item) || seen.has(item.id)) continue;
    seen.add(item.id);
    const entry: StoredChatTab = { id: item.id, kind: item.kind };
    if (item.kind === "draft") {
      if (typeof item.model === "string" && item.model.trim().length > 0) {
        entry.model = item.model.trim();
      }
      if (item.webEnabled === true) {
        entry.webEnabled = true;
      }
    }
    tabs.push(entry);
  }
  const activeId = typeof record.activeId === "string" && seen.has(record.activeId) ? record.activeId : null;
  return { version: CHAT_TABS_STORAGE_VERSION, tabs, activeId };
}

/** 读工作集：从网关界面偏好快照读取；缺失或损坏返回 null。 */
export function loadChatTabs(): StoredChatTabs | null {
  const cached = readUiPreferenceRaw("chat_tabs");
  return cached !== undefined ? parseChatTabs(cached) : null;
}

/** 响应式订阅会话页签工作集（跨标签页经 BroadcastChannel 同步）。 */
export function useStoredChatTabs(): StoredChatTabs | null {
  return useUiPreference("chat_tabs", (raw) => (raw !== undefined ? parseChatTabs(raw) : null));
}

/** 写工作集；空数组也要写——"用户把页签都关了"与"从没打开过"是两种不同的意图。 */
export function saveChatTabs(
  tabs: readonly StoredChatTab[],
  activeId: string | null,
  options?: { userInitiated?: boolean },
): void {
  writeUiPreference(
    "chat_tabs",
    {
      version: CHAT_TABS_STORAGE_VERSION,
      tabs: tabs.map((tab) => {
        const entry: StoredChatTab = { id: tab.id, kind: tab.kind };
        if (tab.kind === "draft") {
          if (typeof tab.model === "string" && tab.model.trim().length > 0) {
            entry.model = tab.model.trim();
          }
          if (tab.webEnabled === true) {
            entry.webEnabled = true;
          }
        }
        return entry;
      }),
      activeId,
    },
    options,
  );
}
