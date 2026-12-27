import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import { ChatSessionLibrary } from "./ChatSessionLibrary";

const SESSION = (sessionId: string, title: string, updatedAt = "2026-11-07T00:00:00+00:00") => ({
  session_id: sessionId,
  title,
  model: "deepseek-flash",
  web_enabled: false,
  has_active_turn: false,
  created_at: "2026-11-07T00:00:00+00:00",
  updated_at: updatedAt,
});

function renderLibrary(overrides: Partial<Parameters<typeof ChatSessionLibrary>[0]> = {}) {
  const onOpen = vi.fn();
  const onRename = vi.fn(async () => undefined);
  const onRemove = vi.fn(async () => undefined);
  const onLoadMore = vi.fn(async () => undefined);
  render(
    <ChatSessionLibrary
      sessions={[SESSION("chat_a", "会话 A"), SESSION("chat_b", "会话 B")]}
      sessionsTotal={2}
      sessionsLoaded
      activeSessionId="chat_a"
      openSessionIds={["chat_a"]}
      hasMoreSessions={false}
      isLoadingSessions={false}
      isLoadingMoreSessions={false}
      onOpen={onOpen}
      onRename={onRename}
      onRemove={onRemove}
      onLoadMore={onLoadMore}
      {...overrides}
    />,
  );
  return { onOpen, onRename, onRemove, onLoadMore };
}

