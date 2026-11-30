import { act, fireEvent, screen, within } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import { renderWithNotifications } from "./notification-test-helper";
import { useNotify } from "./notification-contract";

function Probe() {
  const notify = useNotify();
  return (
    <>
      <button onClick={() => notify.success("设置已保存。", { key: "settings.save" })} type="button">
        成功
      </button>
      <button
        onClick={() => notify.success("导出完成。", { key: "settings.export", dismissAfterMs: 8_000 })}
        type="button"
      >
        长成功
      </button>
      <button onClick={() => notify.error("保存失败。", { key: "settings.save" })} type="button">
        失败
      </button>
      <button onClick={() => notify.error("另一个错误。", { key: "other" })} type="button">
        另一个
      </button>
      <button onClick={() => notify.error("第四个错误。", { key: "fourth" })} type="button">
        第四个
      </button>
      <button onClick={() => notify.error("工作区错误。", { key: "workspace", scope: "workspace" })} type="button">
        工作区
      </button>
      <button onClick={() => notify.dismissByScope("workspace")} type="button">
        清工作区
      </button>
      <button onClick={() => notify.dismissByKey("settings.save")} type="button">
        按键清除
      </button>
    </>
  );
}

function cards() {
  return screen.queryAllByTestId("notification-card").filter((card) => card.dataset.state !== "closed");
}

function closingCards() {
  return screen.queryAllByTestId("notification-card").filter((card) => card.dataset.state === "closed");
}

describe("notifications", () => {
  afterEach(() => {
    vi.useRealTimers();
  });

  it("auto-dismisses success after four seconds", () => {
    vi.useFakeTimers();
    renderWithNotifications(<Probe />);

    fireEvent.click(screen.getByRole("button", { name: "成功" }));
    expect(cards()).toHaveLength(1);
    expect(within(cards()[0]!).getByText("设置已保存。")).toBeTruthy();

    act(() => vi.advanceTimersByTime(4_000));
    expect(cards()).toHaveLength(0);
    expect(closingCards()).toHaveLength(1);
    act(() => vi.advanceTimersByTime(200));
    expect(closingCards()).toHaveLength(0);
  });

  it("honors a per-notification success duration", () => {
    vi.useFakeTimers();
    renderWithNotifications(<Probe />);

    fireEvent.click(screen.getByRole("button", { name: "长成功" }));
    act(() => vi.advanceTimersByTime(4_000));
    expect(cards()).toHaveLength(1);
    act(() => vi.advanceTimersByTime(4_000));
    expect(cards()).toHaveLength(0);
    expect(closingCards()).toHaveLength(1);
    act(() => vi.advanceTimersByTime(200));
    expect(closingCards()).toHaveLength(0);
  });

  it("keeps an error until it is closed", () => {
    vi.useFakeTimers();
    renderWithNotifications(<Probe />);

    fireEvent.click(screen.getByRole("button", { name: "失败" }));
    act(() => vi.advanceTimersByTime(30_000));
    expect(cards()).toHaveLength(1);

    fireEvent.click(screen.getByRole("button", { name: "关闭通知" }));
    expect(cards()).toHaveLength(0);
    expect(closingCards()).toHaveLength(1);
    act(() => vi.advanceTimersByTime(200));
    expect(closingCards()).toHaveLength(0);
  });

  it("lets a success notification be closed before its timer", () => {
    vi.useFakeTimers();
    renderWithNotifications(<Probe />);

    fireEvent.click(screen.getByRole("button", { name: "成功" }));
    expect(cards()).toHaveLength(1);

    fireEvent.click(screen.getByRole("button", { name: "关闭通知" }));
    expect(cards()).toHaveLength(0);
    expect(closingCards()).toHaveLength(1);
    act(() => vi.advanceTimersByTime(200));
    expect(closingCards()).toHaveLength(0);
  });

  it("replaces a message with the same key instead of stacking it", () => {
    renderWithNotifications(<Probe />);

    fireEvent.click(screen.getByRole("button", { name: "失败" }));
    fireEvent.click(screen.getByRole("button", { name: "成功" }));

    expect(cards()).toHaveLength(1);
    expect(within(cards()[0]!).getByText("设置已保存。")).toBeTruthy();
    expect(screen.queryByText("保存失败。")).toBeNull();
  });

  it("keeps the newest success when three errors are already visible", () => {
    renderWithNotifications(<Probe />);

    fireEvent.click(screen.getByRole("button", { name: "失败" }));
    fireEvent.click(screen.getByRole("button", { name: "另一个" }));
    fireEvent.click(screen.getByRole("button", { name: "工作区" }));
    fireEvent.click(screen.getByRole("button", { name: "成功" }));

    expect(cards()).toHaveLength(3);
    expect(screen.getAllByText("设置已保存。").length).toBeGreaterThan(0);
    expect(screen.queryByText("保存失败。")).toBeNull();
  });

  it("keeps at most three notifications and drops the oldest error last", () => {
    renderWithNotifications(<Probe />);

    fireEvent.click(screen.getByRole("button", { name: "失败" }));
    fireEvent.click(screen.getByRole("button", { name: "另一个" }));
    fireEvent.click(screen.getByRole("button", { name: "工作区" }));
    fireEvent.click(screen.getByRole("button", { name: "第四个" }));

    expect(cards()).toHaveLength(3);
    expect(cards().some((card) => card.textContent?.includes("保存失败。"))).toBe(false);
  });

  it("clears workspace-scoped notifications without touching global ones", () => {
    renderWithNotifications(<Probe />);

    fireEvent.click(screen.getByRole("button", { name: "工作区" }));
    fireEvent.click(screen.getByRole("button", { name: "失败" }));
    expect(cards()).toHaveLength(2);

    fireEvent.click(screen.getByRole("button", { name: "清工作区" }));
    expect(cards()).toHaveLength(1);
    expect(within(cards()[0]!).getByText("保存失败。")).toBeTruthy();
  });

  it("uses assertive live semantics only for errors", () => {
    renderWithNotifications(<Probe />);

    fireEvent.click(screen.getByRole("button", { name: "失败" }));
    expect(document.querySelector('[aria-live="assertive"]')?.textContent).toContain("保存失败。");

    fireEvent.click(screen.getByRole("button", { name: "成功" }));
    expect(document.querySelector('[aria-live="polite"]')?.textContent).toContain("设置已保存。");
  });

  it("clears the live-region announcement when the announced notification is dismissed", () => {
    renderWithNotifications(<Probe />);

    fireEvent.click(screen.getByRole("button", { name: "失败" }));
    expect(document.querySelector('[aria-live="assertive"]')?.textContent).toContain("保存失败。");

    fireEvent.click(screen.getByRole("button", { name: "关闭通知" }));
    expect(document.querySelector('[aria-live="assertive"]')?.textContent ?? "").toBe("");

    fireEvent.click(screen.getByRole("button", { name: "成功" }));
    expect(document.querySelector('[aria-live="polite"]')?.textContent).toContain("设置已保存。");
    fireEvent.click(screen.getByRole("button", { name: "按键清除" }));
    expect(document.querySelector('[aria-live="polite"]')?.textContent ?? "").toBe("");

    fireEvent.click(screen.getByRole("button", { name: "工作区" }));
    expect(document.querySelector('[aria-live="assertive"]')?.textContent).toContain("工作区错误。");
    fireEvent.click(screen.getByRole("button", { name: "清工作区" }));
    expect(document.querySelector('[aria-live="assertive"]')?.textContent ?? "").toBe("");
  });
});
