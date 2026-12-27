import { renderHook, waitFor } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

const mocks = vi.hoisted(() => ({
  getChatSession: vi.fn(),
}));

vi.mock("@/ui/domains/chat/chat-client", () => ({
  getChatSession: mocks.getChatSession,
}));

import { GatewayRequestError } from "@/ui/lib/gateway-client";

import type { ChatSessionModel } from "@/generated/gateway-response-contracts";
import { useChatTabRestore } from "./use-chat-tab-restore";

const SESSION: ChatSessionModel = {
  session_id: "chat_a",
  title: "会话 A",
  model: "deepseek-flash",
  web_enabled: false,
  created_at: "2026-11-07T00:00:00+00:00",
  updated_at: "2026-11-07T00:00:00+00:00",
  has_active_turn: false,
};

describe("useChatTabRestore", () => {
  it("fetches metadata for a restored tab that is outside the loaded page", async () => {
    mocks.getChatSession.mockResolvedValue(SESSION);
    const onFound = vi.fn();
    const onMissing = vi.fn();

    renderHook(() =>
      useChatTabRestore({
        restoredSessionIds: ["chat_a"],
        loadedSessions: [],
        enabled: true,
        onFound,
        onMissing,
      }),
    );

    await waitFor(() => expect(onFound).toHaveBeenCalledWith(SESSION));
    expect(onMissing).not.toHaveBeenCalled();
  });

  it("removes a tab only on an authoritative 404", async () => {
    mocks.getChatSession.mockRejectedValue(new GatewayRequestError("gone", { status: 404, kind: "not_found" }));
    const onFound = vi.fn();
    const onMissing = vi.fn();

    renderHook(() =>
      useChatTabRestore({
        restoredSessionIds: ["chat_a"],
        loadedSessions: [],
        enabled: true,
        onFound,
        onMissing,
      }),
    );

    await waitFor(() => expect(onMissing).toHaveBeenCalledWith("chat_a"));
    expect(onFound).not.toHaveBeenCalled();
  });

  it("keeps the tab when the lookup fails for a non-authoritative reason", async () => {
    mocks.getChatSession.mockRejectedValue(new Error("network"));
    const onFound = vi.fn();
    const onMissing = vi.fn();

    renderHook(() =>
      useChatTabRestore({
        restoredSessionIds: ["chat_a"],
        loadedSessions: [],
        enabled: true,
        onFound,
        onMissing,
      }),
    );

    await waitFor(() => expect(mocks.getChatSession).toHaveBeenCalled());
    expect(onFound).not.toHaveBeenCalled();
    expect(onMissing).not.toHaveBeenCalled();
  });
});
