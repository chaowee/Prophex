import type { Chart } from "klinecharts";
import { keyFact, type MessageFact } from "@/ui/lib/gateway-client";
import { useCallback, useEffect, useRef, useState, type MutableRefObject, type PointerEvent } from "react";

import { hasRequiredAnchors, isAssetVisible } from "./chart-panel-runtime";
import { selectedAssetIdsForBox } from "./chart-selection";
import type { ChartAsset, ParsedChartPoint } from "./chart-types";

export type SelectionBoxState = {
  startX: number;
  startY: number;
  endX: number;
  endY: number;
  additive: boolean;
};

type Options = {
  chartRef: MutableRefObject<Chart | null>;
  /** 「隐藏图层」期间不该还能被框选到（否则"看不见却选中"自相矛盾）。 */
  layersHidden: boolean;
  assets: ChartAsset[];
  points: ParsedChartPoint[];
  selectedAssetIds: Set<string>;
  onComplete?: () => void;
  setNotice: (notice: MessageFact | null) => void;
  updateSelection: (next: Set<string>) => void;
  timeframe: string;
};

export function useBoxSelection({
  chartRef,
  layersHidden,
  assets,
  points,
  selectedAssetIds,
  onComplete,
  setNotice,
  updateSelection,
  timeframe,
}: Options) {
  const [selectionBox, setSelectionBox] = useState<SelectionBoxState | null>(null);
  // 拖拽期间每次 pointermove 都 setState 会让整张 ChartPanel 跟着重渲染；指针事件的频率
  // 可以远高于屏幕刷新率。把"最新指针位置"先记进 ref，按 rAF 每帧最多提交一次。
  // 这里不缩短任何时间常数，只是把同一帧内的多次更新合并成一次渲染。
  const pendingPointerRef = useRef<{ x: number; y: number } | null>(null);
  const selectionFrameRef = useRef<number | null>(null);
  const boundsRef = useRef<DOMRect | null>(null);

  const cancelPendingFrame = useCallback(() => {
    if (selectionFrameRef.current !== null) {
      window.cancelAnimationFrame(selectionFrameRef.current);
      selectionFrameRef.current = null;
    }
    pendingPointerRef.current = null;
  }, []);

  useEffect(() => cancelPendingFrame, [cancelPendingFrame]);

  const finish = useCallback(
    (completedBox?: SelectionBoxState) => {
      const box = completedBox ?? selectionBox;
      const chart = chartRef.current;
      if (!box) return;
      if (!chart) {
        setSelectionBox(null);
        setNotice(keyFact("当前图表不可用，未选中图层。"));
        onComplete?.();
        return;
      }
      const left = Math.min(box.startX, box.endX);
      const right = Math.max(box.startX, box.endX);
      const top = Math.min(box.startY, box.endY);
      const bottom = Math.max(box.startY, box.endY);
      if (right - left < 4 || bottom - top < 4) {
        setSelectionBox(null);
        onComplete?.();
        return;
      }
      // 判据与"画不画得出来"**同一套**（`use-chart-overlay-sync` 那份）：框选选中集合 = 屏幕上
      // 看得见的那些。从前这里还要求"至少一个锚点落在窗口时间里"，于是 1w 上画的趋势线切到 15m 之后
      // ——图形横穿屏幕却框不中；像素命中本来就由 `selectedAssetIdsForBox` 自己做
      // 坐标转换与越界剔除，那才是"在不在屏上"的正确判据。
      const visibleAssets = assets.filter(
        (object) =>
          !layersHidden && isAssetVisible(object, timeframe, points) && hasRequiredAnchors(object.kind, object.anchors),
      );
      const selected = selectedAssetIdsForBox(visibleAssets, { left, right, top, bottom }, chart);
      const next = new Set(box.additive ? selectedAssetIds : []);
      for (const id of selected) next.add(id);
      updateSelection(next);
      setNotice(
        selected.length ? keyFact("已选中 {count} 个图层。", { count: selected.length }) : keyFact("未选中图层。"),
      );
      setSelectionBox(null);
      onComplete?.();
    },
    [
      chartRef,
      layersHidden,
      assets,
      onComplete,
      points,
      selectedAssetIds,
      selectionBox,
      setNotice,
      updateSelection,
      timeframe,
    ],
  );

  const onPointerDown = useCallback(
    (event: PointerEvent<HTMLDivElement>) => {
      if (event.button !== 0 || (event.isPrimary === false && Boolean(event.pointerType))) return;
      event.preventDefault();
      event.currentTarget.setPointerCapture?.(event.pointerId);
      // 框选层是整块画布、拖拽期间不会移动：边界读一次就够，别在每个 pointermove 上重排。
      const bounds = event.currentTarget.getBoundingClientRect();
      boundsRef.current = bounds;
      cancelPendingFrame();
      setSelectionBox({
        startX: event.clientX - bounds.left,
        startY: event.clientY - bounds.top,
        endX: event.clientX - bounds.left,
        endY: event.clientY - bounds.top,
        additive: event.shiftKey,
      });
    },
    [cancelPendingFrame],
  );

  const onPointerMove = useCallback((event: PointerEvent<HTMLDivElement>) => {
    const bounds = boundsRef.current ?? event.currentTarget.getBoundingClientRect();
    pendingPointerRef.current = { x: event.clientX - bounds.left, y: event.clientY - bounds.top };
    if (selectionFrameRef.current !== null) return;
    selectionFrameRef.current = window.requestAnimationFrame(() => {
      selectionFrameRef.current = null;
      const point = pendingPointerRef.current;
      if (!point) return;
      setSelectionBox((current) =>
        current
          ? {
              ...current,
              endX: point.x,
              endY: point.y,
            }
          : null,
      );
    });
  }, []);

  const onPointerUp = useCallback(
    (event: PointerEvent<HTMLDivElement>) => {
      if (event.currentTarget.hasPointerCapture?.(event.pointerId))
        event.currentTarget.releasePointerCapture?.(event.pointerId);
      // 释放点以事件自身为准：最后一帧的 rAF 可能还没跑，不能拿尚未提交的 state 当终点。
      const bounds = boundsRef.current ?? event.currentTarget.getBoundingClientRect();
      cancelPendingFrame();
      const completedBox = selectionBox
        ? {
            ...selectionBox,
            endX: event.clientX - bounds.left,
            endY: event.clientY - bounds.top,
          }
        : undefined;
      finish(completedBox);
    },
    [cancelPendingFrame, finish, selectionBox],
  );

  return {
    onPointerCancel: (event: PointerEvent<HTMLDivElement>) => {
      if (event.currentTarget.hasPointerCapture?.(event.pointerId))
        event.currentTarget.releasePointerCapture?.(event.pointerId);
      cancelPendingFrame();
      boundsRef.current = null;
      setSelectionBox(null);
      onComplete?.();
      setNotice(keyFact("批量选择已取消。"));
    },
    onPointerDown,
    onPointerMove,
    onPointerUp,
    selectionBox,
    setSelectionBox,
  };
}
