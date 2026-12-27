import type { ComponentType } from "react";
import type { ReactNode } from "react";

/**
 * 13 枚自绘的绘图工具图标。
 *
 * **为什么自绘**：13 个工具在工具条上按错就是画错东西，近邻对（垂直线 / 平行通道、
 * 射线 / 箭头、斐波回撤 / 扩展、测量 / 盈亏比）必须各自可分辨；
 * 而"同族工具必须同形"要求的是同一套粗细与端点，不是复用同一张图。
 * **为什么仍不引第三方图标包**：这一套只走 `currentColor` 与既有描线基线（24 网格、圆头端点），
 * 因此不需要任何颜色令牌，也不会写进结构色预算。
 */

type ToolIconProps = {
  size?: number;
  strokeWidth?: number;
  className?: string;
};

/** 工具条按 `size` / `strokeWidth` 两个 prop 驱动这一族图标（与 lucide 的用法同形）。 */
export type ToolIconComponent = ComponentType<ToolIconProps>;

function ToolGlyph({ size = 16, strokeWidth = 1.7, className, children }: ToolIconProps & { children: ReactNode }) {
  return (
    <svg
      className={className}
      fill="none"
      height={size}
      stroke="currentColor"
      strokeLinecap="round"
      strokeLinejoin="round"
      strokeWidth={strokeWidth}
      viewBox="0 0 24 24"
      width={size}
      aria-hidden="true"
    >
      {children}
    </svg>
  );
}

/** 水平线：两端实心锚点，表示"钉在两个价位之间"的一条线。 */
export function IconHorizontalLine(props: ToolIconProps) {
  return (
    <ToolGlyph {...props}>
      <path d="M6 12h12" />
      <circle cx="4.4" cy="12" r="1.5" fill="currentColor" stroke="none" />
      <circle cx="19.6" cy="12" r="1.5" fill="currentColor" stroke="none" />
    </ToolGlyph>
  );
}

/** 垂直线：同样两端锚点，方向转 90°，与水平线成对但一眼可分。 */
export function IconVerticalLine(props: ToolIconProps) {
  return (
    <ToolGlyph {...props}>
      <path d="M12 6v12" />
      <circle cx="12" cy="4.4" r="1.5" fill="currentColor" stroke="none" />
      <circle cx="12" cy="19.6" r="1.5" fill="currentColor" stroke="none" />
    </ToolGlyph>
  );
}

/** 趋势线：一条**有始有终**的斜线段，两端各一个锚点。 */
export function IconTrendLine(props: ToolIconProps) {
  return (
    <ToolGlyph {...props}>
      <path d="M6.5 17.5 17.5 6.5" />
      <circle cx="4.9" cy="19.1" r="1.5" fill="currentColor" stroke="none" />
      <circle cx="19.1" cy="4.9" r="1.5" fill="currentColor" stroke="none" />
    </ToolGlyph>
  );
}

/** 射线：起点一个锚点，另一端是**箭头**（往那个方向无限延伸）。 */
export function IconRay(props: ToolIconProps) {
  return (
    <ToolGlyph {...props}>
      <path d="M7 17 16.5 7.5" />
      <path d="M12.6 6.8 17.6 6.8 17.6 11.8" />
      <circle cx="5.2" cy="18.8" r="1.5" fill="currentColor" stroke="none" />
    </ToolGlyph>
  );
}

/** 平行通道：两条平行斜边，中间一条虚线是通道的中线。 */
export function IconParallelChannel(props: ToolIconProps) {
  return (
    <ToolGlyph {...props}>
      <path d="M3.5 14 14 3.5" />
      <path d="M10 20.5 20.5 10" />
      <path d="M6.7 17.2 17.2 6.7" strokeDasharray="2 3" />
    </ToolGlyph>
  );
}

