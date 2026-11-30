/** 溢出恢复与 live 基线：从 use-chat-session.test.tsx 拆出，守住行数预算。 */

import { act, renderHook, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import type { ChatMessagesResponse, ChatSseLine } from "./chat-client";
import { useChatSession } from "./use-chat-session";

const clientMocks = vi.hoisted(() => ({
  listChatSessions: vi.fn(),
  createChatSession: vi.fn(),
  patchChatSession: vi.fn(),
  deleteChatSession: vi.fn(),
  fetchChatMessages: vi.fn(),
  stopChatTurn: vi.fn(),
  openChatMessageStream: vi.fn(),
  openChatReplayStream: vi.fn(),
  retryChatTurn: vi.fn(),
  editChatTurn: vi.fn(),
}));

vi.mock("./chat-client", async (importOriginal) => {
  const original = await importOriginal<typeof import("./chat-client")>();
  return { ...original, ...clientMocks };
});

const SESSION = {
  session_id: "chat_a",
  title: "会话 A",
  model: "deepseek-flash",
  web_enabled: false,
  created_at: "2026-11-07T00:00:00+00:00",
  updated_at: "2026-11-07T00:00:03+00:00",
};

function projection(overrides: Partial<ChatMessagesResponse> = {}): ChatMessagesResponse {
  return { items: [], referenced_reports: {}, retryable_turn_id: null, ...overrides };
}

function line(event: ChatSseLine["event"], seq: number | null = null): ChatSseLine {
  return { seq, event };
}

function liveProjection(text: string, revision: number): ChatMessagesResponse {
  return projection({
    items: [
      {
        kind: "generating",
        seq: 4,
        turn_id: "t-live",
        model: "deepseek-flash",
        text,
        thinking: "",
        text_revision: revision,
        thinking_revision: 0,
      },
    ],
  });
}

describe("useChatSession recovery", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    clientMocks.listChatSessions.mockResolvedValue({ items: [SESSION], total: 1 });
    clientMocks.fetchChatMessages.mockResolvedValue(projection());
    clientMocks.stopChatTurn.mockResolvedValue(undefined);
    clientMocks.retryChatTurn.mockResolvedValue(null);
    clientMocks.editChatTurn.mockResolvedValue(null);
  });

  it("re-subscribes after a stream overflow instead of stalling", async () => {
    const replayCalls: Array<{
      afterSeq: number;
      onEvent: (line: ChatSseLine) => void;
      resolve: (value: number | null) => void;
    }> = [];
    clientMocks.fetchChatMessages.mockResolvedValue(liveProjection("", 0));
    clientMocks.openChatReplayStream.mockImplementation(
      async (_sessionId: string, afterSeq: number, onEvent: (line: ChatSseLine) => void) =>
        new Promise<number | null>((resolve) => {
          replayCalls.push({ afterSeq, onEvent, resolve });
        }),
    );

    const { result, unmount } = renderHook(() => useChatSession(true));
    await waitFor(() => expect(replayCalls).toHaveLength(1));
    const first = replayCalls[0];
    if (first === undefined) throw new Error("replay stream was not opened");
    expect(first.afterSeq).toBe(4);

    act(() => {
      first.onEvent(
        line({
          type: "error",
          code: "stream_overflow",
          message: "连接积压",
          recoverable: true,
        }),
      );
      first.resolve(4);
    });

    await waitFor(() => expect(replayCalls).toHaveLength(2));
    const second = replayCalls[1];
    if (second === undefined) throw new Error("replay stream was not re-opened");
    expect(second.afterSeq).toBe(4);
    expect(result.current.streamStatus).toBe("reconnecting");
    unmount();
  });

  it("restores the live baseline after an overflow and clears the notice", async () => {
    const replayCalls: Array<{
      afterSeq: number;
      onEvent: (line: ChatSseLine) => void;
      resolve: (value: number | null) => void;
    }> = [];
    clientMocks.fetchChatMessages
      .mockResolvedValueOnce(liveProjection("", 0))
      .mockResolvedValueOnce(liveProjection("恢复的正文", 7));
    clientMocks.openChatReplayStream.mockImplementation(
      async (_sessionId: string, afterSeq: number, onEvent: (line: ChatSseLine) => void) =>
        new Promise<number | null>((resolve) => {
          replayCalls.push({ afterSeq, onEvent, resolve });
        }),
    );

    const { result, unmount } = renderHook(() => useChatSession(true));
    await waitFor(() => expect(replayCalls).toHaveLength(1));
    const first = replayCalls[0];
    if (first === undefined) throw new Error("replay stream was not opened");

    act(() => {
      first.onEvent(line({ type: "text_delta", text: "部分", revision: 3 }));
      first.onEvent(
        line({
          type: "error",
          code: "stream_overflow",
          message: "连接积压，正在从日志续传。",
          recoverable: true,
        }),
      );
      first.resolve(4);
    });
    expect(result.current.streaming?.text).toBe("部分");
    expect(result.current.streamNotice).toBe("连接积压，正在从日志续传。");

    // 退避后重拉投影：基线 rev 7 替换 rev 3 的草稿，并清掉可恢复提示。
    await waitFor(() => expect(result.current.streaming?.text).toBe("恢复的正文"), {
      timeout: 2000,
    });
    expect(result.current.streaming?.textRevision).toBe(7);
    expect(result.current.streamNotice).toBeNull();
    await waitFor(() => expect(replayCalls).toHaveLength(2));
    expect(replayCalls[1]?.afterSeq).toBe(4);
    unmount();
  });
});
