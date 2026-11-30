import { fireEvent, render, screen } from "@testing-library/react";
import type { ComponentProps } from "react";
import { describe, expect, it, vi } from "vitest";

import type { MarketSymbolsResponseItem } from "@/ui/pages/workspace/market-client";

vi.mock("@/ui/pages/settings", () => ({ SettingsPage: () => <div data-testid="settings-page" /> }));
vi.mock("@/ui/pages/workspace", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/ui/pages/workspace")>();
  return {
    ...actual,
    WorkspacePage: () => <div data-testid="persistent-workspace" />,
  };
});

import { AppShellView } from "./app-shell-view";

function symbol(name: string): MarketSymbolsResponseItem {
  return {
    symbol: name,
    price: "100.00",
    change_24h: "+1.00%",
    analysis_status: "idle",
    direction: null,
    last_conclusion_at: null,
    data_source: "live",
    market_available: true,
    status_message: null,
  };
}

function dragTransfer(): DataTransfer {
  const store = new Map<string, string>();
  return {
    effectAllowed: "none",
    dropEffect: "none",
    setData: (type: string, value: string) => store.set(type, value),
    getData: (type: string) => store.get(type) ?? "",
    setDragImage: vi.fn(),
  } as unknown as DataTransfer;
}

const SYMBOLS = [symbol("BTCUSDT"), symbol("SOLUSDT"), symbol("ETHUSDT")];

function baseProps(overrides: Partial<ComponentProps<typeof AppShellView>> = {}) {
  return {
    appShellClassName: "app-shell",
    retryInFlight: false,
    activeSettingsSection: "models",
    filteredSymbols: SYMBOLS,
    gatewayConnected: true,
    isAdding: false,
    mode: "workspace",
    onAddSymbol: vi.fn(),
    onReorderSymbols: vi.fn(),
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
  } as ComponentProps<typeof AppShellView>;
}

function mainButton(name: string): HTMLElement {
  return screen.getByRole("button", { name: new RegExp(`^${name}`) });
}

describe("自选列表排序入口", () => {
  it("makes each row a drag source when sorting is available", () => {
    const onReorderSymbols = vi.fn();
    render(<AppShellView {...baseProps({ onReorderSymbols })} />);

    const source = mainButton("BTCUSDT");
    expect(source.getAttribute("draggable")).toBe("true");
    fireEvent.dragStart(source, { dataTransfer: dragTransfer() });

    // 拖起一行本身不改变顺序；落点由 use-watchlist-reorder 的落放路径决定。
    expect(onReorderSymbols).not.toHaveBeenCalled();
  });

  it("moves a focused row with Alt+ArrowDown", () => {
    const onReorderSymbols = vi.fn();
    render(<AppShellView {...baseProps({ onReorderSymbols })} />);

    fireEvent.keyDown(mainButton("BTCUSDT"), { altKey: true, key: "ArrowDown" });

    expect(onReorderSymbols).toHaveBeenCalledWith(["SOLUSDT", "BTCUSDT", "ETHUSDT"]);
  });

  it("leaves plain arrows to the browser", () => {
    const onReorderSymbols = vi.fn();
    render(<AppShellView {...baseProps({ onReorderSymbols })} />);

    fireEvent.keyDown(mainButton("BTCUSDT"), { key: "ArrowDown" });

    expect(onReorderSymbols).not.toHaveBeenCalled();
  });

  it("does not offer sorting while the list is filtered", () => {
    const onReorderSymbols = vi.fn();
    render(<AppShellView {...baseProps({ onReorderSymbols, searchQuery: "btc" })} />);

    const source = mainButton("BTCUSDT");
    expect(source.getAttribute("draggable")).toBe("false");
    fireEvent.keyDown(source, { altKey: true, key: "ArrowDown" });

    expect(onReorderSymbols).not.toHaveBeenCalled();
    expect(screen.queryByText(/拖动交易对可调整顺序/)).toBeNull();
  });
});
