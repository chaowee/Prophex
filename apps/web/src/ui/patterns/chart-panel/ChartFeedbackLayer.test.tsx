import { act, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { ChartFeedbackLayer } from "./ChartFeedbackLayer";
import type { ChartFeedbackModel } from "./chart-feedback";

const feedback = (overrides: Partial<ChartFeedbackModel> = {}): ChartFeedbackModel => ({
  primary: {
    id: "notice",
    message: "Notice",
    tone: "info",
    priority: 10,
    placement: "bottom",
  },
  hiddenCount: 0,
  items: [],
  ...overrides,
});

afterEach(() => vi.useRealTimers());

describe("ChartFeedbackLayer", () => {
  it("renders one accessible announcement while keeping folded feedback compact", () => {
    render(
      <ChartFeedbackLayer
        feedback={feedback({
          items: [
            { id: "notice", message: "Notice", tone: "info", priority: 10, placement: "bottom" },
            { id: "next-1", message: "Next", tone: "info", priority: 9, placement: "bottom" },
            { id: "next-2", message: "Later", tone: "warning", priority: 8, placement: "bottom" },
          ],
        })}
      />,
    );

    expect(screen.getByTestId("chart-feedback-primary").textContent).toContain("Notice");
    expect(screen.getByTestId("chart-feedback-primary").textContent).toContain("+2");
    expect(screen.getAllByRole("status")).toHaveLength(1);
  });

  it("closes the queued list on Escape, and marks it so the chart's own Escape stands down", () => {
    vi.useFakeTimers();
    // 队列只有一个出口（再点 +N），而开着它按 Esc 会去取消背后的绘制/批量选择。
    render(
      <ChartFeedbackLayer
        feedback={feedback({
          items: [
            { id: "notice", message: "Notice", tone: "info", priority: 10, placement: "bottom" },
            { id: "next-1", message: "Next", tone: "info", priority: 9, placement: "bottom" },
          ],
        })}
      />,
    );

    fireEvent.click(screen.getByRole("button", { name: "还有 1 条通知" }));
    const queue = screen.getByTestId("chart-feedback-queue");
    // 记号是图表级 Escape 让开的依据（`hasOpenChartPopover` 只认它）。
    expect(queue.getAttribute("data-chart-popover")).toBe("");

    fireEvent.keyDown(document, { key: "Escape" });
    expect(queue.closest("[data-overlay-presence]")?.getAttribute("data-state")).toBe("closed");
    act(() => vi.advanceTimersByTime(200));
    expect(screen.queryByTestId("chart-feedback-queue")).toBeNull();
  });

  it("shows an in-flight action as busy instead of letting the message vanish ", () => {
    // 「重试保存」/「重试建议操作」是失败态里唯一的出路：点下去必须立刻看得出在飞。
    render(
      <ChartFeedbackLayer
        feedback={feedback({
          primary: {
            id: "save-error",
            message: "更新图层未保存：网关断了",
            tone: "error",
            priority: 100,
            placement: "bottom",
            action: { label: "重试保存", onClick: vi.fn(), busy: true },
          },
        })}
      />,
    );

    const button = screen.getByRole("button", { name: "重试保存中" }) as HTMLButtonElement;
    expect(button.disabled).toBe(true);
    expect(button.getAttribute("aria-busy")).toBe("true");
    expect(button.textContent).toBe("重试保存中");
  });

  it("keeps the retry action operable for an error", () => {
    const retry = vi.fn();
    render(
      <ChartFeedbackLayer
        feedback={feedback({
          primary: {
            id: "save-error",
            message: "Save failed",
            tone: "error",
            priority: 100,
            placement: "bottom",
            action: { label: "Retry", onClick: retry },
          },
        })}
      />,
    );

    fireEvent.click(screen.getByRole("button", { name: "Retry" }));
    expect(retry).toHaveBeenCalledOnce();
    expect(screen.getAllByRole("alert")).toHaveLength(1);
  });

  it("removes transient feedback after its configured lifetime", () => {
    vi.useFakeTimers();
    render(
      <ChartFeedbackLayer
        feedback={feedback({
          primary: {
            id: "notice",
            message: "Saved",
            tone: "progress",
            priority: 10,
            placement: "top",
            dismissAfterMs: 500,
          },
        })}
      />,
    );

    act(() => vi.advanceTimersByTime(500));
    expect(screen.queryByTestId("chart-feedback-layer")).toBeNull();
  });

  it("does not resurrect a dismissed message when unrelated state rebuilds it", () => {
    vi.useFakeTimers();
    const transient = {
      id: "action:已移除图层，正在保存…",
      message: "已移除图层，正在保存…",
      tone: "warning" as const,
      priority: 90,
      placement: "bottom" as const,
      dismissAfterMs: 500,
    };
    const onDismiss = vi.fn();
    const { rerender } = render(
      <ChartFeedbackLayer feedback={feedback({ primary: transient })} onDismiss={onDismiss} />,
    );

    act(() => vi.advanceTimersByTime(500));
    expect(screen.queryByTestId("chart-feedback-layer")).toBeNull();
    expect(onDismiss).toHaveBeenCalledWith(transient.id);

    // 实机现象：删完图层、再点别的图元，这句提示又弹一次。原因是行情流/指标/选中这类状态变化
    // 会重建 feedback 条目（对象换了、id 没换），而消失计时是按对象身份重置的。
    rerender(
      <ChartFeedbackLayer
        feedback={feedback({ primary: { ...transient, message: transient.message } })}
        onDismiss={onDismiss}
      />,
    );

    expect(screen.queryByTestId("chart-feedback-layer")).toBeNull();
  });

  it("allows manually dismissing any non-drawing feedback banner", () => {
    const onDismiss = vi.fn();
    render(
      <ChartFeedbackLayer
        feedback={feedback({
          primary: {
            id: "notice-manual",
            message: "Saved layer",
            tone: "info",
            priority: 10,
            placement: "bottom",
          },
        })}
        onDismiss={onDismiss}
      />,
    );

    fireEvent.click(screen.getByRole("button", { name: "关闭通知" }));
    expect(screen.queryByTestId("chart-feedback-layer")).toBeNull();
    expect(onDismiss).toHaveBeenCalledWith("notice-manual");
  });

  it("promotes the next queued item when the primary banner is dismissed", () => {
    render(
      <ChartFeedbackLayer
        feedback={feedback({
          items: [
            { id: "first", message: "First banner", tone: "info", priority: 20, placement: "bottom" },
            { id: "second", message: "Second banner", tone: "warning", priority: 10, placement: "bottom" },
          ],
        })}
      />,
    );

    expect(screen.getByTestId("chart-feedback-primary").textContent).toContain("First banner");
    fireEvent.click(screen.getByRole("button", { name: "关闭通知" }));
    expect(screen.getByTestId("chart-feedback-primary").textContent).toContain("Second banner");
  });
});
