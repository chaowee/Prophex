import type { OverlayFigure } from "klinecharts";

/**
 * 价位带：横跨整个图表宽度，价位由两个锚点的价格给出，**x 方向不读锚点**。
 * 报告观察区的两个锚点同时间、两个价位——时间只用来把对象锚在图上，不承担跨度语义。
 *
 * 单独成文件的理由与 `rail-linked-chart-layers.tsx` 同一条：`chart-overlay-definitions.ts`
 * 卡在 500 行预算上，这一族（画法 + 可见性规则）自成一段，拆出去比继续挤它干净。
 */

type Point = { x: number; y: number };
type Bounding = { width: number; height: number };
type BandStyles = { rect: Record<string, unknown>; line: Record<string, unknown> };

export function priceBandFigures(coordinates: Point[], styles: BandStyles, bounding?: Bounding): OverlayFigure[] {
  if (!bounding || coordinates.length < 2) return [];
  const [first, second] = coordinates;
  if (!first || !second) return [];
  const top = Math.min(first.y, second.y);
  const bottom = Math.max(first.y, second.y);
  const figures: OverlayFigure[] = [];
  const clippedTop = Math.max(top, 0);
  const clippedBottom = Math.min(bottom, bounding.height);
  // 可见性：价格轴上看不见（换算出的 y 落在绘图区之外）时不画这一侧；两侧都看不见就整条不画
  // ——画一条贴着边框的线会被读成"带子就在那儿"。填充按裁剪后的高度给。
  if (clippedBottom > clippedTop) {
    figures.push({
      type: "rect",
      attrs: { x: 0, y: clippedTop, width: bounding.width, height: clippedBottom - clippedTop },
      styles: styles.rect,
    });
  }
  for (const y of [top, bottom]) {
    if (y < 0 || y > bounding.height) continue;
    figures.push({
      type: "line",
      attrs: {
        coordinates: [
          { x: 0, y },
          { x: bounding.width, y },
        ],
      },
      styles: styles.line,
    });
  }
  return figures;
}
