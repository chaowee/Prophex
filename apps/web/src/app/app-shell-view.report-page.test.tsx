import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

// 与 `app-shell-view.test.tsx` 同一套桩：工作台与设置页都换成最小替身；报告页也一样——
// 它自己会拉数据，真身在这里会把请求发出去（而这个文件要验的只是"层怎么挂"）。
vi.mock("@/ui/pages/settings", () => ({ SettingsPage: () => <div data-testid="settings-page" /> }));
vi.mock("@/ui/pages/workspace", () => ({
  WorkspacePage: ({ isActive }: { isActive?: boolean }) => (
    <div data-testid="persistent-workspace">{String(isActive)}</div>
  ),
}));
vi.mock("@/ui/pages/workspace/ReportPageView", () => ({
  // 替身要把 `onBack` 接出来：这一条验的正是"外壳给它的回调是不是一句能兑现的话"。
  ReportPageView: ({ reportId, onBack }: { reportId: string; onBack: () => void }) => (
    <div data-testid="report-page-view">
      {reportId}
      <button onClick={onBack}>返回工作台</button>
    </div>
  ),
}));

import { AppShellView } from "./app-shell-view";

function shellProps(overrides: Record<string, unknown> = {}) {
  return {
    appShellClassName: "app-shell",
    retryInFlight: false,
    activeSettingsSection: "models" as const,
    filteredSymbols: [],
    gatewayConnected: true,
    isAdding: false,
    mode: "workspace" as const,
    onAddSymbol: vi.fn(),
    onRemoveSymbol: vi.fn(),
    onRetryGatewayConnection: vi.fn(),
    onSearchQueryChange: vi.fn(),
    onSelectSymbol: vi.fn(),
    providerRuntimeLabel: "DeepSeek",
    removingSymbols: new Set<string>(),
    runtimeAlert: null,
    searchQuery: "",
    selectedSymbolId: "BTCUSDT",
    setActiveSettingsSection: vi.fn(),
    setMode: vi.fn(),
    setProviderRuntimeLabel: vi.fn(),
    marketSourceUnavailable: false,
    watchlistFeedback: null,
    ...overrides,
  };
}

describe("AppShellView 的报告层", () => {
  it("shows the report page as a layer while the workbench stays mounted but inactive", async () => {
    render(<AppShellView {...shellProps({ mode: "report", openReportId: "rpt_1" })} />);

    expect((await screen.findByTestId("report-page-view")).textContent).toContain("rpt_1");
    // 工作台只被摘掉 `is-active`（display 切换、不卸载）——返回时选中的交易对与图表都还在。
    expect(screen.getByTestId("persistent-workspace").textContent).toBe("false");
  });

  it("does not mount the report layer without a report, or in the workspace mode", () => {
    const { rerender } = render(<AppShellView {...shellProps({ mode: "report", openReportId: null })} />);
    expect(screen.queryByTestId("report-page-view")).toBeNull();

    rerender(<AppShellView {...shellProps({ mode: "workspace", openReportId: "rpt_1" })} />);
    expect(screen.queryByTestId("report-page-view")).toBeNull();
    expect(screen.getByTestId("persistent-workspace").textContent).toBe("true");
  });

  it("falls back to the workspace when no close callback is given", async () => {
    const setMode = vi.fn();
    render(<AppShellView {...shellProps({ mode: "report", openReportId: "rpt_1", setMode })} />);

    // 「返回工作台」永远可兑现：外壳自己能切回工作台，所以缺省回调不是一句空话。
    fireEvent.click(await screen.findByRole("button", { name: "返回工作台" }));
    expect(setMode).toHaveBeenCalledWith("workspace");
  });
});
