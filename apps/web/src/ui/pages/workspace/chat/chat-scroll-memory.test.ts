import { describe, expect, it } from "vitest";

import { captureChatScroll, restoreChatScroll } from "./chat-scroll-memory";

function element(seq: string, top: number, bottom: number): HTMLElement {
  return {
    dataset: { seq },
    getBoundingClientRect: () => ({
      top,
      bottom,
      left: 0,
      right: 0,
      width: 0,
      height: bottom - top,
      x: 0,
      y: top,
      toJSON: () => ({}),
    }),
  } as unknown as HTMLElement;
}

function container(elements: HTMLElement[], scrollTop = 100): HTMLElement {
  return {
    scrollTop,
    scrollHeight: 1000,
    clientHeight: 300,
    getBoundingClientRect: () => ({
      top: 10,
      bottom: 310,
      left: 0,
      right: 0,
      width: 0,
      height: 300,
      x: 0,
      y: 10,
      toJSON: () => ({}),
    }),
    querySelectorAll: () => elements,
    querySelector: (selector: string) => {
      const match = /data-seq="([^"]+)"/.exec(selector);
      if (match === null) return null;
      return elements.find((item) => item.dataset.seq === match[1]) ?? null;
    },
  } as unknown as HTMLElement;
}

describe("chat scroll memory", () => {
  it("captures the first visible message and restores by its anchor", () => {
    const first = element("1", -100, -20);
    const second = element("2", 40, 100);
    const containerElement = container([first, second]);
    const position = captureChatScroll(containerElement);
    expect(position).toEqual({ anchorKey: "seq:2", anchorTop: 30, scrollTop: 100 });

    const moved = container([element("2", 80, 140)], 100);
    expect(restoreChatScroll(moved, position)).toBe(true);
    expect(moved.scrollTop).toBe(140);
  });

  it("falls back to the pixel position when the anchor is gone", () => {
    const containerElement = container([]);
    expect(restoreChatScroll(containerElement, { anchorKey: "seq:9", anchorTop: 0, scrollTop: 400 })).toBe(false);
    expect(containerElement.scrollTop).toBe(400);
  });

  it("keeps scrollTop when there is no message yet", () => {
    const containerElement = container([], 250);
    expect(captureChatScroll(containerElement)).toEqual({
      anchorKey: "",
      anchorTop: 0,
      scrollTop: 250,
    });
  });
});