/** 锚定 VWAP：左侧定锚竖标与锚点，向右走出一条量价加权均价曲线及上下包络示意。 */
export function IconAnchoredVwap(props: ToolIconProps) {
  return (
    <ToolGlyph {...props}>
      <path d="M4.5 6.5v11" strokeDasharray="2 2.5" />
      <circle cx="4.5" cy="14.5" r="1.6" fill="currentColor" stroke="none" />
      <path d="M4.5 14.5c3.2-.2 5.4-4.2 8.8-4.6 2.8-.3 4.6-1.8 7.2-2.4" />
    </ToolGlyph>
  );
}

/** 矩形：四角框 + 右上角一个拖拽手柄，与"分格的盈亏比"区分开。 */
export function IconRectangle(props: ToolIconProps) {
  return (
    <ToolGlyph {...props}>
      <rect height="11.5" rx="1.2" width="16.5" x="3.8" y="8.5" />
      <circle cx="20.3" cy="3.7" r="1.5" fill="currentColor" stroke="none" />
      <path d="M20.3 5.2v3.3" />
    </ToolGlyph>
  );
}

/** 斐波回撤：上下两条边界，中间两条**不等分**的内线（0.382 / 0.618 那一族）。 */
export function IconFibRetracement(props: ToolIconProps) {
  return (
    <ToolGlyph {...props}>
      <path d="M3.6 4.6h16.8" />
      <path d="M3.6 10.4h11.4" />
      <path d="M3.6 13.6h11.4" />
      <path d="M3.6 19.4h16.8" />
      <circle cx="3.6" cy="4.6" r="1.4" fill="currentColor" stroke="none" />
    </ToolGlyph>
  );
}

/** 斐波扩展：三条基准线向右**射出箭头**——它在边界的另一侧继续走。 */
export function IconFibExtension(props: ToolIconProps) {
  return (
    <ToolGlyph {...props}>
      <path d="M3.6 5.5h9" />
      <path d="M3.6 12h11" />
      <path d="M3.6 18.5h9" />
      <path d="M15.5 12h4.9" />
      <path d="M17.6 9.6 20.9 12l-3.3 2.4" />
    </ToolGlyph>
  );
}

/** 文本：大写 T（顶横梁 + 竖干）。 */
export function IconText(props: ToolIconProps) {
  return (
    <ToolGlyph {...props}>
      <path d="M5.2 5.4h13.6" />
      <path d="M12 5.4v13.2" />
    </ToolGlyph>
  );
}

/** 箭头：一条**弧线**加末端箭头，与射线的直斜线不撞形。 */
export function IconArrow(props: ToolIconProps) {
  return (
    <ToolGlyph {...props}>
      <path d="M4.8 19.2c2.6.4 6.2-1.2 8.4-4.6" />
      <path d="M4.8 19.2c1.2-3.8 4-7.4 8.4-8.6" />
      <path d="M11.2 8.2 15.8 9.2 13.2 13.2" />
    </ToolGlyph>
  );
}

/** 标记：地图针（圆环 + 下尖），落点是**一个时刻**而不是一段区间。 */
export function IconMarker(props: ToolIconProps) {
  return (
    <ToolGlyph {...props}>
      <path d="M12 20.6c-3.6-4.6-5.2-7.4-5.2-9.8a5.2 5.2 0 0 1 10.4 0c0 2.4-1.6 5.2-5.2 9.8Z" />
      <circle cx="12" cy="10.4" r="1.6" fill="currentColor" stroke="none" />
    </ToolGlyph>
  );
}

/** 测量：一条尺寸线，两端垂直短刻度，**中间断开**（断开处放读数）。 */
export function IconMeasure(props: ToolIconProps) {
  return (
    <ToolGlyph {...props}>
      <path d="M4.2 15.9 8.8 13.5" />
      <path d="M15.2 10.1 19.8 7.7" />
      <path d="M6.4 11.4 2.6 18.6" />
      <path d="M21.4 5.4 17.6 12.6" />
    </ToolGlyph>
  );
}

/** 盈亏比：一格被入场线分成上下两格，左侧实心点就是入场价。 */
export function IconRiskReward(props: ToolIconProps) {
  return (
    <ToolGlyph {...props}>
      <rect height="16" rx="1.2" width="12" x="6" y="4" />
      <path d="M6 14.5h12" />
      <circle cx="6" cy="14.5" r="1.5" fill="currentColor" stroke="none" />
    </ToolGlyph>
  );
}

