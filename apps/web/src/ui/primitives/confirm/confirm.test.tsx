import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { useRef, useState } from "react";
import { describe, expect, it, vi } from "vitest";

import { Button } from "@/ui/primitives/button/Button";

import { ConfirmDialog } from "./ConfirmDialog";
import { InlineConfirm } from "./InlineConfirm";

describe("InlineConfirm", () => {
  it("puts the message above the actions and focuses cancel", () => {
    render(
      <InlineConfirm
        confirmLabel="确认删除"
        message="删除该会话与全部记录？此操作不可撤销。"
        onCancel={vi.fn()}
        onConfirm={vi.fn()}
      />,
    );

    expect(screen.getByRole("group", { name: "删除该会话与全部记录？此操作不可撤销。" })).toBeTruthy();
    expect(document.activeElement).toBe(screen.getByRole("button", { name: "取消" }));
    const buttons = screen.getAllByRole("button");
    expect(buttons.map((button) => button.textContent)).toEqual(["取消", "确认删除"]);
  });

  it("cancels on Escape and stops the event from reaching the panel", () => {
    const onCancel = vi.fn();
    render(<InlineConfirm confirmLabel="确认删除" message="删除？" onCancel={onCancel} onConfirm={vi.fn()} />);

    fireEvent.keyDown(screen.getByRole("button", { name: "取消" }), { key: "Escape" });
    expect(onCancel).toHaveBeenCalledTimes(1);
  });

  it("disables both actions while busy and ignores Escape", () => {
    const onCancel = vi.fn();
    const onConfirm = vi.fn();
    render(
      <InlineConfirm
        busy
        busyLabel="正在删除……"
        confirmLabel="确认删除"
        message="删除？"
        onCancel={onCancel}
        onConfirm={onConfirm}
      />,
    );

    const confirm = screen.getByRole("button", { name: "正在删除……" });
    expect(confirm.hasAttribute("disabled")).toBe(true);
    expect(screen.getByRole("button", { name: "取消" }).hasAttribute("disabled")).toBe(true);
    fireEvent.keyDown(confirm, { key: "Escape" });
    expect(onCancel).not.toHaveBeenCalled();
    expect(onConfirm).not.toHaveBeenCalled();
  });
});

function DialogHarness({ busy = false }: { busy?: boolean }) {
  const [open, setOpen] = useState(false);
  const triggerRef = useRef<HTMLButtonElement>(null);
  return (
    <div>
      <Button ref={triggerRef} onClick={() => setOpen(true)}>
        打开
      </Button>
      <ConfirmDialog
        busy={busy}
        confirmLabel="确认删除"
        description="此操作不可撤销。"
        details={[
          { label: "标的", value: "BTCUSDT" },
          { label: "时间", value: "2026-11-15 17:52:17" },
        ]}
        onClose={() => setOpen(false)}
        onConfirm={vi.fn()}
        open={open}
        returnFocusRef={triggerRef}
        title="删除报告"
      />
    </div>
  );
}

describe("ConfirmDialog", () => {
  it("focuses cancel and exposes the description/details", async () => {
    render(<DialogHarness />);

    fireEvent.click(screen.getByRole("button", { name: "打开" }));
    const dialog = await screen.findByRole("dialog", { name: "删除报告" });
    expect(dialog.getAttribute("aria-describedby")).toBeTruthy();
    expect(screen.getByText("此操作不可撤销。")).toBeTruthy();
    expect(screen.getByText("BTCUSDT")).toBeTruthy();
    expect(document.activeElement).toBe(screen.getByRole("button", { name: "取消" }));
  });

  it("does not close on Escape while busy and disables the close button", async () => {
    render(<DialogHarness busy />);

    fireEvent.click(screen.getByRole("button", { name: "打开" }));
    await screen.findByRole("dialog", { name: "删除报告" });
    const close = screen.getByRole("button", { name: "关闭" });
    expect(close.hasAttribute("disabled")).toBe(true);
    fireEvent.keyDown(document, { key: "Escape" });
    expect(screen.getByRole("dialog", { name: "删除报告" })).toBeTruthy();
  });

  it("returns focus to the trigger after closing", async () => {
    render(<DialogHarness />);

    const trigger = screen.getByRole("button", { name: "打开" });
    fireEvent.click(trigger);
    await screen.findByRole("dialog", { name: "删除报告" });
    fireEvent.click(screen.getByRole("button", { name: "取消" }));

    await waitFor(() => expect(screen.queryByRole("dialog", { name: "删除报告" })).toBeNull());
    await waitFor(() => expect(document.activeElement).toBe(trigger));
  });
});
