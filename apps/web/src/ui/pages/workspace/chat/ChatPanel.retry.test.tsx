/** 重试/重新生成的面板级行为：按钮来自投影的 retryable_turn_id，旧回答被替换。 */

import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { ChatPanel } from "./ChatPanel";
import type { ChatMessagesResponse } from "./chat-client";

const clientMocks = vi.hoisted(() => ({
  listChatSessions: vi.fn(),
  fetchChatMessages: vi.fn(),
  retryChatTurn: vi.fn(),
  editChatTurn: vi.fn(),
  listChatReferenceCandidates: vi.fn(),
}));

vi.mock("./chat-client", async (importOriginal) => {
  const original = await importOriginal<typeof import("./chat-client")>();
  return { ...original, ...clientMocks };
});

const SESSION = {
  session_id: "chat_1",
  title: "测试会话",
  model: "deepseek-flash",
  web_enabled: false,
  created_at: "2026-11-07T00:00:00+00:00",
  updated_at: "2026-11-07T00:00:00+00:00",
};

function projection(overrides: Partial<ChatMessagesResponse> = {}): ChatMessagesResponse {
  return { items: [], referenced_reports: {}, retryable_turn_id: null, ...overrides };
}

describe("ChatPanel retry", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    clientMocks.listChatSessions.mockResolvedValue({ items: [SESSION], total: 1 });
    clientMocks.fetchChatMessages.mockResolvedValue(projection());
    clientMocks.listChatReferenceCandidates.mockResolvedValue({ items: [], total: 0, hasMore: false, nextOffset: 0 });
    clientMocks.retryChatTurn.mockResolvedValue(null);
    clientMocks.editChatTurn.mockResolvedValue(null);
  });

  it("replaces the old answer after regenerate", async () => {
    clientMocks.fetchChatMessages
      .mockResolvedValueOnce(
        projection({
          items: [
            { kind: "user", seq: 1, message_id: "u1", content: "问", referenced_report_ids: [] },
            {
              kind: "assistant",
              seq: 2,
              message_id: "a1",
              turn_id: "t1",
              text: "旧回答",
              thinking: null,
              tool_trace: [],
              finish_reason: "stop",
            },
          ],
          retryable_turn_id: "t1",
        }),
      )
      .mockResolvedValue(
        projection({
          items: [
            { kind: "user", seq: 1, message_id: "u1", content: "问", referenced_report_ids: [] },
            {
              kind: "assistant",
              seq: 4,
              message_id: "a2",
              turn_id: "t2",
              text: "新回答",
              thinking: null,
              tool_trace: [],
              finish_reason: "stop",
            },
          ],
          retryable_turn_id: "t2",
        }),
      );
    clientMocks.retryChatTurn.mockImplementation(
      async (_sessionId: string, _turnId: string, onEvent: (line: unknown) => void) => {
        onEvent({ seq: 3, event: { type: "turn_start", turn_id: "t2", model: "m" } });
        onEvent({ seq: 5, event: { type: "turn_end", turn_id: "t2", status: "completed" } });
        return 5;
      },
    );

    render(
      <ChatPanel
        availableModels={["deepseek-flash"]}
        isVisible
        pendingReferenceFromReport={null}
        onClose={vi.fn()}
        onPendingReferenceConsumed={vi.fn()}
      />,
    );

    expect(await screen.findByText("旧回答")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "重新生成" }));
    await waitFor(() =>
      expect(clientMocks.retryChatTurn).toHaveBeenCalledWith(
        "chat_1",
        "t1",
        expect.any(Function),
        expect.any(AbortSignal),
      ),
    );
    expect(await screen.findByText("新回答")).toBeTruthy();
    await waitFor(() => expect(screen.queryByText("旧回答")).toBeNull());
  });

  it("edits the last user message in place", async () => {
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
            },
          ],
          retryable_turn_id: "t2",
        }),
      );
    clientMocks.editChatTurn.mockImplementation(
      async (_sessionId: string, _turnId: string, _content: string, onEvent: (line: unknown) => void) => {
        onEvent({ seq: 3, event: { type: "turn_start", turn_id: "t2", model: "m" } });
        onEvent({ seq: 6, event: { type: "turn_end", turn_id: "t2", status: "completed" } });
        return 6;
      },
    );

    render(
      <ChatPanel
        availableModels={["deepseek-flash"]}
        isVisible
        pendingReferenceFromReport={null}
        onClose={vi.fn()}
        onPendingReferenceConsumed={vi.fn()}
      />,
    );

    expect(await screen.findByText("旧问题")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "编辑重发" }));
    const input = screen.getByRole("textbox", { name: "编辑最后一条消息" });
    expect((input as HTMLTextAreaElement).value).toBe("旧问题");
    fireEvent.change(input, { target: { value: "新问题" } });
    fireEvent.click(screen.getByRole("button", { name: "保存并重发" }));

    await waitFor(() =>
      expect(clientMocks.editChatTurn).toHaveBeenCalledWith(
        "chat_1",
        "t1",
        "新问题",
        expect.any(Function),
        expect.any(AbortSignal),
      ),
    );
    expect(await screen.findByText("新问题")).toBeTruthy();
    expect(await screen.findByText("已编辑")).toBeTruthy();
    await waitFor(() => expect(screen.queryByText("旧问题")).toBeNull());
  });
});
