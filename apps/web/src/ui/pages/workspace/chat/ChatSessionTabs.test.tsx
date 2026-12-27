import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { useState } from "react";
import { beforeAll, describe, expect, it, vi } from "vitest";

import { ChatSessionTabs } from "./ChatSessionTabs";
import type { ChatTab } from "./chat-tab-types";

beforeAll(() => {
  Element.prototype.scrollIntoView = vi.fn();
});

const TABS: ChatTab[] = [
  { id: "chat_a", kind: "session", title: "会话 A" },
  { id: "chat_b", kind: "session", title: "会话 B" },
];

function Harness({ onNew = vi.fn() }: { onNew?: () => void }) {
  const [tabs, setTabs] = useState<ChatTab[]>(TABS);
  const [activeTabId, setActiveTabId] = useState<string | null>("chat_a");
  const [libraryOpen, setLibraryOpen] = useState(false);

  const closeTab = (tabId: string) => {
    const index = tabs.findIndex((tab) => tab.id === tabId);
    const nextTabs = tabs.filter((tab) => tab.id !== tabId);
    setTabs(nextTabs);
    if (activeTabId === tabId) {
      setActiveTabId(nextTabs[index]?.id ?? nextTabs[index - 1]?.id ?? null);
    }
  };

  return (
    <ChatSessionTabs
      tabs={tabs}
      activeTabId={activeTabId}
      libraryOpen={libraryOpen}
      onActivate={setActiveTabId}
      onCloseTab={closeTab}
      onNew={onNew}
      onToggleLibrary={() => setLibraryOpen((current) => !current)}
      onCollapse={vi.fn()}
    />
  );
}

describe("ChatSessionTabs", () => {
  it("renders a tablist with the active tab and a sibling close button", () => {
    render(<Harness />);

    const tab = screen.getByRole("tab", { name: "会话 A" });
    const close = screen.getByRole("button", { name: "关闭页签「会话 A」，不会删除会话" });
    expect(tab.getAttribute("aria-selected")).toBe("true");
    expect(tab.getAttribute("aria-controls")).toBe("workspace-chat-session-panel");
    expect(tab.contains(close)).toBe(false);
    expect(close.getAttribute("title")).toBe("关闭页签「会话 A」，不会删除会话");
    expect(screen.getByRole("tablist", { name: "会话页签" })).toBeTruthy();
  });

  it("uses the draft close label without claiming a server session", () => {
    const draft: ChatTab = { id: "chat_draft", kind: "draft", title: "新会话" };
    render(
      <ChatSessionTabs
        tabs={[draft]}
        activeTabId={draft.id}
        libraryOpen={false}
        onActivate={vi.fn()}
        onCloseTab={vi.fn()}
        onNew={vi.fn()}
        onToggleLibrary={vi.fn()}
        onCollapse={vi.fn()}
      />,
    );

    expect(screen.getByRole("button", { name: "关闭页签「新会话」" })).toBeTruthy();
    expect(screen.queryByText(/不会删除会话/)).toBeNull();
  });

  it("moves and activates with Arrow/Home/End", () => {
    render(<Harness />);
    const first = screen.getByRole("tab", { name: "会话 A" });
    const second = screen.getByRole("tab", { name: "会话 B" });

    fireEvent.keyDown(first, { key: "ArrowRight" });
    expect(second.getAttribute("aria-selected")).toBe("true");
    expect(document.activeElement).toBe(second);

    fireEvent.keyDown(second, { key: "Home" });
    expect(first.getAttribute("aria-selected")).toBe("true");
    expect(document.activeElement).toBe(first);

    fireEvent.keyDown(first, { key: "End" });
    expect(second.getAttribute("aria-selected")).toBe("true");
  });

  it("moves focus to the neighbour after closing the active tab", () => {
    render(<Harness />);

    fireEvent.click(screen.getByRole("button", { name: "关闭页签「会话 A」，不会删除会话" }));

    const remaining = screen.getByRole("tab", { name: "会话 B" });
    expect(remaining.getAttribute("aria-selected")).toBe("true");
    expect(document.activeElement).toBe(remaining);
  });

  it("moves focus to a neighbour after closing an inactive tab", () => {
    render(<Harness />);

    fireEvent.click(screen.getByRole("button", { name: "关闭页签「会话 B」，不会删除会话" }));

    expect(document.activeElement).toBe(screen.getByRole("tab", { name: "会话 A" }));
  });

  it("moves focus to the new button after closing every tab", () => {
    render(<Harness />);

    fireEvent.click(screen.getByRole("button", { name: "关闭页签「会话 A」，不会删除会话" }));
    fireEvent.click(screen.getByRole("button", { name: "关闭页签「会话 B」，不会删除会话" }));

    expect(document.activeElement).toBe(screen.getByRole("button", { name: "新建会话" }));
  });

  it("closes the overflow menu on Escape and marks it as an inner layer", () => {
    const scrollWidth = vi.spyOn(Element.prototype, "scrollWidth", "get").mockReturnValue(500);
    const clientWidth = vi.spyOn(Element.prototype, "clientWidth", "get").mockReturnValue(100);
    try {
      render(<Harness />);
      fireEvent.click(screen.getByRole("button", { name: "更多会话" }));
      expect(screen.getByRole("menu")).toBeTruthy();
      expect(document.querySelector('[data-chat-inner-layer="true"]')).toBeTruthy();

      fireEvent.keyDown(document, { key: "Escape" });

      expect(screen.queryByRole("menu")).toBeNull();
      expect(document.querySelector('[data-chat-inner-layer="true"]')).toBeNull();
    } finally {
      scrollWidth.mockRestore();
      clientWidth.mockRestore();
    }
  });

  it("marks the scrollable edge and pans horizontally on a vertical wheel", async () => {
    const scrollWidth = vi.spyOn(Element.prototype, "scrollWidth", "get").mockReturnValue(500);
    const clientWidth = vi.spyOn(Element.prototype, "clientWidth", "get").mockReturnValue(100);
    const scrollBy = vi.fn();
    Object.defineProperty(Element.prototype, "scrollBy", {
      configurable: true,
      value: scrollBy,
    });
    try {
      render(<Harness />);
      const tablist = screen.getByRole("tablist", { name: "会话页签" });
      await waitFor(() => expect(tablist.getAttribute("data-scroll")).toBe("end"));

      fireEvent.wheel(tablist, { deltaY: 100 });

      expect(scrollBy).toHaveBeenCalledWith({ left: 60, behavior: "auto" });
      expect(screen.getByRole("button", { name: "收起" })).toBeTruthy();
    } finally {
      scrollWidth.mockRestore();
      clientWidth.mockRestore();
      delete (Element.prototype as { scrollBy?: unknown }).scrollBy;
    }
  });

  it("toggles the library label and invokes the local new-tab action", () => {
    const onNew = vi.fn();
    render(<Harness onNew={onNew} />);

    const toggle = screen.getByRole("button", { name: "全部会话" });
    fireEvent.click(toggle);
    expect(screen.getByRole("button", { name: "返回会话" })).toBeTruthy();

    fireEvent.click(screen.getByRole("button", { name: "新建会话" }));
    expect(onNew).toHaveBeenCalledTimes(1);
  });
});
