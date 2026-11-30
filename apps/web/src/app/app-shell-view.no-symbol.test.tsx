import { fireEvent, render, screen, within } from "@testing-library/react";
import type { ComponentProps } from "react";
import { describe, expect, it, vi } from "vitest";

vi.mock("@/ui/pages/settings", () => ({ SettingsPage: () => <div data-testid="settings-page" /> }));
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

// 主内容区那一格（没有选中标的时）：行情源结论由这一格说，右栏保留完整页签。
describe("主内容区那一格（没有选中标的时）", () => {
  // 这一格此前不看行情源状态，于是未开代理时它对用户说「暂无自选交易对」——一句它从未验证过的
  // 结论，而侧栏同一刻说「正在读取自选列表…」。现在它读的是画布读的同一个值。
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
    searchQuery: "",
    selectedSymbolId: "",
    setActiveSettingsSection: vi.fn(),
    setMode: vi.fn(),
    setProviderRuntimeLabel: vi.fn(),
    marketSourceUnavailable: false,
    watchlistFeedback: null,
  } as unknown as ComponentProps<typeof AppShellView>;

  it("还没结论时出等待卡，且不给重试（本来就在等）", () => {
    render(<AppShellView {...base} gatewayConnected={null} marketSourceUnavailable={null} watchlistPending />);
    const main = within(screen.getByRole("main"));

    expect(main.getByLabelText("行情连接状态")).toBeTruthy();
    expect(main.getByText("正在确认行情源")).toBeTruthy();
    // 标题已经说完；不再写一句同义副句。
    expect(main.queryByTestId("market-unavailable-detail")).toBeNull();
    expect(main.queryByTestId("retry-connection")).toBeNull();
    // 没读到列表时绝不说"暂无"：那是替一件没验证的事下结论。
    expect(main.queryByText("暂无自选交易对")).toBeNull();
    // 中栏给动作，而不是重复左栏的加载句。
    expect(main.getByText("从左侧选择交易对开始。")).toBeTruthy();
    expect(main.getByText("也可以直接搜索交易对。")).toBeTruthy();
    expect(main.getByRole("button", { name: "搜索交易对" })).toBeTruthy();
    // 右栏仍在，且落在分析页签的空态上。
    expect(screen.getByLabelText("研究坞")).toBeTruthy();
    expect(screen.getByRole("tabpanel", { name: "分析" })).toBeTruthy();
  });

  it("等待期由左栏说列表状态，中栏只给动作", () => {
    // 自选列表自身的加载态归左栏；中栏不重复这句话，只回答“这块区域现在能做什么”。
    const view = render(
      <AppShellView {...base} gatewayConnected={null} marketSourceUnavailable={null} watchlistPending />,
    );
    expect(within(screen.getByRole("complementary", { name: "侧边栏" })).getByText("正在读取自选列表…")).toBeTruthy();
    expect(within(screen.getByRole("main")).getByText("正在确认行情源")).toBeTruthy();
    expect(within(screen.getByRole("main")).queryByText("正在读取自选列表…")).toBeNull();

    // 源不可用（状态条出卡）：左栏仍说列表加载，中栏 body 仍给动作。
    view.rerender(<AppShellView {...base} marketSourceUnavailable watchlistPending />);
    expect(within(screen.getByRole("complementary", { name: "侧边栏" })).getByText("正在读取自选列表…")).toBeTruthy();
    expect(within(screen.getByRole("main")).getByText("也可以直接搜索交易对。")).toBeTruthy();

    // 源是好的、列表还在读：同一分工。
    view.rerender(<AppShellView {...base} watchlistPending />);
    expect(within(screen.getByRole("complementary", { name: "侧边栏" })).getByText("正在读取自选列表…")).toBeTruthy();
    expect(within(screen.getByRole("main")).queryByText("正在读取自选列表…")).toBeNull();
    expect(within(screen.getByRole("main")).getByText("从左侧选择交易对开始。")).toBeTruthy();
  });

  it("源不可用时出那张卡，带诊断原文 + 一句可能性，重试真的重试", () => {
    const retry = vi.fn();
    render(
      <AppShellView
        {...base}
        onRetryGatewayConnection={retry}
        marketSourceUnavailable
        marketSourceUnavailableDetail="行情探测请求超时"
      />,
    );

    expect(screen.getByText("实时行情暂不可用")).toBeTruthy();
    expect(screen.getByTestId("market-unavailable-detail").textContent).toBe(
      "实时行情暂不可用。请检查网关与 Binance 连接后重试。",
    );
    // 诊断原文之后那句是**可能性**，不是网关的结论（见 `MARKET_SOURCE_CAUSE_HINT`）；用逗号接，不用破折号。
    expect(screen.getByTestId("market-unavailable-cause").textContent).toBe(
      "诊断：行情探测请求超时，网络或代理（VPN/CLASH）不通时常见",
    );

    fireEvent.click(screen.getByTestId("retry-connection"));
    expect(retry).toHaveBeenCalledTimes(1);
    expect(screen.getByLabelText("研究坞")).toBeTruthy();
  });

  it("页面级那张卡的重试也会进入「正在重试…」", () => {
    // 此前进行中的那面旗只接到了工作台那侧：无选中标的时点「重试连接」，按钮文案不变、也不置灰，
    // 那一轮探测（本机常态是超时）里屏幕上什么动静都没有——点过与没点过分不出来。
    const { rerender } = render(
      <AppShellView
        {...base}
        marketSourceUnavailable
        marketSourceUnavailableDetail="行情探测请求超时"
        retryInFlight={false}
      />,
    );
    const button = () => screen.getByTestId("retry-connection") as HTMLButtonElement;
    expect(button().disabled).toBe(false);
    expect(button().textContent).toBe("重试连接");

    rerender(
      <AppShellView {...base} marketSourceUnavailable marketSourceUnavailableDetail="行情探测请求超时" retryInFlight />,
    );
    expect(button().disabled).toBe(true);
    expect(button().textContent).toContain("正在重试…");
  });

  it("问过了没答上来时，那张卡带出路", () => {
    // 与等待卡同形、文案不同：等待卡不给重试（本来就在等），这一张**必须有**——
    // 诊断这一轮失败不会自己好，把它说成"正在确认"就是让人一直等。
    const retry = vi.fn();
    render(
      <AppShellView
        {...base}
        marketSourceDiagnosticsFailed
        marketSourceUnavailable={null}
        onRetryGatewayConnection={retry}
      />,
    );

    expect(screen.getByText("没能确认行情源")).toBeTruthy();
    expect(screen.queryByText("正在确认行情源")).toBeNull();
    fireEvent.click(screen.getByTestId("retry-connection"));
    expect(retry).toHaveBeenCalledTimes(1);
  });

  it("说的是网关而不是行情源（够不着时我们对行情源一无所知）", () => {
    render(<AppShellView {...base} gatewayConnected={false} />);

    expect(screen.getByTestId("market-unavailable-detail").textContent).toBe(
      "网关暂不可达。请检查网关是否在运行后重试。",
    );
  });

  it("401 说 token，不说网络（两件事的处置方向相反）", () => {
    render(<AppShellView {...base} gatewayConnected={false} gatewayFailureReason="auth" marketSourceUnavailable />);

    expect(screen.getByTestId("market-unavailable-detail").textContent).toContain("本地 token 不被网关接受");
    expect(screen.getByTestId("market-unavailable-detail").textContent).toContain("重新启动 Prophex");
  });

  it("列表读到了且为空时，左栏说暂无，中栏给添加动作", () => {
    render(<AppShellView {...base} watchlistPending={false} />);
    const main = within(screen.getByRole("main"));
    const sidebar = within(screen.getByRole("complementary", { name: "侧边栏" }));

    expect(sidebar.getByText("暂无自选交易对")).toBeTruthy();
    expect(sidebar.getByText("从上方搜索并添加交易对。")).toBeTruthy();
    expect(main.getByText("搜索并添加第一个交易对")).toBeTruthy();
    expect(main.getByText("添加后，K 线、报告与会话都会按交易对归档。")).toBeTruthy();
    expect(main.queryByText("正在读取自选列表…")).toBeNull();
  });

  it("中栏的搜索动作真的把焦点交给左栏搜索框", () => {
    render(<AppShellView {...base} watchlistPending={false} />);
    const main = within(screen.getByRole("main"));
    const input = screen.getByRole("textbox", { name: "搜索交易对" }) as HTMLInputElement;

    fireEvent.click(main.getByRole("button", { name: "搜索交易对" }));
    expect(document.activeElement).toBe(input);
  });
});
