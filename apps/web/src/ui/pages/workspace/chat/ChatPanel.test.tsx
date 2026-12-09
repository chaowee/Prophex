/**
 * ChatPanel 的壳层行为：非模态面板、会话页签、会话库、每页签草稿、
 * 报告引用入口与 Escape 分层。消息流/重试的细节分别在 `.messages` / `.retry` 测试里。
 */

import { act, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import type { ComponentProps } from "react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { ChatPanel } from "./ChatPanel";
import type { ChatMessagesResponse } from "./chat-types";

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
  return { items: [], referenced_reports: {}, retryable_turn_id: null, ...overrides };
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
    vi.clearAllMocks();
    clientMocks.listChatSessions.mockResolvedValue({ items: [SESSION, OTHER], total: 2 });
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