/** 谐波：X→A→B→C→D 五锚折线（W 形腿），五个实心锚点与两锚趋势线一眼可分。 */
export function IconHarmonic(props: ToolIconProps) {
  return (
    <ToolGlyph {...props}>
      <path d="M4.5 8 9 16 13.5 9 18 16.5 21 6.5" />
      <circle cx="4.5" cy="8" r="1.3" fill="currentColor" stroke="none" />
      <circle cx="9" cy="16" r="1.3" fill="currentColor" stroke="none" />
      <circle cx="13.5" cy="9" r="1.3" fill="currentColor" stroke="none" />
      <circle cx="18" cy="16.5" r="1.3" fill="currentColor" stroke="none" />
      <circle cx="21" cy="6.5" r="1.3" fill="currentColor" stroke="none" />
    </ToolGlyph>
  );
}

/** 形态轮廓：两条收拢的边界 + 四个锚点，表示三角/楔/旗的人工描摹。 */
export function IconPatternOutline(props: ToolIconProps) {
  return (
    <ToolGlyph {...props}>
      <path d="M4 18 20 8" />
      <path d="M4 6 20 16" />
      <circle cx="4" cy="18" r="1.3" fill="currentColor" stroke="none" />
      <circle cx="20" cy="8" r="1.3" fill="currentColor" stroke="none" />
      <circle cx="4" cy="6" r="1.3" fill="currentColor" stroke="none" />
      <circle cx="20" cy="16" r="1.3" fill="currentColor" stroke="none" />
    </ToolGlyph>
  );
}

/** 江恩角度线：原点一个锚点，向右展开上下一对射线（1×1 与 2×1 的示意）。 */
export function IconGannFan(props: ToolIconProps) {
  return (
    <ToolGlyph {...props}>
      <path d="M4.5 12h15" />
      <path d="M4.5 12 20 5.2" />
      <path d="M4.5 12 20 18.8" />
      <path d="M4.5 12 15 20.4" />
      <circle cx="4.5" cy="12" r="1.5" fill="currentColor" stroke="none" />
    </ToolGlyph>
  );
}

/** 斐波那契扇形：趋势线 + 从同一起点展开的两条浅射线，末端虚线弧示意分割档。 */
export function IconFibFan(props: ToolIconProps) {
  return (
    <ToolGlyph {...props}>
      <path d="M4.5 19 20 4.8" />
      <path d="M4.5 19 20 10.4" />
      <path d="M4.5 19 20 15.2" />
      <path d="M15.6 6.6c2.4 3 3.6 6.6 3.5 10.8" strokeDasharray="2 3" />
      <circle cx="4.5" cy="19" r="1.5" fill="currentColor" stroke="none" />
    </ToolGlyph>
  );
}

/** 艾略特推动浪：五波四段的之字折线（1–5），两推两调加收尾。 */
export function IconElliottImpulse(props: ToolIconProps) {
  return (
    <ToolGlyph {...props}>
      <path d="M3.5 15.5 8 7.5 12 14 16.5 5.5 20.5 12.5" />
      <circle cx="3.5" cy="15.5" r="1.3" fill="currentColor" stroke="none" />
      <circle cx="20.5" cy="12.5" r="1.3" fill="currentColor" stroke="none" />
    </ToolGlyph>
  );
}

/** 艾略特修正浪：A-B-C 三点两段折线（一个回头弯），与推动浪的五段不撞形。 */
export function IconElliottCorrection(props: ToolIconProps) {
  return (
    <ToolGlyph {...props}>
      <path d="M4.5 6.5 12 17.5 19.5 10.5" />
      <circle cx="4.5" cy="6.5" r="1.3" fill="currentColor" stroke="none" />
      <circle cx="12" cy="17.5" r="1.3" fill="currentColor" stroke="none" />
      <circle cx="19.5" cy="10.5" r="1.3" fill="currentColor" stroke="none" />
    </ToolGlyph>
  );
}
