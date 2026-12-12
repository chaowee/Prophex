import { fireEvent, render, screen } from "@testing-library/react";
import type { ComponentProps } from "react";
import { describe, expect, it, vi } from "vitest";

vi.mock("@/ui/pages/settings", () => ({ SettingsPage: () => <div data-testid="settings-page" /> }));
vi.mock("@/ui/pages/research", () => ({ ResearchPage: () => <div data-testid="research-page" /> }));
vi.mock("@/ui/pages/workspace", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/ui/pages/workspace")>();
  return {
    ...actual,
    WorkspacePage: ({ isActive }: { isActive?: boolean }) => (
      <div data-testid="persistent-workspace">{String(isActive)}</div>
    ),
  };
});

import { AppShellView } from "./app-shell-view";

describe("AppShellView", () => {
  it("keeps the workspace mounted while viewing settings", () => {
    render(
      <AppShellView
        appShellClassName="app-shell"
        retryInFlight={false}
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
        runtimeAlert={null}
        searchQuery=""
        selectedSymbolId="BTCUSDT"
        setActiveSettingsSection={vi.fn()}
        setMode={vi.fn()}
        setProviderRuntimeLabel={vi.fn()}
        marketSourceUnavailable={false}
        watchlistFeedback={null}
      />,
    );
    expect(screen.getByTestId("persistent-workspace").textContent).toBe("true");
  });

  it("opts the symbol search out of browser form autofill ", () => {
    render(
      <AppShellView
        appShellClassName="app-shell"
        retryInFlight={false}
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
        runtimeAlert={null}
        searchQuery=""
        selectedSymbolId="BTCUSDT"
        setActiveSettingsSection={vi.fn()}
        setMode={vi.fn()}
        setProviderRuntimeLabel={vi.fn()}
        marketSourceUnavailable={false}
        watchlistFeedback={null}
      />,
    );
    expect(screen.getByRole("textbox", { name: "搜索交易对" }).getAttribute("autocomplete")).toBe("off");
  });

  it("keeps the sidebar feedback slot in place when there is no message", () => {
    render(
      <AppShellView
        appShellClassName="app-shell"
        retryInFlight={false}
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
        runtimeAlert={null}
        searchQuery=""
        selectedSymbolId="BTCUSDT"
        setActiveSettingsSection={vi.fn()}
        setMode={vi.fn()}
        setProviderRuntimeLabel={vi.fn()}
        marketSourceUnavailable={false}
        watchlistFeedback={null}
      />,
    );

    // 槽位常驻：提示出现/消失不再压缩下面的自选列表（代价是列表永久少一行高度）。
    expect(screen.getByTestId("sidebar-feedback-slot")).toBeTruthy();
    expect(screen.queryByTestId("sidebar-feedback")).toBeNull();
  });

  it("does not claim the watchlist is empty when the search query simply filtered it out", () => {
    const { rerender } = render(
      <AppShellView
        appShellClassName="app-shell"
        retryInFlight={false}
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
        runtimeAlert={null}
        searchQuery="doge"
        selectedSymbolId="BTCUSDT"
        setActiveSettingsSection={vi.fn()}
        setMode={vi.fn()}
        setProviderRuntimeLabel={vi.fn()}
        marketSourceUnavailable={false}
        watchlistFeedback={null}
      />,
    );

    // 实机踩过：搜索框里留着 doge，三只自选全被筛掉，界面却说「暂无自选交易对」，
    // 于是被读成"自选没了、删除也没了"。筛掉与没有必须分开说。
    expect(screen.getByText("没有匹配的交易对")).toBeTruthy();
    expect(screen.queryByText("暂无自选交易对")).toBeNull();

    rerender(
      <AppShellView
        appShellClassName="app-shell"
        retryInFlight={false}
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
        runtimeAlert={null}
        searchQuery=""
        selectedSymbolId="BTCUSDT"
        setActiveSettingsSection={vi.fn()}
        setMode={vi.fn()}
        setProviderRuntimeLabel={vi.fn()}
        marketSourceUnavailable={false}
        watchlistFeedback={null}
      />,
    );

    expect(screen.getByText("暂无自选交易对")).toBeTruthy();
    expect(screen.getByText("从上方搜索并添加交易对。")).toBeTruthy();
    expect(screen.queryByText("没有匹配的交易对")).toBeNull();
  });

  it("offers catalogue candidates and marks the ones already in the watchlist", () => {
    const onAddCandidate = vi.fn();
    render(
      <AppShellView
        appShellClassName="app-shell"
        retryInFlight={false}
        activeSettingsSection="models"
        filteredSymbols={[]}
        gatewayConnected
        isAdding={false}
        mode="workspace"
        onAddSymbol={vi.fn()}
        onAddCandidate={onAddCandidate}
        symbolCandidates={[
          { symbol: "DOGEUSDT", inWatchlist: false },
          { symbol: "BTCUSDT", inWatchlist: true },
        ]}
        onRemoveSymbol={vi.fn()}
        onRetryGatewayConnection={vi.fn()}
        onSearchQueryChange={vi.fn()}
        onSelectSymbol={vi.fn()}
        providerRuntimeLabel="DeepSeek"
        removingSymbols={new Set()}
        runtimeAlert={null}
        searchQuery="doge"
        selectedSymbolId="BTCUSDT"
        setActiveSettingsSection={vi.fn()}
        setMode={vi.fn()}
        setProviderRuntimeLabel={vi.fn()}
        marketSourceUnavailable={false}
        watchlistFeedback={null}
      />,
    );

    // 候选是浮层（绝对定位），不把自选列表推走——"插入点必须在被操作者之外"。
    expect(screen.getByRole("list", { name: "交易对候选" })).toBeTruthy();
    expect(screen.getByText("已添加")).toBeTruthy();

    fireEvent.click(screen.getByText("DOGEUSDT"));
    expect(onAddCandidate).toHaveBeenCalledWith("DOGEUSDT");
  });

  it("keeps the workspace active when Binance is unavailable", () => {
    render(
      <AppShellView
        appShellClassName="app-shell"
        retryInFlight={false}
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
        runtimeAlert={null}
        searchQuery=""
        selectedSymbolId="BTCUSDT"
        setActiveSettingsSection={vi.fn()}
        setMode={vi.fn()}
        setProviderRuntimeLabel={vi.fn()}
        marketSourceUnavailable
        watchlistFeedback={null}
      />,
    );

    expect(screen.getByTestId("persistent-workspace").textContent).toBe("true");
  });

  it("marks the retained workspace inactive while an auxiliary page is visible", async () => {
    const setMode = vi.fn();
    const { rerender } = render(
      <AppShellView
        appShellClassName="app-shell"
        retryInFlight={false}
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
    fireEvent.click(screen.getByRole("button", { name: "设置" }));
    expect(setMode).toHaveBeenCalledWith("settings");
    rerender(
      <AppShellView
        appShellClassName="app-shell is-settings-mode"
        retryInFlight={false}
        activeSettingsSection="models"
        filteredSymbols={[]}
        gatewayConnected
        isAdding={false}
        mode="settings"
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
    expect(screen.getByTestId("persistent-workspace").textContent).toBe("false");
    expect(await screen.findByTestId("settings-page")).toBeTruthy();
  });

  it("does not claim the gateway is offline before any data has arrived", () => {
    const props = {
      appShellClassName: "app-shell",
      activeSettingsSection: "models" as const,
      filteredSymbols: [],
      isAdding: false,
      mode: "workspace" as const,
      onAddSymbol: vi.fn(),
      onRemoveSymbol: vi.fn(),
      onRetryGatewayConnection: vi.fn(),
      onSearchQueryChange: vi.fn(),
      onSelectSymbol: vi.fn(),
      providerRuntimeLabel: "模型检测中",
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
    };

    const { rerender } = render(<AppShellView {...props} gatewayConnected={null} />);
    // 未水合状态是"连接中"，不是"离线"——后者会把默认值误报成确定结论。
    expect(screen.getByText("网关连接中…")).toBeTruthy();

    rerender(<AppShellView {...props} gatewayConnected={false} />);
    expect(screen.getByText("网关离线")).toBeTruthy();

    rerender(<AppShellView {...props} gatewayConnected />);
    expect(screen.getByText("网关已连接")).toBeTruthy();
  });

  it("keeps the market diagnostic out of the sidebar once the workspace status bar owns it", () => {
    const props = {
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
      runtimeAlert: "unavailable",
      runtimeAlertKind: "market_live",
      searchQuery: "",
      selectedSymbolId: "BTCUSDT",
      setActiveSettingsSection: vi.fn(),
      setMode: vi.fn(),
      setProviderRuntimeLabel: vi.fn(),
      marketSourceUnavailable: false,
      watchlistFeedback: null,
    } as unknown as ComponentProps<typeof AppShellView>;

    const { rerender } = render(<AppShellView {...props} />);
    expect(screen.queryByText("市场数据：不可用")).toBeNull();

    rerender(<AppShellView {...props} runtimeAlert="代理连接失败" runtimeAlertKind="market_network" />);
    expect(screen.queryByRole("alert")).toBeNull();

    rerender(<AppShellView {...props} runtimeAlert="一帧都没收到" runtimeAlertKind="upstream_stream" />);
    expect(screen.queryByRole("alert")).toBeNull();

    rerender(<AppShellView {...props} runtimeAlert="SQLite 数据库无法访问" runtimeAlertKind="database_storage" />);
    expect(screen.getByRole("alert").textContent).toContain("数据库存储：SQLite 数据库无法访问");

    rerender(<AppShellView {...props} mode="research" runtimeAlert="unavailable" runtimeAlertKind="market_live" />);
    expect(screen.queryByText("市场数据：不可用")).toBeNull();

    rerender(<AppShellView {...props} mode="report" runtimeAlert="unavailable" runtimeAlertKind="market_live" />);
    expect(screen.queryByText("市场数据：不可用")).toBeNull();

    rerender(<AppShellView {...props} mode="settings" runtimeAlert="unavailable" runtimeAlertKind="market_live" />);
    expect(screen.queryByText("市场数据：不可用")).toBeNull();

    rerender(
      <AppShellView
        {...props}
        mode="settings"
        runtimeAlert="SQLite 数据库无法访问"
        runtimeAlertKind="database_storage"
      />,
    );
    expect(screen.getByRole("alert").textContent).toContain("数据库存储：SQLite 数据库无法访问");
  });

  it("exposes Research in sidebar utility navigation and renders ResearchPage in research mode", async () => {
    const setMode = vi.fn();
    render(
      <AppShellView
        appShellClassName="app-shell"
        retryInFlight={false}
        activeSettingsSection="models"
        filteredSymbols={[]}
        gatewayConnected
        isAdding={false}
        mode="research"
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

    const researchBtn = screen.getByRole("button", { name: "研究" });
    fireEvent.click(researchBtn);
    expect(setMode).toHaveBeenCalledWith("research");
    expect(await screen.findByTestId("research-page")).toBeTruthy();
    // 唯一左栏切到研究面：首项为行/卡族「研究态势舱」并自带选中态，隐藏自选列表且不再出现第二根左栏
    const cockpitNav = screen.getByRole("button", { name: /研究态势舱/ });
    expect(cockpitNav.className).toContain("sidebar-research__nav-item");
    expect(cockpitNav.className).toContain("is-active");
    expect(document.querySelector(".sidebar__workspace.is-hidden")).toBeTruthy();
    expect(document.querySelector(".sidebar__research:not(.is-hidden)")).toBeTruthy();
  });

  it("renders research sidebar history rows with shared row-family active state and localized lens label", async () => {
    const { ResearchSidebarSection } = await import("./app-sidebar-research");
    const onSelect = vi.fn();
    const onDelete = vi.fn();
    render(
      <ResearchSidebarSection
        documents={[
          {
            research_id: "res_a",
            lens: "panoramic_macro",
            symbol: null,
            title: "全球美元抽水下的筹码真空",
            status: "finalized",
            anchor_active: true,
            guardrail_status: "active",
            updated_at: "2026-12-09T16:25:00Z",
          },
        ]}
        activeDocId="res_a"
        activeAnchor={null}
        onNewResearch={vi.fn()}
        onSelectDocument={onSelect}
        onDeleteDocument={onDelete}
      />,
    );

    const row = screen.getByTestId("sidebar-research-row-res_a");
    expect(row.className).toContain("is-active");
    expect(row.textContent).toContain("全维战略");
    expect(row.textContent).not.toContain("panoramic_macro");

    fireEvent.click(screen.getByRole("button", { name: "删除研报 全球美元抽水下的筹码真空" }));
    expect(onDelete).toHaveBeenCalledWith("res_a");
    expect(onSelect).not.toHaveBeenCalled();
  });
});
