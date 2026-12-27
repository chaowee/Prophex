import { fireEvent, render, screen, within } from "@testing-library/react";
import type { ComponentProps } from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import type { MarketSymbolsResponseItem } from "@/ui/domains/workspace/market-client";

vi.mock("@/ui/pages/settings", () => ({ SettingsPage: () => <div data-testid="settings-page" /> }));
vi.mock("@/ui/pages/research", () => ({ ResearchPage: () => <div data-testid="research-page" /> }));
vi.mock("@/ui/pages/workspace", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/ui/pages/workspace")>();
  return {
    ...actual,
    WorkspacePage: ({
      isActive,
      chatPendingReference,
      symbolSeed,
    }: {
      isActive?: boolean;
      chatPendingReference?: string | null;
      symbolSeed?: { analysisStatus: string } | null;
    }) => (
      <div
        data-pending={chatPendingReference ?? ""}
        data-seed={symbolSeed?.analysisStatus ?? "none"}
        data-testid="persistent-workspace"
      >
        {String(isActive)}
      </div>
    ),
  };
});
vi.mock("@/ui/pages/workspace/ReportPageView", () => ({
  ReportPageView: ({
    reportId,
    onBack,
    onAskInChat,
  }: {
    reportId: string;
    onBack: () => void;
    onAskInChat?: (reportId: string) => void;
  }) => (
    <div data-testid="report-page-view">
      {reportId}
      <button type="button" onClick={onBack}>
        返回工作台
      </button>
      <button type="button" onClick={() => onAskInChat?.(reportId)}>
        在会话中提问
      </button>
    </div>
  ),
}));

import { AppShellView } from "./app-shell-view";

function makeSymbol(name: string, overrides: Partial<MarketSymbolsResponseItem> = {}): MarketSymbolsResponseItem {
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
    status_code: null,
    ...overrides,
  };
}

function makeShellProps(
  overrides: Partial<ComponentProps<typeof AppShellView>> = {},
): ComponentProps<typeof AppShellView> {
  return {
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
            document_no: null,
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

  it("forwards the selected watchlist snapshot to WorkspacePage", () => {
    render(
      <AppShellView
        {...makeShellProps({
          selectedSymbolSeed: {
            symbol: "BTCUSDT",
            analysisStatus: "running",
            dataSource: "live",
            marketAvailable: true,
          },
        })}
      />,
    );

    expect(screen.getByTestId("persistent-workspace").getAttribute("data-seed")).toBe("running");
  });

  it("switches back to the workspace and carries the report reference when asking in chat", async () => {
    const setMode = vi.fn();
    render(<AppShellView {...makeShellProps({ mode: "report", openReportId: "rpt_1", setMode })} />);

    fireEvent.click(await screen.findByRole("button", { name: "在会话中提问" }));

    expect(setMode).toHaveBeenCalledWith("workspace");
    expect(screen.getByTestId("persistent-workspace").getAttribute("data-pending")).toBe("rpt_1");
  });
});

describe("候选浮层的两种「空」", () => {
  it("问目录没读到时说一句，不许沉默成「目录里没有」", () => {
    render(
      <AppShellView
        {...makeShellProps({ searchQuery: "doge", symbolCandidates: [], symbolCandidatesUnavailable: true })}
      />,
    );
    expect(screen.getByTestId("sidebar-suggestions-unavailable").textContent).toContain("这次没读到匹配的标的");
  });

  it("读到了、确实没有匹配，就什么都不给（那是一次结论，不是故障）", () => {
    render(
      <AppShellView
        {...makeShellProps({ searchQuery: "doge", symbolCandidates: [], symbolCandidatesUnavailable: false })}
      />,
    );
    expect(screen.queryByTestId("sidebar-suggestions-unavailable")).toBeNull();
  });

  it("检索期间说「正在检索…」，不让浮层空着", () => {
    render(<AppShellView {...makeShellProps({ searchQuery: "doge", symbolCandidates: [], searchingSymbols: true })} />);
    expect(screen.getByTestId("sidebar-suggestions-searching").textContent).toContain("正在检索");
  });
});

