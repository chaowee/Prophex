import { act, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { applyUiPreferencesSnapshot } from "@/ui/lib/ui-preferences-store";
import { rawDesignTokens } from "@/ui/tokens/raw";

vi.mock("klinecharts", async () => {
  const { klinechartsModule } = await import("./chart-panel-test-harness");
  return klinechartsModule();
});

import { ChartPanel } from "./ChartPanel";
import { CHART_POPOVER_MARKER } from "./chart-interaction-scope";
import type { ChartIndicatorInstance } from "./chart-types";
import {
  chart,
  chartAsset,
  data,
  fireChartAction,
  latestOverlayHandler,
  overlayHandler,
  pressWithRealGesture,
  reportSuggestion,
  setupChartPanelTest,
} from "./chart-panel-test-harness";

const maInstance = { id: "ma-1", type: "ma" as const, params: [5, 20] };

/** 指标条目的名称后面紧跟参数与主/副图；测试环境不加载样式表，块间空格可有可无，同时不能误中同前缀类型（如 MACD）。 */
function indicatorButtonName(label: string): RegExp {
  return new RegExp(`^${label}(?![A-Z])`);
}

async function openIndicatorMenu() {
  await waitFor(() => expect(chart.setDataLoader).toHaveBeenCalled());
  fireEvent.click(screen.getByTestId("indicator-menu-trigger"));
  return screen.findByTestId("indicator-menu");
}

async function selectFirstAsset() {
  await waitFor(() => expect(chart.createOverlay).toHaveBeenCalled());
  act(() => overlayHandler(chartAsset.asset_id, "onSelected")());
}

const contextMenu = () => screen.queryByRole("group", { name: "图层操作菜单" });
const assetToolbar = () => screen.queryByRole("toolbar", { name: "已选图层操作" });
const chartCanvas = () => {
  const node = document.querySelector(".chart-panel__canvas");
  if (!node) throw new Error("expected the chart canvas");
  return node;
};

const makeBars = (timestamps: string[]) =>
  timestamps.map((ts) => ({ ts, open: "100", high: "102", low: "99", close: "101", volume: "10" }));
const makeEngineBars = (timestamps: string[]) => timestamps.map((ts) => ({ timestamp: Date.parse(ts) }));
const NEXT_BARS = makeBars(["2026-07-20T00:00:00Z", "2026-07-20T04:00:00Z"]);
const clearViewportCalls = () => {
  chart.resetData.mockClear();
  chart.scrollToRealTime.mockClear();
  chart.scrollToTimestamp.mockClear();
  chart.scrollToDataIndex.mockClear();
};

describe("ChartPanel", () => {
  setupChartPanelTest();

  it("exposes the Chinese drawing controls and selection toggle state", async () => {
    render(<ChartPanel data={{ symbol: "BTCUSDT", timeframe: "1h", points: data }} />);
    await waitFor(() => expect(chart.setDataLoader).toHaveBeenCalled());
    expect(chart.setStyles).toHaveBeenCalledWith(expect.objectContaining({ indicator: expect.anything() }));
    expect(screen.getByLabelText(/主观交易绘图工具/)).toBeTruthy();
    expect(screen.getByRole("application", { name: /BTCUSDT 1h K线价格走势图/ })).toBeTruthy();
    const selection = screen.getByRole("button", { name: "批量选择" });
    // 状态只由 `aria-pressed` 与黑底选中态表达，标签里不再重复写"已关闭/已开启"。
    expect(selection.getAttribute("aria-pressed")).toBe("false");
    fireEvent.click(selection);
    expect(screen.getByRole("button", { name: "批量选择" }).getAttribute("aria-pressed")).toBe("true");
    const deleteSelected = screen.getByRole("button", { name: "删除所选" });
    expect(deleteSelected.hasAttribute("disabled")).toBe(true);
  });

  it("leaves the canvas' top-left corner to the library's own tooltip", async () => {
    // 常驻图例那一层已撤。它显示"最后一根"、库的 tooltip 显示"光标下那一根"，两套数字顶着
    // 同样的 开/高/低/收 标签画在同一个角落（库的 tooltip 钉在面板左上角）。这条断言钉住"画布上不再
    // 有第二个读数来源"——`chart-legend` 自此没有生产者，有数据时也不该冒出来。
    render(<ChartPanel data={{ symbol: "BTCUSDT", timeframe: "1h", points: data }} />);
    await waitFor(() => expect(chart.setDataLoader).toHaveBeenCalled());

    expect(screen.queryByTestId("chart-legend")).toBeNull();
  });

  it("wires the older-history loader through to the chart, converting market points", async () => {
    // ChartPanel 的 onLoadOlderBars → KLineData 转换 → runtime 的 getBars('forward')。
    // 这条接线只有类型检查覆盖是不算数的：这里证明它真的接上了（此前最容易断的正是它）。
    const onLoadOlderBars = vi.fn(async () => ({
      points: [{ ts: "2026-07-18T23:00:00Z", open: "98", high: "99", low: "97", close: "98", volume: "8" }],
      hasMore: false,
    }));
    render(
      <ChartPanel
        data={{ symbol: "BTCUSDT", timeframe: "1h", points: data }}
        interaction={{ onLoadOlderBars: onLoadOlderBars }}
      />,
    );
    await waitFor(() => expect(chart.setDataLoader).toHaveBeenCalled());

    const callback = vi.fn();
    await act(async () => {
      chart.state.dataLoader?.getBars?.({ type: "forward", timestamp: Date.parse(data[0]!.ts), callback });
    });

    expect(onLoadOlderBars).toHaveBeenCalledTimes(1);
    // 交到 klinecharts 手里的必须是图表自己的形状（timestamp + 数值），不是行情层的 { ts, "100" }。
    expect(callback).toHaveBeenCalledWith(
      [{ timestamp: Date.parse("2026-07-18T23:00:00Z"), open: 98, high: 99, low: 97, close: 98, volume: 8 }],
      { forward: false, backward: false },
    );
  });

  it("wires the return-to-latest props through to the chart's right-edge gate", async () => {
    const onLoadNewerBars = vi.fn();
    render(
      <ChartPanel
        data={{ symbol: "BTCUSDT", timeframe: "1h", points: data }}
        interaction={{ hasNewerBars: true, onLoadNewerBars: onLoadNewerBars }}
      />,
    );
    await waitFor(() => expect(chart.setDataLoader).toHaveBeenCalled());

    const callback = vi.fn();
    await act(async () => {
      chart.state.dataLoader?.getBars?.({ type: "backward", timestamp: Date.parse(data[0]!.ts), callback });
    });

    // 右边缘只发信号，真正的重载在行情层（整窗换到最新）。
    expect(onLoadNewerBars).toHaveBeenCalledTimes(1);
    expect(callback).toHaveBeenCalledWith([], { forward: true, backward: false });
  });

  it("hints that dragging left loads earlier data, and only when that loader exists", async () => {
    const onLoadOlderBars = vi.fn(async () => ({ points: [], hasMore: false }));
    const { unmount } = render(
      <ChartPanel
        data={{ symbol: "BTCUSDT", timeframe: "1h", points: data }}
        interaction={{ onLoadOlderBars: onLoadOlderBars }}
      />,
    );
    await waitFor(() => expect(chart.setDataLoader).toHaveBeenCalled());
    // 按钮移除后"往左拖"是加载更早历史的唯一入口，不能变成"你得先知道"的暗门。
    // 断言落在可见的那一条上：同一句文案也会出现在 aria-live 播报区（反馈层的既定设计）。
    const primary = await screen.findByTestId("chart-feedback-primary");
    expect(primary.textContent).toContain("按住图表向左拖动");
    unmount();

    render(<ChartPanel data={{ symbol: "BTCUSDT", timeframe: "1h", points: data }} />);
    await waitFor(() => expect(chart.setDataLoader).toHaveBeenCalled());
    // 没有这个入口时不许提示——那是在承诺一件做不到的事。
    expect(screen.queryByText(/按住图表向左拖动/)).toBeNull();
  });

  it("groups the command bar by responsibility", async () => {
    render(<ChartPanel data={{ symbol: "BTCUSDT", timeframe: "1h", points: data }} />);
    await waitFor(() => expect(chart.setDataLoader).toHaveBeenCalled());
    // 指标 / 对象操作两组各有一个可读的名字；扁平化成一行会让职责重新糊在一起。
    // 「图表导航」组已随「加载更早 K 线」按钮一起移除：历史改由滚到左边缘自动加载，
    // 命令条因此少一个控件（行高契约不变，只是不再有第三组）。
    for (const name of ["指标", "对象操作"]) {
      expect(screen.getByRole("group", { name })).toBeTruthy();
    }
    expect(screen.queryByRole("group", { name: "图表导航" })).toBeNull();
    // 指标只剩一个胶囊入口：行内不再铺快捷开关（那一行正是因此显示不完整）。
    expect(screen.getByTestId("indicator-menu-trigger")).toBeTruthy();
    expect(screen.getByRole("button", { name: "隐藏图层" })).toBeTruthy();
  });

  it("closes the indicator popover when switching directly to the alert popover", async () => {
    render(<ChartPanel data={{ symbol: "BTCUSDT", timeframe: "1h", points: data }} />);
    await waitFor(() => expect(chart.setDataLoader).toHaveBeenCalled());

    const indicatorTrigger = screen.getByTestId("indicator-menu-trigger");
    const alertTrigger = screen.getByTestId("alert-menu-trigger");
    fireEvent.click(indicatorTrigger);
    expect(indicatorTrigger.getAttribute("aria-expanded")).toBe("true");
    expect(screen.getByTestId("indicator-menu")).toBeTruthy();

    fireEvent.pointerDown(alertTrigger);
    fireEvent.click(alertTrigger);
    expect(indicatorTrigger.getAttribute("aria-expanded")).toBe("false");
    expect(alertTrigger.getAttribute("aria-expanded")).toBe("true");
    expect(screen.getByTestId("alert-popover")).toBeTruthy();
  });

  it("uses KLineCharts drawing progress and only persists a completed drawing", async () => {
    const onCreateAsset = vi.fn();
    render(
      <ChartPanel
        data={{ symbol: "BTCUSDT", timeframe: "1h", points: data }}
        objects={{ onCreateAsset: onCreateAsset }}
      />,
    );
    await waitFor(() => expect(chart.setDataLoader).toHaveBeenCalled());
    fireEvent.click(screen.getByLabelText("绘制矩形区域"));
    const drawing = (chart.createOverlay.mock.calls as unknown as Array<unknown[]>).at(-1)?.[0] as
      | { onDrawing: (event: unknown) => void; onDrawEnd: (event: unknown) => void }
      | undefined;
    if (!drawing) throw new Error("expected a drawing overlay");
    act(() => drawing.onDrawing({ overlay: { currentStep: 2 } }));
    expect(screen.getByRole("status").textContent).toContain("第 2 步");
    act(() =>
      drawing.onDrawEnd({
        overlay: { id: "temporary", points: [{ timestamp: Date.parse(data[0]!.ts), value: 100 }] },
        chart,
      }),
    );
    expect(onCreateAsset).not.toHaveBeenCalled();
  });

  it("protects an annotation draft from an unconfirmed Escape", async () => {
    render(<ChartPanel data={{ symbol: "BTCUSDT", timeframe: "1h", points: data }} />);
    await waitFor(() => expect(chart.setDataLoader).toHaveBeenCalled());
    fireEvent.click(screen.getByLabelText("绘制文本"));
    const drawing = (chart.createOverlay.mock.calls as unknown as Array<unknown[]>).at(-1)?.[0] as
      | { onDrawEnd: (event: unknown) => void }
      | undefined;
    if (!drawing) throw new Error("expected a drawing overlay");
    act(() =>
      drawing.onDrawEnd({
        overlay: { id: "text", points: [{ timestamp: Date.parse(data[0]!.ts), value: 100 }] },
        chart,
      }),
    );
    const input = screen.getByRole("textbox", { name: "文本内容" });
    fireEvent.keyDown(input, { key: "Escape" });
    expect(screen.getByRole("alert").textContent).toContain("确定放弃这次标注吗");
    expect(screen.getByRole("textbox", { name: "文本内容" })).toBeTruthy();
  });

  it("keeps the annotation when the discard confirm is declined", async () => {
    render(<ChartPanel data={{ symbol: "BTCUSDT", timeframe: "1h", points: data }} />);
    await waitFor(() => expect(chart.setDataLoader).toHaveBeenCalled());
    fireEvent.click(screen.getByLabelText("绘制文本"));
    const drawing = (chart.createOverlay.mock.calls as unknown as Array<unknown[]>).at(-1)?.[0] as
      | { onDrawEnd: (event: unknown) => void }
      | undefined;
    if (!drawing) throw new Error("expected a drawing overlay");
    act(() =>
      drawing.onDrawEnd({
        overlay: { id: "text", points: [{ timestamp: Date.parse(data[0]!.ts), value: 100 }] },
        chart,
      }),
    );
    const input = screen.getByRole("textbox", { name: "文本内容" });
    // 这两个按钮曾把 `\uXXXX` 当普通文字渲染（界面上显示「确定」）：JSX 文本不解析转义。
    // 有可见文字的按钮必须念得出自己的文字，否则读屏用户听到的也是那串乱码。
    expect(screen.getByRole("button", { name: "确定" })).toBeTruthy();
    expect(screen.getByRole("button", { name: "取消" })).toBeTruthy();
    fireEvent.keyDown(input, { key: "Escape" });
    fireEvent.click(screen.getByRole("button", { name: "继续" }));
    expect(screen.getByRole("textbox", { name: "文本内容" })).toBeTruthy();
  });

  it("discards the annotation when the discard confirm is accepted", async () => {
    const onCreateAsset = vi.fn();
    render(
      <ChartPanel
        data={{ symbol: "BTCUSDT", timeframe: "1h", points: data }}
        objects={{ onCreateAsset: onCreateAsset }}
      />,
    );
    await waitFor(() => expect(chart.setDataLoader).toHaveBeenCalled());
    fireEvent.click(screen.getByLabelText("绘制文本"));
    const drawing = (chart.createOverlay.mock.calls as unknown as Array<unknown[]>).at(-1)?.[0] as
      | { onDrawEnd: (event: unknown) => void }
      | undefined;
    if (!drawing) throw new Error("expected a drawing overlay");
    act(() =>
      drawing.onDrawEnd({
        overlay: { id: "text", points: [{ timestamp: Date.parse(data[0]!.ts), value: 100 }] },
        chart,
      }),
    );
    const input = screen.getByRole("textbox", { name: "文本内容" });
    fireEvent.keyDown(input, { key: "Escape" });
    fireEvent.click(screen.getByRole("button", { name: "放弃" }));
    expect(screen.queryByRole("textbox", { name: "文本内容" })).toBeNull();
    expect(onCreateAsset).not.toHaveBeenCalled();
  });

  it("cancels an empty text submission instead of writing the placeholder", async () => {
    // 空文本不落图层——「文本」占位词冒充内容的那条路已经封掉。
    const onCreateAsset = vi.fn();
    render(
      <ChartPanel
        data={{ symbol: "BTCUSDT", timeframe: "1h", points: data }}
        objects={{ onCreateAsset: onCreateAsset }}
      />,
    );
    await waitFor(() => expect(chart.setDataLoader).toHaveBeenCalled());
    fireEvent.click(screen.getByLabelText("绘制文本"));
    const drawing = (chart.createOverlay.mock.calls as unknown as Array<unknown[]>).at(-1)?.[0] as
      | { onDrawEnd: (event: unknown) => void }
      | undefined;
    if (!drawing) throw new Error("expected a drawing overlay");
    act(() =>
      drawing.onDrawEnd({
        overlay: { id: "text", points: [{ timestamp: Date.parse(data[0]!.ts), value: 100 }] },
        chart,
      }),
    );
    fireEvent.click(screen.getByRole("button", { name: "确定" }));
    expect(screen.queryByRole("textbox", { name: "文本内容" })).toBeNull();
    expect(onCreateAsset).not.toHaveBeenCalled();
  });

  it("keeps an empty marker as a dot without text", async () => {
    // 标记的语义在位置上——空备注落一枚圆点，note 留空串而不是「标记」。
    const onCreateAsset = vi.fn();
    render(
      <ChartPanel
        data={{ symbol: "BTCUSDT", timeframe: "1h", points: data }}
        objects={{ onCreateAsset: onCreateAsset }}
      />,
    );
    await waitFor(() => expect(chart.setDataLoader).toHaveBeenCalled());
    fireEvent.click(screen.getByLabelText("绘制标记"));
    const drawing = (chart.createOverlay.mock.calls as unknown as Array<unknown[]>).at(-1)?.[0] as
      | { onDrawEnd: (event: unknown) => void }
      | undefined;
    if (!drawing) throw new Error("expected a drawing overlay");
    act(() =>
      drawing.onDrawEnd({
        overlay: { id: "marker", points: [{ timestamp: Date.parse(data[0]!.ts), value: 100 }] },
        chart,
      }),
    );
    fireEvent.click(screen.getByRole("button", { name: "确定" }));
    expect(onCreateAsset).toHaveBeenCalledTimes(1);
    expect((onCreateAsset.mock.calls[0]?.[0] as { note?: string | null }).note).toBe("");
    // 焦点回画布：「确定」吃过焦点后 Ctrl+Z/Del 就失效了——提交完成的下一步
    // 几乎总是画布操作，键盘作用域必须归位。
    expect(document.activeElement).toBe(screen.getByRole("application", { name: /BTCUSDT 1h/ }));
  });

  it("dismisses the discard confirm bar with Escape and keeps the annotation", async () => {
    render(<ChartPanel data={{ symbol: "BTCUSDT", timeframe: "1h", points: data }} />);
    await waitFor(() => expect(chart.setDataLoader).toHaveBeenCalled());
    fireEvent.click(screen.getByLabelText("绘制文本"));
    const drawing = (chart.createOverlay.mock.calls as unknown as Array<unknown[]>).at(-1)?.[0] as
      | { onDrawEnd: (event: unknown) => void }
      | undefined;
    if (!drawing) throw new Error("expected a drawing overlay");
    act(() =>
      drawing.onDrawEnd({
        overlay: { id: "text", points: [{ timestamp: Date.parse(data[0]!.ts), value: 100 }] },
        chart,
      }),
    );
    const input = screen.getByRole("textbox", { name: "文本内容" });
    fireEvent.keyDown(input, { key: "Escape" });
    expect(screen.getByRole("alert")).toBeTruthy();
    fireEvent.keyDown(screen.getByRole("application", { name: /BTCUSDT 1h/ }), { key: "Escape" });
    expect(screen.queryByRole("alert")).toBeNull();
    expect(screen.getByRole("textbox", { name: "文本内容" })).toBeTruthy();
  });

  it("creates indicator instances with calcParams and unique ids", async () => {
    const instances: ChartIndicatorInstance[] = [
      { id: "ma-a", type: "ma", params: [5, 20] },
      { id: "rsi-b", type: "rsi", params: [7] },
    ];
    render(
      <ChartPanel
        data={{ symbol: "BTCUSDT", timeframe: "1h", points: data }}
        indicators={{ indicatorInstances: instances }}
      />,
    );
    await waitFor(() => expect(chart.createIndicator).toHaveBeenCalledTimes(2));
    expect(chart.createIndicator).toHaveBeenCalledWith(
      expect.objectContaining({ id: "ma-a", name: "MA", calcParams: [5, 20] }),
      true,
    );
    expect(chart.createIndicator).toHaveBeenCalledWith(
      expect.objectContaining({ id: "rsi-b", name: "prophexRsi", calcParams: [7] }),
      false,
    );
  });

  it("re-applies params via overrideIndicator when an instance param changes", async () => {
    const { rerender } = render(
      <ChartPanel
        data={{ symbol: "BTCUSDT", timeframe: "1h", points: data }}
        indicators={{ indicatorInstances: [{ id: "ma-1", type: "ma", params: [5, 20] }] }}
      />,
    );
    await waitFor(() => expect(chart.createIndicator).toHaveBeenCalledTimes(1));
    rerender(
      <ChartPanel
        data={{ symbol: "BTCUSDT", timeframe: "1h", points: data }}
        indicators={{ indicatorInstances: [{ id: "ma-1", type: "ma", params: [5, 60] }] }}
      />,
    );
    await waitFor(() =>
      expect(chart.overrideIndicator).toHaveBeenCalledWith({
        id: "ma-1",
        name: "MA",
        calcParams: [5, 60],
      }),
    );
  });

  it("does not restore the viewport when a timeframe switch clears the chart data", async () => {
    const { rerender } = render(<ChartPanel data={{ symbol: "BTCUSDT", timeframe: "1h", points: data }} />);
    await waitFor(() => expect(chart.setDataLoader).toHaveBeenCalled());
    // Switch timeframe: the first render still carries the old bars (context
    // change resets the chart), then the cleared data arrives for the same
    // context. scrollToTimestamp must not run on the now-empty chart.
    rerender(<ChartPanel data={{ symbol: "BTCUSDT", timeframe: "4h", points: data }} />);
    rerender(<ChartPanel data={{ symbol: "BTCUSDT", timeframe: "4h", points: [] }} />);
    await waitFor(() => expect(chart.setPeriod).toHaveBeenCalledWith({ type: "hour", span: 4 }));
    await waitFor(() => expect(chart.resetData).toHaveBeenCalledTimes(3));
    expect(chart.scrollToTimestamp).not.toHaveBeenCalled();
  });

  it("removes all instances of a type when its menu entry is clicked again", async () => {
    const onChange = vi.fn();
    render(
      <ChartPanel
        data={{ symbol: "BTCUSDT", timeframe: "1h", points: data }}
        indicators={{ indicatorInstances: [{ id: "ma-1", type: "ma", params: [5, 20] }], onIndicatorsChange: onChange }}
      />,
    );
    await waitFor(() => expect(chart.setDataLoader).toHaveBeenCalled());
    fireEvent.click(screen.getByTestId("indicator-menu-trigger"));
    const menu = await screen.findByTestId("indicator-menu");
    // 类型即开关：同一类型只保留一个实例，再点一次是整体移除。
    fireEvent.click(within(menu).getByRole("button", { name: indicatorButtonName("MA") }));
    expect(onChange).toHaveBeenCalledWith([]);
  });

  it("renders the empty state when no bars are loaded", async () => {
    render(<ChartPanel data={{ symbol: "BTCUSDT", timeframe: "1h", points: [], marketAvailable: true }} />);
    await waitFor(() => expect(chart.setDataLoader).toHaveBeenCalled());
    expect(screen.getByTestId("chart-empty-state").textContent).toContain("暂无 K 线数据");
  });

  it("renders the loading state while bars are loading", async () => {
    // 只有"行情源已确认可用"时才说"正在加载 K 线"：那才是一句能兑现的承诺。
    render(
      <ChartPanel data={{ symbol: "BTCUSDT", timeframe: "1h", points: [], isLoading: true, marketAvailable: true }} />,
    );
    await waitFor(() => expect(chart.setDataLoader).toHaveBeenCalled());
    expect(screen.getByTestId("chart-empty-state").textContent).toContain("正在加载图表");
  });

  it("does not promise a chart before the market source is confirmed", async () => {
    // 首帧：诊断与图表请求都还在飞（marketAvailable 默认 null），而且请求就在加载中。
    // 此时画了一堆刻度和「正在加载 1h K 线」，几秒后两者都超时——整块被撤掉换成离线卡。
    render(<ChartPanel data={{ symbol: "BTCUSDT", timeframe: "1h", points: [], isLoading: true }} />);
    await waitFor(() => expect(chart.setDataLoader).toHaveBeenCalled());
    const status = screen.getByTestId("chart-empty-state").textContent ?? "";

    expect(status).toContain("正在确认行情源");
    expect(status).not.toContain("正在加载图表");
  });

  it("does not label the stream unavailable before there is a conclusion", async () => {
    // 有数据但还没拿到可用性结论（空态此时不显示，反馈条上的徽章就会露出来）。
    render(<ChartPanel data={{ symbol: "BTCUSDT", timeframe: "1h", points: data }} />);
    await waitFor(() => expect(chart.setDataLoader).toHaveBeenCalled());

    // 徽章的文案必须与空态同源。反馈条把消息套了多层元素，所以按 primary 项里的文本断言。
    expect(screen.getByTestId("chart-feedback-primary").textContent).toBe("连接中");
    expect(screen.queryByText("行情不可用")).toBeNull();
  });

  it("renders the offline state when the market is unavailable", async () => {
    render(<ChartPanel data={{ symbol: "BTCUSDT", timeframe: "1h", points: [], marketAvailable: false }} />);
    await waitFor(() => expect(chart.setDataLoader).toHaveBeenCalled());
    expect(screen.getByRole("status").textContent).toContain("实时行情暂不可用");
  });

  it("says only how long it has been quiet, not that the stream is delayed", async () => {
    // 计时只看**本交易对本周期**上一条推送：冷门对子没人成交与流真的断了，在这一格里长得一样。
    // 所以这句话不许替原因下结论（§2「布局不编码原因」同一条款）。
    render(
      <ChartPanel
        data={{
          symbol: "BTCUSDT",
          timeframe: "1h",
          points: data,
          streamConnected: true,
          streamLastEventAt: new Date(Date.now() - 12_000).toISOString(),
        }}
      />,
    );
    await waitFor(() => expect(chart.setDataLoader).toHaveBeenCalled());
    const badge = screen.getByTestId("chart-feedback-primary").textContent ?? "";
    expect(badge).toContain("没收到新推送");
    expect(badge).not.toContain("延迟");
  });

  it("renders the save retry button and triggers the retry callback", async () => {
    const onRetrySave = vi.fn();
    render(
      <ChartPanel
        data={{ symbol: "BTCUSDT", timeframe: "1h", points: data }}
        objects={{ saveError: { kind: "key", zh: "保存失败" }, onRetrySave: onRetrySave }}
      />,
    );
    await waitFor(() => expect(chart.setDataLoader).toHaveBeenCalled());
    fireEvent.click(screen.getByRole("button", { name: "重试保存" }));
    expect(onRetrySave).toHaveBeenCalled();
  });

  it("restores focus to the annotation input when the discard confirm is declined", async () => {
    render(<ChartPanel data={{ symbol: "BTCUSDT", timeframe: "1h", points: data }} />);
    await waitFor(() => expect(chart.setDataLoader).toHaveBeenCalled());
    fireEvent.click(screen.getByLabelText("绘制文本"));
    const drawing = (chart.createOverlay.mock.calls as unknown as Array<unknown[]>).at(-1)?.[0] as
      | { onDrawEnd: (event: unknown) => void }
      | undefined;
    if (!drawing) throw new Error("expected a drawing overlay");
    act(() =>
      drawing.onDrawEnd({
        overlay: { id: "text", points: [{ timestamp: Date.parse(data[0]!.ts), value: 100 }] },
        chart,
      }),
    );
    const input = screen.getByRole("textbox", { name: "文本内容" });
    fireEvent.keyDown(input, { key: "Escape" });
    fireEvent.click(screen.getByRole("button", { name: "继续" }));
    await waitFor(() => expect(document.activeElement).toBe(input));
  });

  it("leaves a report suggestion preview without a canvas menu or a click handler", async () => {
    // （画布上的建议菜单已退役，组级动作只在右栏）：点一条建议预览不再报身份、也不再弹菜单。
    // 预览 overlay 根本不挂 `onClick`——harness 取它就当场失败，这正是"点了什么都不发生"的形状
    // （挂一个点了没反应的按钮才是撒谎，而这里连按钮都不再有）。
    render(
      <ChartPanel
        data={{ symbol: "BTCUSDT", timeframe: "1h", points: data }}
        indicators={{ suggestions: [reportSuggestion] }}
      />,
    );
    await waitFor(() => expect(chart.createOverlay).toHaveBeenCalled());
    expect(chart.state.overlays.has("suggestion:report-1:condition-1")).toBe(true);

    expect(() => overlayHandler("suggestion:report-1:condition-1", "onClick")).toThrow(/onClick' handler/);
    expect(screen.queryByRole("group", { name: "报告建议操作" })).toBeNull();
  });

  it("opens at the stored right margin and caps dragging at 80% of the plot", async () => {
    applyUiPreferencesSnapshot({ chart_right_margin: { percent: 20 } });

    render(<ChartPanel data={{ symbol: "BTCUSDT", timeframe: "1h", points: data }} />);

    await waitFor(() => expect(chart.setOffsetRightDistance).toHaveBeenCalledWith(192));
    expect(chart.setMaxOffsetRightDistance).toHaveBeenCalledWith(768);
    applyUiPreferencesSnapshot({});
  });
});

describe("ChartPanel indicator menu", () => {
  setupChartPanelTest();

  beforeEach(() => {
    window.localStorage.clear();
  });

  it("counts enabled indicators on the capsule", async () => {
    render(
      <ChartPanel
        data={{ symbol: "BTCUSDT", timeframe: "1h", points: data }}
        indicators={{ indicatorInstances: [maInstance, { id: "rsi-1", type: "rsi", params: [7] }] }}
      />,
    );

    await waitFor(() => expect(chart.createIndicator).toHaveBeenCalledTimes(2));
    expect(screen.getByTestId("indicator-menu-count").textContent).toBe("指标 2");
    expect(screen.queryByTestId("indicator-menu")).toBeNull();
    expect(screen.getByTestId("indicator-menu-trigger").getAttribute("aria-expanded")).toBe("false");
  });

  it("closes on Escape with focus back on the capsule", async () => {
    render(
      <ChartPanel
        data={{ symbol: "BTCUSDT", timeframe: "1h", points: data }}
        indicators={{ indicatorInstances: [] }}
      />,
    );
    const menu = await openIndicatorMenu();
    expect(screen.getByTestId("indicator-menu-trigger").getAttribute("aria-expanded")).toBe("true");
    expect(document.activeElement).toBe(menu);

    fireEvent.keyDown(document, { key: "Escape" });
    await waitFor(() => expect(screen.queryByTestId("indicator-menu")).toBeNull());
    expect(document.activeElement).toBe(screen.getByTestId("indicator-menu-trigger"));
  });

  it("does not capture Tab: the panel is a group you can walk out of", async () => {
    render(
      <ChartPanel
        data={{ symbol: "BTCUSDT", timeframe: "1h", points: data }}
        indicators={{ indicatorInstances: [] }}
      />,
    );
    const menu = await openIndicatorMenu();
    expect(menu.getAttribute(CHART_POPOVER_MARKER)).toBe("");
    const items = Array.from(
      menu.querySelectorAll<HTMLElement>('button, [href], input, select, textarea, [tabindex]:not([tabindex="-1"])'),
    );
    const first = items[0];
    const last = items[items.length - 1];
    expect(first).toBeDefined();
    expect(last).toBeDefined();
    if (!first || !last) return;

    last.focus();
    expect(fireEvent.keyDown(document, { key: "Tab" })).toBe(true);
    expect(document.activeElement).toBe(last);

    first.focus();
    expect(fireEvent.keyDown(document, { key: "Tab", shiftKey: true })).toBe(true);
    expect(document.activeElement).toBe(first);
  });

  it("gives Escape to the open panel instead of cancelling the mode behind it", async () => {
    render(
      <ChartPanel data={{ symbol: "BTCUSDT", timeframe: "1h", points: data }} objects={{ assets: [chartAsset] }} />,
    );
    fireEvent.click(screen.getByRole("button", { name: "批量选择" }));
    await openIndicatorMenu();

    fireEvent.keyDown(document, { key: "Escape" });
    await waitFor(() => expect(screen.queryByTestId("indicator-menu")).toBeNull());
    expect(screen.getByRole("button", { name: "批量选择" }).getAttribute("aria-pressed")).toBe("true");

    fireEvent.keyDown(document, { key: "Escape" });
    await waitFor(() => expect(screen.getByRole("button", { name: "批量选择" })).toBeTruthy());
  });

  it("closes on an outside click without stealing focus", async () => {
    render(
      <ChartPanel
        data={{ symbol: "BTCUSDT", timeframe: "1h", points: data }}
        indicators={{ indicatorInstances: [] }}
      />,
    );
    await openIndicatorMenu();

    fireEvent.pointerDown(document.body);
    await waitFor(() => expect(screen.queryByTestId("indicator-menu")).toBeNull());
  });

  it("adds a type and keeps the menu open so several can be added in one pass", async () => {
    const onChange = vi.fn();
    render(
      <ChartPanel
        data={{ symbol: "BTCUSDT", timeframe: "1h", points: data }}
        indicators={{ indicatorInstances: [], onIndicatorsChange: onChange }}
      />,
    );
    const menu = await openIndicatorMenu();

    fireEvent.click(within(menu).getByRole("button", { name: indicatorButtonName("MA") }));
    fireEvent.click(within(menu).getByRole("button", { name: indicatorButtonName("BOLL") }));

    expect(onChange).toHaveBeenNthCalledWith(1, [expect.objectContaining({ type: "ma" })]);
    expect(onChange).toHaveBeenNthCalledWith(2, [expect.objectContaining({ type: "boll" })]);
    expect(screen.queryByTestId("indicator-menu")).toBeTruthy();
  });

  it("removes a type by clicking its highlighted entry again", async () => {
    const onChange = vi.fn();
    render(
      <ChartPanel
        data={{ symbol: "BTCUSDT", timeframe: "1h", points: data }}
        indicators={{ indicatorInstances: [maInstance], onIndicatorsChange: onChange }}
      />,
    );
    const menu = await openIndicatorMenu();

    const entry = within(menu).getByRole("button", { name: indicatorButtonName("MA") });
    expect(entry.getAttribute("aria-pressed")).toBe("true");
    fireEvent.click(entry);
    expect(onChange).toHaveBeenCalledWith([]);
  });

  it("edits params of an enabled indicator and offers no second removal entry", async () => {
    const onChange = vi.fn();
    render(
      <ChartPanel
        data={{ symbol: "BTCUSDT", timeframe: "1h", points: data }}
        indicators={{ indicatorInstances: [maInstance], onIndicatorsChange: onChange }}
      />,
    );
    const menu = await openIndicatorMenu();

    const params = within(menu).getByLabelText(/参数（逗号分隔）/);
    expect(within(menu).queryByRole("button", { name: /移除/ })).toBeNull();

    fireEvent.change(params, { target: { value: "5, 60" } });
    fireEvent.blur(params);
    expect(onChange).toHaveBeenCalledWith([expect.objectContaining({ id: "ma-1", params: [5, 60] })]);
  });

  it("rejects an oversized param and says why instead of silently reverting", async () => {
    const onChange = vi.fn();
    render(
      <ChartPanel
        data={{ symbol: "BTCUSDT", timeframe: "1h", points: data }}
        indicators={{ indicatorInstances: [maInstance], onIndicatorsChange: onChange }}
      />,
    );
    const menu = await openIndicatorMenu();
    const params = within(menu).getByLabelText(/参数（逗号分隔）/) as HTMLInputElement;

    fireEvent.change(params, { target: { value: "5, 20000" } });
    fireEvent.blur(params);

    expect(onChange).not.toHaveBeenCalled();
    expect(params.value).toBe("5, 20");
    expect(within(menu).getByText(/参数无效/).textContent).toContain("2000");
  });

  it("keeps selection on the left column and settings on the right", async () => {
    render(
      <ChartPanel
        data={{ symbol: "BTCUSDT", timeframe: "1h", points: data }}
        indicators={{ indicatorInstances: [maInstance], onIndicatorsChange: vi.fn() }}
      />,
    );
    const menu = await openIndicatorMenu();

    const catalog = within(menu).getByLabelText("指标目录");
    const settings = within(menu).getByLabelText("已启用指标");
    expect(within(catalog).getByRole("button", { name: indicatorButtonName("MA") })).toBeTruthy();
    expect(within(settings).getByLabelText(/参数（逗号分隔）/)).toBeTruthy();
    expect(within(catalog).queryByLabelText(/参数（逗号分隔）/)).toBeNull();
    expect(within(settings).queryByRole("button", { name: indicatorButtonName("MA") })).toBeNull();
  });

  it("points the empty state at the left column", async () => {
    render(
      <ChartPanel
        data={{ symbol: "BTCUSDT", timeframe: "1h", points: data }}
        indicators={{ indicatorInstances: [], onIndicatorsChange: vi.fn() }}
      />,
    );
    const menu = await openIndicatorMenu();

    expect(within(menu).getByText("尚未启用任何指标。从左边点一个。")).toBeTruthy();
  });

  it("marks each catalog entry with where it will render", async () => {
    render(
      <ChartPanel
        data={{ symbol: "BTCUSDT", timeframe: "1h", points: data }}
        indicators={{ indicatorInstances: [], onIndicatorsChange: vi.fn() }}
      />,
    );
    const catalog = within(await openIndicatorMenu()).getByLabelText("指标目录");

    expect(within(catalog).getByRole("button", { name: indicatorButtonName("MA") }).textContent).toContain("主图");
    expect(within(catalog).getByRole("button", { name: indicatorButtonName("MACD") }).textContent).toContain("副图");
  });

  it("shows how many panes the enabled indicators occupy", async () => {
    render(
      <ChartPanel
        data={{ symbol: "BTCUSDT", timeframe: "1h", points: data }}
        indicators={{
          indicatorInstances: [maInstance, { id: "macd-1", type: "macd", params: [12, 26, 9] }],
          onIndicatorsChange: vi.fn(),
        }}
      />,
    );
    const menu = await openIndicatorMenu();

    expect(within(menu).getByText("已启用（2）· 主图 1 / 副图 1")).toBeTruthy();
  });

  it("closes again when the capsule itself is pressed ", async () => {
    render(<ChartPanel data={{ symbol: "BTCUSDT", timeframe: "1h", points: data }} />);
    await waitFor(() => expect(chart.setDataLoader).toHaveBeenCalled());
    const trigger = screen.getByTestId("indicator-menu-trigger");

    pressWithRealGesture(trigger);
    expect(await screen.findByTestId("indicator-menu")).toBeTruthy();

    pressWithRealGesture(trigger);
    await waitFor(() => expect(screen.queryByTestId("indicator-menu")).toBeNull());
    expect(trigger.getAttribute("aria-expanded")).toBe("false");
  });

  it("gives the focus back to the capsule when Escape closes it", async () => {
    render(<ChartPanel data={{ symbol: "BTCUSDT", timeframe: "1h", points: data }} />);
    await openIndicatorMenu();

    fireEvent.keyDown(document, { key: "Escape" });
    await waitFor(() => expect(screen.queryByTestId("indicator-menu")).toBeNull());
    expect(document.activeElement).toBe(screen.getByTestId("indicator-menu-trigger"));
  });
});

describe("ChartPanel layers hidden", () => {
  setupChartPanelTest();

  beforeEach(() => {
    window.localStorage.clear();
  });

  it("starts drawn, with the toggle reading its real state", async () => {
    render(
      <ChartPanel data={{ symbol: "BTCUSDT", timeframe: "1h", points: data }} objects={{ assets: [chartAsset] }} />,
    );
    await waitFor(() => expect(chart.state.overlays.has("obj-1")).toBe(true));

    const toggle = screen.getByRole("button", { name: "隐藏图层" });
    expect(toggle.getAttribute("aria-pressed")).toBe("false");
    expect(toggle.getAttribute("title")).toBe("共 1 个图层");
  });

  it("hides every layer and the unaccepted previews, then brings them back", async () => {
    render(
      <ChartPanel
        data={{ symbol: "BTCUSDT", timeframe: "1h", points: data }}
        objects={{ assets: [chartAsset] }}
        indicators={{ suggestions: [reportSuggestion] }}
      />,
    );
    await waitFor(() => expect(chart.state.overlays.size).toBeGreaterThan(0));

    fireEvent.click(screen.getByRole("button", { name: "隐藏图层" }));

    expect(chart.state.overlays.size).toBe(0);
    const shown = screen.getByRole("button", { name: "显示图层" });
    expect(shown.getAttribute("aria-pressed")).toBe("true");

    fireEvent.click(shown);

    await waitFor(() => expect(chart.state.overlays.size).toBeGreaterThan(0));
    expect(screen.getByRole("button", { name: "隐藏图层" })).toBeTruthy();
  });

  it("keeps the preference across remounts", async () => {
    const first = render(
      <ChartPanel data={{ symbol: "BTCUSDT", timeframe: "1h", points: data }} objects={{ assets: [chartAsset] }} />,
    );
    await waitFor(() => expect(chart.state.overlays.has("obj-1")).toBe(true));
    fireEvent.click(screen.getByRole("button", { name: "隐藏图层" }));
    first.unmount();

    chart.state.overlays.clear();
    render(
      <ChartPanel data={{ symbol: "BTCUSDT", timeframe: "1h", points: data }} objects={{ assets: [chartAsset] }} />,
    );

    expect(screen.getByRole("button", { name: "显示图层" })).toBeTruthy();
    await waitFor(() => expect(chart.setDataLoader).toHaveBeenCalled());
    expect(chart.state.overlays.size).toBe(0);
  });

  it("draws nothing while the chart has no bars yet", async () => {
    render(<ChartPanel data={{ symbol: "BTCUSDT", timeframe: "1h", points: [] }} objects={{ assets: [chartAsset] }} />);
    await waitFor(() => expect(chart.setDataLoader).toHaveBeenCalled());
    expect(chart.state.overlays.size).toBe(0);
  });
});

describe("ChartPanel object editor", () => {
  setupChartPanelTest();

  beforeEach(() => {
    window.localStorage.clear();
  });

  it("edits an existing layer's note, colour and line type", async () => {
    const onUpdateAsset = vi.fn();
    const purple = rawDesignTokens.color.chart.indicatorLines[1];
    render(
      <ChartPanel
        data={{ symbol: "BTCUSDT", timeframe: "1h", points: data }}
        objects={{ assets: [{ ...chartAsset, note: "旧备注" }], onUpdateAsset: onUpdateAsset }}
      />,
    );
    await selectFirstAsset();

    fireEvent.click(screen.getByRole("button", { name: "编辑图层" }));
    const dialog = await screen.findByRole("dialog", { name: "编辑图层" });
    const note = within(dialog).getByTestId("object-editor-note") as HTMLTextAreaElement;
    expect(note.value).toBe("旧备注");
    expect(note.className).not.toContain("chart-object-editor__note");

    fireEvent.change(note, { target: { value: "判断会演化，备注要能改。" } });
    fireEvent.click(within(dialog).getByRole("button", { name: "颜色 紫" }));
    fireEvent.click(within(dialog).getByTestId("object-editor-line-dashed"));
    await act(async () => {
      fireEvent.click(within(dialog).getByTestId("object-editor-submit"));
    });

    expect(onUpdateAsset).toHaveBeenCalledWith(
      expect.objectContaining({
        asset_id: chartAsset.asset_id,
        note: "判断会演化，备注要能改。",
        style: expect.objectContaining({ color: purple, lineType: "dashed" }),
      }),
    );
  });

  it("clears the note when it is emptied", async () => {
    const onUpdateAsset = vi.fn();
    render(
      <ChartPanel
        data={{ symbol: "BTCUSDT", timeframe: "1h", points: data }}
        objects={{ assets: [{ ...chartAsset, note: "要删掉的备注" }], onUpdateAsset: onUpdateAsset }}
      />,
    );
    await selectFirstAsset();

    fireEvent.click(screen.getByRole("button", { name: "编辑图层" }));
    const dialog = await screen.findByRole("dialog", { name: "编辑图层" });
    fireEvent.change(within(dialog).getByTestId("object-editor-note"), { target: { value: "   " } });
    await act(async () => {
      fireEvent.click(within(dialog).getByTestId("object-editor-submit"));
    });

    expect(onUpdateAsset).toHaveBeenCalledWith(expect.objectContaining({ note: null }));
  });

  it("refuses to delete a locked layer and says why", async () => {
    const onDeleteAsset = vi.fn();
    render(
      <ChartPanel
        data={{ symbol: "BTCUSDT", timeframe: "1h", points: data }}
        objects={{ assets: [{ ...chartAsset, style: { locked: true } }], onDeleteAsset: onDeleteAsset }}
      />,
    );
    await selectFirstAsset();

    await act(async () => {
      fireEvent.click(screen.getByRole("button", { name: "删除图层" }));
    });

    expect(onDeleteAsset).not.toHaveBeenCalled();
    expect(screen.getByTestId("chart-feedback-primary").textContent).toContain("图层已锁定，请先解锁后删除。");
  });
});

describe("ChartPanel object context menu", () => {
  setupChartPanelTest();

  it("keeps the right-clicked layer on the chart and opens its menu there", async () => {
    const onDeleteAsset = vi.fn();
    render(
      <ChartPanel
        data={{ symbol: "BTCUSDT", timeframe: "1h", points: data }}
        objects={{ assets: [chartAsset], onDeleteAsset: onDeleteAsset }}
      />,
    );
    await waitFor(() => expect(chart.createOverlay).toHaveBeenCalled());

    const preventDefault = vi.fn();
    act(() => overlayHandler("obj-1", "onRightClick")({ x: 120, y: 80, preventDefault }));

    expect(preventDefault).toHaveBeenCalledTimes(1);
    expect(chart.state.overlays.has("obj-1")).toBe(true);
    expect(onDeleteAsset).not.toHaveBeenCalled();
    expect(contextMenu()).toBeTruthy();
    expect(assetToolbar()).toBeTruthy();
    expect(screen.getByRole("button", { name: "属性…" })).toBeTruthy();
    expect(screen.getByRole("button", { name: "删除" })).toBeTruthy();
  });

  it("offers 解锁 and explains why 删除 is refused while the layer is locked", async () => {
    const onDeleteAsset = vi.fn();
    render(
      <ChartPanel
        data={{ symbol: "BTCUSDT", timeframe: "1h", points: data }}
        objects={{
          assets: [{ ...chartAsset, style: { ...chartAsset.style, locked: true } }],
          onDeleteAsset: onDeleteAsset,
        }}
      />,
    );
    await waitFor(() => expect(chart.createOverlay).toHaveBeenCalled());

    act(() => overlayHandler("obj-1", "onRightClick")({ x: 10, y: 10, preventDefault: vi.fn() }));
    expect(screen.getByRole("button", { name: "解锁" })).toBeTruthy();

    await act(async () => {
      fireEvent.click(screen.getByRole("button", { name: "删除" }));
    });
    expect(onDeleteAsset).not.toHaveBeenCalled();
    expect(screen.getAllByText("图层已锁定，请先解锁后删除。").length).toBeGreaterThan(0);
  });

  it("runs each action once and closes the menu after it", async () => {
    const onCreateAsset = vi.fn();
    const onUpdateAsset = vi.fn();
    const onDeleteAsset = vi.fn();
    render(
      <ChartPanel
        data={{ symbol: "BTCUSDT", timeframe: "1h", points: data }}
        objects={{
          assets: [chartAsset],
          onCreateAsset: onCreateAsset,
          onDeleteAsset: onDeleteAsset,
          onUpdateAsset: onUpdateAsset,
        }}
      />,
    );
    await waitFor(() => expect(chart.createOverlay).toHaveBeenCalled());
    const openMenu = () =>
      act(() => overlayHandler("obj-1", "onRightClick")({ x: 10, y: 10, preventDefault: vi.fn() }));

    openMenu();
    fireEvent.click(screen.getByRole("button", { name: "复制" }));
    expect(onCreateAsset).toHaveBeenCalledTimes(1);
    await waitFor(() => expect(contextMenu()).toBeNull());

    openMenu();
    fireEvent.click(screen.getByRole("button", { name: "锁定" }));
    expect(onUpdateAsset).toHaveBeenCalledWith(
      expect.objectContaining({ style: expect.objectContaining({ locked: true }) }),
    );
    await waitFor(() => expect(contextMenu()).toBeNull());

    openMenu();
    fireEvent.click(screen.getByRole("button", { name: "删除" }));
    expect(onDeleteAsset).toHaveBeenCalledWith("obj-1");
    await waitFor(() => expect(contextMenu()).toBeNull());
    expect(assetToolbar()).toBeNull();

    openMenu();
    fireEvent.click(screen.getByRole("button", { name: "属性…" }));
    await waitFor(() => expect(contextMenu()).toBeNull());
    await waitFor(() => expect(screen.getByRole("dialog")).toBeTruthy());
  });

  it("closes on an outside press and on Escape", async () => {
    render(
      <ChartPanel data={{ symbol: "BTCUSDT", timeframe: "1h", points: data }} objects={{ assets: [chartAsset] }} />,
    );
    await waitFor(() => expect(chart.createOverlay).toHaveBeenCalled());
    const openMenu = () =>
      act(() => overlayHandler("obj-1", "onRightClick")({ x: 10, y: 10, preventDefault: vi.fn() }));

    openMenu();
    expect(contextMenu()).toBeTruthy();
    await act(async () => {
      fireEvent.pointerDown(document.body);
    });
    await waitFor(() => expect(contextMenu()).toBeNull());

    openMenu();
    expect(contextMenu()).toBeTruthy();
    await act(async () => {
      fireEvent.keyDown(window, { key: "Escape" });
    });
    await waitFor(() => expect(contextMenu()).toBeNull());
  });

  it("never leaves the right-click menu and a command-bar popover open at the same time", async () => {
    render(
      <ChartPanel data={{ symbol: "BTCUSDT", timeframe: "1h", points: data }} objects={{ assets: [chartAsset] }} />,
    );
    await waitFor(() => expect(chart.createOverlay).toHaveBeenCalled());
    const openMenu = () =>
      act(() => overlayHandler("obj-1", "onRightClick")({ x: 10, y: 10, preventDefault: vi.fn() }));

    openMenu();
    expect(contextMenu()).toBeTruthy();
    fireEvent.pointerDown(screen.getByTestId("indicator-menu-trigger"));
    fireEvent.click(screen.getByTestId("indicator-menu-trigger"));
    expect(await screen.findByTestId("indicator-menu")).toBeTruthy();
    await waitFor(() => expect(contextMenu()).toBeNull());

    openMenu();
    expect(contextMenu()).toBeTruthy();
    fireEvent.pointerDown(chartCanvas());
    await waitFor(() => expect(screen.queryByTestId("indicator-menu")).toBeNull());
  });

  it("clears the selection when the press landed on empty canvas, keeps it when it landed on a layer", async () => {
    render(
      <ChartPanel data={{ symbol: "BTCUSDT", timeframe: "1h", points: data }} objects={{ assets: [chartAsset] }} />,
    );
    await waitFor(() => expect(chart.createOverlay).toHaveBeenCalled());

    act(() => overlayHandler("obj-1", "onSelected")());
    expect(assetToolbar()).toBeTruthy();
    fireEvent.mouseUp(chartCanvas());
    expect(assetToolbar()).toBeTruthy();

    fireEvent.mouseUp(chartCanvas());
    expect(assetToolbar()).toBeNull();

    act(() => overlayHandler("obj-1", "onSelected")());
    fireEvent.mouseUp(chartCanvas());
    expect(assetToolbar()).toBeTruthy();
  });
});

describe("ChartPanel assets and suggestions", () => {
  setupChartPanelTest();

  it("commits a dragged layer once at release with the final anchors", async () => {
    const onCommitMove = vi.fn();
    render(
      <ChartPanel
        data={{ symbol: "BTCUSDT", timeframe: "1h", points: data }}
        objects={{ assets: [chartAsset], onCommitMove: onCommitMove }}
      />,
    );
    await waitFor(() => expect(chart.state.overlays.get("obj-1")).toBeTruthy());
    const overlayAt = (price: number) =>
      ({ points: [{ timestamp: Date.parse("2026-07-19T00:00:00Z"), value: price }] }) as never;

    act(() => overlayHandler("obj-1", "onPressedMoveStart")({ overlay: overlayAt(100) }));
    act(() => overlayHandler("obj-1", "onPressedMoving")({ overlay: overlayAt(101) }));
    act(() => overlayHandler("obj-1", "onPressedMoving")({ overlay: overlayAt(102) }));
    act(() => overlayHandler("obj-1", "onPressedMoveEnd")({ overlay: overlayAt(102) }));

    expect(onCommitMove).toHaveBeenCalledTimes(1);
    expect(onCommitMove).toHaveBeenCalledWith("obj-1", [{ time: "2026-07-19T00:00:00.000Z", price: "102" }]);
  });

  it("does not commit a layer that was only clicked", async () => {
    const onCommitMove = vi.fn();
    render(
      <ChartPanel
        data={{ symbol: "BTCUSDT", timeframe: "1h", points: data }}
        objects={{ assets: [chartAsset], onCommitMove: onCommitMove }}
      />,
    );
    await waitFor(() => expect(chart.state.overlays.get("obj-1")).toBeTruthy());
    const overlay = { points: [{ timestamp: Date.parse("2026-07-19T00:00:00Z"), value: 100 }] } as never;

    act(() => overlayHandler("obj-1", "onPressedMoveStart")({ overlay }));
    act(() => overlayHandler("obj-1", "onPressedMoveEnd")({ overlay }));

    expect(onCommitMove).not.toHaveBeenCalled();
  });

  it("shows object actions for a selected hand-drawn layer", async () => {
    const onCreateAsset = vi.fn();
    const onUpdateAsset = vi.fn();
    render(
      <ChartPanel
        data={{ symbol: "BTCUSDT", timeframe: "1h", points: data }}
        objects={{
          assets: [{ ...chartAsset, note: "等回踩到 100 再看。" }],
          onCreateAsset: onCreateAsset,
          onUpdateAsset: onUpdateAsset,
        }}
      />,
    );
    await waitFor(() => expect(chart.createOverlay).toHaveBeenCalled());
    await act(async () => {
      overlayHandler("obj-1", "onSelected")();
    });
    expect(screen.getByRole("toolbar", { name: "已选图层操作" })).toBeTruthy();
    expect(screen.getByTestId("object-note").textContent).toBe("等回踩到 100 再看。");
    await act(async () => {
      fireEvent.click(screen.getByRole("button", { name: "锁定图层" }));
    });
    expect(onUpdateAsset).toHaveBeenCalledWith(expect.objectContaining({ style: { locked: true } }));
    await act(async () => {
      fireEvent.click(screen.getByRole("button", { name: "复制图层" }));
    });
    const draft = onCreateAsset.mock.calls[0]![0] as Record<string, unknown>;
    expect(draft).toMatchObject({ kind: "horizontal_line" });
  });

  it("keeps the tool bar silent while a layer saves and names the failure when it fails", async () => {
    const renderWith = (state: "saving" | "saved" | "error" | "conflict") => (
      <ChartPanel
        data={{ symbol: "BTCUSDT", timeframe: "1h", points: data }}
        objects={{ assets: [chartAsset], assetSaveStates: { "obj-1": state } }}
      />
    );
    const { rerender } = render(renderWith("saving"));
    await waitFor(() => expect(chart.createOverlay).toHaveBeenCalled());
    act(() => overlayHandler("obj-1", "onSelected")());
    expect(screen.getByRole("toolbar", { name: "已选图层操作" })).toBeTruthy();

    expect(screen.queryByText("保存中")).toBeNull();
    rerender(renderWith("saved"));
    expect(screen.queryByText("已保存")).toBeNull();

    rerender(renderWith("error"));
    expect(screen.getByText("保存失败")).toBeTruthy();
    rerender(renderWith("conflict"));
    expect(screen.getByText("已按服务器版本刷新")).toBeTruthy();
  });

  it("blocks editing a locked layer from the floating toolbar until unlocked", async () => {
    const onUpdateAsset = vi.fn();
    render(
      <ChartPanel
        data={{ symbol: "BTCUSDT", timeframe: "1h", points: data }}
        objects={{ assets: [{ ...chartAsset, style: { locked: true } }], onUpdateAsset: onUpdateAsset }}
      />,
    );
    await waitFor(() => expect(chart.createOverlay).toHaveBeenCalled());
    act(() => overlayHandler("obj-1", "onSelected")());
    expect(screen.queryByRole("button", { name: "重新定位图层" })).toBeNull();
    await act(async () => {
      fireEvent.click(screen.getByRole("button", { name: "编辑图层" }));
    });
    expect(onUpdateAsset).not.toHaveBeenCalled();
    expect(screen.getByTestId("chart-feedback-primary").textContent).toContain("图层已锁定，请先解锁后编辑。");
  });

  it("deletes the selected layer via the command-bar button", async () => {
    const onDeleteAssets = vi.fn();
    render(
      <ChartPanel
        data={{ symbol: "BTCUSDT", timeframe: "1h", points: data }}
        objects={{ assets: [chartAsset], onDeleteAssets: onDeleteAssets }}
      />,
    );
    await waitFor(() => expect(chart.createOverlay).toHaveBeenCalled());
    act(() => latestOverlayHandler("onSelected")());
    const deleteButton = screen.getByRole("button", { name: "删除所选" });
    expect(deleteButton.hasAttribute("disabled")).toBe(false);
    fireEvent.click(deleteButton);
    expect(onDeleteAssets).toHaveBeenCalledWith(["obj-1"]);
  });

  it("clears the canvas after confirmation", async () => {
    const onDeleteAssets = vi.fn();
    render(
      <ChartPanel
        data={{ symbol: "BTCUSDT", timeframe: "1h", points: data }}
        objects={{ assets: [chartAsset], onDeleteAssets: onDeleteAssets }}
      />,
    );
    await waitFor(() => expect(chart.setDataLoader).toHaveBeenCalled());
    fireEvent.click(screen.getByTestId("layer-menu-trigger"));
    fireEvent.click(screen.getByRole("button", { name: "清空画布" }));
    const dialog = await screen.findByRole("dialog", { name: /清空画布/ });
    fireEvent.click(within(dialog).getByRole("button", { name: "清空" }));
    expect(onDeleteAssets).toHaveBeenCalledWith(["obj-1"]);
  });

  it("keeps layers when clear canvas is cancelled", async () => {
    const onDeleteAssets = vi.fn();
    render(
      <ChartPanel
        data={{ symbol: "BTCUSDT", timeframe: "1h", points: data }}
        objects={{ assets: [chartAsset], onDeleteAssets: onDeleteAssets }}
      />,
    );
    await waitFor(() => expect(chart.setDataLoader).toHaveBeenCalled());
    fireEvent.click(screen.getByTestId("layer-menu-trigger"));
    fireEvent.click(screen.getByRole("button", { name: "清空画布" }));
    const dialog = await screen.findByRole("dialog", { name: /清空画布/ });
    fireEvent.click(within(dialog).getByRole("button", { name: "取消" }));
    expect(onDeleteAssets).not.toHaveBeenCalled();
  });

  it("does not delete anything when the canvas is already empty", async () => {
    const onDeleteAssets = vi.fn();
    render(
      <ChartPanel
        data={{ symbol: "BTCUSDT", timeframe: "1h", points: data }}
        objects={{ onDeleteAssets: onDeleteAssets }}
      />,
    );
    await waitFor(() => expect(chart.setDataLoader).toHaveBeenCalled());
    fireEvent.click(screen.getByTestId("layer-menu-trigger"));
    const clearButton = screen.getByRole("button", { name: "清空画布" });
    expect(clearButton.hasAttribute("disabled")).toBe(true);
    fireEvent.click(clearButton);
    expect(screen.queryByRole("dialog", { name: /清空画布/ })).toBeNull();
    expect(onDeleteAssets).not.toHaveBeenCalled();
  });

  it("removes a read-only suggestion overlay when the suggestion disappears", async () => {
    const suggestion = {
      report_id: "r1",
      suggestion_key: "entry",
      symbol: "BTCUSDT",
      report_version: "2026-08-15T00:00:00Z",
      kind: "entry" as const,
      side: "long" as const,
      object_kind: "horizontal_line" as const,
      anchors: [{ time: "2026-07-19T00:00:00Z", price: "100" }],
      style: {},
      note: null,
      raw_value: {},
      status: "pending" as const,
      created_at: "2026-08-15T00:00:00Z",
      updated_at: "2026-08-15T00:00:00Z",
    };
    const { rerender } = render(
      <ChartPanel
        data={{ symbol: "BTCUSDT", timeframe: "1h", points: data }}
        indicators={{ suggestions: [suggestion] }}
      />,
    );
    await waitFor(() =>
      expect(chart.createOverlay).toHaveBeenCalledWith(expect.objectContaining({ id: "suggestion:r1:entry" })),
    );
    rerender(
      <ChartPanel data={{ symbol: "BTCUSDT", timeframe: "1h", points: data }} indicators={{ suggestions: [] }} />,
    );
    await waitFor(() => expect(chart.removeOverlay).toHaveBeenCalledWith({ id: "suggestion:r1:entry" }));
  });

  it("keeps non-blocking feedback outside the chart workarea flow", async () => {
    const { rerender } = render(
      <ChartPanel data={{ symbol: "BTCUSDT", timeframe: "1h", points: data, isLoadingLevels: true }} />,
    );
    await waitFor(() => expect(chart.setDataLoader).toHaveBeenCalled());
    const stage = screen.getByRole("application", { name: /BTCUSDT 1h/ });
    const workarea = screen.getByTestId("chart-panel__workarea");

    expect(workarea.querySelector('[data-testid="chart-feedback-layer"]')).toBeNull();
    expect(workarea.querySelector('[data-testid="chart-feedback-primary"]')).toBeNull();
    expect(screen.getByTestId("chart-feedback-layer")).not.toBeNull();

    rerender(
      <ChartPanel
        data={{ symbol: "BTCUSDT", timeframe: "1h", points: data }}
        objects={{ saveError: { kind: "key", zh: "Save failed" } }}
      />,
    );
    expect(screen.getByRole("application", { name: /BTCUSDT 1h/ })).toBe(stage);
    expect(screen.getByTestId("chart-feedback-primary").textContent).toContain("Save failed");
  });
});

describe("ChartPanel timeframe switch", () => {
  setupChartPanelTest();

  it("lands on the latest bar when the new timeframe's first data arrives", async () => {
    const { rerender } = render(<ChartPanel data={{ symbol: "BTCUSDT", timeframe: "1h", points: data }} />);
    await waitFor(() => expect(chart.setDataLoader).toHaveBeenCalled());

    rerender(<ChartPanel data={{ symbol: "BTCUSDT", timeframe: "4h", points: [] }} />);
    clearViewportCalls();

    rerender(<ChartPanel data={{ symbol: "BTCUSDT", timeframe: "4h", points: NEXT_BARS }} />);

    await waitFor(() => expect(chart.scrollToRealTime).toHaveBeenCalled());
    expect(chart.resetData).toHaveBeenCalled();
    expect(chart.scrollToTimestamp).not.toHaveBeenCalled();
  });

  it("lands on the latest bar when the symbol changes too (same rule, no separate path)", async () => {
    const { rerender } = render(<ChartPanel data={{ symbol: "BTCUSDT", timeframe: "1h", points: data }} />);
    await waitFor(() => expect(chart.setDataLoader).toHaveBeenCalled());

    rerender(<ChartPanel data={{ symbol: "ETHUSDT", timeframe: "1h", points: [] }} />);
    clearViewportCalls();

    rerender(<ChartPanel data={{ symbol: "ETHUSDT", timeframe: "1h", points: NEXT_BARS }} />);

    await waitFor(() => expect(chart.scrollToRealTime).toHaveBeenCalled());
    expect(chart.scrollToTimestamp).not.toHaveBeenCalled();
  });

  it("still restores the anchor when the same context's window is rebuilt", async () => {
    const { rerender } = render(<ChartPanel data={{ symbol: "BTCUSDT", timeframe: "1h", points: data }} />);
    await waitFor(() => expect(chart.setDataLoader).toHaveBeenCalled());

    const engine = makeEngineBars(["2026-07-19T00:00:00Z", "2026-07-19T01:00:00Z", "2026-07-19T02:00:00Z"]);
    chart.getDataList.mockReturnValue(engine);
    chart.getVisibleRange.mockReturnValue({ from: 0, to: 2, realFrom: 0, realTo: 2 });
    act(() => fireChartAction("onScroll"));
    clearViewportCalls();

    rerender(
      <ChartPanel
        data={{
          symbol: "BTCUSDT",
          timeframe: "1h",
          points: makeBars(["2026-07-19T01:00:00Z", "2026-07-19T02:00:00Z", "2026-07-19T03:00:00Z"]),
        }}
      />,
    );

    await waitFor(() => expect(chart.scrollToDataIndex).toHaveBeenCalledWith(0));
    expect(chart.scrollToTimestamp).not.toHaveBeenCalled();
    expect(chart.scrollToRealTime).not.toHaveBeenCalled();
  });

  it("stays put when a rebuild lands while following the live edge", async () => {
    const { rerender } = render(<ChartPanel data={{ symbol: "BTCUSDT", timeframe: "1h", points: data }} />);
    await waitFor(() => expect(chart.setDataLoader).toHaveBeenCalled());

    chart.getDataList.mockReturnValue(makeEngineBars(["2026-07-19T00:00:00Z", "2026-07-19T01:00:00Z"]));
    chart.getVisibleRange.mockReturnValue({ from: 0, to: 2, realFrom: 0, realTo: 2 });
    act(() => fireChartAction("onScroll"));
    clearViewportCalls();

    rerender(
      <ChartPanel
        data={{
          symbol: "BTCUSDT",
          timeframe: "1h",
          points: makeBars(["2026-07-19T01:00:00Z", "2026-07-19T02:00:00Z", "2026-07-19T03:00:00Z"]),
        }}
      />,
    );

    await waitFor(() => expect(chart.resetData).toHaveBeenCalled());
    expect(chart.scrollToRealTime).not.toHaveBeenCalled();
    expect(chart.scrollToDataIndex).not.toHaveBeenCalled();
    expect(chart.scrollToTimestamp).not.toHaveBeenCalled();
  });
});

describe("ChartPanel magnet, lock-draw, visibility, exact price & layer popover", () => {
  setupChartPanelTest();

  beforeEach(() => {
    window.localStorage.clear();
  });

  it("cancels active drawing cleanly on right-click without leaving a zombie tool state", async () => {
    render(<ChartPanel data={{ symbol: "BTCUSDT", timeframe: "1h", points: data }} />);
    await waitFor(() => expect(chart.setDataLoader).toHaveBeenCalled());

    const trendButton = screen.getByLabelText("绘制趋势线");
    fireEvent.click(trendButton);
    expect(trendButton.getAttribute("aria-pressed")).toBe("true");

    const drawingCall = (chart.createOverlay.mock.calls as unknown as Array<unknown[]>).at(-1)?.[0] as {
      onRightClick?: (event: { preventDefault?: () => void }) => void;
    };
    const preventDefault = vi.fn();
    act(() => {
      drawingCall.onRightClick?.({ preventDefault });
    });

    expect(preventDefault).toHaveBeenCalledTimes(1);
    expect(trendButton.getAttribute("aria-pressed")).toBe("false");
  });

  it("toggles OHLC magnet and continuous drawing lock on the tool rail", async () => {
    const onCreateAsset = vi.fn();
    render(
      <ChartPanel
        data={{ symbol: "BTCUSDT", timeframe: "1h", points: data }}
        objects={{ onCreateAsset: onCreateAsset }}
      />,
    );
    await waitFor(() => expect(chart.setDataLoader).toHaveBeenCalled());

    const magnetBtn = screen.getByRole("button", { name: "OHLC 磁吸" });
    const lockBtn = screen.getByRole("button", { name: "连续绘制" });
    expect(magnetBtn.getAttribute("aria-pressed")).toBe("false");
    expect(lockBtn.getAttribute("aria-pressed")).toBe("false");

    fireEvent.click(magnetBtn);
    fireEvent.click(lockBtn);
    expect(magnetBtn.getAttribute("aria-pressed")).toBe("true");
    expect(lockBtn.getAttribute("aria-pressed")).toBe("true");

    fireEvent.click(screen.getByLabelText("绘制水平线"));
    const firstDrawing = (chart.createOverlay.mock.calls as unknown as Array<unknown[]>).at(-1)?.[0] as {
      mode?: string;
      onDrawEnd: (event: unknown) => void;
    };
    expect(firstDrawing.mode).toBe("weak_magnet");

    const callsBeforeEnd = chart.createOverlay.mock.calls.length;
    await act(async () => {
      firstDrawing.onDrawEnd({
        overlay: { id: "draw-1", points: [{ timestamp: Date.parse("2026-07-19T00:00:00Z"), value: 105.12345 }] },
        chart,
      });
    });

    expect(onCreateAsset).toHaveBeenCalledTimes(1);
    await waitFor(() => expect(chart.createOverlay.mock.calls.length).toBeGreaterThan(callsBeforeEnd));
    expect(screen.getByLabelText("绘制水平线").getAttribute("aria-pressed")).toBe("true");
  });

  it("edits exact anchor price and timeframe visibility in the editor modal", async () => {
    const onUpdateAsset = vi.fn();
    render(
      <ChartPanel
        data={{ symbol: "BTCUSDT", timeframe: "1h", points: data }}
        objects={{ assets: [chartAsset], onUpdateAsset: onUpdateAsset }}
      />,
    );
    await waitFor(() => expect(chart.createOverlay).toHaveBeenCalled());
    act(() => overlayHandler(chartAsset.asset_id, "onSelected")());

    fireEvent.click(screen.getByRole("button", { name: "编辑图层" }));
    const dialog = await screen.findByRole("dialog", { name: "编辑图层" });
    const priceInput = within(dialog).getByTestId("object-editor-price-0") as HTMLInputElement;
    fireEvent.change(priceInput, { target: { value: "108500.5" } });
    fireEvent.click(within(dialog).getByTestId("object-editor-vis-le"));

    await act(async () => {
      fireEvent.click(within(dialog).getByTestId("object-editor-submit"));
    });

    expect(onUpdateAsset).toHaveBeenCalledWith(
      expect.objectContaining({
        asset_id: chartAsset.asset_id,
        anchors: [expect.objectContaining({ price: "108500.5" })],
        visibility_mode: "timeframe_restricted",
        visibility_timeframes: ["15m", "30m", "1h"],
      }),
    );
  });

  it("locates, hides, locks, and deletes layers directly from the top-bar layer popover", async () => {
    const onUpdateAsset = vi.fn();
    const onDeleteAsset = vi.fn();
    render(
      <ChartPanel
        data={{ symbol: "BTCUSDT", timeframe: "1h", points: data }}
        objects={{ assets: [chartAsset], onUpdateAsset: onUpdateAsset, onDeleteAsset: onDeleteAsset }}
      />,
    );
    await waitFor(() => expect(chart.createOverlay).toHaveBeenCalled());

    const trigger = screen.getByTestId("layer-menu-trigger");
    expect(trigger.textContent).toContain("图层 1");
    fireEvent.click(trigger);

    const popover = await screen.findByTestId("layer-popover");
    fireEvent.click(within(popover).getByRole("button", { name: /隐藏图层 水平线/ }));
    expect(onUpdateAsset).toHaveBeenCalledWith(
      expect.objectContaining({
        asset_id: chartAsset.asset_id,
        style: expect.objectContaining({ hidden: true }),
      }),
    );

    fireEvent.click(within(popover).getByRole("button", { name: /删除图层 水平线/ }));
    expect(onDeleteAsset).toHaveBeenCalledWith(chartAsset.asset_id);
  });
});
