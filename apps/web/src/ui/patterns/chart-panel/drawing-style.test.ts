import { describe, expect, it } from "vitest";

import {
  resolveDrawingStyle,
  toKlineOverlayStyles,
  toReadonlyOverlayStyles,
  toSuggestionOverlayStyles,
  withOpacity,
} from "./drawing-style";
import { rawDesignTokens } from "@/ui/tokens/raw";

describe("drawing style adapter", () => {
  it("maps the flat preference shape to KLineCharts styles", () => {
    expect(toKlineOverlayStyles({ color: "#2563eb", lineType: "dashed", opacity: 0.5 })).toMatchObject({
      line: { color: "rgba(37, 99, 235, 0.5)", size: 1, style: "dashed", dashedValue: [6, 4] },
      rect: {
        style: "stroke_fill",
        color: "rgba(37, 99, 235, 0.09)",
        borderColor: "rgba(37, 99, 235, 0.5)",
        borderSize: 1,
        borderStyle: "dashed",
      },
      polygon: { style: "stroke_fill", color: "rgba(37, 99, 235, 0.5)", borderColor: "rgba(37, 99, 235, 0.5)" },
    });
    // 标签：无底、无边、统一深灰——白药丸那一版已退役。整对象断言，
    // 谁把背景/边框加回来这里就会红。
    expect(toKlineOverlayStyles({ color: "#2563eb", lineType: "dashed", opacity: 0.5 }).text).toEqual({
      style: "fill",
      color: rawDesignTokens.color.chart.label,
      size: 14,
      family: rawDesignTokens.font.family.sans,
      weight: 600,
      backgroundColor: "transparent",
      borderColor: "transparent",
      borderSize: 0,
      borderRadius: 0,
      paddingLeft: 0,
      paddingRight: 0,
      paddingTop: 0,
      paddingBottom: 0,
    });
  });

  it("uses a solid border for area tools unless the preset explicitly requests dashes", () => {
    expect(toKlineOverlayStyles({ color: "#000000" })).toMatchObject({
      rect: { borderStyle: "solid" },
      polygon: { borderStyle: "solid" },
    });
  });

  it("ignores the retired nested preference shape instead of guessing its intent", () => {
    expect(resolveDrawingStyle({ line: { color: "#ff0000", style: "dashed", width: 4 }, text: { size: 20 } })).toEqual({
      color: "rgba(37, 99, 235, 1)",
      fillColor: "rgba(37, 99, 235, 0.18)",
      lineStyle: "solid",
    });
  });

  it("leaves non-hex report suggestion colors intact", () => {
    expect(withOpacity("rgba(1, 2, 3, 0.7)", 0.2)).toBe("rgba(1, 2, 3, 0.7)");
  });

  it("reads only the current lineType key", () => {
    // 工具栏那组「线型」按钮写的就是 `lineType`；早先的 `lineStyle` 不再认。
    expect(resolveDrawingStyle({ color: "#7c3aed", lineStyle: "dashed" })).toMatchObject({
      color: "rgba(124, 58, 237, 1)",
      lineStyle: "solid",
    });
    expect(toKlineOverlayStyles({ color: "#7c3aed", lineType: "dashed" }).line).toMatchObject({
      style: "dashed",
      dashedValue: [6, 4],
    });
  });

  it("ignores the legacy report `alpha` key instead of folding it into opacity", () => {
    // 有意不把 alpha 当 opacity 用：渲染端的填充固定是 opacity×0.18，本来就约等于它想表达的
    // 16% 填充；折成 opacity 会让观察区变成 0.03 的填充，几乎看不见——比不改更糟。
    expect(resolveDrawingStyle({ color: "#4f8cff", alpha: 0.16 }).color).toBe("rgba(79, 140, 255, 1)");
  });

  it("keeps text figures background-free with tokenised ink", () => {
    // 标签没有表面可谈：断言它无底无边、墨色来自令牌（不跟线色）。
    const text = toKlineOverlayStyles({ color: "#2563eb" }).text;
    expect(text).toMatchObject({
      color: rawDesignTokens.color.chart.label,
      // 画布上的字必须跟界面同一张脸：这一支此前写死过 `system-ui…'Segoe UI'`，
      // 于是画布上的拉丁是 Segoe UI、界面上的拉丁是雅黑。断言它读的是令牌。
      family: rawDesignTokens.font.family.sans,
    });
    expect(text).not.toHaveProperty("backgroundColor", "rgba(255, 255, 255, 0.96)");
  });

  it("suppresses the library's blue label default through the three-layer merge", () => {
    // 教训与防复发：klinecharts 画 figure 前做三层合并（图表默认 ← overlay.styles ←
    // figure.styles），而库默认的文字就是**蓝底白字**（`getDefaultOverlayStyle().text`）。
    // 只"删键"的那一版在这里漏了蓝底——上一条 not.toHaveProperty 断言只看我们自己的
    // 记录，看不见合并结果。这条按库的真实合并形状（`OverlayView.drawFigures` 的
    // `{...defaultStyles[type], ...overlay.styles?.[type], ...styles}`）模拟合并，
    // 键只要缺席一次，蓝底就会在这里红出来。
    const libraryDefaultText = {
      style: "fill",
      color: "#FFFFFF",
      size: 12,
      family: "Helvetica Neue",
      weight: "normal",
      borderStyle: "solid",
      borderDashedValue: [2, 2],
      borderSize: 1,
      borderRadius: 2,
      borderColor: "#1677FF",
      paddingLeft: 4,
      paddingRight: 4,
      paddingTop: 4,
      paddingBottom: 4,
      backgroundColor: "#1677FF",
    };
    const merged = {
      ...libraryDefaultText,
      ...(toKlineOverlayStyles({ color: "#2563eb" }).text as Record<string, unknown>),
    };
    expect(merged.backgroundColor).toBe("transparent");
    expect(merged.color).toBe(rawDesignTokens.color.chart.label);
    expect(merged.borderSize).toBe(0);
  });

  it("suppresses the library's blue point handle defaults through the merge", () => {
    // 同一条合并定律的另一半：库默认 point 的激活/悬停色是它的蓝——
    // 选中图层时手柄会整体变蓝。激活键必须也由我们给出，才算堵完。
    const libraryDefaultPoint = {
      color: "#1677FF",
      borderColor: "rgba(22, 119, 255, 0.35)",
      borderSize: 1,
      radius: 5,
      activeColor: "#1677FF",
      activeBorderColor: "rgba(22, 119, 255, 0.35)",
      activeBorderSize: 3,
      activeRadius: 5,
    };
    const merged = {
      ...libraryDefaultPoint,
      ...(toKlineOverlayStyles({ color: "#2563eb" }).point as Record<string, unknown>),
    };
    expect(merged.color).toBe(rawDesignTokens.color.chart.pointFill);
    expect(merged.activeColor).toBe(rawDesignTokens.color.chart.pointFill);
    expect(merged.activeBorderColor).toBe("rgba(37, 99, 235, 1)");
    expect(merged.activeRadius).toBe(6);
  });

  it("reads the anchor handle fill from the pointFill token", () => {
    // 手柄白填充走令牌，边随线色。
    expect(toKlineOverlayStyles({ color: "#2563eb" }).point).toMatchObject({
      color: rawDesignTokens.color.chart.pointFill,
      borderColor: "rgba(37, 99, 235, 1)",
    });
  });

  it("renders a report suggestion with the same appearance as a hand-drawn line", () => {
    // 收缩了 "虚线/低饱和 vs 实线"：建议与自绘同形，区分改由来源标签与
    // 处理状态承担。这条钉的是**同形**本身——它的样式逐字等于自绘那一套。
    const suggestion = { color: "#7c3aed" };
    expect(toSuggestionOverlayStyles(suggestion)).toEqual(toKlineOverlayStyles(suggestion));
    expect(toSuggestionOverlayStyles(suggestion).line).toMatchObject({
      color: "rgba(124, 58, 237, 1)",
      style: "solid",
    });
  });

  it("keeps the objective level mark subdued and dashed", () => {
    // 位标记与建议**刻意分开**：位标记说的是"这是一条客观读数"，与"报告里的一个价位"不是同一件事。
    const styles = toReadonlyOverlayStyles({});
    expect(styles.line).toMatchObject({
      color: rawDesignTokens.color.chart.flat,
      size: 1.5,
      style: "dashed",
      dashedValue: [6, 4],
    });
    // 手柄点与自己的线同色。
    expect(styles.point).toMatchObject({ borderColor: rawDesignTokens.color.chart.flat });
    // 文字块走令牌而不是写死色；底保留，边随 去掉。
    expect(styles.text).toMatchObject({
      color: rawDesignTokens.color.chart.label,
      backgroundColor: rawDesignTokens.color.chart.labelBackground,
      borderSize: 0,
    });
  });

  it("does not let a level mark inherit the suggestible line color", () => {
    // 位标记不带样式，但万一有人传了颜色进来，也不该让它变成彩色。
    const styles = toReadonlyOverlayStyles({ color: "#dc2626" });
    expect(styles.line).toMatchObject({ color: rawDesignTokens.color.chart.flat });
  });
});
