/** ChatPanel 的消息流契约：投影渲染、生成中续传、Markdown、partial/turn_notice、
 * turn_end 事件驱动收尾与 SSE 错误。壳层/页签/会话库在 `ChatPanel.test.tsx`。 */

import { act, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { ChatPanel } from "./ChatPanel";
import type { ChatMessagesResponse, ChatSseLine } from "./chat-client";

const clientMocks = vi.hoisted(() => ({
  listChatSessions: vi.fn(),
  fetchChatMessages: vi.fn(),
  stopChatTurn: vi.fn(),
  openChatMessageStream: vi.fn(),
  openChatReplayStream: vi.fn(),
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

function renderPanel() {
  return render(
    <ChatPanel
      availableModels={["deepseek-flash"]}
      defaultModel="deepseek-flash"
      isVisible
      pendingReferenceFromReport={null}
      onClose={vi.fn()}
      onPendingReferenceConsumed={vi.fn()}
    />,
  );
}

describe("ChatPanel messages", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    clientMocks.listChatSessions.mockResolvedValue({ items: [SESSION], total: 1 });
    clientMocks.fetchChatMessages.mockResolvedValue(projection());
    clientMocks.stopChatTurn.mockResolvedValue(undefined);
    clientMocks.listChatReferenceCandidates.mockResolvedValue({ items: [], total: 0, hasMore: false, nextOffset: 0 });
  });

  it("renders projected messages with chips and the compaction separator", async () => {
    clientMocks.fetchChatMessages.mockResolvedValue(
      projection({
        items: [
          {
            kind: "user",
            seq: 1,
            message_id: "m1",
            content: "看看 BTC",
            referenced_report_ids: ["rpt_a"],
          },
          { kind: "compaction", seq: 2, summary: "此前讨论了 BTC", shadowed_count: 3 },
          {
            kind: "assistant",
            seq: 3,
            message_id: "a1",
            turn_id: "t1",
            text: "BTC 当前 68000",
            thinking: "先看价格",
            tool_trace: [],
            finish_reason: "stop",
          },
        ],
        referenced_reports: { rpt_a: "BTC 日报" },
      }),
    );
    renderPanel();

    expect(await screen.findByText("看看 BTC")).toBeTruthy();
    expect(screen.getByText("BTC 日报")).toBeTruthy();
    expect(screen.queryByText(/\(rpt_a\)/)).toBeNull();
    expect(screen.getByText(/早期对话已压缩（3 条）/)).toBeTruthy();
    expect(screen.getByText("BTC 当前 68000")).toBeTruthy();
    fireEvent.click(screen.getByText("思考过程"));
    expect(screen.getByText("先看价格")).toBeTruthy();
  });

  it("shows the generating placeholder for an open turn and re-subscribes via replay", async () => {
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
    clientMocks.openChatReplayStream.mockResolvedValue(4);
    renderPanel();

    expect(await screen.findByText(/正在生成（模型 deepseek-flash）……/)).toBeTruthy();
    await waitFor(() => {
      expect(clientMocks.openChatReplayStream).toHaveBeenCalledWith("chat_1", 4, expect.anything(), expect.anything());
    });
    expect(clientMocks.openChatMessageStream).not.toHaveBeenCalled();
  });

  it("loads reference candidates across symbols, with status and time", async () => {
    clientMocks.listChatReferenceCandidates.mockResolvedValue({
      items: [
        {
          report_id: "rpt_eth",
          symbol: "ETHUSDT",
          updated_at: "2026-11-07T00:00:00Z",
          status: "completed",
        },
      ],
      total: 1,
      hasMore: false,
      nextOffset: 1,
    });
    renderPanel();
    await screen.findByRole("tab", { name: "测试会话" });
    await waitFor(() => expect(screen.queryByText("正在载入会话……")).toBeNull());

    fireEvent.click(screen.getByRole("button", { name: "引用报告" }));

    expect(await screen.findByText("ETHUSDT")).toBeTruthy();
    expect(screen.getByText(/完成 ·/)).toBeTruthy();
    expect(screen.queryByText(/rpt_eth/)).toBeNull();
  });

  it("renders completed answers as safe Markdown", async () => {
    clientMocks.fetchChatMessages.mockResolvedValue(
      projection({
        items: [
          {
            kind: "assistant",
            seq: 2,
            message_id: "a1",
            turn_id: "t1",
            text: "**重点**\n\n| 指标 | 值 |\n| --- | --- |\n| 价格 | 68000 |",
            thinking: null,
            tool_trace: [],
            finish_reason: "stop",
          },
        ],
      }),
    );
    renderPanel();

    const strong = await screen.findByText("重点");
    expect(strong.tagName).toBe("STRONG");
    expect(screen.getByText("68000")).toBeTruthy();
  });

  it("shows a projection read failure as a retryable state, not as a stalled stream", async () => {
    clientMocks.fetchChatMessages.mockRejectedValue(new Error("会话内容读取失败"));
    renderPanel();

    expect(await screen.findByText("会话内容读取失败")).toBeTruthy();
    expect(screen.getByText("会话内容没读到")).toBeTruthy();
    expect(screen.getByRole("button", { name: "重试" })).toBeTruthy();
  });

  it("renders a partial answer and a cancelled turn notice as durable facts", async () => {
    clientMocks.fetchChatMessages.mockResolvedValue(
      projection({
        items: [
          { kind: "user", seq: 1, message_id: "u1", content: "问", referenced_report_ids: [] },
          {
            kind: "assistant",
            seq: 2,
            message_id: "a1",
            turn_id: "t1",
            text: "半截回答",
            thinking: null,
            tool_trace: [],
            finish_reason: "cancelled",
            partial: true,
          },
          {
            kind: "turn_notice",
            seq: 3,
            turn_id: "t1",
            status: "cancelled",
            message: "已停止生成；本轮没有已流出的正文。",
          },
        ],
      }),
    );
    renderPanel();

    expect(await screen.findByText("半截回答")).toBeTruthy();
    expect(screen.getByText("已停止生成；以下为已生成内容。")).toBeTruthy();
    expect(screen.getByText("已停止生成；本轮没有已流出的正文。")).toBeTruthy();
  });

  it("finalizes on turn_end while the stream itself stays open", async () => {
    /** 服务器流是持久订阅（keep-alive，不关流）：turn_end 必须事件驱动收尾，
     * 不能"等流结束"——否则面板永远停在草稿态、按钮永远显示「停止」。 */
    clientMocks.fetchChatMessages.mockResolvedValueOnce(projection()).mockResolvedValueOnce(
      projection({
        items: [
          {
            kind: "assistant",
            seq: 3,
            message_id: "a1",
            turn_id: "t1",
            text: "最终回答",
            thinking: null,
            tool_trace: [],
            finish_reason: "stop",
          },
        ],
      }),
    );
    clientMocks.openChatMessageStream.mockImplementation(
      async (
        _sessionId: string,
        _body: unknown,
        onEvent: (line: {
          seq: number | null;
          event: { type: string; turn_id?: string; model?: string; text?: string; status?: string };
        }) => void,
      ) => {
        onEvent({ seq: 1, event: { type: "turn_start", turn_id: "t1", model: "m" } });
        onEvent({ seq: null, event: { type: "text_delta", text: "流式回答" } });
        onEvent({ seq: 3, event: { type: "turn_end", turn_id: "t1", status: "completed" } });
        await new Promise(() => {}); // 流保持开（与真实服务器一致）
      },
    );
    renderPanel();

    await screen.findByRole("tab", { name: "测试会话" });
    await waitFor(() => expect(screen.queryByText("正在载入会话……")).toBeNull());
    const input = screen.getByLabelText("聊天输入");
    fireEvent.change(input, { target: { value: "问题" } });
    fireEvent.submit(input.closest("form") as HTMLFormElement);

    await waitFor(() => {
      expect(screen.queryByRole("button", { name: "停止" })).toBeNull();
    });
    expect(screen.getByText("最终回答")).toBeTruthy();
    expect(screen.queryByText("流式回答")).toBeNull();
    expect(clientMocks.fetchChatMessages).toHaveBeenCalledTimes(2);
  });

  it("shows provider usage pushed by the live send stream", async () => {
    clientMocks.openChatMessageStream.mockImplementation(
      async (_sessionId: string, _body: unknown, onEvent: (line: ChatSseLine) => void) => {
        onEvent({ seq: 1, event: { type: "turn_start", turn_id: "t1", model: "deepseek-flash" } });
        onEvent({
          seq: null,
          event: {
            type: "context",
            model: "deepseek-flash",
            context_window: 1_048_576,
            max_output_tokens: 256_000,
            projection_threshold_tokens: 582_860,
            projected_tokens: 125_829,
            percent: 12,
            basis: "provider+delta",
            breakdown: {
              system_tokens: 1_000,
              tools_tokens: 500,
              message_tokens: 2_000,
              other_tokens: 10,
            },
            cache_hit_pct: 80,
            measured: {
              seq: 1,
              turn_id: "t1",
              step: 1,
              prompt_tokens: 125_000,
              cache_hit_tokens: 100_000,
              cache_miss_tokens: 25_000,
              completion_tokens: 10,
              total_tokens: 125_010,
            },
          },
        });
        await new Promise(() => {}); // 流保持开，等上下文环先出现
      },
    );
    renderPanel();

    await screen.findByRole("tab", { name: "测试会话" });
    await waitFor(() => expect(screen.queryByText("正在载入会话……")).toBeNull());
    const input = screen.getByLabelText("聊天输入");
    fireEvent.change(input, { target: { value: "问题" } });
    fireEvent.submit(input.closest("form") as HTMLFormElement);

    expect(await screen.findByRole("button", { name: "上下文容量 12%" })).toBeTruthy();
  });

  it("renders the flushed live baseline for an open turn", async () => {
    clientMocks.fetchChatMessages.mockResolvedValue(
      projection({
        items: [
          {
            kind: "generating",
            seq: 4,
            turn_id: "t-live",
            model: "deepseek-flash",
            text: "已流出的正文",
            thinking: "",
            text_revision: 3,
            thinking_revision: 0,
          },
        ],
      }),
    );
    clientMocks.openChatReplayStream.mockImplementation(() => new Promise<number | null>(() => {}));
    renderPanel();

    expect(await screen.findByText("已流出的正文")).toBeTruthy();
    expect(screen.queryByText(/正在生成（模型/)).toBeNull();
  });

  it("shows a recoverable overflow as a status notice and clears it on the next event", async () => {
    let onEvent: ((line: ChatSseLine) => void) | null = null;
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
      async (_sessionId: string, _afterSeq: number, callback: (line: ChatSseLine) => void) => {
        onEvent = callback;
        return new Promise<number | null>(() => {});
      },
    );
    renderPanel();
    await waitFor(() => expect(onEvent).not.toBeNull());

    act(() => {
      onEvent?.({
        seq: null,
        event: {
          type: "error",
          code: "stream_overflow",
          message: "连接积压，正在从日志续传。",
          recoverable: true,
        },
      });
    });
    expect(await screen.findByText("连接积压，正在从日志续传。")).toBeTruthy();
    expect(screen.queryByRole("alert")).toBeNull();

    act(() => {
      onEvent?.({ seq: null, event: { type: "text_delta", text: "继续", revision: 1 } });
    });
    await waitFor(() => expect(screen.queryByText("连接积压，正在从日志续传。")).toBeNull());
    expect(screen.getByText("继续")).toBeTruthy();
  });

  it("recovers a stream that ends without turn_end instead of declaring it stalled", async () => {
    /** POST SSE 可能被代理/中间件提前结束；没有 turn_end 就不能把流结束当轮次结束。 */
    clientMocks.fetchChatMessages.mockResolvedValueOnce(projection()).mockResolvedValue(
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
    clientMocks.openChatMessageStream.mockResolvedValue(null);
    clientMocks.openChatReplayStream.mockImplementation(() => new Promise<number | null>(() => {}));
    renderPanel();

    await screen.findByRole("tab", { name: "测试会话" });
    await waitFor(() => expect(screen.queryByText("正在载入会话……")).toBeNull());
    const input = screen.getByLabelText("聊天输入");
    fireEvent.change(input, { target: { value: "问题" } });
    fireEvent.submit(input.closest("form") as HTMLFormElement);

    await waitFor(
      () => {
        expect(clientMocks.openChatReplayStream).toHaveBeenCalledWith(
          "chat_1",
          4,
          expect.anything(),
          expect.anything(),
        );
      },
      { timeout: 2000 },
    );
    expect(screen.queryByText("连接已断开，本轮可能仍在生成。")).toBeNull();
  });

  it("surfaces SSE error events as the failure reason", async () => {
    clientMocks.openChatMessageStream.mockImplementation(
      async (
        _sessionId: string,
        _body: unknown,
        onEvent: (line: {
          seq: number | null;
          event: { type: string; code?: string; message?: string; turn_id?: string; status?: string };
        }) => void,
      ) => {
        onEvent({
          seq: 1,
          event: {
            type: "error",
            code: "context_window_exceeded",
            message: "上下文超限，请减少引用或开新会话。",
          },
        });
        onEvent({ seq: 2, event: { type: "turn_end", turn_id: "t1", status: "failed" } });
        await new Promise(() => {});
      },
    );
    renderPanel();

    await screen.findByRole("tab", { name: "测试会话" });
    await waitFor(() => expect(screen.queryByText("正在载入会话……")).toBeNull());
    const input = screen.getByLabelText("聊天输入");
    fireEvent.change(input, { target: { value: "问题" } });
    fireEvent.submit(input.closest("form") as HTMLFormElement);

    expect(await screen.findByText("上下文超限，请减少引用或开新会话。")).toBeTruthy();
  });
});
