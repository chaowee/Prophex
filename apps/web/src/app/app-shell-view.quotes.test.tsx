import { render, screen } from "@testing-library/react";
import type { ComponentProps } from "react";
import { describe, expect, it, vi } from "vitest";

vi.mock("@/ui/pages/settings", () => ({ SettingsPage: () => <div data-testid="settings-page" /> }));
vi.mock("@/ui/pages/workspace", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/ui/pages/workspace")>();
  return {
    ...actual,
    WorkspacePage: () => <div data-testid="persistent-workspace" />,
  };
});

import type { MarketSymbolsResponseItem } from "@/ui/pages/workspace/market-client";

import { AppShellView } from "./app-shell-view";

// 中栏的连接门与左栏价格是同一个事实：只有 market_live=ok 才显示价格。
// `app-shell-view.test.tsx` 已顶到 500 行预算，这一支单独一个文件。
function symbol(): MarketSymbolsResponseItem {
  return {
    symbol: "BTCUSDT",
    price: "65000.00",
    change_24h: "+1.00%",
    analysis_status: "idle",
    direction: null,
    last_conclusion_at: null,
    data_source: "live",
    market_available: true,
    status_message: null,
  };
}

describe("左栏价格与中栏连接门", () => {
  const base = {
    appShellClassName: "app-shell",
    retryInFlight: false,
    activeSettingsSection: "models",
    filteredSymbols: [symbol()],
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
    searchQuery: "",
    selectedSymbolId: "",
    setActiveSettingsSection: vi.fn(),
    setMode: vi.fn(),
    setProviderRuntimeLabel: vi.fn(),
    marketSourceUnavailable: false,
    watchlistFeedback: null,
  } as unknown as ComponentProps<typeof AppShellView>;

  it("shows the quote only when the strict live status is ok", () => {
    const view = render(<AppShellView {...base} marketSourceLiveStatus="ok" />);

    expect(screen.getByText("65000.00")).toBeTruthy();
    expect(screen.getByText(/\+1\.00%/)).toBeTruthy();

    view.rerender(<AppShellView {...base} marketSourceLiveStatus="attention" />);

    // 行还在，但价格/24h 不显示；同高的空白行由 NBSP 占住，连接恢复时列表不跳。
    expect(screen.getByText("BTCUSDT")).toBeTruthy();
    expect(screen.queryByText("65000.00")).toBeNull();
    expect(screen.queryByText(/\+1\.00%/)).toBeNull();
    const price = document.querySelector(".symbol-card__price");
    expect(price?.textContent).toBe("\u00A0");
    expect(price?.closest(".symbol-card__market")?.getAttribute("aria-hidden")).toBe("true");
  });

  it("keeps the legacy state-derived behavior when no live status is supplied", () => {
    // 测试/嵌套装配不传状态时仍看 marketSource.kind：ok 有价格，down 没有。
    const view = render(<AppShellView {...base} />);
    expect(screen.getByText("65000.00")).toBeTruthy();

    view.rerender(<AppShellView {...base} marketSourceUnavailable />);
    expect(screen.queryByText("65000.00")).toBeNull();
    expect(document.querySelector(".symbol-card__price")?.textContent).toBe("\u00A0");
  });

  it("shows the degraded connection card in the middle while quotes stay hidden", () => {
    render(<AppShellView {...base} marketSourceLiveStatus="attention" />);

    expect(screen.getByText("实时行情暂不可用")).toBeTruthy();
    expect(screen.getByTestId("retry-connection")).toBeTruthy();
    expect(screen.queryByText("65000.00")).toBeNull();
  });
});
