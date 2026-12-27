import type { Chart } from "klinecharts";
import { useEffect, useState, type MutableRefObject, type RefObject } from "react";

import type { ChartAsset } from "./chart-types";
import { anchorToPixel } from "./use-anchored-overlay-position";

export function useAssetToolbarAnchor({
  chartRef,
  chartVersion,
  containerRef,
  assets,
  selectedAssetIds,
}: {
  chartRef: MutableRefObject<Chart | null>;
  chartVersion: number;
  containerRef: RefObject<HTMLDivElement | null>;
  assets: ChartAsset[];
  selectedAssetIds: Set<string>;
}): { x: number; y: number } | null {
  const [assetToolbarAnchor, setAssetToolbarAnchor] = useState<{ x: number; y: number } | null>(null);

  useEffect(() => {
    const updateToolbarAnchor = () => {
      const object = assets.find((item) => selectedAssetIds.has(item.asset_id));
      setAssetToolbarAnchor(anchorToPixel(object?.anchors ?? [], chartRef.current));
    };
    updateToolbarAnchor();
    const chart = chartRef.current;
    if (chart && typeof chart.subscribeAction === "function") {
      chart.subscribeAction("onScroll", updateToolbarAnchor);
      chart.subscribeAction("onZoom", updateToolbarAnchor);
    }
    const node = containerRef.current;
    const observer = node && typeof ResizeObserver !== "undefined" ? new ResizeObserver(updateToolbarAnchor) : null;
    if (node) observer?.observe(node);
    window.addEventListener("resize", updateToolbarAnchor);
    return () => {
      if (chart && typeof chart.unsubscribeAction === "function") {
        chart.unsubscribeAction("onScroll", updateToolbarAnchor);
        chart.unsubscribeAction("onZoom", updateToolbarAnchor);
      }
      observer?.disconnect();
      window.removeEventListener("resize", updateToolbarAnchor);
    };
  }, [chartRef, chartVersion, containerRef, assets, selectedAssetIds]);

  return assetToolbarAnchor;
}
