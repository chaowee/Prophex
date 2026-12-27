/**
 * ChatPanel 完整面板测试：壳层、会话页签与会话库、消息投影与流式续传、重试/编辑重发、
 * 附件回滚与边界交互。
 */

import { act, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import type { ComponentProps } from "react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { GatewayRequestError } from "@/ui/lib/gateway-client";

import { ChatContextMeter } from "./ChatContextMeter";
import { ChatPanel } from "./ChatPanel";
import type { ChatSseLine } from "@/ui/domains/chat/chat-types";
import type { ChatMessagesResponse } from "@/generated/gateway-response-contracts";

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

vi.mock("@/ui/domains/chat/chat-client", async (importOriginal) => {
  const original = await importOriginal<typeof import("@/ui/domains/chat/chat-client")>();
  return { ...original, ...clientMocks };
});

vi.mock("@/ui/domains/chat/chat-attachment-client", async (importOriginal) => {
  const original = await importOriginal<typeof import("@/ui/domains/chat/chat-attachment-client")>();
  return { ...original, ...attachmentMocks };
});

const SESSION = {
  session_id: "chat_1",
  title: "测试会话",
  model: "deepseek-flash",
  web_enabled: false,
  created_at: "2026-11-07T00:00:00+00:00",
  updated_at: "2026-11-07T00:00:03+00:00",
};
const OTHER = {
  ...SESSION,
  session_id: "chat_2",
  title: "第二个会话",
  updated_at: "2026-11-07T00:00:02+00:00",
};
const NEW = {
  ...SESSION,
  session_id: "chat_new",
  title: "新会话",
  updated_at: "2026-11-07T00:00:04+00:00",
};

function projection(overrides: Partial<ChatMessagesResponse> = {}): ChatMessagesResponse {
  return { items: [], referenced_reports: {}, retryable_turn_id: null, context: null, ...overrides };
}

function renderPanel(overrides: Partial<ComponentProps<typeof ChatPanel>> = {}) {
  const onClose = vi.fn();
  const onPendingReferenceConsumed = vi.fn();
  const view = render(
    <ChatPanel
      availableModels={["deepseek-flash"]}
      defaultModel="deepseek-flash"
      isVisible
      pendingReferenceFromReport={null}
      onClose={onClose}
      onPendingReferenceConsumed={onPendingReferenceConsumed}
      {...overrides}
    />,
  );
  return { ...view, onClose, onPendingReferenceConsumed };
}

async function openLibrary() {
  await act(async () => {
    fireEvent.click(screen.getByRole("button", { name: "全部会话" }));
  });
  return screen.getByRole("region", { name: "全部会话" });
}

describe("ChatPanel", () => {
  beforeEach(() => {
    vi.resetAllMocks();
    window.localStorage.clear();
    clientMocks.listChatSessions.mockResolvedValue({ items: [SESSION, OTHER], total: 2 });
    clientMocks.getChatSession.mockResolvedValue(SESSION);
    clientMocks.fetchChatMessages.mockResolvedValue(projection());
    clientMocks.createChatSession.mockImplementation(async (input: { sessionId?: string } = {}) => ({
      ...NEW,
      session_id: input.sessionId ?? NEW.session_id,
    }));
    clientMocks.patchChatSession.mockResolvedValue(SESSION);
    clientMocks.deleteChatSession.mockResolvedValue(undefined);
    clientMocks.stopChatTurn.mockResolvedValue(undefined);
    clientMocks.openChatMessageStream.mockResolvedValue(null);
    clientMocks.openChatReplayStream.mockResolvedValue(null);
    clientMocks.retryChatTurn.mockResolvedValue(null);
    clientMocks.editChatTurn.mockResolvedValue(null);
    clientMocks.listChatReferenceCandidates.mockResolvedValue({ items: [], total: 0, hasMore: false, nextOffset: 0 });
  });

  it("renders a non-modal panel and opens the most recent session as the first tab", async () => {
    renderPanel();

    expect(await screen.findByRole("tab", { name: "测试会话" })).toBeTruthy();
    expect(screen.getByRole("tab", { name: "测试会话" }).getAttribute("aria-selected")).toBe("true");
    expect(screen.queryByRole("dialog")).toBeNull();
    expect(document.querySelector('[aria-modal="true"]')).toBeNull();
    expect(screen.getByRole("tablist", { name: "会话页签" })).toBeTruthy();
    const tab = screen.getByRole("tab", { name: "测试会话" });
    const panel = document.getElementById(tab.getAttribute("aria-controls") ?? "");
    expect(panel?.getAttribute("role")).toBe("tabpanel");
    expect(panel?.getAttribute("aria-labelledby")).toBe(tab.id);
  });

  it("opens a local draft tab without creating a server session", async () => {
    renderPanel();
    await screen.findByRole("tab", { name: "测试会话" });

    fireEvent.click(screen.getByRole("button", { name: "新建会话" }));

    const tab = await screen.findByRole("tab", { name: "新会话" });
    expect(tab.getAttribute("aria-selected")).toBe("true");
    expect(clientMocks.createChatSession).not.toHaveBeenCalled();
    expect(clientMocks.fetchChatMessages).not.toHaveBeenCalledWith("chat_new");
    expect(screen.getByRole("textbox", { name: "聊天输入" })).toBeTruthy();
  });

  it("closes the last tab into a fresh draft instead of an empty state", async () => {
    renderPanel();
    await screen.findByRole("tab", { name: "测试会话" });

    fireEvent.click(screen.getByRole("button", { name: "关闭页签「测试会话」，不会删除会话" }));

    expect(clientMocks.deleteChatSession).not.toHaveBeenCalled();
    await waitFor(() => expect(screen.queryByRole("tab", { name: "测试会话" })).toBeNull());
    expect(clientMocks.createChatSession).not.toHaveBeenCalled();
    const draft = await screen.findByRole("tab", { name: "新会话" });
    expect(draft.getAttribute("aria-selected")).toBe("true");
    expect(screen.queryByText(/还没有打开的会话/)).toBeNull();
  });

  it("restores an empty new-session draft after a restart instead of reopening the closed session", async () => {
    // 用户场景：关掉历史会话 → 面板补一张空草稿 → 没发消息 → 重启。
    // 草稿只在本地；不落工作集的话，重启只能按 updated_at 取回旧会话。
    const first = renderPanel();
    await screen.findByRole("tab", { name: "测试会话" });
    fireEvent.click(screen.getByRole("button", { name: "关闭页签「测试会话」，不会删除会话" }));
    const draft = await screen.findByRole("tab", { name: "新会话" });
    const draftDomId = draft.getAttribute("id");
    expect(draft.getAttribute("aria-selected")).toBe("true");
    first.unmount();

    renderPanel();
    const restored = await screen.findByRole("tab", { name: "新会话" });
    expect(restored.getAttribute("id")).toBe(draftDomId);
    expect(restored.getAttribute("aria-selected")).toBe("true");
    expect(screen.queryByRole("tab", { name: "测试会话" })).toBeNull();
    const draftId = (draftDomId ?? "").replace("workspace-chat-session-tab-", "");
    expect(clientMocks.fetchChatMessages).not.toHaveBeenCalledWith(draftId);
    expect(clientMocks.createChatSession).not.toHaveBeenCalled();
  });

  it("turns a draft into a session on first send with the preallocated id", async () => {
    renderPanel();
    await screen.findByRole("tab", { name: "测试会话" });
    fireEvent.click(screen.getByRole("button", { name: "新建会话" }));
    const draft = await screen.findByRole("tab", { name: "新会话" });
    const draftId = (draft.getAttribute("id") ?? "").replace("workspace-chat-session-tab-", "");
    expect(draftId).not.toBe("");

    const input = screen.getByRole("textbox", { name: "聊天输入" }) as HTMLTextAreaElement;
    fireEvent.change(input, { target: { value: "你好" } });
    fireEvent.submit(input.closest("form") as HTMLFormElement);

    await waitFor(() =>
      expect(clientMocks.createChatSession).toHaveBeenCalledWith({
        sessionId: draftId,
        model: null,
        webEnabled: false,
      }),
    );
    await waitFor(() =>
      expect(clientMocks.openChatMessageStream).toHaveBeenCalledWith(
        draftId,
        expect.objectContaining({ content: "你好" }),
        expect.any(Function),
        expect.any(AbortSignal),
      ),
    );
    expect(screen.getByRole("tab", { name: "新会话" }).getAttribute("aria-selected")).toBe("true");
    expect((screen.getByRole("textbox", { name: "聊天输入" }) as HTMLTextAreaElement).value).toBe("");
  });

  it("opens a local draft when the loaded session list is empty", async () => {
    clientMocks.listChatSessions.mockResolvedValue({ items: [], total: 0 });
    renderPanel();

    const draft = await screen.findByRole("tab", { name: "新会话" });
    expect(draft.getAttribute("aria-selected")).toBe("true");
    expect(clientMocks.createChatSession).not.toHaveBeenCalled();
    expect(screen.queryByText(/还没有会话/)).toBeNull();
    expect(screen.getByRole("textbox", { name: "聊天输入" })).toBeTruthy();
  });

  it("opens a session from the library and closes the library", async () => {
    renderPanel();
    await screen.findByRole("tab", { name: "测试会话" });
    const library = await openLibrary();

    fireEvent.click(within(library).getByRole("button", { name: "第二个会话" }));

    expect(await screen.findByRole("tab", { name: "第二个会话" })).toBeTruthy();
    expect(screen.queryByRole("region", { name: "全部会话" })).toBeNull();
    await waitFor(() => expect(clientMocks.fetchChatMessages).toHaveBeenCalledWith("chat_2"));
  });

  it("keeps the draft and pinned references per session tab", async () => {
    renderPanel();
    await screen.findByRole("tab", { name: "测试会话" });

    const input = await screen.findByLabelText("聊天输入");
    fireEvent.change(input, { target: { value: "A 的草稿" } });
    const library = await openLibrary();
    fireEvent.click(within(library).getByRole("button", { name: "第二个会话" }));
    await screen.findByRole("tab", { name: "第二个会话" });

    expect((screen.getByLabelText("聊天输入") as HTMLTextAreaElement).value).toBe("");
    fireEvent.change(screen.getByLabelText("聊天输入"), { target: { value: "B 的草稿" } });

    fireEvent.click(screen.getByRole("tab", { name: "测试会话" }));
    expect((screen.getByLabelText("聊天输入") as HTMLTextAreaElement).value).toBe("A 的草稿");

    fireEvent.click(screen.getByRole("tab", { name: "第二个会话" }));
    expect((screen.getByLabelText("聊天输入") as HTMLTextAreaElement).value).toBe("B 的草稿");

    // 每次切页签都会触发消息拉取/草稿落位；在测试结束前把它们冲干净。
    await act(async () => {
      await Promise.resolve();
      await Promise.resolve();
    });
  });

  it("lists every loaded session without a search box", async () => {
    renderPanel();
    await screen.findByRole("tab", { name: "测试会话" });
    const library = await openLibrary();

    expect(within(library).queryByRole("searchbox")).toBeNull();
    expect(within(library).getByRole("button", { name: "测试会话" })).toBeTruthy();
    expect(within(library).getByRole("button", { name: "第二个会话" })).toBeTruthy();
  });

  it("renames a session from the library and updates its tab title", async () => {
    clientMocks.patchChatSession.mockResolvedValueOnce({ ...SESSION, title: "新标题" });
    renderPanel();
    await screen.findByRole("tab", { name: "测试会话" });
    const library = await openLibrary();
    const row = within(library).getByText("测试会话").closest("li");
    if (row === null) throw new Error("session row was not rendered");

    fireEvent.click(within(row).getByRole("button", { name: "重命名" }));
    const input = within(row).getByLabelText("新的会话标题");
    fireEvent.change(input, { target: { value: "新标题" } });
    fireEvent.click(within(row).getByRole("button", { name: "保存" }));

    await waitFor(() => {
      expect(clientMocks.patchChatSession).toHaveBeenCalledWith("chat_1", { title: "新标题" });
    });
    expect(await screen.findByRole("tab", { name: "新标题" })).toBeTruthy();
  });

  it("deletes a session only after the inline confirmation", async () => {
    renderPanel();
    await screen.findByRole("tab", { name: "测试会话" });
    const library = await openLibrary();
    const row = within(library).getByText("测试会话").closest("li");
    if (row === null) throw new Error("session row was not rendered");

    fireEvent.click(within(row).getByRole("button", { name: "删除" }));
    expect(clientMocks.deleteChatSession).not.toHaveBeenCalled();
    fireEvent.click(within(row).getByRole("button", { name: "确认删除" }));

    await waitFor(() => expect(clientMocks.deleteChatSession).toHaveBeenCalledWith("chat_1"));
    await waitFor(() => expect(screen.queryByRole("tab", { name: "测试会话" })).toBeNull());
  });

  it("shows the true loaded/total scope and loads older sessions", async () => {
    clientMocks.listChatSessions
      .mockResolvedValueOnce({ items: [SESSION, OTHER], total: 3 })
      .mockResolvedValueOnce({ items: [SESSION, OTHER], total: 3 })
      .mockResolvedValueOnce({
        items: [{ ...SESSION, session_id: "chat_3", title: "更早会话", updated_at: "2026-11-06T00:00:00+00:00" }],
        total: 3,
      });
    renderPanel();
    await screen.findByRole("tab", { name: "测试会话" });
    const library = await openLibrary();

    expect(within(library).getByText(/已载入 2 \/ 3/)).toBeTruthy();
    fireEvent.click(within(library).getByRole("button", { name: "加载更早会话" }));

    expect(await within(library).findByRole("button", { name: "更早会话" })).toBeTruthy();
    await waitFor(() => expect(within(library).queryByRole("button", { name: "加载更早会话" })).toBeNull());
  });

  it("does not claim there are no sessions when the list read failed", async () => {
    clientMocks.listChatSessions.mockRejectedValue(new Error("会话列表读取失败"));
    renderPanel();

    expect(await screen.findByText("会话列表读取失败")).toBeTruthy();
    expect(screen.getByText("会话列表没读到")).toBeTruthy();
    expect(screen.queryByText(/还没有会话/)).toBeNull();
  });

  it("keeps the draft when the gateway rejects the send", async () => {
    clientMocks.openChatMessageStream.mockRejectedValue(new Error("网关拒绝"));
    renderPanel();
    await screen.findByRole("tab", { name: "测试会话" });

    const input = await screen.findByLabelText("聊天输入");
    fireEvent.change(input, { target: { value: "别丢的问题" } });
    fireEvent.submit(input.closest("form") as HTMLFormElement);

    expect(await screen.findByText("网关拒绝")).toBeTruthy();
    await waitFor(() => {
      expect((screen.getByLabelText("聊天输入") as HTMLTextAreaElement).value).toBe("别丢的问题");
    });
  });

  it("sends with the report reference and clears the chips", async () => {
    renderPanel({ pendingReferenceFromReport: "rpt_x" });
    await screen.findByRole("tab", { name: "测试会话" });
    await screen.findByLabelText("待引用报告");

    const input = screen.getByLabelText("聊天输入");
    fireEvent.change(input, { target: { value: "这份报告结论是什么" } });
    fireEvent.submit(input.closest("form") as HTMLFormElement);

    await waitFor(() => {
      expect(clientMocks.openChatMessageStream).toHaveBeenCalledWith(
        "chat_1",
        { content: "这份报告结论是什么", referenced_report_ids: ["rpt_x"] },
        expect.anything(),
        expect.anything(),
      );
    });
    await waitFor(() => expect(screen.queryByLabelText("待引用报告")).toBeNull());
  });

  it("closes the reference picker before the panel on Escape", async () => {
    const { onClose } = renderPanel();
    await screen.findByRole("tab", { name: "测试会话" });
    const referenceButton = screen.getByRole("button", { name: "引用报告" }) as HTMLButtonElement;
    await waitFor(() => expect(referenceButton.disabled).toBe(false));
    fireEvent.click(referenceButton);
    expect(await screen.findByRole("region", { name: "引用报告" })).toBeTruthy();

    fireEvent.keyDown(document, { key: "Escape" });

    await waitFor(() => expect(screen.queryByRole("region", { name: "引用报告" })).toBeNull());
    expect(onClose).not.toHaveBeenCalled();
  });

  it("does not close the library when Escape happens outside the panel", async () => {
    renderPanel();
    await screen.findByRole("tab", { name: "测试会话" });
    await openLibrary();
    expect(document.activeElement).toBe(document.body);

    fireEvent.keyDown(document, { key: "Escape" });

    expect(screen.getByRole("region", { name: "全部会话" })).toBeTruthy();
  });

  it("closes the library on Escape from a row and returns focus to the active tab", async () => {
    renderPanel();
    await screen.findByRole("tab", { name: "测试会话" });
    const library = await openLibrary();
    within(library).getByRole("button", { name: "测试会话" }).focus();

    fireEvent.keyDown(document, { key: "Escape" });

    await waitFor(() => expect(screen.queryByRole("region", { name: "全部会话" })).toBeNull());
    await waitFor(() => expect(document.activeElement).toBe(screen.getByRole("tab", { name: "测试会话" })));
  });

  it("lets the library's delete confirmation consume Escape before closing the library", async () => {
    renderPanel();
    await screen.findByRole("tab", { name: "测试会话" });
    const library = await openLibrary();
    const row = within(library).getByText("测试会话").closest("li");
    if (row === null) throw new Error("session row was not rendered");
    fireEvent.click(within(row).getByRole("button", { name: "删除" }));
    expect(within(row).getByText(/此操作不可撤销/)).toBeTruthy();

    fireEvent.keyDown(document, { key: "Escape" });

    expect(screen.getByRole("region", { name: "全部会话" })).toBeTruthy();
    expect(within(row).queryByText(/此操作不可撤销/)).toBeNull();
  });

  it("focuses the new tab after opening a session from the library", async () => {
    renderPanel();
    await screen.findByRole("tab", { name: "测试会话" });
    const library = await openLibrary();

    fireEvent.click(within(library).getByRole("button", { name: "第二个会话" }));

    const tab = await screen.findByRole("tab", { name: "第二个会话" });
    await waitFor(() => expect(document.activeElement).toBe(tab));
    await act(async () => {
      await Promise.resolve();
    });
  });

  it("returns focus to the reference trigger after Escape closes the picker", async () => {
    renderPanel();
    await screen.findByRole("tab", { name: "测试会话" });
    await waitFor(() => expect(screen.queryByText("正在载入会话……")).toBeNull());
    fireEvent.click(screen.getByRole("button", { name: "引用报告" }));

    expect(await screen.findByRole("region", { name: "引用报告" })).toBeTruthy();
    fireEvent.keyDown(document, { key: "Escape" });

    await waitFor(() => expect(screen.queryByRole("region", { name: "引用报告" })).toBeNull());
    await waitFor(() => expect(document.activeElement).toBe(screen.getByRole("button", { name: "引用报告" })));
  });

  it("lets the tab overflow menu consume Escape before collapsing the panel", async () => {
    const scrollWidth = vi.spyOn(Element.prototype, "scrollWidth", "get").mockReturnValue(500);
    const clientWidth = vi.spyOn(Element.prototype, "clientWidth", "get").mockReturnValue(100);
    try {
      const { onClose } = renderPanel();
      await screen.findByRole("tab", { name: "测试会话" });
      fireEvent.click(await screen.findByRole("button", { name: "更多会话" }));
      screen.getByRole("menuitem", { name: "测试会话" }).focus();

      fireEvent.keyDown(document, { key: "Escape" });

      // 等菜单真正卸载：它的 document 级 Escape 监听在 effect cleanup 里移除，
      // 不等就会把 preventDefault 泄漏给同文件的下一个 Escape 用例。
      await waitFor(() => expect(screen.queryByRole("menu")).toBeNull());
      expect(onClose).not.toHaveBeenCalled();
    } finally {
      scrollWidth.mockRestore();
      clientWidth.mockRestore();
    }
  });

  it("collapses on Escape only when focus is inside the panel", async () => {
    const { onClose } = renderPanel();
    await screen.findByRole("tab", { name: "测试会话" });

    fireEvent.keyDown(document, { key: "Escape" });
    expect(onClose).not.toHaveBeenCalled();

    const input = screen.getByLabelText("聊天输入") as HTMLTextAreaElement;
    await waitFor(() => expect(input.disabled).toBe(false));
    input.focus();
    expect(document.activeElement).toBe(input);
    fireEvent.keyDown(document, { key: "Escape" });
    expect(onClose).toHaveBeenCalledTimes(1);
  });

  it("preserves newly typed draft text if the user edits while an async send is in flight", async () => {
    let resolveSend!: () => void;
    clientMocks.openChatMessageStream.mockImplementationOnce(
      () =>
        new Promise((resolve) => {
          resolveSend = () => resolve(null);
        }),
    );
    renderPanel();
    await screen.findByRole("tab", { name: "测试会话" });

    const input = screen.getByLabelText("聊天输入") as HTMLTextAreaElement;
    await waitFor(() => expect(input.disabled).toBe(false));
    fireEvent.change(input, { target: { value: "第一句问题" } });
    fireEvent.submit(input.closest("form") as HTMLFormElement);

    fireEvent.change(input, { target: { value: "等待期间新敲的追问" } });
    await act(async () => {
      resolveSend();
    });

    expect((screen.getByLabelText("聊天输入") as HTMLTextAreaElement).value).toBe("等待期间新敲的追问");
  });
});

describe("ChatPanel messages", () => {
  const MESSAGE_SESSION = {
    session_id: "chat_1",
    title: "测试会话",
    model: "deepseek-flash",
    web_enabled: false,
    created_at: "2026-11-07T00:00:00+00:00",
    updated_at: "2026-11-07T00:00:00+00:00",
  };

  beforeEach(() => {
    vi.resetAllMocks();
    window.localStorage.clear();
    clientMocks.listChatSessions.mockResolvedValue({ items: [MESSAGE_SESSION], total: 1 });
    clientMocks.getChatSession.mockResolvedValue(MESSAGE_SESSION);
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
            turn_id: "",
            attachments: [],
            edited: false,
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
            partial: false,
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
            partial: false,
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
          {
            kind: "user",
            seq: 1,
            message_id: "u1",
            content: "问",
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
            partial: false,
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
        await new Promise(() => {});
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
        await new Promise(() => {});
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

describe("ChatPanel retry", () => {
  const RETRY_SESSION = {
    session_id: "chat_1",
    title: "测试会话",
    model: "deepseek-flash",
    web_enabled: false,
    created_at: "2026-11-07T00:00:00+00:00",
    updated_at: "2026-11-07T00:00:00+00:00",
  };

  beforeEach(() => {
    vi.resetAllMocks();
    window.localStorage.clear();
    clientMocks.listChatSessions.mockResolvedValue({ items: [RETRY_SESSION], total: 1 });
    clientMocks.getChatSession.mockResolvedValue(RETRY_SESSION);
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
            {
              kind: "user",
              seq: 1,
              message_id: "u1",
              content: "问",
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
              content: "问",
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

describe("ChatPanel interactions", () => {
  const INTERACTION_SESSION = {
    session_id: "chat_000000000001",
    title: "主会话",
    model: "deepseek-flash",
    web_enabled: false,
    has_active_turn: false,
    created_at: "2026-11-07T00:00:00+00:00",
    updated_at: "2026-11-07T00:00:03+00:00",
  };

  function renderInteractionPanel(overrides: Partial<ComponentProps<typeof ChatPanel>> = {}) {
    return renderPanel({
      availableModels: ["deepseek-flash", "deepseek-v4-pro"],
      visionModels: ["deepseek-flash"],
      ...overrides,
    });
  }

  beforeEach(() => {
    vi.resetAllMocks();
    window.localStorage.clear();
    Object.defineProperty(URL, "createObjectURL", {
      configurable: true,
      value: vi.fn(() => "blob:draft-img"),
    });
    Object.defineProperty(URL, "revokeObjectURL", {
      configurable: true,
      value: vi.fn(),
    });
    clientMocks.listChatSessions.mockResolvedValue({ items: [INTERACTION_SESSION], total: 1 });
    clientMocks.getChatSession.mockResolvedValue(INTERACTION_SESSION);
    clientMocks.fetchChatMessages.mockResolvedValue(projection());
    clientMocks.createChatSession.mockImplementation(async (input: { sessionId?: string } = {}) => ({
      ...INTERACTION_SESSION,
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

    renderInteractionPanel();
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
    renderInteractionPanel();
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

    renderInteractionPanel();

    expect(await screen.findByText("会话事件格式比当前网关更新，请升级网关后再续传。")).toBeTruthy();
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
            attachments: [],
            edited: false,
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
            partial: false,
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

    renderInteractionPanel();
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
      ...INTERACTION_SESSION,
      session_id: "chat_000000000002",
      title: "后台会话",
      updated_at: "2026-11-07T00:00:02+00:00",
      has_active_turn: true,
    };
    const bgSettled = { ...bgGenerating, has_active_turn: false };
    clientMocks.listChatSessions
      .mockResolvedValueOnce({ items: [INTERACTION_SESSION], total: 1 })
      .mockResolvedValueOnce({ items: [INTERACTION_SESSION, bgGenerating], total: 2 })
      .mockResolvedValueOnce({ items: [INTERACTION_SESSION, bgSettled], total: 2 });
    clientMocks.stopChatTurn.mockRejectedValueOnce(
      new GatewayRequestError("会话当前没有进行中的生成", { status: 409, kind: "unknown" }),
    );

    renderInteractionPanel();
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
    const view = renderInteractionPanel({ defaultModel: "", settingsLoadFailed: true, onRetrySettings });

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
