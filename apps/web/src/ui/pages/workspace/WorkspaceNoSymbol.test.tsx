import { fireEvent, render, screen, within } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import { resolveMarketSourceState } from "@/ui/lib/market-source-state";

import { WorkspaceNoSymbol } from "./WorkspaceNoSymbol";

function source(overrides: Partial<Parameters<typeof resolveMarketSourceState>[0]> = {}) {
  return resolveMarketSourceState({
    gatewayDown: null,
    marketUnavailable: false,
    marketLiveStatus: "ok",
    ...overrides,
  });
}

function renderNoSymbol(
  marketSource: ReturnType<typeof source>,
  {
    watchlistPending = false,
    watchlistCount = 0,
    retryInFlight = false,
  }: { watchlistPending?: boolean; watchlistCount?: number; retryInFlight?: boolean } = {},
) {
  const retry = vi.fn();
  const focusSearch = vi.fn();
  render(
    <WorkspaceNoSymbol
      marketSource={marketSource}
      watchlistPending={watchlistPending}
      watchlistCount={watchlistCount}
      onRetryGatewayConnection={retry}
      retryInFlight={retryInFlight}
      onFocusSymbolSearch={focusSearch}
    />,
  );
  return { retry, focusSearch };
}

describe("WorkspaceNoSymbol", () => {
  it("keeps the three-column frame, status bar and research dock while the market source is unknown", () => {
    renderNoSymbol(source({ marketUnavailable: null, marketLiveStatus: null }), { watchlistCount: 3 });

    const center = screen.getByRole("region", { name: "工作台主区" });
    expect(center.className).toContain("workspace-canvas--empty");
    expect(center.className).toContain("workspace-canvas--with-status");
    expect(within(center).getByText("正在确认行情源")).toBeTruthy();
    expect(within(center).queryByTestId("retry-connection")).toBeNull();
    expect(within(center).getByText("从左侧选择交易对开始。")).toBeTruthy();
    expect(screen.getByLabelText("研究坞")).toBeTruthy();
    expect(screen.getByRole("tabpanel", { name: "分析" })).toBeTruthy();
    expect(screen.queryByText("还没有选中的报告。")).toBeNull();
  });

  it("shows the unavailable card with retry when the market source is down", () => {
    const { retry } = renderNoSymbol(source({ marketUnavailable: true, marketUnavailableDetail: "行情探测请求超时" }), {
      watchlistCount: 3,
    });

    const center = screen.getByRole("region", { name: "工作台主区" });
    expect(within(center).getByText("实时行情暂不可用")).toBeTruthy();
    expect(within(center).getByTestId("market-unavailable-detail")).toBeTruthy();
    fireEvent.click(within(center).getByTestId("retry-connection"));
    expect(retry).toHaveBeenCalledTimes(1);
    expect(screen.getByLabelText("研究坞")).toBeTruthy();
  });

  it("shows the unconfirmed card with retry when diagnostics failed without a verdict", () => {
    renderNoSymbol(source({ marketUnavailable: null, diagnosticsFailed: true }), { watchlistCount: 3 });

    const center = screen.getByRole("region", { name: "工作台主区" });
    expect(within(center).getByText("没能确认行情源")).toBeTruthy();
    expect(within(center).getByTestId("retry-connection")).toBeTruthy();
    expect(screen.getByLabelText("研究坞")).toBeTruthy();
  });

  it("gives a working search action while the watchlist is still loading", () => {
    const { focusSearch } = renderNoSymbol(source(), { watchlistPending: true });

    const center = screen.getByRole("region", { name: "工作台主区" });
    expect(within(center).queryByLabelText("行情连接状态")).toBeNull();
    expect(within(center).getByText("从左侧选择交易对开始。")).toBeTruthy();
    expect(within(center).getByText("也可以直接搜索交易对。")).toBeTruthy();
    fireEvent.click(within(center).getByRole("button", { name: "搜索交易对" }));
    expect(focusSearch).toHaveBeenCalledTimes(1);
    expect(screen.getByLabelText("研究坞")).toBeTruthy();
  });

  it("prompts to add the first symbol when the watchlist is empty", () => {
    renderNoSymbol(source(), { watchlistCount: 0 });

    const center = screen.getByRole("region", { name: "工作台主区" });
    expect(within(center).getByText("搜索并添加第一个交易对")).toBeTruthy();
    expect(within(center).getByText("添加后，K 线、报告与会话都会按交易对归档。")).toBeTruthy();
    expect(within(center).getByRole("button", { name: "搜索交易对" })).toBeTruthy();
  });

  it("prompts to select a symbol when the watchlist has items but none is selected", () => {
    const { focusSearch } = renderNoSymbol(source(), { watchlistCount: 3 });

    const center = screen.getByRole("region", { name: "工作台主区" });
    expect(within(center).getByText("从左侧选择交易对开始。")).toBeTruthy();
    expect(within(center).getByText("选一个自选交易对查看 K 线、报告与会话。")).toBeTruthy();
    fireEvent.click(within(center).getByRole("button", { name: "搜索交易对" }));
    expect(focusSearch).toHaveBeenCalledTimes(1);
  });
});
