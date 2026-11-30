import { render } from "@testing-library/react";
import { useRef } from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { useFlip } from "./use-flip";

function List({ ids, contextKey }: { ids: string[]; contextKey: string }) {
  const ref = useRef<HTMLDivElement | null>(null);
  useFlip(ref, ids.join(","), ".row", (node) => node.dataset.rowId ?? "", contextKey);
  return (
    <div ref={ref}>
      {ids.map((id) => (
        <div key={id} data-row-id={id} className="row">
          {id}
        </div>
      ))}
    </div>
  );
}

function defineTops(container: HTMLElement, tops: Record<string, number>) {
  for (const node of container.querySelectorAll<HTMLElement>(".row")) {
    const id = node.dataset.rowId ?? "";
    Object.defineProperty(node, "offsetTop", { configurable: true, get: () => tops[id] ?? 0 });
  }
}

function HorizontalList({ ids }: { ids: string[] }) {
  const ref = useRef<HTMLDivElement | null>(null);
  useFlip(ref, ids.join(","), ".row", (node) => node.dataset.rowId ?? "", "", "x");
  return (
    <div ref={ref}>
      {ids.map((id) => (
        <div key={id} data-row-id={id} className="row">
          {id}
        </div>
      ))}
    </div>
  );
}

function defineLefts(container: HTMLElement, lefts: Record<string, number>) {
  for (const node of container.querySelectorAll<HTMLElement>(".row")) {
    const id = node.dataset.rowId ?? "";
    Object.defineProperty(node, "offsetLeft", { configurable: true, get: () => lefts[id] ?? 0 });
  }
}

const originalAnimate = Element.prototype.animate;
let animateSpy: ReturnType<typeof vi.fn>;

beforeEach(() => {
  animateSpy = vi.fn(() => ({ cancel: vi.fn() }) as unknown as Animation);
  Object.defineProperty(Element.prototype, "animate", { configurable: true, writable: true, value: animateSpy });
});

afterEach(() => {
  if (originalAnimate) {
    Object.defineProperty(Element.prototype, "animate", {
      configurable: true,
      writable: true,
      value: originalAnimate,
    });
  } else {
    delete (Element.prototype as { animate?: unknown }).animate;
  }
});

describe("useFlip 的上下文边界", () => {
  it("still animates a reorder inside the same context", () => {
    const tops = { a: 0, b: 40 };
    const { container, rerender } = render(<List ids={["a", "b"]} contextKey="BTCUSDT" />);
    defineTops(container, tops);
    animateSpy.mockClear();

    // 同一交易对里两行换位：既有行应该按位移弹簧滑到新位置。
    tops.a = 40;
    tops.b = 0;
    rerender(<List ids={["b", "a"]} contextKey="BTCUSDT" />);

    expect(animateSpy).toHaveBeenCalled();
  });

  it("animates horizontal movement on the x axis", () => {
    const lefts = { a: 0, b: 40 };
    const { container, rerender } = render(<HorizontalList ids={["a", "b"]} />);
    defineLefts(container, lefts);
    animateSpy.mockClear();

    lefts.a = 40;
    lefts.b = 0;
    rerender(<HorizontalList ids={["b", "a"]} />);

    expect(animateSpy).toHaveBeenCalledWith(
      [{ transform: "translateX(-40px)" }, { transform: "none" }],
      expect.objectContaining({ duration: 190 }),
    );
  });

  it("plays the labelIn entrance for a newly inserted row", () => {
    const tops = { a: 0, b: 40 };
    const { container, rerender } = render(<List ids={["a", "b"]} contextKey="BTCUSDT" />);
    defineTops(container, tops);
    animateSpy.mockClear();

    rerender(<List ids={["a", "b", "c"]} contextKey="BTCUSDT" />);

    expect(animateSpy).toHaveBeenCalledWith(
      [
        { opacity: 0, filter: "blur(4px)" },
        { opacity: 1, filter: "blur(0)" },
      ],
      expect.objectContaining({ duration: 220, easing: "ease-out" }),
    );
  });

  it("drops the old baseline when the context changes", () => {
    const tops = { a: 0, b: 40 };
    const { container, rerender } = render(<List ids={["a", "b"]} contextKey="BTCUSDT" />);
    defineTops(container, tops);
    animateSpy.mockClear();

    // 换标的：即使同一批节点还在，旧基准也不能拿来播跨上下文位移。
    tops.b = 80;
    rerender(<List ids={["a", "b"]} contextKey="ETHUSDT" />);
    expect(animateSpy).not.toHaveBeenCalled();

    // 新上下文自己的换位仍然要播。
    tops.a = 80;
    tops.b = 0;
    rerender(<List ids={["b", "a"]} contextKey="ETHUSDT" />);
    expect(animateSpy).toHaveBeenCalled();
  });
});
