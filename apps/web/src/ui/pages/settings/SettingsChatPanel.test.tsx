import { render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import { SettingsChatPane } from "./SettingsChatPanel";
import type { SettingsDataResponse } from "@/ui/domains/settings/settings-client";

function chatWith(thinkingLevel: SettingsDataResponse["chat_model"]["thinking_level"] = "high") {
  return {
    model: "deepseek-flash",
    thinking_level: thinkingLevel,
  };
}

describe("SettingsChatPane", () => {
  it("exposes only the session model and its thinking level, not sampling fields", () => {
    render(
      <SettingsChatPane
        availableModels={["deepseek-flash", "deepseek-v4-pro"]}
        visionModels={["deepseek-flash"]}
        busy={false}
        chat={chatWith()}
        updateChatModel={vi.fn()}
      />,
    );

    expect(screen.getByText("会话模型")).toBeTruthy();
    expect(screen.getByRole("combobox", { name: "会话模型" })).toBeTruthy();
    expect(screen.getByRole("combobox", { name: "会话模型思考等级" })).toBeTruthy();
    expect(screen.queryByRole("textbox", { name: /温度/ })).toBeNull();
    expect(screen.queryByRole("textbox", { name: /Top P/ })).toBeNull();
    expect(screen.queryByRole("textbox", { name: /最大输出/ })).toBeNull();
  });

  it("keeps the missing-model warning visible", () => {
    render(
      <SettingsChatPane
        availableModels={["deepseek-v4-pro"]}
        visionModels={["deepseek-flash"]}
        busy={false}
        chat={chatWith()}
        updateChatModel={vi.fn()}
      />,
    );

    expect(screen.getByRole("alert").textContent).toContain("未在 /models 返回");
  });

  it("has no follow-analysis option or a second API key input", () => {
    render(
      <SettingsChatPane
        availableModels={["deepseek-flash"]}
        visionModels={["deepseek-flash"]}
        busy={false}
        chat={chatWith()}
        updateChatModel={vi.fn()}
      />,
    );

    expect(screen.queryByText("跟随分析模型")).toBeNull();
    expect(screen.queryByText("全部跟随分析模型")).toBeNull();
    expect(screen.queryByLabelText("DeepSeek API 密钥")).toBeNull();
    expect(screen.getByRole("combobox", { name: "会话模型" })).toBeTruthy();
  });
});