describe("换标的的动效作用域", () => {
  const originalAnimate = Element.prototype.animate;
  let animateSpy: ReturnType<typeof vi.fn>;
  const motionSymbols = [
    makeSymbol("BTCUSDT", { analysis_status: "ready", direction: "long" }),
    makeSymbol("ETHUSDT", { analysis_status: "ready", direction: "long" }),
  ];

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

  it("does not replay an entrance animation on the whole workbench layer", () => {
    const view = render(
      <AppShellView {...makeShellProps({ filteredSymbols: motionSymbols, selectedSymbolId: "BTCUSDT" })} />,
    );
    animateSpy.mockClear();

    view.rerender(
      <AppShellView {...makeShellProps({ filteredSymbols: motionSymbols, selectedSymbolId: "ETHUSDT" })} />,
    );

    expect(animateSpy).not.toHaveBeenCalled();
  });

  it("plays label-in on the newly selected card's name only", () => {
    const view = render(
      <AppShellView {...makeShellProps({ filteredSymbols: motionSymbols, selectedSymbolId: "BTCUSDT" })} />,
    );
    const nameOf = (symbolName: string) =>
      screen.getByRole("button", { name: new RegExp(`^${symbolName}`) }).querySelector(".symbol-card__name");

    expect(nameOf("BTCUSDT")?.className).toContain("label-in");

    view.rerender(
      <AppShellView {...makeShellProps({ filteredSymbols: motionSymbols, selectedSymbolId: "ETHUSDT" })} />,
    );

    expect(nameOf("ETHUSDT")?.className).toContain("label-in");
    expect(nameOf("BTCUSDT")?.className).not.toContain("label-in");
  });
});

