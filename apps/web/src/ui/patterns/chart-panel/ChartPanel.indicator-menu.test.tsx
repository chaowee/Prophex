import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

vi.mock("klinecharts", async () => {
  const { klinechartsModule } = await import("./chart-panel-test-harness");
  return klinechartsModule();
});

import { ChartPanel } from "./ChartPanel";
import { CHART_POPOVER_MARKER } from "./chart-interaction-scope";
import { chart, chartAsset, data, pressWithRealGesture, setupChartPanelTest } from "./chart-panel-test-harness";

const maInstance = { id: "ma-1", type: "ma" as const, params: [5, 20] };

/** 打开指标浮层（胶囊 → 面板）。浮层不在控制栏那一行里。 */
async function openIndicatorMenu() {
  await waitFor(() => expect(chart.setDataLoader).toHaveBeenCalled());
  fireEvent.click(screen.getByTestId("indicator-menu-trigger"));
  return screen.findByTestId("indicator-menu");
}

describe("ChartPanel indicator menu", () => {
  setupChartPanelTest();

  beforeEach(() => {
    // 指标是持久化偏好：不清理会让上一个用例的实例漏到下一个。
    window.localStorage.clear();
  });

  it("counts enabled indicators on the capsule", async () => {
    render(
      <ChartPanel
        symbol="BTCUSDT"
        timeframe="1h"
        data={data}
        indicatorInstances={[maInstance, { id: "rsi-1", type: "rsi", params: [7] }]}
      />,
    );

    await waitFor(() => expect(chart.createIndicator).toHaveBeenCalledTimes(2));
    expect(screen.getByTestId("indicator-menu-count").textContent).toBe("指标 2");
    // 收起态只有胶囊：五六个快捷开关常驻才是行内显示不完整的来源。
    expect(screen.queryByTestId("indicator-menu")).toBeNull();
    expect(screen.getByTestId("indicator-menu-trigger").getAttribute("aria-expanded")).toBe("false");
  });

  it("closes on Escape with focus back on the capsule", async () => {
    render(<ChartPanel symbol="BTCUSDT" timeframe="1h" data={data} indicatorInstances={[]} />);
    const menu = await openIndicatorMenu();
    expect(screen.getByTestId("indicator-menu-trigger").getAttribute("aria-expanded")).toBe("true");
    // 打开即把焦点收进面板：Tab 于是从面板里第一项开始，而不是回到控制栏那一行重走一遍。
    expect(document.activeElement).toBe(menu);

    fireEvent.keyDown(document, { key: "Escape" });
    await waitFor(() => expect(screen.queryByTestId("indicator-menu")).toBeNull());
    expect(document.activeElement).toBe(screen.getByTestId("indicator-menu-trigger"));
  });

  it("does not capture Tab: the panel is a group you can walk out of", async () => {
    render(<ChartPanel symbol="BTCUSDT" timeframe="1h" data={data} indicatorInstances={[]} />);
    const menu = await openIndicatorMenu();
    // 记号的属性名与 `hasOpenChartPopover` 的查询式对不上时，红的是这一条而不是下一条的假绿。
    expect(menu.getAttribute(CHART_POPOVER_MARKER)).toBe("");
    const items = Array.from(
      menu.querySelectorAll<HTMLElement>('button, [href], input, select, textarea, [tabindex]:not([tabindex="-1"])'),
    );
    const first = items[0];
    const last = items[items.length - 1];
    expect(first).toBeDefined();
    expect(last).toBeDefined();
    if (!first || !last) return;

    // 面板拦不走 Tab：它关得掉（Escape / 点外部），就没有理由把人留在里面。
    // jsdom 没有顺序 Tab 引擎，所以钉的是"我们不抢"——原先那段环绕会 preventDefault 并搬走焦点。
    last.focus();
    expect(fireEvent.keyDown(document, { key: "Tab" })).toBe(true);
    expect(document.activeElement).toBe(last);

    first.focus();
    expect(fireEvent.keyDown(document, { key: "Tab", shiftKey: true })).toBe(true);
    expect(document.activeElement).toBe(first);
  });

  it("gives Escape to the open panel instead of cancelling the mode behind it", async () => {
    render(<ChartPanel symbol="BTCUSDT" timeframe="1h" data={data} assets={[chartAsset]} />);
    fireEvent.click(screen.getByRole("button", { name: "批量选择" }));
    await openIndicatorMenu();

    // 一次按键只做一件事：关掉浮层。批量选择不是这次的对象——它此前靠 role="dialog" 兜住，
    // 那个 role 同时承诺了做不到的 Tab 契约。
    fireEvent.keyDown(document, { key: "Escape" });
    await waitFor(() => expect(screen.queryByTestId("indicator-menu")).toBeNull());
    expect(screen.getByRole("button", { name: "批量选择" }).getAttribute("aria-pressed")).toBe("true");

    // 反向：浮层关着时，同一个键回到"取消当前模式"那条路上。
    fireEvent.keyDown(document, { key: "Escape" });
    await waitFor(() => expect(screen.getByRole("button", { name: "批量选择" })).toBeTruthy());
  });

  it("closes on an outside click without stealing focus", async () => {
    render(<ChartPanel symbol="BTCUSDT" timeframe="1h" data={data} indicatorInstances={[]} />);
    await openIndicatorMenu();

    fireEvent.pointerDown(document.body);
    await waitFor(() => expect(screen.queryByTestId("indicator-menu")).toBeNull());
  });

  it("adds a type and keeps the menu open so several can be added in one pass", async () => {
    const onChange = vi.fn();
    render(
      <ChartPanel symbol="BTCUSDT" timeframe="1h" data={data} indicatorInstances={[]} onIndicatorsChange={onChange} />,
    );
    const menu = await openIndicatorMenu();

    fireEvent.click(within(menu).getByRole("button", { name: /^MA / }));
    fireEvent.click(within(menu).getByRole("button", { name: /^BOLL / }));

    expect(onChange).toHaveBeenNthCalledWith(1, [expect.objectContaining({ type: "ma" })]);
    expect(onChange).toHaveBeenNthCalledWith(2, [expect.objectContaining({ type: "boll" })]);
    // 点一次就关掉会让"加两个指标"要开两次菜单。
    expect(screen.queryByTestId("indicator-menu")).toBeTruthy();
  });

  it("removes a type by clicking its highlighted entry again", async () => {
    const onChange = vi.fn();
    render(
      <ChartPanel
        symbol="BTCUSDT"
        timeframe="1h"
        data={data}
        indicatorInstances={[maInstance]}
        onIndicatorsChange={onChange}
      />,
    );
    const menu = await openIndicatorMenu();

    const entry = within(menu).getByRole("button", { name: /^MA / });
    expect(entry.getAttribute("aria-pressed")).toBe("true");
    fireEvent.click(entry);
    expect(onChange).toHaveBeenCalledWith([]);
  });

  it("edits params of an enabled indicator and offers no second removal entry", async () => {
    const onChange = vi.fn();
    render(
      <ChartPanel
        symbol="BTCUSDT"
        timeframe="1h"
        data={data}
        indicatorInstances={[maInstance]}
        onIndicatorsChange={onChange}
      />,
    );
    const menu = await openIndicatorMenu();

    const params = within(menu).getByLabelText(/参数（逗号分隔）/);
    // 移除只有一个入口（目录里的切换）：参数区不再放第二个"移除"。
    expect(within(menu).queryByRole("button", { name: /移除/ })).toBeNull();

    fireEvent.change(params, { target: { value: "5, 60" } });
    fireEvent.blur(params);
    expect(onChange).toHaveBeenCalledWith([expect.objectContaining({ id: "ma-1", params: [5, 60] })]);
  });

  it("rejects an oversized param and says why instead of silently reverting", async () => {
    const onChange = vi.fn();
    render(
      <ChartPanel
        symbol="BTCUSDT"
        timeframe="1h"
        data={data}
        indicatorInstances={[maInstance]}
        onIndicatorsChange={onChange}
      />,
    );
    const menu = await openIndicatorMenu();
    const params = within(menu).getByLabelText(/参数（逗号分隔）/) as HTMLInputElement;

    // 20000 这类笔误会把预热需求撑到 60000、窗口预算撑到 6 万根以上，用户一路左滚就能把
    // 数组涨到全部历史。必须在输入处拦住。
    fireEvent.change(params, { target: { value: "5, 20000" } });
    fireEvent.blur(params);

    expect(onChange).not.toHaveBeenCalled();
    expect(params.value).toBe("5, 20");
    // 静默改回用户刚输入的值，会让他以为输入生效了——所以要给一句可见的原因。
    expect(within(menu).getByText(/参数无效/).textContent).toContain("2000");
  });

  it("keeps selection on the left column and settings on the right", async () => {
    render(
      <ChartPanel
        symbol="BTCUSDT"
        timeframe="1h"
        data={data}
        indicatorInstances={[maInstance]}
        onIndicatorsChange={vi.fn()}
      />,
    );
    const menu = await openIndicatorMenu();

    // 两栏并列、各管一件事：目录（点选）在左，已启用与参数（设置）在右。
    // 这一条同时锁住"点一个条目不会把目录推走"的结构前提——它们不在同一条纵向流里。
    const catalog = within(menu).getByLabelText("指标目录");
    const settings = within(menu).getByLabelText("已启用指标");
    expect(within(catalog).getByRole("button", { name: /^MA / })).toBeTruthy();
    expect(within(settings).getByLabelText(/参数（逗号分隔）/)).toBeTruthy();
    // 反向：各自的另一件事不在对方栏里。
    expect(within(catalog).queryByLabelText(/参数（逗号分隔）/)).toBeNull();
    expect(within(settings).queryByRole("button", { name: /^MA / })).toBeNull();
  });

  it("points the empty state at the left column", async () => {
    render(
      <ChartPanel symbol="BTCUSDT" timeframe="1h" data={data} indicatorInstances={[]} onIndicatorsChange={vi.fn()} />,
    );
    const menu = await openIndicatorMenu();

    expect(within(menu).getByText("尚未启用任何指标。从左边点一个。")).toBeTruthy();
  });

  it("marks each catalog entry with where it will render", async () => {
    render(
      <ChartPanel symbol="BTCUSDT" timeframe="1h" data={data} indicatorInstances={[]} onIndicatorsChange={vi.fn()} />,
    );
    const catalog = within(await openIndicatorMenu()).getByLabelText("指标目录");

    // 主图叠在 K 线上、副图各占一块高度——这是"点下去图会怎么变"，得写在条目上。
    expect(within(catalog).getByRole("button", { name: /^MA / }).textContent).toContain("主图");
    expect(within(catalog).getByRole("button", { name: /^MACD / }).textContent).toContain("副图");
  });

  it("shows how many panes the enabled indicators occupy", async () => {
    render(
      <ChartPanel
        symbol="BTCUSDT"
        timeframe="1h"
        data={data}
        indicatorInstances={[maInstance, { id: "macd-1", type: "macd", params: [12, 26, 9] }]}
        onIndicatorsChange={vi.fn()}
      />,
    );
    const menu = await openIndicatorMenu();

    // 副图每多一个就压掉一截图表高度：构成要出现在你决策的地方。
    expect(within(menu).getByText("已启用（2）· 主图 1 / 副图 1")).toBeTruthy();
  });

  it("closes again when the capsule itself is pressed ", async () => {
    // 与图层胶囊同一条根因：同一个手势被两处判据各处理一次（pointerdown 收起、click 再打开）。
    render(<ChartPanel symbol="BTCUSDT" timeframe="1h" data={data} />);
    await waitFor(() => expect(chart.setDataLoader).toHaveBeenCalled());
    const trigger = screen.getByTestId("indicator-menu-trigger");

    pressWithRealGesture(trigger);
    expect(await screen.findByTestId("indicator-menu")).toBeTruthy();

    pressWithRealGesture(trigger);
    await waitFor(() => expect(screen.queryByTestId("indicator-menu")).toBeNull());
    expect(trigger.getAttribute("aria-expanded")).toBe("false");
  });

  it("gives the focus back to the capsule when Escape closes it", async () => {
    render(<ChartPanel symbol="BTCUSDT" timeframe="1h" data={data} />);
    await openIndicatorMenu();

    fireEvent.keyDown(document, { key: "Escape" });
    await waitFor(() => expect(screen.queryByTestId("indicator-menu")).toBeNull());
    // 按 Escape 的那只手还在键盘上：焦点必须回到打开它的那枚胶囊（点外面则不还——
    // 那一击已经把焦点放去了用户选的地方）。
    expect(document.activeElement).toBe(screen.getByTestId("indicator-menu-trigger"));
  });
});
