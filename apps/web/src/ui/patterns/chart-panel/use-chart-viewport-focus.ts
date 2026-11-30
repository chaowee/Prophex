import type { Chart } from "klinecharts";
import { useEffect, useRef, type MutableRefObject } from "react";

import { writeLayersHidden } from "./chart-layers-hidden";
import type { ChartAsset, ChartViewportFocusRequest, ParsedChartPoint } from "./chart-types";

interface UseChartViewportFocusOptions {
  chartRef: MutableRefObject<Chart | null>;
  parsedData: ParsedChartPoint[];
  viewportFocusRequest: ChartViewportFocusRequest | null;
  assets: ChartAsset[];
  layersHidden: boolean;
  onUpdateAsset?: (asset: ChartAsset) => void;
  updateSelection: (next: Set<string>) => void;
}

/**
 * 智能视口寻址：目标时间区间已落在当前可视窗口内时原地保持不动，避免扫描列表点选时画面无谓晃动；
 * 仅在结构超出可视边界时平滑滚动至区间中点，并在携带 `assetId` 时唤醒并选中对应画布图层。
 */
export function useChartViewportFocus({
  chartRef,
  parsedData,
  viewportFocusRequest,
  assets,
  layersHidden,
  onUpdateAsset,
  updateSelection,
}: UseChartViewportFocusOptions): void {
  const handledTokenRef = useRef(0);

  useEffect(() => {
    if (!viewportFocusRequest || viewportFocusRequest.token === handledTokenRef.current) return;
    handledTokenRef.current = viewportFocusRequest.token;

    const { startMs, endMs, assetId } = viewportFocusRequest;
    if (assetId) {
      if (layersHidden) writeLayersHidden(false);
      const matched = assets.find((item) => item.asset_id === assetId);
      if (matched && matched.style.hidden === true) {
        onUpdateAsset?.({ ...matched, style: { ...matched.style, hidden: false } });
      }
      updateSelection(new Set([assetId]));
    }

    const chart = chartRef.current;
    if (!chart || parsedData.length === 0 || !Number.isFinite(startMs) || !Number.isFinite(endMs)) return;

    const minMs = Math.min(startMs, endMs);
    const maxMs = Math.max(startMs, endMs);
    if (typeof chart.getVisibleRange === "function") {
      const range = chart.getVisibleRange();
      const fromIdx = Math.max(0, Math.min(parsedData.length - 1, range.from));
      const toIdx = Math.max(0, Math.min(parsedData.length - 1, range.to - 1));
      const visStart = parsedData[fromIdx]?.time;
      const visEnd = parsedData[toIdx]?.time;
      if (
        visStart !== undefined &&
        visEnd !== undefined &&
        visEnd >= visStart &&
        minMs >= visStart &&
        maxMs <= visEnd
      ) {
        return;
      }
    }

    if (typeof chart.scrollToTimestamp === "function") {
      const centerMs = Math.round((minMs + maxMs) / 2);
      chart.scrollToTimestamp(centerMs, 180);
    }
  }, [assets, chartRef, layersHidden, onUpdateAsset, parsedData, updateSelection, viewportFocusRequest]);
}
