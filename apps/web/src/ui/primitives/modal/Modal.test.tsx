import { createRef, useState } from "react";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import { Modal } from "./Modal";

/**
 * jsdom 不解析 Tailwind 的 keyframes，Radix 的 Presence 关闭时会认为"没有动画"并立即卸载，
 * 看不到退场帧。这里把带 `data-state` 的节点的 animationName 按 open/closed 报成两个不同的值
 * ——正是 `data-[state=open]:animate-[modal-in…]` 与 `data-[state=closed]:animate-[modal-sink…]`
 * 在浏览器里的效果——让 Presence 走"保留内容直到 animationend"的真实路径。
 */
function stubExitAnimation() {
  const real = window.getComputedStyle.bind(window);
  vi.spyOn(window, "getComputedStyle").mockImplementation((element, pseudoElement) => {
    const style = real(element, pseudoElement);
    if (!(element instanceof Element) || element.getAttribute("data-state") === null) return style;
    return new Proxy(style, {
      get(target, property, receiver) {
        if (property === "animationName") {
          return element.getAttribute("data-state") === "open" ? "modal-in" : "modal-sink";
        }
        const value = Reflect.get(target, property, receiver);
        return typeof value === "function" ? value.bind(target) : value;
      },
    }) as CSSStyleDeclaration;
  });
}

describe("Modal", () => {
  afterEach(() => {
    vi.restoreAllMocks();
  });

  it("keeps the last open frame while the exit animation runs", () => {
    stubExitAnimation();
    const onOpenChange = vi.fn();
    const { rerender } = render(
      <Modal open onOpenChange={onOpenChange} title="许可与第三方声明" footer={<button>关闭</button>}>
        <p>{"Apache-2.0；完整文本见仓库根目录 LICENSE。"}</p>
      </Modal>,
    );
    expect(screen.getByRole("dialog", { name: "许可与第三方声明" })).toBeTruthy();

    // 调用点在 onOpenChange(false) 里同步清空驱动内容的状态。退场这 160ms 里，
    // 框必须还停在上一帧，而不是先换成兜底标题、再把正文塌空。
    rerender(
      <Modal open={false} onOpenChange={onOpenChange} title="系统说明">
        {null}
      </Modal>,
    );

    expect(screen.getByRole("dialog", { name: "许可与第三方声明" })).toBeTruthy();
    expect(screen.getByText(/完整文本见仓库根目录 LICENSE/)).toBeTruthy();
    expect(screen.queryByText("系统说明")).toBeNull();
  });

  it("hands the content node to the caller for geometry-driven chrome", () => {
    // 技术输入弹窗按内容高度做过渡，需要拿到 Dialog.Content 本身量 header/body/footer。
    const contentRef = createRef<HTMLDivElement>();
    render(
      <Modal
        contentClassName="technical-inputs-modal"
        contentRef={contentRef}
        open
        onOpenChange={vi.fn()}
        title="技术输入"
      >
        <p>内容</p>
      </Modal>,
    );

    expect(contentRef.current).toBe(screen.getByRole("dialog", { name: "技术输入" }));
    expect(contentRef.current?.className).toContain("technical-inputs-modal");
  });

  it("renders fresh content again once reopened", () => {
    stubExitAnimation();
    const onOpenChange = vi.fn();
    const { rerender } = render(
      <Modal open onOpenChange={onOpenChange} title="许可与第三方声明">
        <p>{"旧内容"}</p>
      </Modal>,
    );

    rerender(
      <Modal open={false} onOpenChange={onOpenChange} title="系统说明">
        {null}
      </Modal>,
    );
    expect(screen.getByText("旧内容")).toBeTruthy();

    rerender(
      <Modal open onOpenChange={onOpenChange} title="免责声明说明">
        <p>{"新内容"}</p>
      </Modal>,
    );

    expect(screen.getByRole("dialog", { name: "免责声明说明" })).toBeTruthy();
    expect(screen.getByText("新内容")).toBeTruthy();
    expect(screen.queryByText("旧内容")).toBeNull();
  });

  it("restores focus to the trigger button on close when no custom returnFocusRef is provided", async () => {
    function TriggeredModal() {
      const [open, setOpen] = useState(false);
      return (
        <div>
          <button type="button" onClick={() => setOpen(true)}>
            打开说明
          </button>
          <Modal open={open} onOpenChange={setOpen} title="系统说明">
            <p>正文内容</p>
          </Modal>
        </div>
      );
    }

    render(<TriggeredModal />);
    const trigger = screen.getByRole("button", { name: "打开说明" });
    trigger.focus();
    fireEvent.click(trigger);

    await screen.findByRole("dialog", { name: "系统说明" });
    fireEvent.click(screen.getByRole("button", { name: "关闭" }));

    await waitFor(() => expect(screen.queryByRole("dialog", { name: "系统说明" })).toBeNull());
    await waitFor(() => expect(document.activeElement).toBe(trigger));
  });
});
