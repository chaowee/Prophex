import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { renderWithNotifications as render } from "@/ui/notifications/notification-test-helper";
import { SettingsPage } from "./SettingsPage";
import { clientActions as actions, stubCoreActions, stubModelActions } from "./settings-page-test-harness";
import { makeSettings } from "./settings-response-test-helper";

vi.mock("./settings-client", async () => {
  const { clientActions } = await import("./settings-page-test-harness");
  return { ...clientActions };
});

describe("SettingsPage · 恢复默认", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    const settings = makeSettings();
    stubCoreActions(settings);
    stubModelActions(settings);
  });

  it("confirms a reset before discarding all settings", async () => {
    render(<SettingsPage activeSection="models" onRuntimeSync={vi.fn()} />);
    await screen.findByRole("heading", { name: "DeepSeek" });

    fireEvent.click(screen.getByRole("button", { name: "恢复默认" }));
    expect(actions.resetSettings).not.toHaveBeenCalled();
    expect(await screen.findByRole("dialog", { name: "恢复默认设置" })).not.toBeNull();

    fireEvent.click(screen.getByRole("button", { name: "确认继续" }));
    await waitFor(() => expect(actions.resetSettings).toHaveBeenCalledWith());
    // 成功才关框；结果由顶部成功 toast 说，不再挂在页尾。
    await waitFor(() => expect(screen.queryByRole("dialog", { name: "恢复默认设置" })).toBeNull());
    await waitFor(() => expect(screen.getByTestId("notification-card").textContent).toContain("已恢复默认设置"));
  });

  it("keeps the confirm dialog open and reports the failure as a persistent toast", async () => {
    actions.resetSettings.mockRejectedValueOnce(new Error("网关断了"));
    render(<SettingsPage activeSection="models" onRuntimeSync={vi.fn()} />);
    await screen.findByRole("heading", { name: "DeepSeek" });

    fireEvent.click(screen.getByRole("button", { name: "恢复默认" }));
    fireEvent.click(await screen.findByRole("button", { name: "确认继续" }));

    const dialog = await screen.findByRole("dialog", { name: "恢复默认设置" });
    // 框留着：还能再试一次或取消；错误只由常驻 toast 说，框里不再重复。
    expect(screen.getByRole("button", { name: "确认继续" })).toBeTruthy();
    expect(within(dialog).queryByRole("alert")).toBeNull();
    await waitFor(() => expect(screen.getByTestId("notification-card").textContent).toContain("网关断了"));
  });
});
