import { useCallback, useEffect, useRef, useState } from "react";
import type { RefObject } from "react";

import type { ChartAsset } from "./chart-types";

type Options = {
  containerRef: RefObject<HTMLDivElement | null>;
  updateSelection: (next: Set<string>) => void;
  /** 当前选中：菜单的**前提**（见下面那个 effect）。 */
  selectedAssetIds: Set<string>;
};

export function useChartAssetContextMenu({ containerRef, updateSelection, selectedAssetIds }: Options) {
  const [assetMenuAnchor, setAssetMenuAnchor] = useState<{ x: number; y: number } | null>(null);
  const openAssetMenu = useCallback(
    (object: ChartAsset, anchor: { x: number; y: number }) => {
      updateSelection(new Set([object.asset_id]));
      setAssetMenuAnchor(anchor);
    },
    [updateSelection],
  );
  const closeAssetMenu = useCallback(() => setAssetMenuAnchor(null), []);

  useEffect(() => {
    if (assetMenuAnchor !== null && selectedAssetIds.size === 0) setAssetMenuAnchor(null);
  }, [assetMenuAnchor, selectedAssetIds]);
  const overlayInteractCountRef = useRef(0);
  const overlayInteractSeenRef = useRef(0);
  const noteOverlayInteract = useCallback(() => {
    overlayInteractCountRef.current += 1;
  }, []);

  /** "离开这条图层的上下文"：选中的图层与图层右键菜单一起收。 */
  const clearAssetContext = useCallback(() => {
    updateSelection(new Set());
    setAssetMenuAnchor(null);
  }, [updateSelection]);

  useEffect(() => {
    const node = containerRef.current;
    if (!node) return;
    const onMouseUp = () => {
      if (overlayInteractCountRef.current !== overlayInteractSeenRef.current) {
        overlayInteractSeenRef.current = overlayInteractCountRef.current;
        return;
      }
      clearAssetContext();
    };
    node.addEventListener("mouseup", onMouseUp);
    return () => node.removeEventListener("mouseup", onMouseUp);
  }, [clearAssetContext, containerRef]);

  return {
    assetMenuAnchor,
    setAssetMenuAnchor,
    openAssetMenu,
    closeAssetMenu,
    noteOverlayInteract,
    clearAssetContext,
  };
}
