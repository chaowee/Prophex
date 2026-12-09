import { screen } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { renderWithNotifications as render } from "@/ui/notifications/notification-test-helper";
import { SettingsPage } from "./SettingsPage";
import { stubCoreActions, stubModelActions } from "./settings-page-test-harness";
import { makeSettings } from "./settings-response-test-helper";

vi.mock("./settings-client", async () => {
  const { clientActions } = await import("./settings-page-test-harness");
  return { ...clientActions };
});

describe("SettingsPage · 远端模型清单缺失告警", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    const settings = makeSettings();
    stubCoreActions(settings);
    stubModelActions(settings);
  });

  it("surfaces real missing-from-/models alerts for both analysis and chat models", async () => {
    stubCoreActions({
      ...makeSettings({
        model: {
          model: "deepseek-flash",
          available_models: ["deepseek-v4-pro"],
        },
      }),
      chat_model: {
        model: "deepseek-flash",
        thinking_level: "high",
      },
    });
    render(<SettingsPage activeSection="models" onRuntimeSync={vi.fn()} />);
    await screen.findByRole("heading", { name: "DeepSeek" });

    const alerts = screen.getAllByRole("alert").map((el) => el.textContent ?? "");
    expect(alerts.some((text) => text.includes("当前分析模型 deepseek-flash 未在 /models 返回"))).toBe(true);
    expect(alerts.some((text) => text.includes("当前会话模型 deepseek-flash 未在 /models 返回"))).toBe(true);
  });
});
