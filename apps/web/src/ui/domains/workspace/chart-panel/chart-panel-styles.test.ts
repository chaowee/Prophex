import { describe, expect, it } from "vitest";

import { rawDesignTokens } from "@/ui/tokens/raw";

import { CANDLE_TEXT_STYLES, CHART_AXIS_STYLES, INDICATOR_TEXT_STYLES } from "./chart-panel-styles";

const family = rawDesignTokens.font.family.sans;

describe("chart text font family", () => {
  it("uses the bundled UI font for every canvas text group", () => {
    expect(CANDLE_TEXT_STYLES.tooltip.title.family).toBe(family);
    expect(CANDLE_TEXT_STYLES.tooltip.legend.family).toBe(family);
    expect(CANDLE_TEXT_STYLES.priceMark.high.textFamily).toBe(family);
    expect(CANDLE_TEXT_STYLES.priceMark.low.textFamily).toBe(family);
    expect(CANDLE_TEXT_STYLES.priceMark.last.text.family).toBe(family);
    expect(INDICATOR_TEXT_STYLES.tooltip.title.family).toBe(family);
    expect(INDICATOR_TEXT_STYLES.tooltip.legend.family).toBe(family);
    expect(INDICATOR_TEXT_STYLES.lastValueMark.text.family).toBe(family);
    expect(CHART_AXIS_STYLES.xAxis.tickText.family).toBe(family);
    expect(CHART_AXIS_STYLES.yAxis.tickText.family).toBe(family);
    expect(CHART_AXIS_STYLES.crosshair.horizontal.text.family).toBe(family);
    expect(CHART_AXIS_STYLES.crosshair.vertical.text.family).toBe(family);
    expect(CHART_AXIS_STYLES.overlay.text.family).toBe(family);
  });

  it("keeps the bundled Geist/Noto stack in the token source", () => {
    expect(family).toContain("Geist Variable");
    expect(family).toContain("Noto Sans SC Variable");
    expect(rawDesignTokens.font.family.mono).toContain("Geist Mono Variable");
  });
});
