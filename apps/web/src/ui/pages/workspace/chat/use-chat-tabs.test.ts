import { act, renderHook } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import { applyUiPreferencesSnapshot } from "@/ui/lib/ui-preferences-store";
import { CHAT_SESSION_ID_PATTERN, createDraftSessionId } from "./chat-session-id";
import type { ChatSessionModel } from "@/generated/gateway-response-contracts";
import { loadChatTabs, saveChatTabs } from "./chat-tab-storage";
import { useChatTabs } from "./use-chat-tabs";

const SESSION = (sessionId: string, title: string): ChatSessionModel => ({
  session_id: sessionId,
  title,
  model: "deepseek-flash",
  web_enabled: false,
  created_at: "2026-11-07T00:00:00+00:00",
  updated_at: "2026-11-07T00:00:00+00:00",
  has_active_turn: false,
});

const SESSIONS = [SESSION("chat_a", "会话 A"), SESSION("chat_b", "会话 B"), SESSION("chat_c", "会话 C")];

describe("useChatTabs", () => {
  it("opens the most recent session once and keeps the order stable", () => {
    const { result, rerender } = renderHook(({ sessions }) => useChatTabs(sessions), {
      initialProps: { sessions: SESSIONS },
    });

    act(() => result.current.initialize(SESSIONS, { complete: true }));
    expect(result.current.openSessionIds).toEqual(["chat_a"]);
    expect(result.current.activeSessionId).toBe("chat_a");

    act(() => result.current.openSession("chat_c"));
    expect(result.current.openSessionIds).toEqual(["chat_a", "chat_c"]);
    expect(result.current.tabs.map((tab) => tab.title)).toEqual(["会话 A", "会话 C"]);

    // 列表按 updated_at 重排也不改变工作集顺序。
    rerender({ sessions: [SESSIONS[2]!, SESSIONS[0]!, SESSIONS[1]!] });
    expect(result.current.openSessionIds).toEqual(["chat_a", "chat_c"]);
  });

  it("opens one local draft when the list is empty, with a server-format future ID", () => {
    const { result } = renderHook(() => useChatTabs([]));
    act(() => result.current.initialize([], { complete: true }));

    expect(result.current.tabs).toHaveLength(1);
    const draft = result.current.tabs[0]!;
    expect(draft.kind).toBe("draft");
    expect(draft.title).toBe("新会话");
    expect(draft.id).toMatch(CHAT_SESSION_ID_PATTERN);
    expect(result.current.activeTabId).toBe(draft.id);
    expect(result.current.activeSessionId).toBeNull();
    expect(result.current.openSessionIds).toEqual([]);
  });

  it("reuses the existing draft instead of opening a second one", () => {
    const { result } = renderHook(() => useChatTabs([]));
    let firstId = "";
    act(() => {
      firstId = result.current.openDraft();
    });
    act(() => {
      result.current.openSession("chat_a");
    });
    let secondId = "";
    act(() => {
      secondId = result.current.openDraft();
    });

    expect(secondId).toBe(firstId);
    expect(result.current.tabs.filter((tab) => tab.kind === "draft")).toHaveLength(1);
    expect(result.current.activeTabId).toBe(firstId);
  });

  it("promotes a draft in place and demotes it back when the rollback succeeds", () => {
    const { result } = renderHook(() => useChatTabs(SESSIONS));
    act(() => result.current.initialize(SESSIONS, { complete: true }));
    let draftId = "";
    act(() => {
      draftId = result.current.openDraft();
    });
    expect(result.current.activeTabId).toBe(draftId);

    act(() => result.current.promoteDraft(draftId));
    expect(result.current.tabs.map((tab) => tab.id)).toEqual(["chat_a", draftId]);
    expect(result.current.tabs[1]?.kind).toBe("session");
    expect(result.current.activeSessionId).toBe(draftId);
    expect(result.current.openSessionIds).toContain(draftId);

    act(() => result.current.demoteDraft(draftId));
    expect(result.current.tabs[1]?.kind).toBe("draft");
    expect(result.current.activeSessionId).toBeNull();
    expect(result.current.openSessionIds).not.toContain(draftId);
  });

  it("closes the active tab to its right neighbour, else the left", () => {
    const { result } = renderHook(() => useChatTabs(SESSIONS));
    act(() => result.current.initialize(SESSIONS, { complete: true }));
    act(() => result.current.openSession("chat_b"));
    act(() => result.current.openSession("chat_c"));
    expect(result.current.openSessionIds).toEqual(["chat_a", "chat_b", "chat_c"]);

    act(() => result.current.close("chat_b"));
    expect(result.current.activeSessionId).toBe("chat_c");

    act(() => result.current.close("chat_c"));
    expect(result.current.activeSessionId).toBe("chat_a");

    act(() => result.current.close("chat_a"));
    expect(result.current.openSessionIds).toEqual([]);
    expect(result.current.activeSessionId).toBeNull();
  });

  it("keeps a closed-everything working set empty; the panel supplies the draft invariant", () => {
    const { result } = renderHook(() => useChatTabs(SESSIONS));
    act(() => result.current.initialize(SESSIONS, { complete: true }));
    act(() => result.current.close("chat_a"));

    act(() => result.current.initialize(SESSIONS, { complete: true }));
    expect(result.current.openSessionIds).toEqual([]);
    expect(result.current.activeSessionId).toBeNull();
  });

  it("drops a vanished session tab but keeps the draft tab", () => {
    const { result } = renderHook(() => useChatTabs(SESSIONS));
    act(() => result.current.initialize(SESSIONS, { complete: true }));
    act(() => result.current.openSession("chat_b"));
    act(() => result.current.openDraft());

    act(() => result.current.reconcile([SESSION("chat_a", "会话 A"), SESSION("chat_c", "会话 C")], { complete: true }));

    expect(result.current.openSessionIds).toEqual(["chat_a"]);
    expect(result.current.tabs.filter((tab) => tab.kind === "draft")).toHaveLength(1);
    expect(result.current.activeTab?.kind).toBe("draft");
  });

  it("uses the latest title for the tab without reordering it", () => {
    const { result, rerender } = renderHook(({ sessions }) => useChatTabs(sessions), {
      initialProps: { sessions: SESSIONS },
    });
    act(() => result.current.initialize(SESSIONS, { complete: true }));

    rerender({ sessions: [SESSION("chat_a", "改名后的会话"), ...SESSIONS.slice(1)] });
    expect(result.current.tabs[0]?.title).toBe("改名后的会话");
  });

  it("restores the persisted working set and active tab", () => {
    const draftId = createDraftSessionId();
    saveChatTabs(
      [
        { id: "chat_b", kind: "session" },
        { id: draftId, kind: "draft" },
      ],
      draftId,
    );

    const { result } = renderHook(() => useChatTabs(SESSIONS));
    act(() => result.current.initialize(SESSIONS, { complete: true }));

    expect(result.current.tabs.map((tab) => tab.id)).toEqual(["chat_b", draftId]);
    expect(result.current.activeTabId).toBe(draftId);
    expect(result.current.openSessionIds).toEqual(["chat_b"]);
  });

  it("keeps a restored session when only the first page is loaded", () => {
    const draftId = createDraftSessionId();
    saveChatTabs(
      [
        { id: "chat_missing", kind: "session" },
        { id: draftId, kind: "draft" },
      ],
      "chat_missing",
    );

    const { result } = renderHook(() => useChatTabs(SESSIONS));
    act(() => result.current.initialize(SESSIONS, { complete: false }));

    expect(result.current.tabs.map((tab) => tab.id)).toEqual(["chat_missing", draftId]);
    expect(result.current.activeTabId).toBe("chat_missing");
    expect(result.current.restoredSessionIds).toEqual(["chat_missing"]);
  });

  it("does not prune on a partial list, but prunes once the list is complete", () => {
    const { result } = renderHook(() => useChatTabs(SESSIONS));
    act(() => result.current.initialize(SESSIONS, { complete: false }));
    act(() => result.current.openSession("chat_missing"));
    const partial = [SESSION("chat_a", "会话 A")];

    act(() => result.current.reconcile(partial, { complete: false }));
    expect(result.current.openSessionIds).toEqual(["chat_a", "chat_missing"]);

    act(() => result.current.reconcile(partial, { complete: true }));
    expect(result.current.openSessionIds).toEqual(["chat_a"]);
  });

  it("drops a persisted session that no longer exists but keeps the draft", () => {
    const draftId = createDraftSessionId();
    saveChatTabs(
      [
        { id: "chat_missing", kind: "session" },
        { id: draftId, kind: "draft" },
      ],
      "chat_missing",
    );

    const { result } = renderHook(() => useChatTabs(SESSIONS));
    act(() => result.current.initialize(SESSIONS, { complete: true }));

    expect(result.current.tabs.map((tab) => tab.id)).toEqual([draftId]);
    expect(result.current.activeTabId).toBe(draftId);
    expect(result.current.openSessionIds).toEqual([]);
  });

  it("restores an empty working set instead of reopening the newest session", () => {
    const first = renderHook(() => useChatTabs(SESSIONS));
    act(() => first.result.current.initialize(SESSIONS, { complete: true }));
    act(() => first.result.current.close("chat_a"));
    first.unmount();

    expect(loadChatTabs()).toEqual({ version: 1, tabs: [], activeId: null });

    const second = renderHook(() => useChatTabs(SESSIONS));
    act(() => second.result.current.initialize(SESSIONS, { complete: true }));
    expect(second.result.current.tabs).toEqual([]);
    expect(second.result.current.activeTabId).toBeNull();
  });

  it("keeps an empty draft tab across a remount without creating a server session", () => {
    const first = renderHook(() => useChatTabs([]));
    act(() => first.result.current.initialize([], { complete: true }));
    const draftId = first.result.current.activeTabId;
    expect(draftId).not.toBeNull();
    first.unmount();

    const second = renderHook(() => useChatTabs([]));
    act(() => second.result.current.initialize([], { complete: true }));

    expect(second.result.current.activeTabId).toBe(draftId);
    expect(second.result.current.activeTab?.kind).toBe("draft");
    expect(second.result.current.openSessionIds).toEqual([]);
  });

  it("writes the working set on open, activate, promote and close", () => {
    const { result } = renderHook(() => useChatTabs(SESSIONS));
    act(() => result.current.initialize(SESSIONS, { complete: true }));
    expect(loadChatTabs()).toMatchObject({ tabs: [{ id: "chat_a", kind: "session" }], activeId: "chat_a" });

    act(() => result.current.openSession("chat_b"));
    expect(loadChatTabs()).toMatchObject({
      tabs: [
        { id: "chat_a", kind: "session" },
        { id: "chat_b", kind: "session" },
      ],
      activeId: "chat_b",
    });

    act(() => result.current.activate("chat_a"));
    expect(loadChatTabs()?.activeId).toBe("chat_a");

    let draftId = "";
    act(() => {
      draftId = result.current.openDraft();
    });
    expect(loadChatTabs()?.tabs.find((tab) => tab.id === draftId)).toEqual({ id: draftId, kind: "draft" });

    act(() => result.current.promoteDraft(draftId));
    expect(loadChatTabs()?.tabs.find((tab) => tab.id === draftId)).toEqual({ id: draftId, kind: "session" });

    act(() => result.current.close("chat_b"));
    expect(loadChatTabs()?.tabs.map((tab) => tab.id)).toEqual(["chat_a", draftId]);
  });

  it("falls back to the newest session when the stored payload is unusable", () => {
    applyUiPreferencesSnapshot({ chat_tabs: "{not json" });

    const { result } = renderHook(() => useChatTabs(SESSIONS));
    act(() => result.current.initialize(SESSIONS, { complete: true }));

    expect(result.current.openSessionIds).toEqual(["chat_a"]);
    expect(result.current.activeSessionId).toBe("chat_a");
  });
});
