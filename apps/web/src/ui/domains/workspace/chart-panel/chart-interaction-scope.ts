import type { RefObject } from "react";

/**
 * 目标是否是可编辑控件（或真对话框内）——键盘处理要让它过去。
 *
 * 这里只留这一个判定：工作台**不做键盘快捷键**（用户决定），
 * 唯一保留的键盘路径是"取消当前模式"的 Esc（对话框惯例，也是绘图/重定位唯一的退出键），
 * 它的作用域判定在 `ChartPanel` 里单独写——不能再要求"事件目标落在面板内"，
 * 否则点过画布（焦点在 body）之后 Esc 会静默失效。
 */
export function isEditableChartTarget(target: EventTarget | null) {
  return (
    target instanceof Element &&
    (target.matches("input, textarea, select") ||
      (target instanceof HTMLElement && target.isContentEditable) ||
      Boolean(target.closest?.('[role="dialog"]')))
  );
}

/**
 * 挂在 `ChartPanelView` 里那两块浮层（指标面板、反馈队列）各自的根：
 * `data-chart-popover` 是它们共用的那一个记号。
 */
export const CHART_POPOVER_MARKER = "data-chart-popover";

/** 记号的查询式。属性名在浮层的 JSX 里是字面量写的——两边对不上由测试当场红。 */
const CHART_POPOVER_SELECTOR = `[${CHART_POPOVER_MARKER}]`;

/**
 * 这块图表面板里此刻有没有开着的浮层——有，Escape 就归它，
 * 图表级"取消当前模式"要让开，否则一次按键既关掉浮层又取消在途的绘图。
 *
 * 查 DOM 而不是查事件目标的祖先：浮层没有"打开即聚焦"的约定，焦点常留在触发胶囊上，
 * 按 target 找就会漏掉。记号写在浮层的根元素上（`ChartIndicatorMenu` / `ChartFeedbackLayer` 的队列）。
 */
export function hasOpenChartPopover(containerRef: RefObject<HTMLDivElement | null>) {
  const panel = containerRef.current?.closest(".chart-panel");
  if (!panel) return false;
  return Array.from(panel.querySelectorAll(CHART_POPOVER_SELECTOR)).some(
    (node) => !node.closest('[data-state="closed"]'),
  );
}

/** 容器是否仍挂载在图表区（Esc 取消只在自己这一块在场时才动作）。 */
export function isChartPanelMounted(containerRef: RefObject<HTMLDivElement | null>) {
  return Boolean(containerRef.current?.closest(".chart-panel"));
}
