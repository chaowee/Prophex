import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import { ChatMessageList } from "./ChatMessageList";

function renderList() {
  const view = render(
    <ChatMessageList
      activeSessionId="chat_1"
      activeTabId="chat_1"
      isLoadingMessages={false}
      isLoadingSessions={false}
      isVisible={false}
      items={[]}
      referencedReports={{}}
      retryableTurnId={null}
      scrollToBottomToken={0}
      sessionsCount={1}
      sessionsLoaded
      streamStatus="idle"
      streaming={null}
      onEditTurn={vi.fn(async () => undefined)}
      onRetryTurn={vi.fn(async () => undefined)}
    />,
  );
  const scroller = view.container.querySelector(".chat-panel__messages") as HTMLDivElement;
  Object.defineProperty(scroller, "scrollHeight", { configurable: true, value: 1000 });
  Object.defineProperty(scroller, "clientHeight", { configurable: true, value: 400 });
  Object.defineProperty(scroller, "scrollTop", {
    configurable: true,
    writable: true,
    value: 0,
  });
  return { ...view, scroller };
}

describe("ChatMessageList", () => {
  it("keeps the back-to-bottom control outside the scroll container", async () => {
    const { container, scroller } = renderList();

    fireEvent.scroll(scroller);
    const jump = await waitFor(() => {
      const element = container.querySelector(".chat-panel__jump");
      expect(element).not.toBeNull();
      return element as HTMLElement;
    });

    expect(jump.closest(".chat-panel__messages")).toBeNull();
    expect(jump.isConnected).toBe(true);
    expect(jump.parentElement?.classList.contains("chat-panel__message-area")).toBe(true);
    expect(screen.getByRole("button", { name: "回到底部" })).toBeTruthy();

    scroller.scrollTop = 600;
    fireEvent.scroll(scroller);
    await waitFor(() => expect(screen.queryByRole("button", { name: "回到底部" })).toBeNull());
  });
});
