import { describe, expect, it, vi } from "vitest";
import { selectChartFeedback, type ChartFeedbackItem } from "./chart-feedback";

function item(overrides: Partial<ChartFeedbackItem> = {}): ChartFeedbackItem {
  return {
    id: "notice",
    message: "Notice",
    tone: "info",
    priority: 10,
    placement: "bottom",
    ...overrides,
  };
}

describe("chart feedback model", () => {
  it("selects the highest-priority item and reports folded messages", () => {
    const result = selectChartFeedback([
      item({ id: "notice", tone: "info", priority: 10 }),
      item({ id: "drawing", tone: "info", priority: 80 }),
      item({ id: "error", tone: "error", priority: 100 }),
    ]);

    expect(result.primary?.id).toBe("error");
    expect(result.hiddenCount).toBe(2);
  });

  it("deduplicates a feedback id using its latest state", () => {
    const result = selectChartFeedback([
      item({ id: "save", message: "Saving", priority: 50 }),
      item({ id: "save", message: "Saved", tone: "warning", priority: 10 }),
    ]);

    expect(result.primary).toMatchObject({ id: "save", message: "Saved", tone: "warning" });
    expect(result.hiddenCount).toBe(0);
  });

  it("preserves retry actions on the selected error", () => {
    const retry = vi.fn();
    const result = selectChartFeedback([
      item({ id: "notice", priority: 20 }),
      item({ id: "save-error", tone: "error", priority: 100, action: { label: "Retry", onClick: retry } }),
    ]);

    result.primary?.action?.onClick();
    expect(retry).toHaveBeenCalledOnce();
  });
});
