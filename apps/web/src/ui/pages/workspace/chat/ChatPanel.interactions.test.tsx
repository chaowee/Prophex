/**
 * ChatPanel 交互完整性回归测试：
 * - 草稿首条消息带图发送失败回滚后重发（无 422 循环）与失效页签预览 URL 清理；
 * - 不可重试续传错误（404/409）直接报错不进 stalled；
 * - 重新生成后紧接编辑重发不留双份用户气泡；
 * - 会话库打开刷新、409 停止收敛、引用候选分页与设置加载失败重试；
 * - 容量环与溢出菜单的 Escape 作用域隔离。
 */

import { act, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import type { ComponentProps } from "react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { GatewayRequestError } from "@/ui/lib/gateway-client";
import { ChatPanel } from "./ChatPanel";
import { ChatContextMeter } from "./ChatContextMeter";
import type { ChatMessagesResponse } from "./chat-client";

const clientMocks = vi.hoisted(() => ({
  listChatSessions: vi.fn(),
  getChatSession: vi.fn(),
  createChatSession: vi.fn(),
  patchChatSession: vi.fn(),
  deleteChatSession: vi.fn(),
  fetchChatMessages: vi.fn(),
  stopChatTurn: vi.fn(),
  openChatMessageStream: vi.fn(),
  openChatReplayStream: vi.fn(),
  retryChatTurn: vi.fn(),
  editChatTurn: vi.fn(),
  listChatReferenceCandidates: vi.fn(),
}));

const attachmentMocks = vi.hoisted(() => ({
  uploadChatAttachment: vi.fn(),
  clearChatAttachmentUrls: vi.fn(),
}));

vi.mock("./chat-client", async (importOriginal) => {
  const original = await importOriginal<typeof import("./chat-client")>();
  return { ...original, ...clientMocks };
});

vi.mock("./chat-attachment-client", async (importOriginal) => {
  const original = await importOriginal<typeof import("./chat-attachment-client")>();
  return { ...original, ...attachmentMocks };
});

const SESSION = {
  session_id: "chat_000000000001",
  title: "主会话",
  model: "deepseek-flash",
  web_enabled: false,
  has_active_turn: false,
  created_at: "2026-11-07T00:00:00+00:00",
  updated_at: "2026-11-07T00:00:03+00:00",
};

function projection(overrides: Partial<ChatMessagesResponse> = {}): ChatMessagesResponse {
  return { items: [], referenced_reports: {}, retryable_turn_id: null, ...overrides };
}

function renderPanel(overrides: Partial<ComponentProps<typeof ChatPanel>> = {}) {
  return render(
    <ChatPanel
      availableModels={["deepseek-flash", "deepseek-v4-pro"]}
      visionModels={["deepseek-flash"]}
      defaultModel="deepseek-flash"
      isVisible
      pendingReferenceFromReport={null}
      onClose={vi.fn()}
      onPendingReferenceConsumed={vi.fn()}
      {...overrides}
    />,
  );
}

describe("ChatPanel interactions", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    window.localStorage.clear();
    Object.defineProperty(URL, "createObjectURL", {
      configurable: true,
      value: vi.fn(() => "blob:draft-img"),
    });
    Object.defineProperty(URL, "revokeObjectURL", {
      configurable: true,
      value: vi.fn(),
    });
    clientMocks.listChatSessions.mockResolvedValue({ items: [SESSION], total: 1 });
    clientMocks.fetchChatMessages.mockResolvedValue(projection());
    clientMocks.createChatSession.mockImplementation(async (input: { sessionId?: string } = {}) => ({
      ...SESSION,
      session_id: input.sessionId ?? "chat_000000000099",
      title: "",
    }));
    clientMocks.deleteChatSession.mockResolvedValue(undefined);
    clientMocks.stopChatTurn.mockResolvedValue(undefined);
    clientMocks.openChatMessageStream.mockResolvedValue(null);
    clientMocks.openChatReplayStream.mockResolvedValue(null);
    clientMocks.retryChatTurn.mockResolvedValue(null);
    clientMocks.editChatTurn.mockResolvedValue(null);
    clientMocks.listChatReferenceCandidates.mockResolvedValue({
      items: [],
      total: 0,
      hasMore: false,
      nextOffset: 0,
    });
  });

  it("resets uploaded draft attachments on first-send rollback so the next retry re-uploads cleanly", async () => {
    clientMocks.listChatSessions.mockResolvedValue({ items: [], total: 0 });
    attachmentMocks.uploadChatAttachment
      .mockResolvedValueOnce({
        attachment_id: "att_first_deleted",
        mime: "image/png",
        width: 100,
        height: 100,
        bytes: 64,
        name: "chart.png",
      })
      .mockResolvedValueOnce({
        attachment_id: "att_second_fresh",
        mime: "image/png",
        width: 100,
        height: 100,
        bytes: 64,
        name: "chart.png",
      });
    clientMocks.openChatMessageStream.mockRejectedValueOnce(new Error("首次发消息网络中断")).mockResolvedValueOnce(1);

    renderPanel();
    await screen.findByRole("tab", { name: "新会话" });

    const fileInput = document.querySelector('input[type="file"]') as HTMLInputElement;
    const pngFile = new File(["png"], "chart.png", { type: "image/png" });
    fireEvent.change(fileInput, { target: { files: [pngFile] } });

    const input = screen.getByLabelText("聊天输入");
    fireEvent.change(input, { target: { value: "帮我看图" } });
    fireEvent.submit(input.closest("form") as HTMLFormElement);

    await waitFor(() => expect(clientMocks.deleteChatSession).toHaveBeenCalledTimes(1));
    expect(attachmentMocks.uploadChatAttachment).toHaveBeenCalledTimes(1);
    expect(URL.revokeObjectURL).not.toHaveBeenCalled();

    // 第二次点发送：不沿用已随回滚会话级联删除的 att_first_deleted，重新上传拿新 ID 发送成功。
    fireEvent.submit(input.closest("form") as HTMLFormElement);
    await waitFor(() => expect(attachmentMocks.uploadChatAttachment).toHaveBeenCalledTimes(2));
    await waitFor(() =>
      expect(clientMocks.openChatMessageStream).toHaveBeenLastCalledWith(
        expect.any(String),
        expect.objectContaining({ attachment_ids: ["att_second_fresh"] }),
        expect.any(Function),
        expect.any(AbortSignal),
      ),
    );
  });

  it("revokes attachment preview URLs when a session tab is pruned during reconcile", async () => {
    renderPanel();
    await screen.findByRole("tab", { name: "主会话" });

    attachmentMocks.uploadChatAttachment.mockResolvedValue({
      attachment_id: "att_1",
      mime: "image/png",
      width: 10,
      height: 10,
      bytes: 8,
      name: "p.png",
    });
    const fileInput = document.querySelector('input[type="file"]') as HTMLInputElement;
    fireEvent.change(fileInput, {
      target: { files: [new File(["x"], "p.png", { type: "image/png" })] },
    });
    await waitFor(() => expect(URL.createObjectURL).toHaveBeenCalledTimes(1));

    // 打开会话库触发列表刷新，且服务端该会话已被外部删除：reconcile 退场时必须释放预览 URL。
    clientMocks.listChatSessions.mockResolvedValueOnce({ items: [], total: 0 });
    fireEvent.click(screen.getByRole("button", { name: "全部会话" }));

    await waitFor(() => expect(URL.revokeObjectURL).toHaveBeenCalledWith("blob:draft-img"));
  });

  it("halts immediately on a 409 replay stream error instead of retrying into stalled", async () => {
    clientMocks.fetchChatMessages.mockResolvedValue(
      projection({
        items: [
          {
            kind: "compaction",
            seq: 10,
            summary: "早期摘要",
            shadowed_count: 5,
          },
          {
            kind: "generating",
            seq: 2,
            turn_id: "t_live",
            model: "deepseek-flash",
            text: "",
            thinking: "",
            text_revision: 0,
            thinking_revision: 0,
          },
        ],
      }),
    );
    clientMocks.openChatReplayStream.mockRejectedValue(
      new GatewayRequestError("会话事件格式比当前网关更新，请升级网关后再续传。", {
        status: 409,
        kind: "unknown",
      }),
    );

    renderPanel();

    expect(await screen.findByText("会话事件格式比当前网关更新，请升级网关后再续传。")).toBeTruthy();
    // 上一个用例草稿会话的加载可能在本用例开始后才落地；只统计本用例的活动会话。
    const replayCalls = clientMocks.openChatReplayStream.mock.calls.filter(
      ([sessionId]) => sessionId === "chat_000000000001",
    );
    expect(replayCalls).toHaveLength(1);
    expect(clientMocks.openChatReplayStream).toHaveBeenCalledWith(
      "chat_000000000001",
      2,
      expect.any(Function),
      expect.any(AbortSignal),
    );
    expect(screen.queryByText("连接已断开，本轮可能仍在生成。")).toBeNull();
  });

  it("removes the original user bubble when editing after a regenerate turn", async () => {
    // 重试后的投影：user 消息来自原 turn t1（或无 turn_id），retryable_turn_id 是新 turn t2。
    clientMocks.fetchChatMessages.mockResolvedValueOnce(
      projection({
        items: [
          {
            kind: "user",
            seq: 1,
            message_id: "u_orig",
            turn_id: "t1",
            content: "最初的问题",
            referenced_report_ids: [],
          },
          {
            kind: "assistant",
            seq: 5,
            message_id: "a_regen",
            turn_id: "t2",
            text: "重试后的回答",
            thinking: null,
            tool_trace: [],
            finish_reason: "stop",
          },
        ],
        retryable_turn_id: "t2",
      }),
    );
    clientMocks.editChatTurn.mockImplementation(
      async (_sid: string, _tid: string, _content: string, onEvent: (line: unknown) => void) => {
        onEvent({ seq: 6, event: { type: "turn_start", turn_id: "t3", model: "deepseek-flash" } });
        return new Promise<number | null>(() => {});
      },
    );

    renderPanel();
    expect(await screen.findByText("重试后的回答")).toBeTruthy();

    fireEvent.click(screen.getByRole("button", { name: "编辑重发" }));
    const editBox = screen.getByRole("textbox", { name: "编辑最后一条消息" });
    fireEvent.change(editBox, { target: { value: "改写后的问题" } });
    fireEvent.click(screen.getByRole("button", { name: "保存并重发" }));

    expect(await screen.findByText("改写后的问题")).toBeTruthy();
    expect(screen.queryByText("最初的问题")).toBeNull();
  });

  it("refreshes sessions on opening the library and settles 409 stop without error", async () => {
    const bgGenerating = {
      ...SESSION,
      session_id: "chat_000000000002",
      title: "后台会话",
      updated_at: "2026-11-07T00:00:02+00:00",
      has_active_turn: true,
    };
    const bgSettled = { ...bgGenerating, has_active_turn: false };
    clientMocks.listChatSessions
      .mockResolvedValueOnce({ items: [SESSION], total: 1 })
      .mockResolvedValueOnce({ items: [SESSION, bgGenerating], total: 2 })
      .mockResolvedValueOnce({ items: [SESSION, bgSettled], total: 2 });
    clientMocks.stopChatTurn.mockRejectedValueOnce(
      new GatewayRequestError("会话当前没有进行中的生成", { status: 409, kind: "unknown" }),
    );

    renderPanel();
    await screen.findByRole("tab", { name: "主会话" });

    fireEvent.click(screen.getByRole("button", { name: "全部会话" }));
    const library = await screen.findByRole("region", { name: "全部会话" });
    expect(await within(library).findByText(/正在生成/)).toBeTruthy();

    fireEvent.click(within(library).getByRole("button", { name: "停止" }));
    await waitFor(() => expect(within(library).queryByText(/正在生成/)).toBeNull());
    expect(within(library).queryByRole("alert")).toBeNull();
  });

  it("paginates reference candidates honestly and renders settings load retry banner", async () => {
    clientMocks.listChatReferenceCandidates
      .mockResolvedValueOnce({
        items: [{ report_id: "rpt_1", symbol: "BTCUSDT", updated_at: "2026-11-07T00:00:00Z", status: "completed" }],
        total: 2,
        hasMore: true,
        nextOffset: 1,
      })
      .mockResolvedValueOnce({
        items: [{ report_id: "rpt_1", symbol: "BTCUSDT", updated_at: "2026-11-07T00:00:00Z", status: "completed" }],
        total: 2,
        hasMore: true,
        nextOffset: 1,
      })
      .mockResolvedValueOnce({
        items: [{ report_id: "rpt_2", symbol: "ETHUSDT", updated_at: "2026-11-06T00:00:00Z", status: "completed" }],
        total: 2,
        hasMore: false,
        nextOffset: 2,
      });

    const onRetrySettings = vi.fn();
    clientMocks.listChatSessions.mockResolvedValue({ items: [], total: 0 });
    const view = renderPanel({ defaultModel: "", settingsLoadFailed: true, onRetrySettings });

    expect(await screen.findByText("默认会话模型配置没读到，暂时无法发送。")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "重试" }));
    expect(onRetrySettings).toHaveBeenCalledTimes(1);

    view.rerender(
      <ChatPanel
        availableModels={["deepseek-flash", "deepseek-v4-pro"]}
        visionModels={["deepseek-flash"]}
        defaultModel="deepseek-flash"
        settingsLoadFailed={false}
        onRetrySettings={onRetrySettings}
        isVisible
        pendingReferenceFromReport={null}
        onClose={vi.fn()}
        onPendingReferenceConsumed={vi.fn()}
      />,
    );
    await waitFor(() => expect(screen.queryByText("默认会话模型配置没读到，暂时无法发送。")).toBeNull());

    fireEvent.click(screen.getByRole("button", { name: "引用报告" }));
    const picker = await screen.findByRole("region", { name: "引用报告" });
    expect(await within(picker).findByText("已载入 1 份（共 2 份）")).toBeTruthy();

    fireEvent.click(within(picker).getByRole("button", { name: "加载更早的" }));
    expect(await within(picker).findByText("ETHUSDT")).toBeTruthy();
    await waitFor(() => expect(within(picker).queryByRole("button", { name: "加载更早的" })).toBeNull());
  });

  it("does not hijack Escape in ChatContextMeter when focus is outside .chat-panel", () => {
    render(
      <div>
        <button type="button">画布外部按钮</button>
        <div className="chat-panel">
          <ChatContextMeter
            model="deepseek-flash"
            context={{
              model: "deepseek-flash",
              context_window: 1_000_000,
              max_output_tokens: 256_000,
              projection_threshold_tokens: 544_000,
              projected_tokens: 200_000,
              percent: 20,
              basis: "provider+delta",
              breakdown: { system_tokens: 100, tools_tokens: 100, message_tokens: 100, other_tokens: 0 },
              cache_hit_pct: null,
              measured: {
                seq: 1,
                turn_id: "t1",
                step: 1,
                prompt_tokens: 200_000,
                cache_hit_tokens: null,
                cache_miss_tokens: null,
                completion_tokens: 10,
                total_tokens: 200_010,
              },
            }}
          />
        </div>
      </div>,
    );

    fireEvent.click(screen.getByRole("button", { name: "上下文容量 20%" }));
    expect(screen.getByRole("dialog", { name: "上下文容量" })).toBeTruthy();

    const outsideButton = screen.getByRole("button", { name: "画布外部按钮" });
    act(() => {
      outsideButton.focus();
    });
    const escapeOutside = new KeyboardEvent("keydown", { key: "Escape", bubbles: true, cancelable: true });
    outsideButton.dispatchEvent(escapeOutside);
    expect(escapeOutside.defaultPrevented).toBe(false);
    expect(screen.getByRole("dialog", { name: "上下文容量" })).toBeTruthy();
  });
});
