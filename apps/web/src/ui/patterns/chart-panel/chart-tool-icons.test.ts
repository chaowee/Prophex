import { describe, expect, it } from "vitest";

import { CHART_TOOL_LABELS } from "./chart-labels";
import { TOOL_ICONS } from "./chart-tool-rail";

/**
 * 工具图标的契约：一个工具一枚，谁也不与谁共用。
 *
 * 这条用例存在的理由就是它要防的那个回归——"共用图标"在门禁里没有任何别的信号：
 * 图标形状不进快照、不进 CSS，改回 `icon: IconRay` 两次也不会有任何一段红。
 */
describe("chart tool icons", () => {
  it("每个工具都有图标，且没有任何两个工具共用同一枚", () => {
    const labels = Object.keys(CHART_TOOL_LABELS).sort();
    const iconIds = Object.keys(TOOL_ICONS).sort();
    // 词表只有一份：新增一个 ChartAssetKind 而不给它图标，这里就红。
    expect(iconIds).toEqual(labels);
    expect(new Set(Object.values(TOOL_ICONS)).size).toBe(iconIds.length);
    for (const icon of Object.values(TOOL_ICONS)) {
      expect(typeof icon).toBe("function");
    }
  });
});
