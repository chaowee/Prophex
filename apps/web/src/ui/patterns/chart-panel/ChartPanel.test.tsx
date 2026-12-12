import { act, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

vi.mock("klinecharts", async () => {
  const { klinechartsModule } = await import("./chart-panel-test-harness");
  return klinechartsModule();
});

import { ChartPanel } from "./ChartPanel";
import type { ChartIndicatorInstance } from "./chart-types";
import { chart, data, overlayHandler, reportSuggestion, setupChartPanelTest } from "./chart-panel-test-harness";

describe("ChartPanel", () => {
  setupChartPanelTest();

  it("exposes the Chinese drawing controls and selection toggle state", async () => {
    render(<ChartPanel symbol="BTCUSDT" timeframe="1h" data={data} />);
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
    render(<ChartPanel symbol="BTCUSDT" timeframe="1h" data={data} />);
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
    render(<ChartPanel symbol="BTCUSDT" timeframe="1h" data={data} onLoadOlderBars={onLoadOlderBars} />);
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
    render(<ChartPanel symbol="BTCUSDT" timeframe="1h" data={data} hasNewerBars onLoadNewerBars={onLoadNewerBars} />);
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
      <ChartPanel symbol="BTCUSDT" timeframe="1h" data={data} onLoadOlderBars={onLoadOlderBars} />,
    );
    await waitFor(() => expect(chart.setDataLoader).toHaveBeenCalled());
    // 按钮移除后"往左拖"是加载更早历史的唯一入口，不能变成"你得先知道"的暗门。
    // 断言落在可见的那一条上：同一句文案也会出现在 aria-live 播报区（反馈层的既定设计）。
    const primary = await screen.findByTestId("chart-feedback-primary");
    expect(primary.textContent).toContain("按住图表向左拖动");
    unmount();

    render(<ChartPanel symbol="BTCUSDT" timeframe="1h" data={data} />);
    await waitFor(() => expect(chart.setDataLoader).toHaveBeenCalled());
    // 没有这个入口时不许提示——那是在承诺一件做不到的事。
    expect(screen.queryByText(/按住图表向左拖动/)).toBeNull();
  });

  it("groups the command bar by responsibility", async () => {
    render(<ChartPanel symbol="BTCUSDT" timeframe="1h" data={data} />);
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
    render(<ChartPanel symbol="BTCUSDT" timeframe="1h" data={data} />);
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
    render(<ChartPanel symbol="BTCUSDT" timeframe="1h" data={data} onCreateAsset={onCreateAsset} />);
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
    render(<ChartPanel symbol="BTCUSDT" timeframe="1h" data={data} />);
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
    render(<ChartPanel symbol="BTCUSDT" timeframe="1h" data={data} />);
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
    render(<ChartPanel symbol="BTCUSDT" timeframe="1h" data={data} onCreateAsset={onCreateAsset} />);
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
    render(<ChartPanel symbol="BTCUSDT" timeframe="1h" data={data} onCreateAsset={onCreateAsset} />);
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
    render(<ChartPanel symbol="BTCUSDT" timeframe="1h" data={data} onCreateAsset={onCreateAsset} />);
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
    render(<ChartPanel symbol="BTCUSDT" timeframe="1h" data={data} />);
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
    render(<ChartPanel symbol="BTCUSDT" timeframe="1h" data={data} indicatorInstances={instances} />);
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
        symbol="BTCUSDT"
        timeframe="1h"
        data={data}
        indicatorInstances={[{ id: "ma-1", type: "ma", params: [5, 20] }]}
      />,
    );
    await waitFor(() => expect(chart.createIndicator).toHaveBeenCalledTimes(1));
    rerender(
      <ChartPanel
        symbol="BTCUSDT"
        timeframe="1h"
        data={data}
        indicatorInstances={[{ id: "ma-1", type: "ma", params: [5, 60] }]}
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
    const { rerender } = render(<ChartPanel symbol="BTCUSDT" timeframe="1h" data={data} />);
    await waitFor(() => expect(chart.setDataLoader).toHaveBeenCalled());
    // Switch timeframe: the first render still carries the old bars (context
    // change resets the chart), then the cleared data arrives for the same
    // context. scrollToTimestamp must not run on the now-empty chart.
    rerender(<ChartPanel symbol="BTCUSDT" timeframe="4h" data={data} />);
    rerender(<ChartPanel symbol="BTCUSDT" timeframe="4h" data={[]} />);
    await waitFor(() => expect(chart.setPeriod).toHaveBeenCalledWith({ type: "hour", span: 4 }));
    await waitFor(() => expect(chart.resetData).toHaveBeenCalledTimes(3));
    expect(chart.scrollToTimestamp).not.toHaveBeenCalled();
  });

  it("removes all instances of a type when its menu entry is clicked again", async () => {
    const onChange = vi.fn();
    render(
      <ChartPanel
        symbol="BTCUSDT"
        timeframe="1h"
        data={data}
        indicatorInstances={[{ id: "ma-1", type: "ma", params: [5, 20] }]}
        onIndicatorsChange={onChange}
      />,
    );
    await waitFor(() => expect(chart.setDataLoader).toHaveBeenCalled());
    fireEvent.click(screen.getByTestId("indicator-menu-trigger"));
    const menu = await screen.findByTestId("indicator-menu");
    // 类型即开关：同一类型只保留一个实例，再点一次是整体移除。
    fireEvent.click(within(menu).getByRole("button", { name: /^MA / }));
    expect(onChange).toHaveBeenCalledWith([]);
  });

  it("renders the empty state when no bars are loaded", async () => {
    render(<ChartPanel symbol="BTCUSDT" timeframe="1h" data={[]} marketAvailable />);
    await waitFor(() => expect(chart.setDataLoader).toHaveBeenCalled());
    expect(screen.getByTestId("chart-empty-state").textContent).toContain("暂无 K 线数据");
  });

  it("renders the loading state while bars are loading", async () => {
    // 只有"行情源已确认可用"时才说"正在加载 K 线"：那才是一句能兑现的承诺。
    render(<ChartPanel symbol="BTCUSDT" timeframe="1h" data={[]} isLoading marketAvailable />);
    await waitFor(() => expect(chart.setDataLoader).toHaveBeenCalled());
    expect(screen.getByTestId("chart-empty-state").textContent).toContain("正在加载图表");
  });

  it("does not promise a chart before the market source is confirmed", async () => {
    // 首帧：诊断与图表请求都还在飞（marketAvailable 默认 null），而且请求就在加载中。
    // 此时画了一堆刻度和「正在加载 1h K 线」，几秒后两者都超时——整块被撤掉换成离线卡。
    render(<ChartPanel symbol="BTCUSDT" timeframe="1h" data={[]} isLoading />);
    await waitFor(() => expect(chart.setDataLoader).toHaveBeenCalled());
    const status = screen.getByTestId("chart-empty-state").textContent ?? "";

    expect(status).toContain("正在确认行情源");
    expect(status).not.toContain("正在加载图表");
  });

  it("does not label the stream unavailable before there is a conclusion", async () => {
    // 有数据但还没拿到可用性结论（空态此时不显示，反馈条上的徽章就会露出来）。
    render(<ChartPanel symbol="BTCUSDT" timeframe="1h" data={data} />);
    await waitFor(() => expect(chart.setDataLoader).toHaveBeenCalled());

    // 徽章的文案必须与空态同源。反馈条把消息套了多层元素，所以按 primary 项里的文本断言。
    expect(screen.getByTestId("chart-feedback-primary").textContent).toBe("连接中");
    expect(screen.queryByText("行情不可用")).toBeNull();
  });

  it("renders the offline state when the market is unavailable", async () => {
    render(<ChartPanel symbol="BTCUSDT" timeframe="1h" data={[]} marketAvailable={false} />);
    await waitFor(() => expect(chart.setDataLoader).toHaveBeenCalled());
    expect(screen.getByRole("status").textContent).toContain("实时行情暂不可用");
  });

  it("says only how long it has been quiet, not that the stream is delayed", async () => {
    // 计时只看**本交易对本周期**上一条推送：冷门对子没人成交与流真的断了，在这一格里长得一样。
    // 所以这句话不许替原因下结论（§2「布局不编码原因」同一条款）。
    render(
      <ChartPanel
        symbol="BTCUSDT"
        timeframe="1h"
        data={data}
        streamConnected
        streamLastEventAt={new Date(Date.now() - 12_000).toISOString()}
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
        symbol="BTCUSDT"
        timeframe="1h"
        data={data}
        saveError={{ kind: "key", zh: "保存失败" }}
        onRetrySave={onRetrySave}
      />,
    );
    await waitFor(() => expect(chart.setDataLoader).toHaveBeenCalled());
    fireEvent.click(screen.getByRole("button", { name: "重试保存" }));
    expect(onRetrySave).toHaveBeenCalled();
  });

  it("restores focus to the annotation input when the discard confirm is declined", async () => {
    render(<ChartPanel symbol="BTCUSDT" timeframe="1h" data={data} />);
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
    render(<ChartPanel symbol="BTCUSDT" timeframe="1h" data={data} suggestions={[reportSuggestion]} />);
    await waitFor(() => expect(chart.createOverlay).toHaveBeenCalled());
    expect(chart.state.overlays.has("suggestion:report-1:condition-1")).toBe(true);

    expect(() => overlayHandler("suggestion:report-1:condition-1", "onClick")).toThrow(/onClick' handler/);
    expect(screen.queryByRole("group", { name: "报告建议操作" })).toBeNull();
  });
});
