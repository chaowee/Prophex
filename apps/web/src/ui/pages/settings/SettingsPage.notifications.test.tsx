import { fireEvent, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { renderWithNotifications as render } from "@/ui/notifications/notification-test-helper";
import { SettingsPage } from "./SettingsPage";
import {
  clientActions as actions,
  stubCoreActions,
  stubDiagnosticsActions,
  stubModelActions,
} from "./settings-page-test-harness";
import { makeSettings } from "./settings-response-test-helper";

vi.mock("./settings-client", async () => {
  const { clientActions } = await import("./settings-page-test-harness");
  return { ...clientActions };
});

function notificationText() {
  return screen
    .queryAllByTestId("notification-card")
    .map((card) => card.textContent ?? "")
    .join(" ");
}

describe("SettingsPage · 动作通知", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    const settings = makeSettings();
    stubCoreActions(settings);
    stubModelActions(settings);
  });

  it("sends an explicit save result to the global notification", async () => {
    render(<SettingsPage activeSection="models" onRuntimeSync={vi.fn()} />);
    await screen.findByRole("heading", { name: "DeepSeek" });

    fireEvent.click(screen.getByRole("button", { name: "保存设置" }));
    await waitFor(() => expect(actions.saveSettings).toHaveBeenCalledTimes(1));
    await waitFor(() => expect(notificationText()).toContain("设置已保存。"));
  });

  it("reports a save failure as a persistent notification instead of the old page footer", async () => {
    actions.saveSettings.mockRejectedValueOnce(new Error("offline"));
    render(<SettingsPage activeSection="models" onRuntimeSync={vi.fn()} />);
    await screen.findByRole("heading", { name: "DeepSeek" });

    fireEvent.click(screen.getByRole("button", { name: "保存设置" }));
    await waitFor(() => expect(notificationText()).toContain("设置当前不可用"));
    expect(screen.queryByRole("status")?.textContent ?? "").not.toContain("设置当前不可用");
  });

  it("keeps the clear-key dialog open on failure and puts the reason in the notification", async () => {
    stubCoreActions(makeSettings({ model: { api_key_present: true } }));
    actions.clearModelKey.mockRejectedValueOnce(new Error("key store offline"));
    render(<SettingsPage activeSection="models" onRuntimeSync={vi.fn()} />);
    await screen.findByRole("heading", { name: "DeepSeek" });

    fireEvent.click(screen.getByRole("button", { name: "清除密钥" }));
    fireEvent.click(await screen.findByRole("button", { name: "确认继续" }));

    expect(await screen.findByRole("dialog", { name: "清除 DeepSeek API 密钥" })).toBeTruthy();
    await waitFor(() => expect(notificationText()).toContain("DeepSeek 当前不可用"));
    expect(screen.getByRole("button", { name: "确认继续" })).toBeTruthy();
  });

  it("reports model test failure as a notification", async () => {
    actions.testModel.mockRejectedValueOnce(new Error("probe down"));
    render(<SettingsPage activeSection="models" onRuntimeSync={vi.fn()} />);
    await screen.findByRole("heading", { name: "DeepSeek" });

    fireEvent.change(screen.getByLabelText("DeepSeek API 密钥"), {
      target: { value: "sk-test-key" },
    });
    fireEvent.click(screen.getByRole("button", { name: "测试连接" }));
    await waitFor(() => expect(notificationText()).toContain("DeepSeek 当前不可用"));
  });

  it("reports an unsuccessful model probe response as an error notification instead of success", async () => {
    const settings = makeSettings({ model: { api_key_present: true } });
    stubCoreActions(settings);
    actions.testModel.mockResolvedValueOnce({
      ok: false,
      message: "DeepSeek 连接测试失败，请检查密钥与地址。",
      section_id: "models",
      runtime: { ...settings.model, runtime_status: "failed", error_message: "auth_failed" },
      available_models: settings.model.available_models,
    });
    render(<SettingsPage activeSection="models" onRuntimeSync={vi.fn()} />);
    await screen.findByRole("heading", { name: "DeepSeek" });

    fireEvent.click(screen.getByRole("button", { name: "测试连接" }));
    await waitFor(() => expect(screen.getByLabelText("错误通知").textContent).toContain("DeepSeek 连接测试失败"));
  });

  it("reports diagnostics export success with the path", async () => {
    stubDiagnosticsActions();
    render(<SettingsPage activeSection="diagnostics" onRuntimeSync={vi.fn()} />);
    await screen.findByRole("heading", { name: "诊断" });

    fireEvent.click(screen.getByRole("button", { name: "导出" }));
    await waitFor(() => expect(actions.exportDiagnosticsBundle).toHaveBeenCalledWith());
    await waitFor(() => expect(notificationText()).toContain("诊断摘要已导出"));
    expect(notificationText()).toContain("/tmp/diag.zip");
  });
});