describe("主内容区那一格（没有选中标的时）", () => {
  const noSymbolProps = (overrides: Partial<ComponentProps<typeof AppShellView>> = {}) =>
    makeShellProps({ selectedSymbolId: "", ...overrides });

  it("还没结论时出等待卡，且不给重试（本来就在等）", () => {
    render(
      <AppShellView
        {...noSymbolProps({ gatewayConnected: null, marketSourceUnavailable: null, watchlistPending: true })}
      />,
    );
    const main = within(screen.getByRole("main"));

    expect(main.getByLabelText("行情连接状态")).toBeTruthy();
    expect(main.getByText("正在确认行情源")).toBeTruthy();
    expect(main.queryByTestId("market-unavailable-detail")).toBeNull();
    expect(main.queryByTestId("retry-connection")).toBeNull();
    expect(main.queryByText("暂无自选交易对")).toBeNull();
    expect(main.getByText("从左侧选择交易对开始。")).toBeTruthy();
    expect(main.getByText("也可以直接搜索交易对。")).toBeTruthy();
    expect(main.getByRole("button", { name: "搜索交易对" })).toBeTruthy();
    expect(screen.getByLabelText("研究坞")).toBeTruthy();
    expect(screen.getByRole("tabpanel", { name: "分析" })).toBeTruthy();
  });

  it("等待期由左栏说列表状态，中栏只给动作", () => {
    const view = render(
      <AppShellView
        {...noSymbolProps({ gatewayConnected: null, marketSourceUnavailable: null, watchlistPending: true })}
      />,
    );
    expect(within(screen.getByRole("complementary", { name: "侧边栏" })).getByText("正在读取自选列表…")).toBeTruthy();
    expect(within(screen.getByRole("main")).getByText("正在确认行情源")).toBeTruthy();
    expect(within(screen.getByRole("main")).queryByText("正在读取自选列表…")).toBeNull();

    view.rerender(<AppShellView {...noSymbolProps({ marketSourceUnavailable: true, watchlistPending: true })} />);
    expect(within(screen.getByRole("complementary", { name: "侧边栏" })).getByText("正在读取自选列表…")).toBeTruthy();
    expect(within(screen.getByRole("main")).getByText("也可以直接搜索交易对。")).toBeTruthy();

    view.rerender(<AppShellView {...noSymbolProps({ watchlistPending: true })} />);
    expect(within(screen.getByRole("complementary", { name: "侧边栏" })).getByText("正在读取自选列表…")).toBeTruthy();
    expect(within(screen.getByRole("main")).queryByText("正在读取自选列表…")).toBeNull();
    expect(within(screen.getByRole("main")).getByText("从左侧选择交易对开始。")).toBeTruthy();
  });

  it("源不可用时出那张卡，带诊断原文 + 一句可能性，重试真的重试", () => {
    const retry = vi.fn();
    render(
      <AppShellView
        {...noSymbolProps({
          onRetryGatewayConnection: retry,
          marketSourceUnavailable: true,
          marketSourceUnavailableDetail: "行情探测请求超时",
        })}
      />,
    );

    expect(screen.getByText("实时行情暂不可用")).toBeTruthy();
    expect(screen.getByTestId("market-unavailable-detail").textContent).toBe(
      "实时行情暂不可用。请检查网关与 Binance 连接后重试。",
    );
    expect(screen.getByTestId("market-unavailable-cause").textContent).toBe(
      "诊断：行情探测请求超时，网络或系统代理不通时常见",
    );

    fireEvent.click(screen.getByTestId("retry-connection"));
    expect(retry).toHaveBeenCalledTimes(1);
    expect(screen.getByLabelText("研究坞")).toBeTruthy();
  });

  it("页面级那张卡的重试也会进入「正在重试…」", () => {
    const { rerender } = render(
      <AppShellView
        {...noSymbolProps({
          marketSourceUnavailable: true,
          marketSourceUnavailableDetail: "行情探测请求超时",
          retryInFlight: false,
        })}
      />,
    );
    const button = () => screen.getByTestId("retry-connection") as HTMLButtonElement;
    expect(button().disabled).toBe(false);
    expect(button().textContent).toBe("重试连接");

    rerender(
      <AppShellView
        {...noSymbolProps({
          marketSourceUnavailable: true,
          marketSourceUnavailableDetail: "行情探测请求超时",
          retryInFlight: true,
        })}
      />,
    );
    expect(button().disabled).toBe(true);
    expect(button().textContent).toContain("正在重试…");
  });

  it("问过了没答上来时，那张卡带出路", () => {
    const retry = vi.fn();
    render(
      <AppShellView
        {...noSymbolProps({
          marketSourceDiagnosticsFailed: true,
          marketSourceUnavailable: null,
          onRetryGatewayConnection: retry,
        })}
      />,
    );

    expect(screen.getByText("没能确认行情源")).toBeTruthy();
    expect(screen.queryByText("正在确认行情源")).toBeNull();
    fireEvent.click(screen.getByTestId("retry-connection"));
    expect(retry).toHaveBeenCalledTimes(1);
  });

  it("说的是网关而不是行情源（够不着时我们对行情源一无所知）", () => {
    render(<AppShellView {...noSymbolProps({ gatewayConnected: false })} />);

    expect(screen.getByTestId("market-unavailable-detail").textContent).toBe(
      "网关暂不可达。请检查网关是否在运行后重试。",
    );
  });

  it("401 说 token，不说网络（两件事的处置方向相反）", () => {
    render(
      <AppShellView
        {...noSymbolProps({ gatewayConnected: false, gatewayFailureReason: "auth", marketSourceUnavailable: true })}
      />,
    );

    expect(screen.getByTestId("market-unavailable-detail").textContent).toContain("本地 token 不被网关接受");
    expect(screen.getByTestId("market-unavailable-detail").textContent).toContain("重新启动 Prophex");
  });

  it("列表读到了且为空时，左栏说暂无，中栏给添加动作", () => {
    render(<AppShellView {...noSymbolProps({ watchlistPending: false })} />);
    const main = within(screen.getByRole("main"));
    const sidebar = within(screen.getByRole("complementary", { name: "侧边栏" }));

    expect(sidebar.getByText("暂无自选交易对")).toBeTruthy();
    expect(sidebar.getByText("从上方搜索并添加交易对。")).toBeTruthy();
    expect(main.getByText("搜索并添加第一个交易对")).toBeTruthy();
    expect(main.getByText("添加后，K 线、报告与会话都会按交易对归档。")).toBeTruthy();
    expect(main.queryByText("正在读取自选列表…")).toBeNull();
  });

  it("中栏的搜索动作真的把焦点交给左栏搜索框", () => {
    render(<AppShellView {...noSymbolProps({ watchlistPending: false })} />);
    const main = within(screen.getByRole("main"));
    const input = screen.getByRole("textbox", { name: "搜索交易对" }) as HTMLInputElement;

    fireEvent.click(main.getByRole("button", { name: "搜索交易对" }));
    expect(document.activeElement).toBe(input);
  });
});

