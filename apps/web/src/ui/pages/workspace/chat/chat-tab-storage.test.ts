import { describe, expect, it } from "vitest";

import { applyUiPreferencesSnapshot, resetUiPreferencesStore } from "@/ui/lib/ui-preferences-store";
import { loadChatTabs, saveChatTabs } from "./chat-tab-storage";

describe("chat tab storage", () => {
  it("round-trips the working set and the active tab", () => {
    saveChatTabs(
      [
        { id: "chat_a", kind: "session" },
        { id: "chat_draft", kind: "draft" },
      ],
      "chat_draft",
    );

    expect(loadChatTabs()).toEqual({
      version: 1,
      tabs: [
        { id: "chat_a", kind: "session" },
        { id: "chat_draft", kind: "draft" },
      ],
      activeId: "chat_draft",
    });
  });

  it("keeps an intentionally empty working set distinct from 'never saved'", () => {
    saveChatTabs([], null);

    expect(loadChatTabs()).toEqual({ version: 1, tabs: [], activeId: null });
  });

  it("falls back to null on corrupt or foreign payloads", () => {
    applyUiPreferencesSnapshot({ chat_tabs: "{not json" });
    expect(loadChatTabs()).toBeNull();

    applyUiPreferencesSnapshot({ chat_tabs: { version: 999, tabs: [] } });
    expect(loadChatTabs()).toBeNull();

    applyUiPreferencesSnapshot({ chat_tabs: { version: 1, tabs: "nope" } });
    expect(loadChatTabs()).toBeNull();
  });

  it("drops invalid and duplicate entries instead of failing the whole restore", () => {
    applyUiPreferencesSnapshot({
      chat_tabs: {
        version: 1,
        tabs: [
          { id: "chat_a", kind: "session" },
          { id: "chat_a", kind: "session" },
          { id: "", kind: "session" },
          { id: "chat_b", kind: "other" },
          { id: "chat_c", kind: "draft" },
          null,
        ],
        activeId: "chat_c",
      },
    });

    expect(loadChatTabs()).toEqual({
      version: 1,
      tabs: [
        { id: "chat_a", kind: "session" },
        { id: "chat_c", kind: "draft" },
      ],
      activeId: "chat_c",
    });
  });

  it("treats an active id that is not in the working set as no active tab", () => {
    applyUiPreferencesSnapshot({
      chat_tabs: {
        version: 1,
        tabs: [{ id: "chat_a", kind: "session" }],
        activeId: "chat_missing",
      },
    });

    expect(loadChatTabs()?.activeId).toBeNull();
  });

  it("persists draft model and webEnabled and protects user-initiated writes while preferences load", () => {
    resetUiPreferencesStore();
    saveChatTabs(
      [{ id: "chat_draft_cfg", kind: "draft", model: "deepseek-v4-pro", webEnabled: true }],
      "chat_draft_cfg",
      { userInitiated: true },
    );

    // 偏好快照稍后到达时，用户已主动修改过的脏页签工作集不会被旧服务器快照冲掉。
    applyUiPreferencesSnapshot({
      chat_tabs: { version: 1, tabs: [{ id: "chat_old", kind: "session" }], activeId: "chat_old" },
    });

    expect(loadChatTabs()).toEqual({
      version: 1,
      tabs: [{ id: "chat_draft_cfg", kind: "draft", model: "deepseek-v4-pro", webEnabled: true }],
      activeId: "chat_draft_cfg",
    });
    resetUiPreferencesStore();
  });
});
