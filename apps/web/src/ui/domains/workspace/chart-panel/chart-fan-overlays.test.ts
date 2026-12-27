import { beforeEach, describe, expect, it, vi } from "vitest";

import { estimateTextWidth } from "./chart-overlay-figure";

const klinecharts = vi.hoisted(() => ({ registerOverlay: vi.fn() }));
vi.mock("klinecharts", () => klinecharts);

const STYLES = {
  line: { color: "#123456" },
  rect: { color: "#123456" },
  polygon: { color: "#123456" },
  circle: { color: "#123456" },
  text: { color: "#334155", size: 14 },
};

const BOUNDING = { width: 400, height: 400 };

function figuresOf(name: string, coordinates: Array<{ x: number; y: number }>) {
  const call = klinecharts.registerOverlay.mock.calls.map(([definition]) => definition).find((d) => d.name === name);
  return call.createPointFigures({ bounding: BOUNDING, coordinates, overlay: { styles: STYLES } });
}

describe("fan overlays", () => {
  beforeEach(async () => {
    vi.resetModules();
    klinecharts.registerOverlay.mockReset();
    const { registerFanOverlays } = await import("./chart-fan-overlays");
    registerFanOverlays();
  });

  it("clips all 18 gann fan rays across right, top, and bottom viewport edges", () => {
    const figures = figuresOf("prophexGannFan", [
      { x: 0, y: 200 },
      { x: 200, y: 150 },
    ]);
    const lines = figures.filter((figure: { type: string }) => figure.type === "line");
    const labels = figures
      .filter((figure: { type: string }) => figure.type === "text")
      .map((figure: { attrs: { text: string } }) => figure.attrs.text);

    expect(lines).toHaveLength(18);
    expect(labels).toContain("1×1");
    expect(labels).toContain("8×1");
    const unit = lines.find(
      (line: { attrs: { coordinates: Array<{ x: number; y: number }> } }) =>
        line.attrs.coordinates[1]?.x === BOUNDING.width && line.attrs.coordinates[1]?.y === 100,
    );
    expect(unit, "1×1（朝尺度点那侧）右端应落在 (400, 100)").toBeTruthy();
  });

  it("clips rays cleanly when origin has scrolled left of the viewport and rejects reversed scale", () => {
    const scrolledLeft = figuresOf("prophexFibonacciFan", [
      { x: -100, y: 200 },
      { x: 100, y: 100 },
    ]);
    const lines = scrolledLeft.filter((figure: { type: string }) => figure.type === "line");
    expect(lines).toHaveLength(6);
    for (const line of lines) {
      expect(line.attrs.coordinates[0].x).toBeGreaterThanOrEqual(0);
    }

    const reversed = figuresOf("prophexFibonacciFan", [
      { x: 200, y: 200 },
      { x: 100, y: 100 },
    ]);
    expect(reversed).toEqual([]);
  });

  it("draws nothing when the scale point has not been pulled apart horizontally", () => {
    const figures = figuresOf("prophexGannFan", [
      { x: 100, y: 200 },
      { x: 100, y: 150 },
    ]);
    expect(figures).toEqual([]);
  });

  it("draws the fibonacci fan one-sided with level labels", () => {
    const figures = figuresOf("prophexFibonacciFan", [
      { x: 0, y: 200 },
      { x: 200, y: 100 },
    ]);
    const lines = figures.filter((figure: { type: string }) => figure.type === "line");
    const labels = figures
      .filter((figure: { type: string }) => figure.type === "text")
      .map((figure: { attrs: { text: string } }) => figure.attrs.text);

    // 六档全部落在屏内；扇形只往趋势一侧（没有镜像组）。
    expect(lines).toHaveLength(6);
    expect(labels).toContain("100.0%");
    expect(labels).toContain("23.6%");
    // 100% 那条就是趋势线本身：过趋势点 (200, 100)。
    const trend = lines.find(
      (line: { attrs: { coordinates: Array<{ x: number; y: number }> } }) => line.attrs.coordinates[1]?.y === 0,
    );
    // 斜率 -0.5：x=200 处 y = 200 - 0.5×200 = 100 = 趋势点。
    expect(trend).toBeTruthy();
  });

  it("right-aligns ray labels inside the canvas so wide labels are not clipped", () => {
    // 标签按估宽右对齐收进画布——"100.0%"这类宽标签写死 `width - 34` 会被裁角。
    const figures = figuresOf("prophexFibonacciFan", [
      { x: 0, y: 200 },
      { x: 200, y: 100 },
    ]);
    const texts = figures.filter(
      (figure: { type: string; attrs?: { text?: string; x?: number } }) => figure.type === "text",
    ) as Array<{ attrs: { text: string; x: number } }>;
    expect(texts.length).toBeGreaterThan(0);
    for (const figure of texts) {
      const width = estimateTextWidth(figure.attrs.text, 14);
      expect(figure.attrs.x).toBeGreaterThanOrEqual(4);
      expect(figure.attrs.x + width).toBeLessThanOrEqual(BOUNDING.width);
    }
  });
});