describe("左栏价格与中栏连接门", () => {
  const quoteProps = (overrides: Partial<ComponentProps<typeof AppShellView>> = {}) =>
    makeShellProps({
      filteredSymbols: [makeSymbol("BTCUSDT", { price: "65000.00" })],
      selectedSymbolId: "",
      ...overrides,
    });

  it("shows the quote only when the strict live status is ok", () => {
    const view = render(<AppShellView {...quoteProps({ marketSourceLiveStatus: "ok" })} />);

    expect(screen.getByText("65000.00")).toBeTruthy();
    expect(screen.getByText(/\+1\.00%/)).toBeTruthy();

    view.rerender(<AppShellView {...quoteProps({ marketSourceLiveStatus: "attention" })} />);

    expect(screen.getByText("BTCUSDT")).toBeTruthy();
    expect(screen.queryByText("65000.00")).toBeNull();
    expect(screen.queryByText(/\+1\.00%/)).toBeNull();
    const price = document.querySelector(".symbol-card__price");
    expect(price?.textContent).toBe("\u00A0");
    expect(price?.closest(".symbol-card__market")?.getAttribute("aria-hidden")).toBe("true");
  });

  it("keeps the legacy state-derived behavior when no live status is supplied", () => {
    const view = render(<AppShellView {...quoteProps()} />);
    expect(screen.getByText("65000.00")).toBeTruthy();

    view.rerender(<AppShellView {...quoteProps({ marketSourceUnavailable: true })} />);
    expect(screen.queryByText("65000.00")).toBeNull();
    expect(document.querySelector(".symbol-card__price")?.textContent).toBe("\u00A0");
  });

  it("shows the degraded connection card in the middle while quotes stay hidden", () => {
    render(<AppShellView {...quoteProps({ marketSourceLiveStatus: "attention" })} />);

    expect(screen.getByText("实时行情暂不可用")).toBeTruthy();
    expect(screen.getByTestId("retry-connection")).toBeTruthy();
    expect(screen.queryByText("65000.00")).toBeNull();
  });
});

describe("自选列表排序入口", () => {
  const reorderSymbols = [makeSymbol("BTCUSDT"), makeSymbol("SOLUSDT"), makeSymbol("ETHUSDT")];
  const mainButton = (name: string): HTMLElement => screen.getByRole("button", { name: new RegExp(`^${name}`) });

  it("makes each row a drag source when sorting is available", () => {
    const onReorderSymbols = vi.fn();
    render(<AppShellView {...makeShellProps({ filteredSymbols: reorderSymbols, onReorderSymbols })} />);

    const source = mainButton("BTCUSDT");
    expect(source.getAttribute("draggable")).toBe("true");
    fireEvent.dragStart(source, { dataTransfer: dragTransfer() });

    expect(onReorderSymbols).not.toHaveBeenCalled();
  });

  it("moves a focused row with Alt+ArrowDown", () => {
    const onReorderSymbols = vi.fn();
    render(<AppShellView {...makeShellProps({ filteredSymbols: reorderSymbols, onReorderSymbols })} />);

    fireEvent.keyDown(mainButton("BTCUSDT"), { altKey: true, key: "ArrowDown" });

    expect(onReorderSymbols).toHaveBeenCalledWith(["SOLUSDT", "BTCUSDT", "ETHUSDT"]);
  });

  it("leaves plain arrows to the browser", () => {
    const onReorderSymbols = vi.fn();
    render(<AppShellView {...makeShellProps({ filteredSymbols: reorderSymbols, onReorderSymbols })} />);

    fireEvent.keyDown(mainButton("BTCUSDT"), { key: "ArrowDown" });

    expect(onReorderSymbols).not.toHaveBeenCalled();
  });

  it("does not offer sorting while the list is filtered", () => {
    const onReorderSymbols = vi.fn();
    render(
      <AppShellView {...makeShellProps({ filteredSymbols: reorderSymbols, onReorderSymbols, searchQuery: "btc" })} />,
    );

    const source = mainButton("BTCUSDT");
    expect(source.getAttribute("draggable")).toBe("false");
    fireEvent.keyDown(source, { altKey: true, key: "ArrowDown" });

    expect(onReorderSymbols).not.toHaveBeenCalled();
    expect(screen.queryByText(/拖动交易对可调整顺序/)).toBeNull();
  });
});

describe("AppShellView 的报告层", () => {
  it("shows the report page as a layer while the workbench stays mounted but inactive", async () => {
    render(<AppShellView {...makeShellProps({ mode: "report", openReportId: "rpt_1" })} />);

    expect((await screen.findByTestId("report-page-view")).textContent).toContain("rpt_1");
    expect(screen.getByTestId("persistent-workspace").textContent).toBe("false");
  });

  it("does not mount the report layer without a report, or in the workspace mode", () => {
    const { rerender } = render(<AppShellView {...makeShellProps({ mode: "report", openReportId: null })} />);
    expect(screen.queryByTestId("report-page-view")).toBeNull();

    rerender(<AppShellView {...makeShellProps({ mode: "workspace", openReportId: "rpt_1" })} />);
    expect(screen.queryByTestId("report-page-view")).toBeNull();
    expect(screen.getByTestId("persistent-workspace").textContent).toBe("true");
  });

  it("falls back to the workspace when no close callback is given", async () => {
    const setMode = vi.fn();
    render(<AppShellView {...makeShellProps({ mode: "report", openReportId: "rpt_1", setMode })} />);

    fireEvent.click(await screen.findByRole("button", { name: "返回工作台" }));
    expect(setMode).toHaveBeenCalledWith("workspace");
  });
});
