import { describe, expect, it } from "vitest";

import { CHART_TOOL_LABELS } from "./chart-labels";
import { TOOL_ICONS, TOOL_RAIL, toolRailDrawerActive, toolRailFaceIcon } from "./chart-tool-rail";

/** 轨上（含抽屉内）能点到的全部工具，按轨序展平。 */
function toolRailToolIds() {
  return TOOL_RAIL.flatMap(({ entry }) => (entry.type === "tool" ? [entry.id] : [...entry.tools]));
}

/**
 * 工具轨版面的契约：轨是"工具与抽屉"的一张版面表，抽屉收纳同族工具。
 * 漏一件/多一件/重复登记，在词表侧与画布侧都不会红——只有这里能红。
 */
describe("tool rail layout", () => {
  it("展平后的工具集合与词表完全相等，且每件恰好出现一次", () => {
    const flat = toolRailToolIds();
    expect([...flat].sort()).toEqual(Object.keys(CHART_TOOL_LABELS).sort());
    expect(new Set(flat).size).toBe(flat.length);
  });

  it("抽屉成员都是真工具；无激活时面孔固定取组内第一件", () => {
    const drawers = TOOL_RAIL.flatMap(({ entry }) => (entry.type === "drawer" ? [entry] : []));
    // 斐波那契（回撤/扩展/扇形）与波浪（推动/修正）两只，少了哪只这里红。
    expect(drawers.map((drawer) => drawer.id).sort()).toEqual(["elliott", "fibonacci"]);
    for (const drawer of drawers) {
      expect(drawer.tools.length).toBeGreaterThan(0);
      for (const id of drawer.tools) {
        expect(id in CHART_TOOL_LABELS, `${id} 不是已登记的工具`).toBe(true);
      }
      expect(toolRailFaceIcon(drawer, null)).toBe(TOOL_ICONS[drawer.tools[0]!]);
      expect(toolRailDrawerActive(drawer, null)).toBe(false);
    }
  });

  it("组内工具激活时，面孔亮它、触发器记按压态；组外激活不影响", () => {
    // 激活的工具收在关着的抽屉里而轨上毫无表示，就是"选中了却看不出来"（AGENTS §2）。
    const elliott = TOOL_RAIL.flatMap(({ entry }) => (entry.type === "drawer" ? [entry] : [])).find(
      (drawer) => drawer.id === "elliott",
    )!;
    const impulse = elliott.tools[0]!;
    const correction = elliott.tools[1]!;
    expect(toolRailFaceIcon(elliott, impulse)).toBe(TOOL_ICONS[impulse!]);
    expect(toolRailDrawerActive(elliott, impulse)).toBe(true);
    expect(toolRailFaceIcon(elliott, correction)).toBe(TOOL_ICONS[correction!]);
    expect(toolRailDrawerActive(elliott, correction)).toBe(true);
    // 激活的是抽屉外的工具（或什么都没激活）：面孔回组内第一件、按压态消失。
    expect(toolRailFaceIcon(elliott, "harmonic")).toBe(TOOL_ICONS[elliott.tools[0]!]);
    expect(toolRailDrawerActive(elliott, "harmonic")).toBe(false);
  });

  it("每件工具的图标有且只有一处登记（轨上直接读这张表）", () => {
    for (const id of toolRailToolIds()) {
      expect(TOOL_ICONS[id], `${id} 缺图标`).toBeTruthy();
    }
  });
});
