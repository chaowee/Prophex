import { renderHook } from "@testing-library/react";
import type { RefObject } from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { useChatSessionFade } from "./use-chat-session-fade";

const originalAnimate = Element.prototype.animate;
let animateSpy: ReturnType<typeof vi.fn>;

function containerRef(): { ref: RefObject<HTMLElement | null>; element: HTMLDivElement } {
  const element = document.createElement("div");
  const ref = { current: element };
  return { ref, element };
}

beforeEach(() => {
  animateSpy = vi.fn(() => ({ cancel: vi.fn() }) as unknown as Animation);
  Object.defineProperty(Element.prototype, "animate", { configurable: true, writable: true, value: animateSpy });
});

afterEach(() => {
  if (originalAnimate) {
    Object.defineProperty(Element.prototype, "animate", { configurable: true, writable: true, value: originalAnimate });
  } else {
    delete (Element.prototype as { animate?: unknown }).animate;
  }
});

describe("useChatSessionFade", () => {
  it("skips the first mount and fades after the next session projection lands", () => {
    const { ref } = containerRef();
    const { rerender } = renderHook(
      ({ activeSessionId, isLoadingMessages }) =>
        useChatSessionFade({ containerRef: ref, activeSessionId, isLoadingMessages, isVisible: true }),
      { initialProps: { activeSessionId: "chat_a", isLoadingMessages: false } },
    );
    expect(animateSpy).not.toHaveBeenCalled();

    rerender({ activeSessionId: "chat_b", isLoadingMessages: true });
    expect(animateSpy).not.toHaveBeenCalled();

    rerender({ activeSessionId: "chat_b", isLoadingMessages: false });
    expect(animateSpy).toHaveBeenCalledWith(
      [{ opacity: 0 }, { opacity: 1 }],
      expect.objectContaining({ duration: 140 }),
    );
  });
});
