import { act, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

vi.mock("klinecharts", async () => {
  const { klinechartsModule } = await import("./chart-panel-test-harness");
  return klinechartsModule();
});

import { ChartPanel } from "./ChartPanel";
import { chart, chartAsset, data, overlayHandler, setupChartPanelTest } from "./chart-panel-test-harness";

const menu = () => screen.queryByRole("group", { name: "图层操作菜单" });
const toolbar = () => screen.queryByRole("toolbar", { name: "已选图层操作" });
const canvas = () => {
  const node = document.querySelector(".chart-panel__canvas");
  if (!node) throw new Error("expected the chart canvas");
  return node;
};

/**
 * 图层右键菜单。它存在的**第一个理由是挡住库的默认行为**：klinecharts 的
 * `_figureMouseRightClickEvent` 在 `onRightClick` 没被 preventDefault 时会 `removeOverlay`，
 * 那条路径不读 `overlay.lock`、应用也收不到通知——用户会看到画的线当场消失，而图层计数、
 * 对象工具条与撤销栈都还当它存在。
 */
describe("ChartPanel object context menu", () => {
  setupChartPanelTest();

  it("keeps the right-clicked layer on the chart and opens its menu there", async () => {
    const onDeleteAsset = vi.fn();
    render(
      <ChartPanel symbol="BTCUSDT" timeframe="1h" data={data} assets={[chartAsset]} onDeleteAsset={onDeleteAsset} />,
    );
    await waitFor(() => expect(chart.createOverlay).toHaveBeenCalled());

    const preventDefault = vi.fn();
    act(() => overlayHandler("obj-1", "onRightClick")({ x: 120, y: 80, preventDefault }));

    // 这一行就是"图层没被删掉"的机制本身：库只在 preventDefault 被调用时才**不**执行 removeOverlay。
    expect(preventDefault).toHaveBeenCalledTimes(1);
    expect(chart.state.overlays.has("obj-1")).toBe(true);
    expect(onDeleteAsset).not.toHaveBeenCalled();
    // 菜单在该处弹出，并且这一条同时被选中——否则菜单里的动作会作用在"上一个选中的"东西上。
    expect(menu()).toBeTruthy();
    expect(toolbar()).toBeTruthy();
    expect(screen.getByRole("button", { name: "属性…" })).toBeTruthy();
    expect(screen.getByRole("button", { name: "删除" })).toBeTruthy();
  });

  it("offers 解锁 and explains why 删除 is refused while the layer is locked", async () => {
    const onDeleteAsset = vi.fn();
    render(
      <ChartPanel
        symbol="BTCUSDT"
        timeframe="1h"
        data={data}
        assets={[{ ...chartAsset, style: { ...chartAsset.style, locked: true } }]}
        onDeleteAsset={onDeleteAsset}
      />,
    );
    await waitFor(() => expect(chart.createOverlay).toHaveBeenCalled());

    act(() => overlayHandler("obj-1", "onRightClick")({ x: 10, y: 10, preventDefault: vi.fn() }));
    expect(screen.getByRole("button", { name: "解锁" })).toBeTruthy();

    await act(async () => {
      fireEvent.click(screen.getByRole("button", { name: "删除" }));
    });
    // 锁定即"别动它"：这一枚点了不删，而是说明为什么（与对象工具条那一枚同一口径）。
    expect(onDeleteAsset).not.toHaveBeenCalled();
    // 反馈层把那句话同时挂在一个 `role="status"` 与可见药丸上（既有形状），所以按"至少一处"断言。
    expect(screen.getAllByText("图层已锁定，请先解锁后删除。").length).toBeGreaterThan(0);
  });

  it("runs each action once and closes the menu after it", async () => {
    const onCreateAsset = vi.fn();
    const onUpdateAsset = vi.fn();
    const onDeleteAsset = vi.fn();
    render(
      <ChartPanel
        symbol="BTCUSDT"
        timeframe="1h"
        data={data}
        assets={[chartAsset]}
        onCreateAsset={onCreateAsset}
        onDeleteAsset={onDeleteAsset}
        onUpdateAsset={onUpdateAsset}
      />,
    );
    await waitFor(() => expect(chart.createOverlay).toHaveBeenCalled());
    const openMenu = () =>
      act(() => overlayHandler("obj-1", "onRightClick")({ x: 10, y: 10, preventDefault: vi.fn() }));

    openMenu();
    fireEvent.click(screen.getByRole("button", { name: "复制" }));
    expect(onCreateAsset).toHaveBeenCalledTimes(1);
    await waitFor(() => expect(menu()).toBeNull());

    openMenu();
    fireEvent.click(screen.getByRole("button", { name: "锁定" }));
    expect(onUpdateAsset).toHaveBeenCalledWith(
      expect.objectContaining({ style: expect.objectContaining({ locked: true }) }),
    );
    await waitFor(() => expect(menu()).toBeNull());

    openMenu();
    fireEvent.click(screen.getByRole("button", { name: "删除" }));
    expect(onDeleteAsset).toHaveBeenCalledWith("obj-1");
    // 删除后这条不再被选中，菜单也就没有存在的理由（锚点在，但对象没了）。
    await waitFor(() => expect(menu()).toBeNull());
    expect(toolbar()).toBeNull();

    openMenu();
    fireEvent.click(screen.getByRole("button", { name: "属性…" }));
    await waitFor(() => expect(menu()).toBeNull());
    await waitFor(() => expect(screen.getByRole("dialog")).toBeTruthy());
  });

  it("closes on an outside press and on Escape", async () => {
    render(<ChartPanel symbol="BTCUSDT" timeframe="1h" data={data} assets={[chartAsset]} />);
    await waitFor(() => expect(chart.createOverlay).toHaveBeenCalled());
    const openMenu = () =>
      act(() => overlayHandler("obj-1", "onRightClick")({ x: 10, y: 10, preventDefault: vi.fn() }));

    openMenu();
    expect(menu()).toBeTruthy();
    await act(async () => {
      fireEvent.pointerDown(document.body);
    });
    await waitFor(() => expect(menu()).toBeNull());

    openMenu();
    expect(menu()).toBeTruthy();
    await act(async () => {
      fireEvent.keyDown(window, { key: "Escape" });
    });
    await waitFor(() => expect(menu()).toBeNull());
  });

  it("never leaves the right-click menu and a command-bar popover open at the same time", async () => {
    // 两者可以同时在场时，右键菜单（z-index 10）会压在指标浮层（9）上面——那不是"两个功能"，
    // 是两块浮层抢同一块地方。两个方向都要通。
    render(<ChartPanel symbol="BTCUSDT" timeframe="1h" data={data} assets={[chartAsset]} />);
    await waitFor(() => expect(chart.createOverlay).toHaveBeenCalled());
    const openMenu = () =>
      act(() => overlayHandler("obj-1", "onRightClick")({ x: 10, y: 10, preventDefault: vi.fn() }));

    openMenu();
    expect(menu()).toBeTruthy();
    // 方向一：菜单开着时按胶囊 ⇒ 菜单收起（胶囊那一击落在"别处"）。
    fireEvent.pointerDown(screen.getByTestId("indicator-menu-trigger"));
    fireEvent.click(screen.getByTestId("indicator-menu-trigger"));
    expect(await screen.findByTestId("indicator-menu")).toBeTruthy();
    await waitFor(() => expect(menu()).toBeNull());

    // 方向二：浮层开着时在画布上右键 ⇒ 浮层收起（那一下是画布上的 pointerdown）。
    openMenu();
    expect(menu()).toBeTruthy();
    fireEvent.pointerDown(canvas());
    await waitFor(() => expect(screen.queryByTestId("indicator-menu")).toBeNull());
  });

  it("clears the selection when the press landed on empty canvas, keeps it when it landed on a layer", async () => {
    render(<ChartPanel symbol="BTCUSDT" timeframe="1h" data={data} assets={[chartAsset]} />);
    await waitFor(() => expect(chart.createOverlay).toHaveBeenCalled());

    act(() => overlayHandler("obj-1", "onSelected")());
    expect(toolbar()).toBeTruthy();
    // 真实时序：点一下 = 库的点击回调 + 紧接着的那次抬起。这次抬起把"见过几次交互"对齐掉。
    fireEvent.mouseUp(canvas());
    expect(toolbar()).toBeTruthy();

    // 点空白画布：库不会为"点在空白处"派发任何东西，所以判据是"这一段时间里没有图层交互"。
    fireEvent.mouseUp(canvas());
    expect(toolbar()).toBeNull();

    // 点中的是图层那一支：库的点击回调报了一次，抬起时不该把刚选中的东西清掉。
    act(() => overlayHandler("obj-1", "onSelected")());
    fireEvent.mouseUp(canvas());
    expect(toolbar()).toBeTruthy();
  });
});
