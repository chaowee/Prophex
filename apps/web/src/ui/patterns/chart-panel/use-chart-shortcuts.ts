import { useEffect } from "react";
import type { RefObject } from "react";

import type { ChartTool } from "./chart-panel-view-types";
import { hasOpenChartPopover, isChartPanelMounted, isEditableChartTarget } from "./chart-interaction-scope";

/** 图表聚焦时的工具热键。没有列出的小工具仍可用鼠标/工具轨。 */
export const CHART_TOOL_SHORTCUTS: Readonly<Record<string, ChartTool>> = {
  h: "horizontal_line",
  t: "trend_line",
  r: "rectangle",
  f: "fibonacci_retracement",
  m: "measure",
  x: "text",
};

interface ChartShortcutsOptions {
  isActive: boolean;
  containerRef: RefObject<HTMLDivElement | null>;
  selectedCount: number;
  onDeleteSelected: () => void;
  onUndo?: () => void;
  onRedo?: () => void;
  activateTool: (tool: ChartTool, discardPending: boolean) => void;
}

function dialogIsOpen(): boolean {
  return document.querySelector('[role="dialog"][aria-modal="true"]') !== null;
}

/**
 * 画布键盘操作：只在**图表容器自己拿到焦点**时生效。
 *
 * 早先只有 Escape 一条全局路径；Delete/撤销/工具热键如果也挂全局，用户在侧栏选中一行
 * 再按 Delete 就会删掉画布图层。这里把作用域限定在焦点落在画布内，输入框、浮层与模态
 * 都不触发。
 */
export function useChartShortcuts(options: ChartShortcutsOptions) {
  const { isActive, containerRef, selectedCount, onDeleteSelected, onUndo, onRedo, activateTool } = options;

  useEffect(() => {
    const onKeyDown = (event: KeyboardEvent) => {
      if (!isActive || event.repeat) return;
      if (event.altKey) return;
      if (isEditableChartTarget(event.target)) return;
      if (dialogIsOpen()) return;
      if (!isChartPanelMounted(containerRef)) return;
      const container = containerRef.current;
      if (!container?.contains(document.activeElement)) return;
      if (hasOpenChartPopover(containerRef)) return;

      const key = event.key.toLowerCase();
      const command = event.ctrlKey || event.metaKey;
      if (command) {
        if (key === "z") {
          event.preventDefault();
          if (event.shiftKey) onRedo?.();
          else onUndo?.();
          return;
        }
        if (key === "y") {
          event.preventDefault();
          onRedo?.();
          return;
        }
        return;
      }

      if (event.key === "Delete" || event.key === "Backspace") {
        if (selectedCount === 0) return;
        event.preventDefault();
        onDeleteSelected();
        return;
      }

      const tool = CHART_TOOL_SHORTCUTS[key];
      if (!tool) return;
      event.preventDefault();
      activateTool(tool, false);
    };

    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [activateTool, containerRef, isActive, onDeleteSelected, onRedo, onUndo, selectedCount]);
}
