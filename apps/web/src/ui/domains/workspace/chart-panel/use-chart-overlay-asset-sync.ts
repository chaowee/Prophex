import type { Chart, OverlayMode } from "klinecharts";
import { useEffect, type MutableRefObject } from "react";

import { hasRequiredAnchors, isAssetVisible, overlayValue } from "./chart-panel-runtime";
import type { ChartAsset } from "./chart-types";
import type { normalizeChartPoints } from "./chart-utils";
import type { OverlayGestures } from "./use-overlay-move";

type ChartPoints = ReturnType<typeof normalizeChartPoints>;

export function useChartOverlayAssetSync({
  chartRef,
  chartVersion,
  gestures,
  gestureVersion,
  layersHidden,
  magnetMode,
  assets,
  overlaySignaturesRef,
  parsedDataRef,
  windowKey,
  updateSelection,
  onAssetContextMenu,
  onOverlayInteract,
  timeframe,
}: {
  chartRef: MutableRefObject<Chart | null>;
  chartVersion: number;
  gestures: OverlayGestures;
  gestureVersion: number;
  layersHidden: boolean;
  magnetMode?: OverlayMode;
  assets: ChartAsset[];
  overlaySignaturesRef: MutableRefObject<Map<string, string>>;
  parsedDataRef: MutableRefObject<ChartPoints>;
  windowKey: string;
  updateSelection: (next: Set<string>) => void;
  onAssetContextMenu: (object: ChartAsset, anchor: { x: number; y: number }) => void;
  onOverlayInteract: () => void;
  timeframe: string;
}): void {
  useEffect(() => {
    const chart = chartRef.current;
    if (!chart) return;
    const data = parsedDataRef.current;

    // 没有 K 线时不渲染任何图层：锚点换不成坐标，图形（尤其是备注文字）会被丢到边上，
    // 加载期间就会看到一条悬空的报告文本。置空后下面既有的移除循环会自动清干净。
    // 「隐藏图层」也在这里收口：一键清场时全部图层一起收。
    const renderable =
      data.length > 0 && !layersHidden
        ? assets.filter((item) => isAssetVisible(item, timeframe, data) && hasRequiredAnchors(item.kind, item.anchors))
        : [];
    const nextIds = new Set(renderable.map((item) => item.asset_id));
    for (const id of overlaySignaturesRef.current.keys()) {
      if (!nextIds.has(id)) {
        chart.removeOverlay({ id });
        overlaySignaturesRef.current.delete(id);
      }
    }

    for (const object of renderable) {
      // 手势进行中的那一条：几何由 klinecharts 自己持有，模型里的锚点可能还是上一次落库的。
      // 这时 override 会把用户手上的线拽回去，并换掉回调闭包；拖动结束后 `gestureVersion`
      // 会再跑一次本 effect，把拖动期间到达的模型变化补上。
      if (gestures.pressedAssetIdRef.current === object.asset_id) continue;
      const signature = JSON.stringify([
        object.kind,
        object.anchors,
        object.style,
        object.note,
        magnetMode ?? "normal",
      ]);
      if (overlaySignaturesRef.current.get(object.asset_id) === signature) continue;

      const value = overlayValue(
        object,
        {
          onSelect: () => updateSelection(new Set([object.asset_id])),
          onPressStart: (overlay) => gestures.begin(object.asset_id, overlay),
          onMoving: (overlay) => gestures.move(object.asset_id, overlay),
          onMoveEnd: (overlay) => gestures.end(object.asset_id, overlay),
          onContextMenu: (anchor) => onAssetContextMenu(object, anchor),
          onInteract: onOverlayInteract,
        },
        magnetMode,
      );
      if (chart.getOverlays({ id: object.asset_id }).length) chart.overrideOverlay(value);
      else chart.createOverlay(value);
      overlaySignaturesRef.current.set(object.asset_id, signature);
    }
  }, [
    chartRef,
    chartVersion,
    gestures,
    gestureVersion,
    assets,
    overlaySignaturesRef,
    parsedDataRef,
    windowKey,
    updateSelection,
    onAssetContextMenu,
    onOverlayInteract,
    timeframe,
    layersHidden,
    magnetMode,
  ]);
}
