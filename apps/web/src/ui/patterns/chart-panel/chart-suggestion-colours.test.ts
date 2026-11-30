import { describe, expect, it } from "vitest";

import type { ReportChartSuggestion, ReportOverlayProjectionKind } from "./chart-types";
import { suggestionColour, suggestionFillColour, withSuggestionColour } from "./chart-suggestion-colours";

describe("suggestion colours come from tokens ", () => {
  it("maps every kind to a distinct token colour", () => {
    const kinds: ReportOverlayProjectionKind[] = ["observation_zone", "condition", "entry", "invalidation", "target"];
    const colours = kinds.map((kind) => suggestionColour(kind));

    for (const colour of colours) expect(colour).toMatch(/^#[0-9a-f]{6}$/i);
    expect(new Set(colours).size).toBe(kinds.length);
    // 两格填充与它们各自的边同色系（图形读的就是这两支）。
    expect(suggestionFillColour("target")).toContain("163, 74");
    expect(suggestionFillColour("invalidation")).toContain("220, 38");
  });

  it("injects the colour by kind without touching the rest of the style", () => {
    const styled = withSuggestionColour({ text: "站上再看", locked: true }, "condition");

    expect(styled).toEqual({ text: "站上再看", locked: true, color: suggestionColour("condition") });
  });

  it("keeps the suggestion's own style keys when previewing", () => {
    // 预览与方案框两条渲染路径共用同一张映射；`ReportChartSuggestion` 的 kind 直接可用。
    const suggestion = { kind: "target" } as ReportChartSuggestion;
    expect(withSuggestionColour({}, suggestion.kind)).toEqual({ color: suggestionColour("target") });
  });
});
