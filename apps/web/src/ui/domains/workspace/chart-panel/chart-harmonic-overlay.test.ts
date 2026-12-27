import { beforeEach, describe, expect, it, vi } from "vitest";

const klinecharts = vi.hoisted(() => ({ registerOverlay: vi.fn() }));
vi.mock("klinecharts", () => klinecharts);

/** 教科书 Gartley 多头的价格（与 chart-harmonic-templates.test.ts 的构造同源）。 */
const GARTLEY_VALUES = [100, 160, 160 - 60 * 0.618, 160 - 60 * 0.618 + 60 * 0.618 * 0.5, 160 - 60 * 0.786];

const STYLES = {
  line: { color: "#123456" },
  rect: { color: "rgba(1,2,3,0.18)", borderColor: "#123456", borderSize: 1 },
  polygon: { color: "#123456" },
  circle: { color: "#123456" },
  text: { color: "#334155", size: 14 },
};

function coordinatesOf(values: number[]) {
  return values.map((value, index) => ({ x: index * 50, y: 300 - value }));
}

function pointValues(values: number[]) {
  return values.map((value) => ({ value }));
}

describe("harmonic overlay readings", () => {
  beforeEach(async () => {
    vi.resetModules();
    klinecharts.registerOverlay.mockReset();
    const { registerHarmonicOverlay } = await import("./chart-harmonic-overlay");
    registerHarmonicOverlay();
  });

  const definition = () =>
    klinecharts.registerOverlay.mock.calls.map(([call]) => call).find((call) => call.name === "prophexHarmonic")!;

  it("labels the five vertices, the four legs, and the family verdict when complete", () => {
    const figures = definition().createPointFigures({
      bounding: { width: 400, height: 300 },
      coordinates: coordinatesOf(GARTLEY_VALUES),
      overlay: { styles: STYLES, points: pointValues(GARTLEY_VALUES), currentStep: -1 },
    });
    const texts = figures
      .filter((figure: { type: string }) => figure.type === "text")
      .map((figure: { attrs: { text: string } }) => figure.attrs.text);

    for (const letter of ["X", "A", "B", "C", "D"]) expect(texts).toContain(letter);
    expect(texts).toContain("AB/XA 0.62");
    expect(texts).toContain("BC/AB 0.50");
    expect(texts).toContain("CD/BC 1.54");
    expect(texts).toContain("AD/XA 0.79");
    // 族判定：达标族写进画布，不是只存在于识别层。
    expect(texts.some((text: string) => text.startsWith("达标：Gartley"))).toBe(true);

    // AD 对角线是一条虚线（判据腿不在折线上）。
    const dashed = figures.find(
      (figure: { type: string; styles?: { style?: string } }) =>
        figure.type === "line" && figure.styles?.style === "dashed",
    );
    expect(dashed).toBeTruthy();
  });

  it("projects the PRZ while D is being placed and labels it as a projection", () => {
    const placed = GARTLEY_VALUES.slice(0, 4);
    const figures = definition().createPointFigures({
      bounding: { width: 400, height: 300 },
      // 第 5 个坐标是跟着指针的悬停点（currentStep 5 = X/A/B/C 已落定）。
      coordinates: [...coordinatesOf(placed), { x: 220, y: 200 }],
      overlay: {
        styles: STYLES,
        points: [...pointValues(placed), { value: 118 }],
        currentStep: 5,
      },
    });

    const rects = figures.filter((figure: { type: string }) => figure.type === "rect");
    expect(rects).toHaveLength(1);
    expect(rects[0].attrs.x).toBe(150);
    const texts = figures
      .filter((figure: { type: string }) => figure.type === "text")
      .map((figure: { attrs: { text: string } }) => figure.attrs.text);
    // 投影必须自己声明是投影（AGENTS §2），并列出参与投影的族。
    expect(texts.some((text: string) => text.startsWith("PRZ（投影）· Gartley"))).toBe(true);
  });

  it("says the structure is not XABCD instead of staying silent", () => {
    // 否定也要出声。D 在 C 之上继续走（非交替）时，八个族都不适用——
    // 沉默会被读成功能坏了；画布要明说"无族判定"。
    const figures = definition().createPointFigures({
      bounding: { width: 400, height: 300 },
      coordinates: coordinatesOf([100, 160, 110, 135, 150]),
      overlay: { styles: STYLES, points: pointValues([100, 160, 110, 135, 150]), currentStep: -1 },
    });
    const texts = figures
      .filter((figure: { type: string }) => figure.type === "text")
      .map((figure: { attrs: { text: string } }) => figure.attrs.text);
    expect(texts.some((text: string) => text.includes("交替结构"))).toBe(true);
    expect(texts.some((text: string) => text.startsWith("达标"))).toBe(false);
  });

  it("projects nothing before C is placed or after the pattern is complete", () => {
    const placed = GARTLEY_VALUES.slice(0, 3);
    const early = definition().createPointFigures({
      bounding: { width: 400, height: 300 },
      coordinates: [...coordinatesOf(placed), { x: 180, y: 180 }],
      overlay: { styles: STYLES, points: [...pointValues(placed), { value: 140 }], currentStep: 4 },
    });
    expect(early.filter((figure: { type: string }) => figure.type === "rect")).toHaveLength(0);

    const complete = definition().createPointFigures({
      bounding: { width: 400, height: 300 },
      coordinates: coordinatesOf(GARTLEY_VALUES),
      overlay: { styles: STYLES, points: pointValues(GARTLEY_VALUES), currentStep: -1 },
    });
    expect(complete.filter((figure: { type: string }) => figure.type === "rect")).toHaveLength(0);
  });
});
