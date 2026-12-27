import { act, renderHook, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { formatErrorFact, type ErrorFact } from "@/ui/lib/gateway-client";
import { ChatAttachmentUploadError } from "@/ui/domains/chat/chat-attachment-client";
import type { ChatSseLine } from "@/ui/domains/chat/chat-types";
import type { ChatMessagesResponse } from "@/generated/gateway-response-contracts";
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

vi.mock("@/ui/domains/chat/chat-client", async (importOriginal) => {
  const original = await importOriginal<typeof import("@/ui/domains/chat/chat-client")>();
  return { ...original, ...clientMocks };
});

const SESSION_A = {
  session_id: "chat_a",
  title: "会话 A",
  model: "deepseek-flash",
  web_enabled: false,
  created_at: "2026-11-07T00:00:00+00:00",
  updated_at: "2026-11-07T00:00:03+00:00",
};
const SESSION_B = {
  ...SESSION_A,
  session_id: "chat_b",
  title: "会话 B",
  updated_at: "2026-11-07T00:00:02+00:00",
};
const SESSION_C = {
  ...SESSION_A,
  session_id: "chat_c",
  title: "会话 C",
  updated_at: "2026-11-07T00:00:01+00:00",
};

function projection(overrides: Partial<ChatMessagesResponse> = {}): ChatMessagesResponse {
  return { items: [], referenced_reports: {}, retryable_turn_id: null, context: null, ...overrides };
}

function line(event: ChatSseLine["event"], seq: number | null = null): ChatSseLine {
  return { seq, event };
}

describe("useChatSession", () => {
  beforeEach(() => {
    vi.resetAllMocks();
    window.localStorage.clear();
    clientMocks.listChatSessions.mockResolvedValue({
      items: [SESSION_A, SESSION_B],
      total: 2,
    });
    clientMocks.fetchChatMessages.mockImplementation(async (sessionId: string) =>
      sessionId === "chat_b"
        ? projection({
            items: [
              {
                kind: "user",
                seq: 1,
                message_id: "ub",
                content: "B 的问题",
                referenced_report_ids: [],
                turn_id: "",
                attachments: [],
                edited: false,
              },
            ],
          })
        : projection(),
    );
    clientMocks.stopChatTurn.mockResolvedValue(undefined);
    clientMocks.retryChatTurn.mockResolvedValue(null);
    clientMocks.editChatTurn.mockResolvedValue(null);
  });

  it("loads the active session and does not leave loading stuck when a turn is generating", async () => {
    let replaySignal: AbortSignal | undefined;
    clientMocks.fetchChatMessages.mockResolvedValue(
      projection({
        items: [
          {
            kind: "generating",
            seq: 4,
            turn_id: "t-live",
            model: "deepseek-flash",
            text: "",
            thinking: "",
            text_revision: 0,
            thinking_revision: 0,
          },
        ],
      }),
    );
    clientMocks.openChatReplayStream.mockImplementation(
      async (_sessionId: string, _afterSeq: number, _onEvent: unknown, signal?: AbortSignal) => {
        replaySignal = signal;
        return new Promise<number | null>(() => {});
      },
    );

    const { result, unmount } = renderHook(() => useChatSession(true));

    await waitFor(() => expect(result.current.activeSessionId).toBe("chat_a"));
    // 流状态与 replay 订阅在会话激活后的 effect 链里才落位：负载下同步断言会读到中间态
    // （idle），这里逐项等到位——断言本身不变，只把"何时断言"交给 waitFor。
    await waitFor(() => expect(result.current.isLoadingMessages).toBe(false));
    await waitFor(() => expect(result.current.isLoadingSessions).toBe(false));
    await waitFor(() => expect(result.current.streamStatus).toBe("reconnecting"));
    await waitFor(() =>
      expect(clientMocks.openChatReplayStream).toHaveBeenCalledWith(
        "chat_a",
        4,
        expect.any(Function),
        expect.any(AbortSignal),
      ),
    );

    unmount();
    expect(replaySignal?.aborted).toBe(true);
  });

  it("resolves send on turn_start and finalizes on turn_end without waiting for the stream to close", async () => {
    let onEvent: (line: ChatSseLine) => void = () => {};
    let streamSignal: AbortSignal | undefined;
    const pending = new Promise<number | null>(() => {});
    clientMocks.openChatMessageStream.mockImplementation(
      async (_sessionId: string, _body: unknown, callback: (line: ChatSseLine) => void, signal?: AbortSignal) => {
        onEvent = callback;
        streamSignal = signal;
        return pending;
      },
    );
    clientMocks.fetchChatMessages.mockResolvedValueOnce(projection()).mockResolvedValue(
      projection({
        items: [
          {
            kind: "user",
            seq: 1,
            message_id: "u1",
            content: "你好",
            referenced_report_ids: [],
            turn_id: "",
            attachments: [],
            edited: false,
          },
          {
            kind: "assistant",
            seq: 3,
            message_id: "a1",
            turn_id: "t1",
            text: "最终回答",
            thinking: null,
            tool_trace: [],
            finish_reason: "stop",
            partial: false,
          },
        ],
      }),
    );

    const { result } = renderHook(() => useChatSession(true));
    await waitFor(() => expect(result.current.activeSessionId).toBe("chat_a"));

    let sending: Promise<void> = Promise.resolve();
    act(() => {
      sending = result.current.send("你好", []);
    });
    expect(result.current.streamStatus).toBe("connecting");
    act(() => {
      onEvent(line({ type: "turn_start", turn_id: "t1", model: "deepseek-flash" }, 1));
      onEvent(line({ type: "text_delta", text: "最终回答" }));
      onEvent(line({ type: "turn_end", turn_id: "t1", status: "completed" }, 3));
    });

    await act(async () => {
      await sending;
    });
    await waitFor(() => expect(result.current.items.some((item) => item.kind === "assistant")).toBe(true));
    expect(result.current.streaming).toBeNull();
    expect(result.current.isLoadingMessages).toBe(false);
    expect(streamSignal?.aborted).toBe(true);
    // turn_start 与 turn_end 都刷新会话列表（标题/updated_at 不再等流关闭）。
    expect(clientMocks.listChatSessions.mock.calls.length).toBeGreaterThanOrEqual(3);
  });

  it("loads older sessions without dropping the already loaded page", async () => {
    clientMocks.listChatSessions
      .mockResolvedValueOnce({ items: [SESSION_A, SESSION_B], total: 3 })
      .mockResolvedValueOnce({ items: [SESSION_C], total: 3 });

    const { result } = renderHook(() => useChatSession(true));
    await waitFor(() => expect(result.current.sessions).toHaveLength(2));
    expect(result.current.hasMoreSessions).toBe(true);

    await act(async () => {
      await result.current.loadMoreSessions();
    });

    expect(clientMocks.listChatSessions).toHaveBeenLastCalledWith(50, 2);
    expect(result.current.sessions.map((session) => session.session_id)).toEqual(["chat_a", "chat_b", "chat_c"]);
    expect(result.current.hasMoreSessions).toBe(false);
  });

  it("retries the retryable turn without posting a second user message", async () => {
    clientMocks.fetchChatMessages
      .mockResolvedValueOnce(
        projection({
          items: [
            {
              kind: "user",
              seq: 1,
              message_id: "u1",
              content: "问题",
              referenced_report_ids: [],
              turn_id: "",
              attachments: [],
              edited: false,
            },
            {
              kind: "assistant",
              seq: 2,
              message_id: "a1",
              turn_id: "t1",
              text: "旧回答",
              thinking: null,
              tool_trace: [],
              finish_reason: "stop",
              partial: false,
            },
          ],
          retryable_turn_id: "t1",
        }),
      )
      .mockResolvedValue(
        projection({
          items: [
            {
              kind: "user",
              seq: 1,
              message_id: "u1",
              content: "问题",
              referenced_report_ids: [],
              turn_id: "",
              attachments: [],
              edited: false,
            },
            {
              kind: "assistant",
              seq: 4,
              message_id: "a2",
              turn_id: "t2",
              text: "新回答",
              thinking: null,
              tool_trace: [],
              finish_reason: "stop",
              partial: false,
            },
          ],
          retryable_turn_id: "t2",
        }),
      );
    clientMocks.retryChatTurn.mockImplementation(
      async (_sessionId: string, _turnId: string, onEvent: (line: ChatSseLine) => void) => {
        onEvent(line({ type: "turn_start", turn_id: "t2", model: "m" }, 3));
        onEvent(line({ type: "turn_end", turn_id: "t2", status: "completed" }, 5));
        return 5;
      },
    );

    const { result } = renderHook(() => useChatSession(true));
    await waitFor(() => expect(result.current.items).toHaveLength(2));
    expect(result.current.retryableTurnId).toBe("t1");

    await act(async () => {
      await result.current.retryLastTurn();
    });

    expect(clientMocks.retryChatTurn).toHaveBeenCalledWith(
      "chat_a",
      "t1",
      expect.any(Function),
      expect.any(AbortSignal),
    );
    expect(clientMocks.openChatMessageStream).not.toHaveBeenCalled();
    await waitFor(() => {
      const assistant = result.current.items.find((item) => item.kind === "assistant");
      expect(assistant).toMatchObject({ text: "新回答", turn_id: "t2" });
    });
    expect(result.current.items.some((item) => "turn_id" in item && item.turn_id === "t1")).toBe(false);
  });

  it("edits the last user message without posting a second one", async () => {
    clientMocks.fetchChatMessages
      .mockResolvedValueOnce(
        projection({
          items: [
            {
              kind: "user",
              seq: 1,
              message_id: "u1",
              turn_id: "t1",
              content: "旧问题",
              referenced_report_ids: [],
              attachments: [],
              edited: false,
            },
            {
              kind: "assistant",
              seq: 2,
              message_id: "a1",
              turn_id: "t1",
              text: "旧回答",
              thinking: null,
              tool_trace: [],
              finish_reason: "stop",
              partial: false,
            },
          ],
          retryable_turn_id: "t1",
        }),
      )
      .mockResolvedValue(
        projection({
          items: [
            {
              kind: "user",
              seq: 4,
              message_id: "u2",
              turn_id: "t2",
              content: "新问题",
              referenced_report_ids: [],
              edited: true,
              attachments: [],
            },
            {
              kind: "assistant",
              seq: 5,
              message_id: "a2",
              turn_id: "t2",
              text: "新回答",
              thinking: null,
              tool_trace: [],
              finish_reason: "stop",
              partial: false,
            },
          ],
          retryable_turn_id: "t2",
        }),
      );
    clientMocks.editChatTurn.mockImplementation(
      async (_sessionId: string, _turnId: string, _content: string, onEvent: (line: ChatSseLine) => void) => {
        onEvent(line({ type: "turn_start", turn_id: "t2", model: "m" }, 3));
        onEvent(line({ type: "turn_end", turn_id: "t2", status: "completed" }, 6));
        return 6;
      },
    );

    const { result } = renderHook(() => useChatSession(true));
    await waitFor(() => expect(result.current.items).toHaveLength(2));

    await act(async () => {
      await result.current.editLastTurn("新问题");
    });

    expect(clientMocks.editChatTurn).toHaveBeenCalledWith(
      "chat_a",
      "t1",
      "新问题",
      expect.any(Function),
      expect.any(AbortSignal),
    );
    expect(clientMocks.openChatMessageStream).not.toHaveBeenCalled();
    await waitFor(() => {
      const user = result.current.items.find((item) => item.kind === "user");
      expect(user).toMatchObject({ content: "新问题", edited: true, turn_id: "t2" });
    });
    expect(result.current.items.some((item) => "turn_id" in item && item.turn_id === "t1")).toBe(false);
  });

  it("closes the active tab to its neighbour without deleting the session", async () => {
    const { result } = renderHook(() => useChatSession(true));
    await waitFor(() => expect(result.current.activeSessionId).toBe("chat_a"));

    act(() => result.current.selectSession("chat_b"));
    await waitFor(() => expect(result.current.activeSessionId).toBe("chat_b"));
    expect(result.current.openSessionIds).toEqual(["chat_a", "chat_b"]);

    act(() => result.current.closeSession("chat_b"));

    expect(result.current.openSessionIds).toEqual(["chat_a"]);
    expect(result.current.activeSessionId).toBe("chat_a");
    expect(clientMocks.deleteChatSession).not.toHaveBeenCalled();

    // 关页签会把 active 切回邻居并触发它的消息拉取；在 act 内冲干净再结束。
    await act(async () => {
      await Promise.resolve();
      await Promise.resolve();
    });
  });

  it("deletes the active session and activates the adjacent open tab", async () => {
    const { result } = renderHook(() => useChatSession(true));
    await waitFor(() => expect(result.current.activeSessionId).toBe("chat_a"));
    act(() => result.current.selectSession("chat_b"));
    await waitFor(() => expect(result.current.activeSessionId).toBe("chat_b"));

    await act(async () => {
      await result.current.removeSession("chat_b");
    });

    expect(clientMocks.deleteChatSession).toHaveBeenCalledWith("chat_b");
    expect(result.current.openSessionIds).toEqual(["chat_a"]);
    expect(result.current.activeSessionId).toBe("chat_a");
  });

  it("does not pretend an unread session list is empty", async () => {
    clientMocks.listChatSessions.mockRejectedValue(new Error("列表没读到"));
    const { result } = renderHook(() => useChatSession(true));

    await waitFor(() => expect(result.current.listError).not.toBeNull());
    // 错误槽存事实；zh 面组装出网关原话。
    expect(formatErrorFact(result.current.listError as ErrorFact)).toBe("列表没读到");
    expect(result.current.sessionsLoaded).toBe(false);
    expect(result.current.sessions).toEqual([]);
    expect(result.current.activeSessionId).toBeNull();
  });

  it("aborts the previous session's replay and never applies its projection to the new session", async () => {
    let replaySignal: AbortSignal | undefined;
    clientMocks.fetchChatMessages.mockImplementation(async (sessionId: string) =>
      sessionId === "chat_a"
        ? projection({
            items: [
              {
                kind: "generating",
                seq: 4,
                turn_id: "t-a",
                model: "deepseek-flash",
                text: "",
                thinking: "",
                text_revision: 0,
                thinking_revision: 0,
              },
            ],
          })
        : projection({
            items: [
              {
                kind: "user",
                seq: 1,
                message_id: "ub",
                content: "B 的问题",
                referenced_report_ids: [],
                turn_id: "",
                attachments: [],
                edited: false,
              },
            ],
          }),
    );
    clientMocks.openChatReplayStream.mockImplementation(
      async (_sessionId: string, _afterSeq: number, _onEvent: unknown, signal?: AbortSignal) => {
        replaySignal = signal;
        return new Promise<number | null>(() => {});
      },
    );

    const { result } = renderHook(() => useChatSession(true));
    await waitFor(() => expect(result.current.activeSessionId).toBe("chat_a"));
    await waitFor(() => expect(result.current.streamStatus).toBe("reconnecting"));
    const firstSignal = replaySignal;

    act(() => {
      result.current.selectSession("chat_b");
    });

    await waitFor(() => expect(result.current.activeSessionId).toBe("chat_b"));
    await waitFor(() => expect(result.current.items).toHaveLength(1));
    expect(firstSignal?.aborted).toBe(true);
    expect(result.current.streaming).toBeNull();
    expect(result.current.items[0]).toMatchObject({
      kind: "user",
      content: "B 的问题",
      turn_id: "",
      attachments: [],
      edited: false,
    });
  });
});

describe("useChatSession draft tabs", () => {
  beforeEach(() => {
    vi.resetAllMocks();
    window.localStorage.clear();
    clientMocks.listChatSessions.mockResolvedValue({ items: [SESSION_A], total: 1 });
    clientMocks.fetchChatMessages.mockResolvedValue(projection());
    clientMocks.stopChatTurn.mockResolvedValue(undefined);
    clientMocks.retryChatTurn.mockResolvedValue(null);
    clientMocks.editChatTurn.mockResolvedValue(null);
  });

  it("opens a local draft tab without creating a server session", async () => {
    const { result } = renderHook(() => useChatSession(true));
    await waitFor(() => expect(result.current.activeSessionId).toBe("chat_a"));

    act(() => {
      result.current.openDraftTab();
    });

    expect(result.current.activeTab?.kind).toBe("draft");
    expect(result.current.activeSessionId).toBeNull();
    expect(result.current.tabs.filter((tab) => tab.kind === "draft")).toHaveLength(1);
    expect(clientMocks.createChatSession).not.toHaveBeenCalled();
  });

  it("creates the preallocated session on first send and streams to it", async () => {
    let streamedSession = "";
    clientMocks.createChatSession.mockImplementation(
      async (input: { sessionId: string; model?: string | null; webEnabled?: boolean }) => ({
        ...SESSION_A,
        session_id: input.sessionId,
        title: "新会话",
        model: input.model ?? "deepseek-flash",
        web_enabled: input.webEnabled ?? false,
      }),
    );
    clientMocks.openChatMessageStream.mockImplementation(
      async (sessionId: string, _body: unknown, onEvent: (line: ChatSseLine) => void) => {
        streamedSession = sessionId;
        onEvent(line({ type: "turn_start", turn_id: "t1", model: "deepseek-flash" }, 1));
        onEvent(line({ type: "turn_end", turn_id: "t1", status: "completed" }, 2));
        return 2;
      },
    );

    const { result } = renderHook(() => useChatSession(true));
    await waitFor(() => expect(result.current.activeSessionId).toBe("chat_a"));

    let draftId = "";
    act(() => {
      draftId = result.current.openDraftTab();
    });
    act(() => {
      result.current.setDraftModel("deepseek-v4-pro");
      result.current.setDraftWebEnabled(true);
    });
    await act(async () => {
      await result.current.send("首条消息", []);
    });

    expect(clientMocks.createChatSession).toHaveBeenCalledWith({
      sessionId: draftId,
      model: "deepseek-v4-pro",
      webEnabled: true,
    });
    expect(streamedSession).toBe(draftId);
    expect(result.current.activeTab?.id).toBe(draftId);
    expect(result.current.activeTab?.kind).toBe("session");
    expect(result.current.activeSessionId).toBe(draftId);
  });

  it("uploads attachments after creating the draft session and sends their ids", async () => {
    const captured: { body: { attachment_ids?: string[] } | null } = { body: null };
    const order: string[] = [];
    clientMocks.createChatSession.mockImplementation(async (input: { sessionId: string }) => {
      order.push("create");
      return { ...SESSION_A, session_id: input.sessionId, title: "新会话" };
    });
    clientMocks.openChatMessageStream.mockImplementation(
      async (_sessionId: string, body: { attachment_ids?: string[] }, onEvent: (line: ChatSseLine) => void) => {
        order.push("send");
        captured.body = body;
        onEvent(line({ type: "turn_start", turn_id: "t1", model: "deepseek-flash" }, 1));
        onEvent(line({ type: "turn_end", turn_id: "t1", status: "completed" }, 2));
        return 2;
      },
    );

    const { result } = renderHook(() => useChatSession(true));
    await waitFor(() => expect(result.current.activeSessionId).toBe("chat_a"));
    let draftId = "";
    act(() => {
      draftId = result.current.openDraftTab();
    });
    const prepare = vi.fn(async (sessionId: string) => {
      order.push(`upload:${sessionId}`);
      return [
        {
          attachment_id: "att_1",
          mime: "image/png",
          width: 640,
          height: 480,
          bytes: 1024,
          name: "kline.png",
        },
      ];
    });

    await act(async () => {
      await result.current.send("看图", [], prepare);
    });

    expect(order).toEqual(["create", `upload:${draftId}`, "send"]);
    expect(captured.body?.attachment_ids).toEqual(["att_1"]);
  });

  it("rolls back a failed first send and keeps the draft tab", async () => {
    clientMocks.createChatSession.mockImplementation(async (input: { sessionId: string }) => ({
      ...SESSION_A,
      session_id: input.sessionId,
      title: "新会话",
    }));
    clientMocks.openChatMessageStream.mockRejectedValue(new Error("boom"));
    clientMocks.deleteChatSession.mockResolvedValue(undefined);

    const { result } = renderHook(() => useChatSession(true));
    await waitFor(() => expect(result.current.activeSessionId).toBe("chat_a"));
    let draftId = "";
    act(() => {
      draftId = result.current.openDraftTab();
    });

    await act(async () => {
      await expect(result.current.send("发不出去", [])).rejects.toThrow("boom");
    });

    expect(clientMocks.deleteChatSession).toHaveBeenCalledWith(draftId);
    expect(result.current.activeTab?.id).toBe(draftId);
    expect(result.current.activeTab?.kind).toBe("draft");
    expect(result.current.activeSessionId).toBeNull();
    expect(formatErrorFact(result.current.actionError as ErrorFact)).toBe("会话当前不可用。");
  });

  it("keeps an upload failure in the attachment rail instead of a global banner", async () => {
    clientMocks.createChatSession.mockImplementation(async (input: { sessionId: string }) => ({
      ...SESSION_A,
      session_id: input.sessionId,
      title: "新会话",
    }));
    clientMocks.deleteChatSession.mockResolvedValue(undefined);

    const { result } = renderHook(() => useChatSession(true));
    await waitFor(() => expect(result.current.activeSessionId).toBe("chat_a"));
    let draftId = "";
    act(() => {
      draftId = result.current.openDraftTab();
    });

    await act(async () => {
      await expect(
        result.current.send("看图", [], async () => {
          throw new ChatAttachmentUploadError("图片没有上传：网关不可达或跨源请求被拒绝。");
        }),
      ).rejects.toThrow("网关不可达");
    });

    expect(clientMocks.deleteChatSession).toHaveBeenCalledWith(draftId);
    expect(result.current.activeTab?.kind).toBe("draft");
    expect(result.current.actionError).toBeNull();
  });

  it("keeps the session tab when a failed first send cannot be rolled back", async () => {
    clientMocks.createChatSession.mockImplementation(async (input: { sessionId: string }) => ({
      ...SESSION_A,
      session_id: input.sessionId,
      title: "新会话",
    }));
    clientMocks.openChatMessageStream.mockRejectedValue(new Error("boom"));
    clientMocks.deleteChatSession.mockRejectedValue(new Error("会话正在生成，请先停止再删除"));

    const { result } = renderHook(() => useChatSession(true));
    await waitFor(() => expect(result.current.activeSessionId).toBe("chat_a"));
    let draftId = "";
    act(() => {
      draftId = result.current.openDraftTab();
    });

    await act(async () => {
      await expect(result.current.send("发不出去", [])).rejects.toThrow("boom");
    });

    expect(result.current.activeTab?.id).toBe(draftId);
    expect(result.current.activeTab?.kind).toBe("session");
    expect(result.current.activeSessionId).toBe(draftId);
    expect(formatErrorFact(result.current.streamError as ErrorFact)).toBe("会话当前不可用。");
  });
});

describe("useChatSession recovery", () => {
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

  beforeEach(() => {
    vi.resetAllMocks();
    window.localStorage.clear();
    clientMocks.listChatSessions.mockResolvedValue({ items: [SESSION_A], total: 1 });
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
