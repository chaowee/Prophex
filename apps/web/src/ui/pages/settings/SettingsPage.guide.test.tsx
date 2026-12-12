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

describe("SettingsPage · 使用说明", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    const settings = makeSettings({ model: { api_key_present: false } });
    stubCoreActions(settings);
    stubModelActions(settings);
    stubDiagnosticsActions();
  });

  it("renders the read-only two-rail topology blueprint without save or reset buttons", async () => {
    render(<SettingsPage activeSection="guide" onRuntimeSync={vi.fn()} />);

    await screen.findByRole("heading", { name: "使用说明" });
    expect(screen.getByTestId("guide-topology")).toBeTruthy();
    expect(screen.getByTestId("guide-node-cockpit")).toBeTruthy();
    expect(screen.getByTestId("guide-node-strategic_anchor")).toBeTruthy();
    expect(screen.getByTestId("guide-node-canvas_recognition")).toBeTruthy();
    expect(screen.getByTestId("guide-node-chat_alerts")).toBeTruthy();
    expect(screen.getByText("为什么行情或期权提示地区受限（HTTP 451）或限流？")).toBeTruthy();
    expect(screen.queryByRole("heading", { name: "职责边界" })).toBeNull();

    expect(screen.queryByRole("button", { name: "保存设置" })).toBeNull();
    expect(screen.queryByRole("button", { name: "保存更改" })).toBeNull();
    expect(screen.queryByRole("button", { name: "恢复默认" })).toBeNull();
  });

  it("switches scenario highlights, node details, and real navigation actions", async () => {
    actions.loadDiagnosticsSummary.mockResolvedValue({
      overall_status: "attention",
      updated_at: "2026-12-11T10:00:00Z",
      checks: [
        { check_id: "deepseek_model", status: "fail", detail: "missing key", checked_at: "2026-12-11T10:00:00Z" },
        { check_id: "market_live", status: "ok", detail: "ok", checked_at: "2026-12-11T10:00:00Z" },
      ],
    });
    const onNavigateMode = vi.fn();
    const onSelectSection = vi.fn();

    render(
      <SettingsPage
        activeSection="guide"
        onRuntimeSync={vi.fn()}
        onNavigateMode={onNavigateMode}
        onSelectSection={onSelectSection}
      />,
    );

    await screen.findByRole("heading", { name: "使用说明" });
    await waitFor(() => expect(screen.getByText("模型未就绪")).toBeTruthy());
    expect(screen.getByText("行情已连通")).toBeTruthy();

    // 切到「单标的分析」情境：上轨态势舱变暗，焦点自动切到下轨起点「画布与识别」。
    fireEvent.click(screen.getByRole("button", { name: "单标的分析" }));
    expect(screen.getByTestId("guide-node-cockpit").className).toContain("is-dimmed");
    expect(screen.getByTestId("guide-node-canvas_recognition").getAttribute("aria-pressed")).toBe("true");
    const detailCard = screen.getByTestId("guide-node-detail");
    expect(within(detailCard).getByRole("heading", { name: "画布与识别" })).toBeTruthy();

    // 点击卡片内直达按钮，触发真实模式/分栏导航。
    fireEvent.click(within(detailCard).getByRole("button", { name: "前往工作台" }));
    expect(onNavigateMode).toHaveBeenCalledWith("workspace");

    fireEvent.click(screen.getByRole("button", { name: "配置模型" }));
    expect(onSelectSection).toHaveBeenCalledWith("models");

    // 切下一环节验证顺次浏览。
    fireEvent.click(within(detailCard).getByRole("button", { name: "下一环节" }));
    expect(within(detailCard).getByRole("heading", { name: "多角色分析" })).toBeTruthy();
  });
});
