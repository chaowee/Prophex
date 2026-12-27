import type { Chart } from "klinecharts";
import { useEffect, useRef, useState, type MutableRefObject } from "react";

import { tWarn } from "@/ui/lib/i18n/ui-language";

import { INDICATOR_CONFIG } from "./chart-panel-runtime";
import type { ChartIndicatorInstance } from "./chart-types";
import { resolveIndicatorPrecision } from "./indicator-param-schema";

function instanceSignature(instance: ChartIndicatorInstance, precision: number | undefined): string {
  return `${instance.type}:${instance.params.join(",")}:${precision ?? "auto"}:${instance.paneHeight ?? "default"}`;
}

/**
 * 指标实例向 KLineCharts 引擎的增删改同步与副图拖拽高度回写。
 *
 * `visible === false` 的暂隐指标从引擎卸下（彻底释放副图纵向空间），但保留在内存与偏好中；
 * 非价格序列副图动态同步 `resolveIndicatorPrecision`，避免低价币读数拍扁成 `0.0000`。
 */
export function useChartIndicatorSync({
  chartRef,
  chartVersion,
  instances,
  pricePrecision,
  onIndicatorPaneHeightChange,
}: {
  chartRef: MutableRefObject<Chart | null>;
  chartVersion: number;
  instances: ChartIndicatorInstance[];
  pricePrecision: number;
  onIndicatorPaneHeightChange?: (indicatorId: string, height: number) => void;
}): string | null {
  const indicatorRefs = useRef(new Map<string, string>());
  const indicatorPaneIdsRef = useRef(new Map<string, string>());
  const paneHeightCallbackRef = useRef(onIndicatorPaneHeightChange);
  paneHeightCallbackRef.current = onIndicatorPaneHeightChange;
  const [indicatorError, setIndicatorError] = useState<string | null>(null);

  useEffect(() => {
    const chart = chartRef.current;
    const refs = indicatorRefs.current;
    const paneIds = indicatorPaneIdsRef.current;
    refs.clear();
    paneIds.clear();
    if (!chart) return;
    let paneDragTimer: number | null = null;
    const syncPaneHeights = () => {
      if (paneDragTimer !== null) window.clearTimeout(paneDragTimer);
      paneDragTimer = window.setTimeout(() => {
        paneDragTimer = null;
        if (chartRef.current !== chart || typeof chart.getPaneOptions !== "function") return;
        for (const [indicatorId, paneId] of paneIds) {
          const pane = chart.getPaneOptions(paneId);
          const height = !Array.isArray(pane) ? pane?.height : undefined;
          if (typeof height === "number" && Number.isFinite(height)) {
            paneHeightCallbackRef.current?.(indicatorId, Math.min(240, Math.max(64, Math.round(height))));
          }
        }
      }, 220);
    };
    chart.subscribeAction("onPaneDrag", syncPaneHeights);
    return () => {
      if (paneDragTimer !== null) window.clearTimeout(paneDragTimer);
      chart.unsubscribeAction("onPaneDrag", syncPaneHeights);
      refs.clear();
      paneIds.clear();
    };
  }, [chartRef, chartVersion]);

  useEffect(() => {
    const chart = chartRef.current;
    if (!chart) return;
    const refs = indicatorRefs.current;
    const paneIds = indicatorPaneIdsRef.current;
    const activeInstances = instances.filter((instance) => instance.visible !== false);
    const requested = new Map(activeInstances.map((instance) => [instance.id, instance]));
    for (const [id, signature] of refs) {
      const next = requested.get(id);
      if (!next) {
        chart.removeIndicator({ id });
        refs.delete(id);
        paneIds.delete(id);
      } else {
        const precision = resolveIndicatorPrecision(next.type, pricePrecision);
        const nextSignature = instanceSignature(next, precision);
        if (signature !== nextSignature) {
          chart.overrideIndicator({
            id,
            name: INDICATOR_CONFIG[next.type].name,
            calcParams: next.params,
            ...(precision !== undefined ? { precision } : {}),
          });
          const paneId = paneIds.get(id);
          if (paneId && next.paneHeight && typeof chart.setPaneOptions === "function") {
            chart.setPaneOptions({ id: paneId, height: next.paneHeight });
          }
          refs.set(id, nextSignature);
        }
      }
    }
    let hasFailure = false;
    for (const instance of activeInstances) {
      if (refs.has(instance.id)) continue;
      const config = INDICATOR_CONFIG[instance.type];
      const precision = resolveIndicatorPrecision(instance.type, pricePrecision);
      const options = {
        id: instance.id,
        name: config.name,
        calcParams: instance.params,
        ...(precision !== undefined ? { precision } : {}),
        ...(config.paneId ? { paneId: config.paneId } : {}),
      };
      const created = chart.createIndicator(options, config.isStack);
      if (created) {
        refs.set(instance.id, instanceSignature(instance, precision));
        if (!config.isStack && typeof created === "string") {
          paneIds.set(instance.id, created);
          if (instance.paneHeight && typeof chart.setPaneOptions === "function") {
            chart.setPaneOptions({ id: created, height: instance.paneHeight });
          }
        }
      } else {
        hasFailure = true;
      }
    }
    setIndicatorError(hasFailure ? tWarn("指标加载失败，将在重建图表或调整指标后重试。") : null);
  }, [chartRef, chartVersion, instances, pricePrecision]);

  return indicatorError;
}
