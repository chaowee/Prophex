import { keyFact, type MessageFact } from "@/ui/lib/gateway-client";
import type { Chart } from "klinecharts";
import { useCallback, useEffect, useMemo, useState, type MutableRefObject, type RefObject } from "react";

import { LOCKED_DELETE_NOTICE } from "./chart-labels";
import { writeLayersHidden } from "./chart-layers-hidden";
import type { ChartAssetEditPatch } from "./chart-object-editor-modal";
import { formatAnchorPrice, toChartAssetDraft } from "./chart-panel-runtime";
import type { ChartAsset, ChartPanelProps } from "./chart-types";
import { parseTimeframeMs, timeframesAtOrBelow } from "./chart-utils";
import { anchorToPixel } from "./use-anchored-overlay-position";

type Options = {
  chartRef: MutableRefObject<Chart | null>;
  chartVersion: number;
  containerRef: RefObject<HTMLDivElement | null>;
  assets: ChartAsset[];
  selectedAssetIds: Set<string>;
  timeframe: string;
  pricePrecision?: number;
  layersHidden?: boolean;
  updateSelection: (next: Set<string>) => void;
  onCreateAsset?: ChartPanelProps["onCreateAsset"];
  onUpdateAsset?: ChartPanelProps["onUpdateAsset"];
  onDeleteAsset?: ChartPanelProps["onDeleteAsset"];
  onDeleteAssets?: ChartPanelProps["onDeleteAssets"];
  setNotice: (notice: MessageFact | null) => void;
};

