/** 报告页「在会话中提问」的外壳契约：先回工作台，再把引用请求交给会话面板。 */

import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

vi.mock("@/ui/pages/settings", () => ({ SettingsPage: () => <div data-testid="settings-page" /> }));
vi.mock("@/ui/pages/workspace", () => ({
  WorkspacePage: ({ chatPendingReference }: { chatPendingReference?: string | null }) => (
    <div data-pending={chatPendingReference ?? ""} data-testid="persistent-workspace" />
  ),
}));
vi.mock("@/ui/pages/workspace/ReportPageView", () => ({
  ReportPageView: ({ onAskInChat }: { onAskInChat?: (reportId: string) => void }) => (
    <div data-testid="report-page">
      <button type="button" onClick={() => onAskInChat?.("rpt_1")}>
        在会话中提问
      </button>
    </div>
  ),
}));

import { AppShellView } from "./app-shell-view";

describe("AppShellView chat entry", () => {
  it("switches back to the workspace and carries the report reference when asking in chat", async () => {
    const setMode = vi.fn();
    render(
      <AppShellView
        appShellClassName="app-shell"
        retryInFlight={false}
        activeSettingsSection="models"
        filteredSymbols={[]}
        gatewayConnected
        isAdding={false}
        mode="report"
        openReportId="rpt_1"
        onAddSymbol={vi.fn()}
        onRemoveSymbol={vi.fn()}
        onRetryGatewayConnection={vi.fn()}
        onSearchQueryChange={vi.fn()}
        onSelectSymbol={vi.fn()}
        providerRuntimeLabel="DeepSeek"
        removingSymbols={new Set()}
        runtimeAlert={null}
        searchQuery=""
        selectedSymbolId="BTCUSDT"
        setActiveSettingsSection={vi.fn()}
        setMode={setMode}
        setProviderRuntimeLabel={vi.fn()}
        marketSourceUnavailable={false}
        watchlistFeedback={null}
      />,
    );

    fireEvent.click(await screen.findByRole("button", { name: "在会话中提问" }));

    expect(setMode).toHaveBeenCalledWith("workspace");
    expect(screen.getByTestId("persistent-workspace").getAttribute("data-pending")).toBe("rpt_1");
  });
});
