import { beforeEach, describe, expect, it, vi } from "vitest";

const klinecharts = vi.hoisted(() => ({ registerOverlay: vi.fn() }));
vi.mock("klinecharts", () => klinecharts);

describe("custom chart overlays", () => {
  beforeEach(async () => {
    vi.resetModules();
    klinecharts.registerOverlay.mockReset();
  });

  it("labels a custom figure with the layer note and adds nothing when there is none", async () => {
    const { registerProphexOverlays } = await import("./chart-overlay-definitions");
    registerProphexOverlays();
    const definitions = new Map(
      klinecharts.registerOverlay.mock.calls.map(([definition]) => [definition.name, definition]),
    );
    const styles = { text: { color: "#123456", size: 14 } };
    const call = (extendData: Record<string, unknown>) =>
      definitions.get("prophexRectangle").createPointFigures({
        bounding: { width: 200, height: 120 },
        coordinates: [
          { x: 10, y: 20 },
          { x: 60, y: 80 },
        ],
        overlay: { styles, extendData },
      });

    const withNote = call({ note: "观察区：跌破这里就作废" });

    expect(withNote.some((figure: { type: string }) => figure.type === "text")).toBe(true);

    // 没有备注时不产出任何额外图形——既有对象的视觉完全不变。
    const withoutNote = call({});

    expect(withoutNote.some((figure: { type: string }) => figure.type === "text")).toBe(false);
  });

  it("draws the fibonacci retracement as bounded segments, not full-width lines", async () => {
    const { RETRACEMENT_LEVELS } = await import("@/generated/gateway-contracts");
    const { registerProphexOverlays } = await import("./chart-overlay-definitions");
    const { TOOL_META } = await import("./chart-tool-meta");
    registerProphexOverlays();
    const definitions = new Map(
      klinecharts.registerOverlay.mock.calls.map(([definition]) => [definition.name, definition]),
    );
    // 从 TOOL_META 查名字而不是写死：这样"回撤被指回内置 fibonacciLine"会直接失败——
    // 有界线段与备注都来自自研 overlay，接线断了它们就都没了。
    const overlayName = TOOL_META.fibonacci_retracement.overlayName;
    const definition = definitions.get(overlayName);
    expect(definition, `回撤必须走自研 overlay，当前是 ${overlayName}`).toBeTruthy();
    const styles = { text: { color: "#123456", size: 14 } };
    const figures = definition.createPointFigures({
      bounding: { width: 400, height: 300 },
      coordinates: [
        { x: 20, y: 30 },
        { x: 180, y: 150 },
      ],
      overlay: { styles, points: [{ value: 100 }, { value: 80 }] },
    });

    // 7 档 × (线 + 标签)：线只在两个锚点之间，不再铺满整个画布。
    expect(figures).toHaveLength(RETRACEMENT_LEVELS.length * 2);
    const lines = figures.filter((figure: { type: string }) => figure.type === "line");
    expect(lines).toHaveLength(RETRACEMENT_LEVELS.length);
    for (const line of lines) {
      expect(line.attrs.coordinates.map((point: { x: number }) => point.x)).toEqual([20, 180]);
    }
    // 0% 落在第二个锚点的高度上（与内置以及框选数学同一套几何）。
    expect(lines[0].attrs.coordinates[0].y).toBe(150);
    expect(lines.at(-1)!.attrs.coordinates[0].y).toBe(30);
    // 标签带档位与价格，位于线段右端。
    const labels = figures.filter((figure: { type: string }) => figure.type === "text");
    expect(labels.map((label: { attrs: { text: string } }) => label.attrs.text)).toContain("61.8% 92.36");
  });

  it("labels retracement levels with the symbol's data precision", async () => {
    const { RETRACEMENT_LEVELS } = await import("@/generated/gateway-contracts");
    const { registerProphexOverlays } = await import("./chart-overlay-definitions");
    const { TOOL_META } = await import("./chart-tool-meta");
    registerProphexOverlays();
    const definitions = new Map(
      klinecharts.registerOverlay.mock.calls.map(([definition]) => [definition.name, definition]),
    );
    // 一个小数六位的合约：精度读**画布数据**，不是锚点自己的小数位——
    // 锚点价是像素反算的全精度浮点，按它定小数位会把浮点噪声印上画布。
    const chart = {
      getDataList: () => [
        { open: 0.456789, high: 0.456789, low: 0.123456, close: 0.456789 },
        { open: 0.456789, high: 0.456789, low: 0.123456, close: 0.456789 },
      ],
    };
    const figures = definitions.get(TOOL_META.fibonacci_retracement.overlayName).createPointFigures({
      chart,
      bounding: { width: 400, height: 300 },
      coordinates: [
        { x: 20, y: 30 },
        { x: 180, y: 150 },
      ],
      overlay: { styles: { text: {} }, points: [{ value: 0.456789 }, { value: 0.123456 }] },
    });

    const labels = figures
      .filter((figure: { type: string }) => figure.type === "text")
      .map((label: { attrs: { text: string } }) => label.attrs.text);

    expect(labels).toHaveLength(RETRACEMENT_LEVELS.length);
    expect(labels).toContain("61.8% 0.329456");
    // 反过来也要钉住：0% 那一档就是第二个锚点本身，精度一致而不是被截成 `0.12`。
    expect(labels[0]).toBe("0.0% 0.123456");
  });

  it("prints level prices with thousands grouping at the symbol's precision", async () => {
    const { registerProphexOverlays } = await import("./chart-overlay-definitions");
    const { TOOL_META } = await import("./chart-tool-meta");
    registerProphexOverlays();
    const definitions = new Map(
      klinecharts.registerOverlay.mock.calls.map(([definition]) => [definition.name, definition]),
    );
    // BTC 周线那种两位小数的行情：61.8% 那一档 = 80000 + 20000 × 0.618 = 92,360.00，
    // 千分位与图例同一写法；不再出现锚点反算出来的浮点噪声。
    const chart = {
      getDataList: () => [{ open: 81114.3, high: 81953.7, low: 76444, close: 77719.2 }],
    };
    const labels = definitions
      .get(TOOL_META.fibonacci_retracement.overlayName)
      .createPointFigures({
        chart,
        bounding: { width: 400, height: 300 },
        coordinates: [
          { x: 20, y: 30 },
          { x: 180, y: 150 },
        ],
        overlay: { styles: { text: {} }, points: [{ value: 100000 }, { value: 80000 }] },
      })
      .filter((figure: { type: string }) => figure.type === "text")
      .map((label: { attrs: { text: string } }) => label.attrs.text);

    expect(labels).toContain("61.8% 92,360.00");
  });

  it("appends bar count and duration to the measure label when both ends land on bars", async () => {
    const { registerProphexOverlays } = await import("./chart-overlay-definitions");
    registerProphexOverlays();
    const definitions = new Map(
      klinecharts.registerOverlay.mock.calls.map(([definition]) => [definition.name, definition]),
    );
    const bars = Array.from({ length: 11 }, (_, index) => ({
      timestamp: index * 60_000,
      open: 100,
      high: 110,
      low: 95,
      close: 105,
    }));
    const labelAt = (points: Array<{ value: number; timestamp: number }>) =>
      definitions
        .get("prophexMeasure")
        .createPointFigures({
          chart: { getDataList: () => bars },
          bounding: { width: 400, height: 300 },
          coordinates: [
            { x: 20, y: 30 },
            { x: 180, y: 150 },
          ],
          overlay: { styles: { text: {} }, points },
        })
        .filter((figure: { type: string }) => figure.type === "text")
        .map((label: { attrs: { text: string } }) => label.attrs.text)[0];

    // 两端都在数据里：价差 + 百分比 + 根数 + 时长。
    expect(
      labelAt([
        { value: 100, timestamp: 0 },
        { value: 110, timestamp: 600_000 },
      ]),
    ).toBe("+10.00 (10.00%) · 10 根 · 10 分");
    // 跨周期中间时间戳按包含它的 K 线归位，未来锚点按周期步距外推（与后端 Bars.index_for 同口径）。
    expect(
      labelAt([
        { value: 100, timestamp: 0 },
        { value: 110, timestamp: 999_999 },
      ]),
    ).toBe("+10.00 (10.00%) · 16 根 · 16 分");
    // 起点早于已加载窗口首根时返回无时间读数——缺前置数据不猜。
    expect(
      labelAt([
        { value: 100, timestamp: -60_000 },
        { value: 110, timestamp: 600_000 },
      ]),
    ).toBe("+10.00 (10.00%)");
  });

  it("draws an empty marker as a dot without placeholder text", async () => {
    //：空备注的标记 = 一枚圆点；「标记」占位词不再冒充内容。
    const { registerProphexOverlays } = await import("./chart-overlay-definitions");
    registerProphexOverlays();
    const definitions = new Map(
      klinecharts.registerOverlay.mock.calls.map(([definition]) => [definition.name, definition]),
    );
    const figures = definitions.get("prophexMarker").createPointFigures({
      bounding: { width: 200, height: 120 },
      coordinates: [{ x: 30, y: 40 }],
      overlay: { styles: { circle: { color: "#123456" }, text: {} }, extendData: { note: "" } },
    });
    expect(figures.some((figure: { type: string }) => figure.type === "circle")).toBe(true);
    expect(figures.some((figure: { type: string }) => figure.type === "text")).toBe(false);
  });

  it("refuses to compute a risk/reward ratio out of a price it never read", async () => {
    const { registerProphexOverlays } = await import("./chart-overlay-definitions");
    registerProphexOverlays();
    const definitions = new Map(
      klinecharts.registerOverlay.mock.calls.map(([definition]) => [definition.name, definition]),
    );
    const ratioTexts = (points: Array<{ value?: number }>) =>
      definitions
        .get("prophexRiskReward")
        .createPointFigures({
          bounding: { width: 400, height: 300 },
          coordinates: [
            { x: 20, y: 30 },
            { x: 180, y: 150 },
            { x: 180, y: 220 },
          ],
          overlay: { styles: { text: {} }, points },
        })
        .filter((figure: { type: string }) => figure.type === "text")
        .map((label: { attrs: { text: string } }) => label.attrs.text);

    // 中间那个锚点没读到价格：以前这里会被 `?? 0` 顶成 0 再参加减法，画布上印出一个像结论的比值。
    expect(ratioTexts([{ value: 100 }, {}, { value: 90 }])).toContain("盈亏比 1:--");
    // 反方向对照：三个价格齐备时比值照旧算得出来（防这条判据靠"永远不印数字"变绿）。
    expect(ratioTexts([{ value: 100 }, { value: 120 }, { value: 90 }])).toContain("盈亏比 1:2.00");
  });

  it("passes resolved rectangle, line, and text styles through to custom figures", async () => {
    const { registerProphexOverlays } = await import("./chart-overlay-definitions");
    registerProphexOverlays();
    const definitions = new Map(
      klinecharts.registerOverlay.mock.calls.map(([definition]) => [definition.name, definition]),
    );
    const styles = {
      line: { color: "#123456", size: 4 },
      rect: {
        color: "rgba(1, 2, 3, 0.2)",
        borderColor: "#123456",
        borderSize: 4,
        borderStyle: "dashed",
      },
      polygon: { color: "#123456", borderStyle: "dashed" },
      circle: { color: "rgba(1, 2, 3, 0.2)", borderColor: "#123456" },
      text: { color: "#123456", size: 21 },
    };
    const rectangle = definitions.get("prophexRectangle").createPointFigures({
      coordinates: [
        { x: 1, y: 2 },
        { x: 3, y: 4 },
      ],
      overlay: { styles },
    });
    const arrow = definitions.get("prophexArrow").createPointFigures({
      coordinates: [
        { x: 1, y: 2 },
        { x: 3, y: 4 },
      ],
      overlay: { styles },
    });
    const text = definitions.get("prophexText").createPointFigures({
      coordinates: [{ x: 1, y: 2 }],
      overlay: { styles, extendData: { note: "entry" } },
    });
    const marker = definitions.get("prophexMarker").createPointFigures({
      coordinates: [{ x: 1, y: 2 }],
      overlay: { styles, extendData: { note: "entry" } },
    });
    const fibonacci = definitions.get("prophexFibonacciExtension").createPointFigures({
      coordinates: [
        { x: 1, y: 2 },
        { x: 3, y: 4 },
        { x: 5, y: 6 },
      ],
      overlay: {
        styles,
        points: [{ value: 100 }, { value: 110 }, { value: 105 }],
      },
    });
    const riskReward = definitions.get("prophexRiskReward").createPointFigures({
      coordinates: [
        { x: 1, y: 4 },
        { x: 3, y: 2 },
        { x: 3, y: 6 },
      ],
      overlay: {
        styles,
        points: [{ value: 100 }, { value: 110 }, { value: 95 }],
      },
    });
    expect(rectangle[0].styles).toEqual(styles.rect);
    expect(arrow[1].styles).toEqual(styles.polygon);
    expect(text[0].styles).toEqual(styles.text);
    expect(marker[0]).toMatchObject({ type: "circle", styles: styles.circle });
    expect(fibonacci).toHaveLength(8);
    const logChart = {
      getDataList: () => [{ open: 100, high: 400, low: 100, close: 200 }],
      getYAxes: () => [{ name: "logarithm" }],
    };
    const logFibRetr = definitions.get("prophexFibonacciRetracement").createPointFigures({
      chart: logChart,
      coordinates: [
        { x: 1, y: 100 },
        { x: 3, y: 0 },
      ],
      overlay: {
        styles,
        points: [{ value: 100 }, { value: 400 }],
      },
    });
    const logFibTexts = logFibRetr
      .filter((f: { type: string }) => f.type === "text")
      .map((f: { attrs: { text: string } }) => f.attrs.text);
    expect(logFibTexts).toContain("50.0% 200.00");
    const logFibExt = definitions.get("prophexFibonacciExtension").createPointFigures({
      chart: logChart,
      coordinates: [
        { x: 1, y: 100 },
        { x: 3, y: 0 },
        { x: 5, y: 50 },
      ],
      overlay: {
        styles,
        points: [{ value: 100 }, { value: 400 }, { value: 200 }],
      },
    });
    const logExtTexts = logFibExt
      .filter((f: { type: string }) => f.type === "text")
      .map((f: { attrs: { text: string } }) => f.attrs.text);
    expect(logExtTexts).toContain("100.0% 800.00");
    expect(riskReward[0].styles).toMatchObject({ borderColor: "#16a34a" });
    expect(riskReward[1].styles).toMatchObject({ borderColor: "#dc2626" });
    expect(definitions.get("prophexRectangle").totalStep).toBe(3);
    expect(definitions.get("prophexArrow").totalStep).toBe(3);
    expect(definitions.get("prophexMeasure").totalStep).toBe(3);
    expect(definitions.get("prophexFibonacciExtension").totalStep).toBe(4);
    expect(definitions.get("prophexFibonacciRetracement").totalStep).toBe(3);
    expect(definitions.get("prophexRiskReward").totalStep).toBe(4);
    expect(definitions.get("prophexText").totalStep).toBe(2);
    expect(definitions.get("prophexMarker").totalStep).toBe(2);

    // 防漂移交叉断言：**以 TOOL_META 为准**逐个核对——自研 overlay 必须都已注册、
    // 且 totalStep 等于 requiredAnchors + 1。
    // 此前是遍历 definitions 再回头查 TOOL_META，配一句 `if (!kind) continue`，
    // 恰好跳过它要抓的那种情况（注册了但没进 TOOL_META / 名字被改回内置）。
    const { TOOL_META } = await import("./chart-tool-meta");
    const customNames = Object.entries(TOOL_META)
      .map(([tool, meta]) => [tool, meta.overlayName] as const)
      .filter(([, overlayName]) => overlayName.startsWith("prophex"));

    expect(customNames.length).toBeGreaterThan(0);
    for (const [tool, overlayName] of customNames) {
      const definition = definitions.get(overlayName);
      expect(definition, `${tool} 的 overlay ${overlayName} 必须已注册`).toBeTruthy();
      expect(definition!.totalStep).toBe(TOOL_META[tool as keyof typeof TOOL_META].requiredAnchors + 1);
    }
  });

  it("registers the report plan box outside TOOL_META", async () => {
    // 报告方案框：只被预览那一路用到，所以它**必须已注册**，而**不许进 TOOL_META**
    // （进了就会在工具轨上多出一件用户画不出来的工具，锚点张数那张跨端整表也跟着动）。
    const { registerProphexOverlays } = await import("./chart-overlay-definitions");
    const { PLAN_BOX_OVERLAY_NAME, PLAN_BOX_BARS } = await import("./chart-plan-box");
    const { TOOL_META } = await import("./chart-tool-meta");
    registerProphexOverlays();
    const definitions = new Map(
      klinecharts.registerOverlay.mock.calls.map(([definition]) => [definition.name, definition]),
    );

    const definition = definitions.get(PLAN_BOX_OVERLAY_NAME);
    expect(definition, `${PLAN_BOX_OVERLAY_NAME} 必须已注册`).toBeTruthy();
    expect(
      Object.values(TOOL_META).some((meta) => meta.overlayName === PLAN_BOX_OVERLAY_NAME),
      "方案框不在 TOOL_META 里——它是预览，不是一件用户能画的工具",
    ).toBe(false);

    // 图形与 `prophexRiskReward` 同源：两格矩形 + 入场线 + 盈亏比文本（复用同一份画法，
    // 所以这里判的是"形状对不对"，而不是"又抄了一份"）。
    // 三个点**同一时刻**（存下来的对象就是这样）：宽度由 overlay 按每根像素宽投射。
    const figures = definition!.createPointFigures({
      chart: { getBarSpace: () => ({ bar: 8, halfBar: 4, gapBar: 0, halfGapBar: 0 }) },
      bounding: { width: 400, height: 300 },
      coordinates: [
        { x: 10, y: 100 },
        { x: 10, y: 40 },
        { x: 10, y: 160 },
      ],
      overlay: {
        styles: {
          line: { color: "#123456" },
          rect: {},
          polygon: {},
          circle: {},
          text: { color: "#123456" },
        },
        points: [{ value: 100 }, { value: 110 }, { value: 95 }],
      },
    });

    const rects = figures.filter((figure: { type: string }) => figure.type === "rect");
    expect(rects).toHaveLength(2);
    // 投射出来的宽度 = `PLAN_BOX_BARS` × 每根像素宽（8）——三个同刻锚点也能画出框，
    // 这正是"接受后落成的对象"那一侧能同形的依据。
    expect(rects[0]?.attrs).toMatchObject({ x: 10, width: PLAN_BOX_BARS * 8 });
    const ratio = figures.find(
      (figure: { type: string; attrs?: { text?: string } }) =>
        figure.type === "text" && (figure.attrs?.text ?? "").includes("盈亏比"),
    );
    expect(ratio, "框里要写得出盈亏比").toBeTruthy();
  });

  it("keeps text labels inside the drawable chart bounds near an edge", async () => {
    const { registerProphexOverlays } = await import("./chart-overlay-definitions");
    registerProphexOverlays();
    const definitions = new Map(
      klinecharts.registerOverlay.mock.calls.map(([definition]) => [definition.name, definition]),
    );
    const styles = {
      line: {},
      rect: {},
      polygon: {},
      circle: {},
      text: { size: 14 },
    };
    const figures = definitions.get("prophexText").createPointFigures({
      bounding: { width: 100, height: 80 },
      coordinates: [{ x: 96, y: 3 }],
      overlay: { styles, extendData: { note: "edge label" } },
    });

    expect(figures[0].attrs).toMatchObject({
      x: expect.any(Number),
      y: expect.any(Number),
    });
    expect(figures[0].attrs.x).toBeGreaterThanOrEqual(4);
    expect(figures[0].attrs.x).toBeLessThanOrEqual(96);
    expect(figures[0].attrs.y).toBeGreaterThanOrEqual(14);
    expect(figures[0].attrs.y).toBeLessThanOrEqual(76);
  });
});
