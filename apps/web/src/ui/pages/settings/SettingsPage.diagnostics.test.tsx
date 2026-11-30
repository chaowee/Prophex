import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { renderWithNotifications as render } from "@/ui/notifications/notification-test-helper";
import {
  clientActions as actions,
  stubCoreActions,
  stubDiagnosticsActions,
  stubModelActions,
} from "./settings-page-test-harness";

vi.mock("./settings-client", async () => {
  const { clientActions } = await import("./settings-page-test-harness");
  return { ...clientActions };
});

import { SettingsPage } from "./SettingsPage";
import { makeSettings } from "./settings-response-test-helper";

describe("SettingsPage · 诊断", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    const settings = makeSettings();
    stubCoreActions(settings);
    stubModelActions(settings);
    stubDiagnosticsActions();
  });

  it("shows the data architecture and last migration inline instead of a migrations dialog", async () => {
    render(<SettingsPage activeSection="diagnostics" onRuntimeSync={vi.fn()} />);

    await screen.findByRole("heading", { name: "诊断" });
    await waitFor(() => expect(actions.loadMigrations).toHaveBeenCalled());

    expect(screen.getByText("数据架构与迁移")).toBeTruthy();
    expect(screen.getByText("v1")).toBeTruthy();
    expect(screen.getByText("最近迁移")).toBeTruthy();
    // 迁移状态的唯一落点是诊断摘要里的「数据库迁移」检查项与这句版本事实，不再有一个
    // 打开后只重复同样四个值的模态。
    expect(screen.queryByText("本地数据迁移")).toBeNull();
    expect(screen.queryByRole("button", { name: "查看状态" })).toBeNull();
  });

  it("opens the licence and third-party inspector from the diagnostics page", async () => {
    render(<SettingsPage activeSection="diagnostics" onRuntimeSync={vi.fn()} />);
    await screen.findByRole("heading", { name: "诊断" });

    const licenseRow = screen.getByText("许可与第三方声明").closest(".settings-action-row");
    fireEvent.click(within(licenseRow as HTMLElement).getByRole("button", { name: "查看说明" }));
    expect(await screen.findByRole("dialog", { name: "许可与第三方声明" })).not.toBeNull();
    expect(screen.getByText("Python 运行时")).toBeTruthy();
    expect(screen.getByText("许可全文（项目 Apache-2.0 + 例外）")).toBeTruthy();
    expect(screen.getAllByText(/KLineCharts/).length).toBeGreaterThan(0);
    expect(screen.getAllByText(/FastAPI/).length).toBeGreaterThan(0);
  });

  it("opens the disclaimer inspector from the diagnostics page", async () => {
    render(<SettingsPage activeSection="diagnostics" onRuntimeSync={vi.fn()} />);
    await screen.findByRole("heading", { name: "诊断" });

    const disclaimerRow = screen.getByText("免责声明").closest(".settings-action-row");
    fireEvent.click(within(disclaimerRow as HTMLElement).getByRole("button", { name: "查看说明" }));
    expect(await screen.findByRole("dialog", { name: "免责声明说明" })).not.toBeNull();
  });
});
