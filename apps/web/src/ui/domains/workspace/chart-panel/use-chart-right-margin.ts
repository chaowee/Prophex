import { useEffect, useRef, type MutableRefObject, type RefObject } from "react";
import type { Chart } from "klinecharts";

import { createBarSpaceSync } from "./chart-axis-scale";
import { createRightMarginSync } from "./chart-right-margin";

/**
 * 右侧留白与蜡烛缩放宽度的事件同步：拖动/缩放停稳后回报当前百分比与 `barSpace`。
 *
 * 订阅只跟着图表实例版本走；页面换标的、改周期不该重建这张订阅。
 */
export function useChartRightMargin({
  chartRef,
  chartVersion,
  percent,
  onChange,
  onBarSpaceChange,
}: {
  chartRef: RefObject<Chart | null>;
  chartVersion: number;
  percent: number;
  onChange?: (percent: number) => void;
  onBarSpaceChange?: (barSpace: number) => void;
}): MutableRefObject<number> {
  const percentRef = useRef(percent);
  percentRef.current = percent;
  const onChangeRef = useRef(onChange);
  onChangeRef.current = onChange;
  const onBarSpaceChangeRef = useRef(onBarSpaceChange);
  onBarSpaceChangeRef.current = onBarSpaceChange;

  useEffect(() => {
    const chart = chartRef.current;
    if (!chart) return;
    const sync = createRightMarginSync({
      getChart: () => chartRef.current,
      isDisposed: () => chartRef.current !== chart,
      onRightMarginChange: (next) => onChangeRef.current?.(next),
    });
    const barSpaceSync = createBarSpaceSync({
      getChart: () => chartRef.current,
      isDisposed: () => chartRef.current !== chart,
      onBarSpaceChange: (next) => onBarSpaceChangeRef.current?.(next),
    });
    const handleZoom = () => {
      sync.handle();
      barSpaceSync.handle();
    };
    chart.subscribeAction("onScroll", sync.handle);
    chart.subscribeAction("onZoom", handleZoom);
    return () => {
      chart.unsubscribeAction("onScroll", sync.handle);
      chart.unsubscribeAction("onZoom", handleZoom);
      sync.dispose();
      barSpaceSync.dispose();
    };
  }, [chartRef, chartVersion]);

  return percentRef;
}
