import { render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

vi.mock("@/ui/pages/settings", () => ({ SettingsPage: () => <div data-testid="settings-page" /> }));
vi.mock("@/ui/pages/workspace", () => ({
  WorkspacePage: ({ isActive }: { isActive?: boolean }) => (
    <div data-testid="persistent-workspace">{String(isActive)}</div>
  ),
}));

import { AppShellView } from "./app-shell-view";

// 从 `app-shell-view.test.tsx` 搬出来的一支（那个文件顶到 500 行预算）：候选浮层的两种"空"。
describe("候选浮层的两种「空」", () => {
  const base = {
    appShellClassName: "app-shell",
    retryInFlight: false,
    activeSettingsSection: "models",
    filteredSymbols: [],
    gatewayConnected: true,
    isAdding: false,
    mode: "workspace",
    onAddSymbol: vi.fn(),
    onRemoveSymbol: vi.fn(),
    onRetryGatewayConnection: vi.fn(),
    onSearchQueryChange: vi.fn(),
    onSelectSymbol: vi.fn(),
    providerRuntimeLabel: "DeepSeek",
    removingSymbols: new Set<string>(),
    runtimeAlert: null,
    searchQuery: "doge",
    selectedSymbolId: "BTCUSDT",
    setActiveSettingsSection: vi.fn(),
    setMode: vi.fn(),
    setProviderRuntimeLabel: vi.fn(),
    marketSourceUnavailable: false,
    watchlistFeedback: null,
  } as unknown as React.ComponentProps<typeof AppShellView>;

  it("问目录没读到时说一句，不许沉默成「目录里没有」", () => {
    render(<AppShellView {...base} symbolCandidates={[]} symbolCandidatesUnavailable />);
    expect(screen.getByTestId("sidebar-suggestions-unavailable").textContent).toContain("这次没读到匹配的标的");
  });

  it("读到了、确实没有匹配，就什么都不给（那是一次结论，不是故障）", () => {
    render(<AppShellView {...base} symbolCandidates={[]} symbolCandidatesUnavailable={false} />);
    expect(screen.queryByTestId("sidebar-suggestions-unavailable")).toBeNull();
  });

  it("检索期间说「正在检索…」，不让浮层空着", () => {
    // 250ms 防抖加那次请求期间此前毫无迹象：用户看到的只是"浮层不出现"，
    // 与"目录里没有这个代码"分不出来。
    render(<AppShellView {...base} symbolCandidates={[]} searchingSymbols />);
    expect(screen.getByTestId("sidebar-suggestions-searching").textContent).toContain("正在检索");
  });
});
