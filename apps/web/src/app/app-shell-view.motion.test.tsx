import { render, screen } from "@testing-library/react";
import type { ComponentProps } from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

vi.mock("@/ui/pages/settings", () => ({ SettingsPage: () => <div data-testid="settings-page" /> }));
vi.mock("@/ui/pages/workspace", () => ({
  WorkspacePage: ({ isActive }: { isActive?: boolean }) => (
    <div data-testid="persistent-workspace">{String(isActive)}</div>
  ),
}));

import { AppShellView } from "./app-shell-view";
import type { MarketSymbolsResponseItem } from "@/ui/pages/workspace/market-client";

function symbol(name: string): MarketSymbolsResponseItem {
  return {
    symbol: name,
    price: "100.00",
    change_24h: "+1.00%",
    analysis_status: "ready",
    direction: "long",
    last_conclusion_at: null,
    data_source: "live",
    market_available: true,
    status_message: null,
  };
}

const props = {
  appShellClassName: "app-shell",
  activeSettingsSection: "models",
  filteredSymbols: [symbol("BTCUSDT"), symbol("ETHUSDT")],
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
  retryInFlight: false,
  runtimeAlert: null,
  searchQuery: "",
  selectedSymbolId: "BTCUSDT",
  setActiveSettingsSection: vi.fn(),
  setMode: vi.fn(),
  setProviderRuntimeLabel: vi.fn(),
  marketSourceUnavailable: false,
  watchlistFeedback: null,
} as unknown as ComponentProps<typeof AppShellView>;

const originalAnimate = Element.prototype.animate;
let animateSpy: ReturnType<typeof vi.fn>;

beforeEach(() => {
  animateSpy = vi.fn(() => ({ cancel: vi.fn() }) as unknown as Animation);
  Object.defineProperty(Element.prototype, "animate", { configurable: true, writable: true, value: animateSpy });
});

afterEach(() => {
  if (originalAnimate) {
    Object.defineProperty(Element.prototype, "animate", {
      configurable: true,
      writable: true,
      value: originalAnimate,
    });
  } else {
    delete (Element.prototype as { animate?: unknown }).animate;
  }
});

describe("换标的的动效作用域", () => {
  it("does not replay an entrance animation on the whole workbench layer", () => {
    const view = render(<AppShellView {...props} selectedSymbolId="BTCUSDT" />);
    animateSpy.mockClear();

    view.rerender(<AppShellView {...props} selectedSymbolId="ETHUSDT" />);

    // 整层淡出/模糊正是要删掉的东西：换标的时工作台层不产生任何 WAAPI 动画。
    expect(animateSpy).not.toHaveBeenCalled();
  });

  it("plays label-in on the newly selected card's name only", () => {
    const view = render(<AppShellView {...props} selectedSymbolId="BTCUSDT" />);
    const nameOf = (symbolName: string) =>
      screen.getByRole("button", { name: new RegExp(`^${symbolName}`) }).querySelector(".symbol-card__name");

    expect(nameOf("BTCUSDT")?.className).toContain("label-in");

    view.rerender(<AppShellView {...props} selectedSymbolId="ETHUSDT" />);

    expect(nameOf("ETHUSDT")?.className).toContain("label-in");
    expect(nameOf("BTCUSDT")?.className).not.toContain("label-in");
  });
});