export function useChartPanelAssetActions({
  chartRef,
  chartVersion,
  containerRef,
  assets,
  selectedAssetIds,
  timeframe,
  pricePrecision,
  layersHidden,
  updateSelection,
  onCreateAsset,
  onUpdateAsset,
  onDeleteAsset,
  onDeleteAssets,
  setNotice,
}: Options) {
  const [editorAssetId, setEditorAssetId] = useState<string | null>(null);
  const [assetToolbarAnchor, setAssetToolbarAnchor] = useState<{ x: number; y: number } | null>(null);

  const closeAssetEditor = useCallback(() => setEditorAssetId(null), []);

  const deleteSelectedAssets = useCallback(() => {
    const ids = [...selectedAssetIds];
    if (!ids.length) return;
    const idSet = new Set(ids);
    const unlockedCount = assets.filter((item) => idSet.has(item.asset_id) && item.style.locked !== true).length;
    onDeleteAssets?.(ids);
    updateSelection(new Set());
    if (unlockedCount > 0) {
      setNotice(keyFact("已移除图层"));
    }
  }, [assets, onDeleteAssets, selectedAssetIds, updateSelection, setNotice]);

  const selectedAsset = useMemo(
    () => assets.find((item) => selectedAssetIds.has(item.asset_id)) ?? null,
    [assets, selectedAssetIds],
  );

  const editorAsset = useMemo(
    () => assets.find((item) => item.asset_id === editorAssetId) ?? null,
    [editorAssetId, assets],
  );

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

  const duplicateSelectedAsset = useCallback(() => {
    if (!selectedAsset) return;
    const draft = toChartAssetDraft(selectedAsset);
    let shifted = 0;
    const offsetMs = parseTimeframeMs(timeframe) ?? 60_000;
    const anchors = draft.anchors.map((anchor) => {
      const nextAnchor = { ...anchor };
      if (anchor.time) {
        const parsed = Date.parse(anchor.time);
        if (Number.isFinite(parsed)) {
          shifted += 1;
          nextAnchor.time = new Date(parsed + offsetMs).toISOString();
        }
      }
      // 水平线仅靠价格定位，纯时间平移在视觉上 100% 重合：复制时向上微移 0.3% 让副本立即可见可拖。
      if (selectedAsset.kind === "horizontal_line" && anchor.price) {
        const numeric = Number(anchor.price);
        if (Number.isFinite(numeric) && numeric > 0) {
          shifted += 1;
          nextAnchor.price = formatAnchorPrice(numeric * 1.003, pricePrecision);
        }
      }
      return nextAnchor;
    });
    onCreateAsset?.({
      ...draft,
      style: { ...draft.style, locked: false, hidden: false },
      anchors,
    });
    setNotice(
      shifted === 0 && draft.anchors.length > 0
        ? keyFact("图层的时间读数解析不出来，副本与原图重叠放置，请自行拖动。")
        : keyFact("已复制图层"),
    );
  }, [onCreateAsset, pricePrecision, selectedAsset, setNotice, timeframe]);

  const toggleSelectedAssetLock = useCallback(() => {
    if (!selectedAsset) return;
    const locked = selectedAsset.style.locked === true;
    onUpdateAsset?.({ ...selectedAsset, style: { ...selectedAsset.style, locked: !locked } });
    setNotice(keyFact(locked ? "图层已解锁" : "图层已锁定"));
  }, [onUpdateAsset, selectedAsset, setNotice]);

  const toggleSelectedAssetTimeframeScope = useCallback(() => {
    if (!selectedAsset) return;
    if (selectedAsset.style.locked === true) {
      setNotice(keyFact("图层已锁定，请先解锁后编辑。"));
      return;
    }
    const restrict = selectedAsset.visibility_mode === "all";
    onUpdateAsset?.({
      ...selectedAsset,
      visibility_mode: restrict ? "timeframe_restricted" : "all",
      visibility_timeframes: restrict ? timeframesAtOrBelow(timeframe) : [],
    });
    setNotice(keyFact("图层已更新"));
  }, [onUpdateAsset, selectedAsset, setNotice, timeframe]);

  const deleteSelectedAsset = useCallback(() => {
    if (!selectedAsset) return;
    if (selectedAsset.style.locked === true) {
      setNotice(keyFact(LOCKED_DELETE_NOTICE));
      return;
    }
    onDeleteAsset?.(selectedAsset.asset_id);
    updateSelection(new Set());
    setNotice(keyFact("已移除图层"));
  }, [onDeleteAsset, selectedAsset, updateSelection, setNotice]);

  const clearCanvas = useCallback(() => {
    const ids = assets.map((object) => object.asset_id);
    if (!ids.length) return;
    const unlockedCount = assets.filter((object) => object.style.locked !== true).length;
    onDeleteAssets?.(ids);
    updateSelection(new Set());
    if (unlockedCount > 0) {
      setNotice(keyFact("已清空画布"));
    }
  }, [assets, onDeleteAssets, updateSelection, setNotice]);

  const openAssetEditor = useCallback(() => {
    if (!selectedAsset) return;
    if (selectedAsset.style.locked === true) {
      setNotice(keyFact("图层已锁定，请先解锁后编辑。"));
      return;
    }
    setEditorAssetId(selectedAsset.asset_id);
  }, [selectedAsset, setNotice]);

  const submitAssetEditor = useCallback(
    (patch: ChartAssetEditPatch) => {
      const target = editorAsset;
      if (!target) return;
      if (target.style.locked === true) {
        setEditorAssetId(null);
        setNotice(keyFact("图层已锁定，请先解锁后编辑。"));
        return;
      }
      const nextAnchors = patch.anchorPrices
        ? target.anchors.map((anchor, index) =>
            patch.anchorPrices![index] !== undefined ? { ...anchor, price: patch.anchorPrices![index]! } : anchor,
          )
        : target.anchors;
      onUpdateAsset?.({
        ...target,
        anchors: nextAnchors,
        note: patch.note?.trim() ? patch.note : null,
        style: { ...target.style, color: patch.color, lineType: patch.lineType },
        ...(patch.visibilityMode
          ? {
              visibility_mode: patch.visibilityMode,
              visibility_timeframes:
                patch.visibilityMode === "timeframe_restricted" ? (patch.visibilityTimeframes ?? []) : [],
            }
          : {}),
      });
      setEditorAssetId(null);
      setNotice(keyFact("图层已更新"));
    },
    [editorAsset, onUpdateAsset, setNotice],
  );

  const locateAsset = useCallback(
    (asset: ChartAsset) => {
      if (layersHidden) writeLayersHidden(false);
      if (asset.style.hidden === true) {
        onUpdateAsset?.({ ...asset, style: { ...asset.style, hidden: false } });
      }
      const firstTime = asset.anchors[0]?.time ? Date.parse(asset.anchors[0].time) : Number.NaN;
      if (Number.isFinite(firstTime) && typeof chartRef.current?.scrollToTimestamp === "function") {
        chartRef.current.scrollToTimestamp(firstTime, 160);
      }
      updateSelection(new Set([asset.asset_id]));
    },
    [chartRef, layersHidden, onUpdateAsset, updateSelection],
  );

  const toggleAssetHidden = useCallback(
    (asset: ChartAsset) => {
      const hidden = asset.style.hidden === true;
      onUpdateAsset?.({ ...asset, style: { ...asset.style, hidden: !hidden } });
    },
    [onUpdateAsset],
  );

  const toggleAssetLockByItem = useCallback(
    (asset: ChartAsset) => {
      const locked = asset.style.locked === true;
      onUpdateAsset?.({ ...asset, style: { ...asset.style, locked: !locked } });
      setNotice(keyFact(locked ? "图层已解锁" : "图层已锁定"));
    },
    [onUpdateAsset, setNotice],
  );

  const deleteAssetByItem = useCallback(
    (asset: ChartAsset) => {
      if (asset.style.locked === true) {
        setNotice(keyFact(LOCKED_DELETE_NOTICE));
        return;
      }
      onDeleteAsset?.(asset.asset_id);
      if (selectedAssetIds.has(asset.asset_id)) {
        const next = new Set(selectedAssetIds);
        next.delete(asset.asset_id);
        updateSelection(next);
      }
      setNotice(keyFact("已移除图层"));
    },
    [onDeleteAsset, selectedAssetIds, setNotice, updateSelection],
  );

  return {
    selectedAsset,
    assetToolbarAnchor,
    deleteSelectedAssets,
    duplicateSelectedAsset,
    toggleSelectedAssetLock,
    toggleSelectedAssetTimeframeScope,
    deleteSelectedAsset,
    clearCanvas,
    editorAsset,
    openAssetEditor,
    closeAssetEditor,
    submitAssetEditor,
    locateAsset,
    toggleAssetHidden,
    toggleAssetLockByItem,
    deleteAssetByItem,
  };
}
