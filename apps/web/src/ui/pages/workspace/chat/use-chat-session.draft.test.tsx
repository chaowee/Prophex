import { act, renderHook, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { formatErrorFact, type ErrorFact } from "@/ui/lib/gateway-client";
import { ChatAttachmentUploadError } from "./chat-attachment-client";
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

const SESSION_A = {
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

describe("useChatSession draft tabs", () => {
  beforeEach(() => {
    vi.clearAllMocks();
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
    // 未知错误按分档文案出：原始报错不上屏（网关报错才原样透出）。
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
    // 与 actionError 同一分档规则：未知错误按文案出，原始报错不上屏。
    expect(formatErrorFact(result.current.streamError as ErrorFact)).toBe("会话当前不可用。");
  });
});
