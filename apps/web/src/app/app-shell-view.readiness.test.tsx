import { render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

vi.mock("@/ui/pages/settings", () => ({ SettingsPage: () => <div data-testid="settings-page" /> }));
vi.mock("@/ui/pages/workspace", () => ({
  WorkspacePage: ({ symbolSeed }: { symbolSeed?: { analysisStatus: string } | null }) => (
    <div data-testid="seed-status">{symbolSeed?.analysisStatus ?? "none"}</div>
  ),
}));

import { AppShellView } from "./app-shell-view";

describe("AppShellView readiness seed", () => {
  it("forwards the selected watchlist snapshot to WorkspacePage", () => {
    render(
      <AppShellView
        appShellClassName="app-shell"
        activeSettingsSection="models"
        filteredSymbols={[]}
        gatewayConnected
        isAdding={false}
        mode="workspace"
        onAddSymbol={vi.fn()}
        onRemoveSymbol={vi.fn()}
        onRetryGatewayConnection={vi.fn()}
        onSearchQueryChange={vi.fn()}
        onSelectSymbol={vi.fn()}
        providerRuntimeLabel="DeepSeek"
        removingSymbols={new Set()}
        retryInFlight={false}
        runtimeAlert={null}
        searchQuery=""
        selectedSymbolId="BTCUSDT"
        selectedSymbolSeed={{
          symbol: "BTCUSDT",
          analysisStatus: "running",
          dataSource: "live",
          marketAvailable: true,
        }}
        setActiveSettingsSection={vi.fn()}
        setMode={vi.fn()}
        setProviderRuntimeLabel={vi.fn()}
        marketSourceUnavailable={false}
        watchlistFeedback={null}
      />,
    );

    expect(screen.getByTestId("seed-status").textContent).toBe("running");
  });
});