describe("ChatSessionLibrary", () => {
  it("lists every loaded session without a search box or empty header bar", () => {
    renderLibrary();

    expect(screen.getByRole("button", { name: "会话 A" })).toBeTruthy();
    expect(screen.getByRole("button", { name: "会话 B" })).toBeTruthy();
    expect(screen.queryByRole("searchbox")).toBeNull();
    expect(document.querySelector(".chat-session-library__head")).toBeNull();
  });

  it("states the loaded scope without promising a search", () => {
    renderLibrary({ sessionsTotal: 5, hasMoreSessions: true });

    expect(document.querySelector(".chat-session-library__head")).not.toBeNull();
    expect(screen.getByText(/已载入 2 \/ 5；可加载更早会话。/)).toBeTruthy();
  });

  it("opens a session and marks the active one", () => {
    const { onOpen } = renderLibrary();

    fireEvent.click(screen.getByRole("button", { name: "会话 B" }));

    expect(onOpen).toHaveBeenCalledWith("chat_b");
    expect(screen.getByRole("button", { name: "会话 A" }).getAttribute("aria-current")).toBe("true");
  });

  it("renames a session inline", async () => {
    const { onRename } = renderLibrary();
    const row = screen.getByRole("button", { name: "会话 A" }).closest("li");
    if (row === null) throw new Error("row missing");

    fireEvent.click(within(row).getByRole("button", { name: "重命名" }));
    fireEvent.change(within(row).getByLabelText("新的会话标题"), { target: { value: "新标题" } });
    fireEvent.click(within(row).getByRole("button", { name: "保存" }));

    await waitFor(() => expect(onRename).toHaveBeenCalledWith("chat_a", "新标题"));
  });

  it("requires the inline delete confirmation and keeps it open after a failure", async () => {
    const onRemove = vi.fn(async () => {
      throw new Error("该会话正在生成");
    });
    renderLibrary({ onRemove });
    const row = screen.getByRole("button", { name: "会话 A" }).closest("li");
    if (row === null) throw new Error("row missing");

    fireEvent.click(within(row).getByRole("button", { name: "删除" }));
    expect(onRemove).not.toHaveBeenCalled();
    fireEvent.click(within(row).getByRole("button", { name: "确认删除" }));

    await waitFor(() => expect(onRemove).toHaveBeenCalledWith("chat_a"));
    expect(within(row).getByText(/删除该会话与全部记录？/)).toBeTruthy();
  });

  it("puts the confirmation outside the row actions and focuses cancel", () => {
    renderLibrary();
    const row = screen.getByRole("button", { name: "会话 A" }).closest("li");
    if (row === null) throw new Error("row missing");

    fireEvent.click(within(row).getByRole("button", { name: "删除" }));

    const actions = row.querySelector(".chat-session-library__actions");
    expect(actions?.querySelector(".inline-confirm")).toBeNull();
    expect(within(row).getByRole("group", { name: /删除该会话与全部记录/ })).toBeTruthy();
    expect(document.activeElement).toBe(within(row).getByRole("button", { name: "取消" }));
  });

  it("cancels the inline confirmation and returns focus to delete", async () => {
    const { onRemove } = renderLibrary();
    const row = screen.getByRole("button", { name: "会话 A" }).closest("li");
    if (row === null) throw new Error("row missing");
    const deleteButton = within(row).getByRole("button", { name: "删除" });

    fireEvent.click(deleteButton);
    fireEvent.click(within(row).getByRole("button", { name: "取消" }));

    await waitFor(() => expect(within(row).queryByRole("group")).toBeNull());
    await waitFor(() => expect(document.activeElement).toBe(deleteButton));
    expect(onRemove).not.toHaveBeenCalled();
  });

  it("cancels the inline confirmation with Escape without deleting", async () => {
    const { onRemove } = renderLibrary();
    const row = screen.getByRole("button", { name: "会话 A" }).closest("li");
    if (row === null) throw new Error("row missing");

    fireEvent.click(within(row).getByRole("button", { name: "删除" }));
    fireEvent.keyDown(within(row).getByRole("button", { name: "取消" }), { key: "Escape" });

    await waitFor(() => expect(within(row).queryByRole("group")).toBeNull());
    expect(onRemove).not.toHaveBeenCalled();
  });

  it("keeps the confirmation open and disables both actions while deleting", async () => {
    let resolveDelete: (() => void) | undefined;
    const onRemove = vi.fn(
      () =>
        new Promise<void>((resolve) => {
          resolveDelete = resolve;
        }),
    );
    renderLibrary({ onRemove });
    const row = screen.getByRole("button", { name: "会话 A" }).closest("li");
    if (row === null) throw new Error("row missing");

    fireEvent.click(within(row).getByRole("button", { name: "删除" }));
    fireEvent.click(within(row).getByRole("button", { name: "确认删除" }));

    const busy = await within(row).findByRole("button", { name: "正在删除……" });
    expect(busy.hasAttribute("disabled")).toBe(true);
    expect(within(row).getByRole("button", { name: "取消" }).hasAttribute("disabled")).toBe(true);
    fireEvent.keyDown(busy, { key: "Escape" });
    expect(within(row).getByRole("group")).toBeTruthy();

    resolveDelete?.();
    await waitFor(() => expect(document.activeElement).toBe(screen.getByRole("button", { name: "会话 A" })));
  });

  it("deletes only the chosen session after confirmation and focuses the first row", async () => {
    const { onRemove } = renderLibrary();
    const row = screen.getByRole("button", { name: "会话 A" }).closest("li");
    if (row === null) throw new Error("row missing");

    fireEvent.click(within(row).getByRole("button", { name: "删除" }));
    fireEvent.click(within(row).getByRole("button", { name: "确认删除" }));

    await waitFor(() => expect(onRemove).toHaveBeenCalledWith("chat_a"));
    expect(onRemove).toHaveBeenCalledTimes(1);
    expect(document.activeElement).toBe(screen.getByRole("button", { name: "会话 A" }));
  });

  it("loads older sessions from the bottom action", async () => {
    const { onLoadMore } = renderLibrary({ sessionsTotal: 3, hasMoreSessions: true });
    fireEvent.click(screen.getByRole("button", { name: "加载更早会话" }));
    await waitFor(() => expect(onLoadMore).toHaveBeenCalledTimes(1));
  });

  it("distinguishes loading, read failure and genuinely empty", () => {
    const { unmount } = render(
      <ChatSessionLibrary
        sessions={[]}
        sessionsTotal={0}
        sessionsLoaded={false}
        activeSessionId={null}
        openSessionIds={[]}
        hasMoreSessions={false}
        isLoadingSessions
        isLoadingMoreSessions={false}
        onOpen={vi.fn()}
        onRename={vi.fn(async () => undefined)}
        onRemove={vi.fn(async () => undefined)}
        onLoadMore={vi.fn(async () => undefined)}
      />,
    );
    expect(screen.getByText("正在读取会话列表……")).toBeTruthy();
    unmount();

    renderLibrary({
      sessions: [],
      sessionsTotal: 0,
      sessionsLoaded: false,
      listError: { kind: "key", zh: "列表没读到" },
    });
    expect(screen.getByText("会话列表没读到")).toBeTruthy();
    expect(screen.getByText("列表没读到")).toBeTruthy();
    expect(screen.queryByText(/还没有会话/)).toBeNull();
  });
});
