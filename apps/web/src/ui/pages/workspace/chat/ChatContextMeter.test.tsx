import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import type { ChatContextUsage } from "@/ui/domains/chat/chat-context-types";
import { ChatContextMeter } from "./ChatContextMeter";

function usage(overrides: Partial<ChatContextUsage> = {}): ChatContextUsage {
  return {
    model: "deepseek-flash",
    context_window: 1_048_576,
    max_output_tokens: 256000,
    projection_threshold_tokens: 582860,
    projected_tokens: 630_000,
    percent: 60,
    basis: "provider+delta",
    breakdown: {
      system_tokens: 1_000,
      tools_tokens: 20_000,
      message_tokens: 600_000,
      other_tokens: 9_000,
    },
    cache_hit_pct: 99.7,
    measured: {
      seq: 4,
      turn_id: "turn_1",
      step: 1,
      prompt_tokens: 630_000,
      cache_hit_tokens: 628_000,
      cache_miss_tokens: 2_000,
      completion_tokens: 100,
      total_tokens: 630_100,
    },
    ...overrides,
  };
}

describe("ChatContextMeter", () => {
  it("renders nothing without usage or when the model does not match", () => {
    const { rerender } = render(<ChatContextMeter context={null} model="deepseek-flash" />);
    expect(screen.queryByRole("button")).toBeNull();

    rerender(<ChatContextMeter context={usage()} model="deepseek-v4-pro" />);
    expect(screen.queryByRole("button")).toBeNull();
  });

  it("shows the ring percent and the breakdown/cache panel", () => {
    render(<ChatContextMeter context={usage()} model="deepseek-flash" />);

    const trigger = screen.getByRole("button", { name: "上下文容量 60%" });
    expect(trigger.textContent).toContain("60%");

    fireEvent.click(trigger);
    const panel = screen.getByRole("dialog", { name: "上下文容量" });
    expect(panel.textContent).toContain("系统提示词");
    expect(panel.textContent).toContain("工具 schema");
    expect(panel.textContent).toContain("消息");
    expect(panel.textContent).toContain("其他");
    expect(panel.textContent).toContain("会话平均缓存命中");
    expect(panel.textContent).toContain("99.7%");
  });

  it("closes on Escape", () => {
    render(<ChatContextMeter context={usage()} model="deepseek-flash" />);

    fireEvent.click(screen.getByRole("button", { name: "上下文容量 60%" }));
    expect(screen.getByRole("dialog", { name: "上下文容量" })).toBeTruthy();

    fireEvent.keyDown(document, { key: "Escape" });
    expect(screen.queryByRole("dialog", { name: "上下文容量" })).toBeNull();
  });
});
