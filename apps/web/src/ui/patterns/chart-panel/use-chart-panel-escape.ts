import type { MessageFact } from "@/ui/lib/gateway-client";
import { useEffect } from "react";
import type { RefObject } from "react";

import { tWarn } from "@/ui/lib/i18n/ui-language";
import { hasOpenChartPopover, isChartPanelMounted, isEditableChartTarget } from "./chart-interaction-scope";
import type { AnnotationDiscardRequest, PendingAnnotation } from "./chart-types";

interface ChartPanelEscapeOptions {
  isActive: boolean;
  containerRef: RefObject<HTMLDivElement | null>;
  annotationDiscardRequest: AnnotationDiscardRequest | null;
  setAnnotationDiscardRequest: (request: AnnotationDiscardRequest | null) => void;
  pendingAnnotation: PendingAnnotation | null;
  discardPendingAnnotation: () => void;
  activeDrawingOverlayIdRef: { current: string | null };
  cancelActiveDrawing: () => void;
  setLockedSkipMessage: (notice: MessageFact | null) => void;
  /** 图层右键菜单：Esc 关它而不动别的。 */
  assetMenuAnchor: { x: number; y: number } | null;
  setAssetMenuAnchor: (anchor: { x: number; y: number } | null) => void;
  selectionMode: boolean;
  setSelectionMode: (value: boolean) => void;
  setSelectionBox: (box: null) => void;
}

export function useChartPanelEscape(options: ChartPanelEscapeOptions) {
  const {
    isActive,
    containerRef,
    annotationDiscardRequest,
    setAnnotationDiscardRequest,
    pendingAnnotation,
    discardPendingAnnotation,
    activeDrawingOverlayIdRef,
    cancelActiveDrawing,
    setLockedSkipMessage,
    assetMenuAnchor,
    setAssetMenuAnchor,
    selectionMode,
    setSelectionMode,
    setSelectionBox,
  } = options;

  useEffect(() => {
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key !== "Escape") return;
      if (!isActive || isEditableChartTarget(event.target)) return;
      if (!isChartPanelMounted(containerRef)) return;
      if (hasOpenChartPopover(containerRef)) return;
      if (annotationDiscardRequest) {
        event.preventDefault();
        setAnnotationDiscardRequest(null);
        return;
      }
      if (pendingAnnotation) {
        event.preventDefault();
        discardPendingAnnotation();
        return;
      }
      if (activeDrawingOverlayIdRef.current) {
        event.preventDefault();
        cancelActiveDrawing();
        return;
      }
      if (assetMenuAnchor) {
        event.preventDefault();
        setAssetMenuAnchor(null);
        return;
      }
      if (selectionMode) {
        event.preventDefault();
        setSelectionMode(false);
        setSelectionBox(null);
        setLockedSkipMessage(tWarn("已退出批量选择。"));
      }
    };

    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [
    isActive,
    containerRef,
    annotationDiscardRequest,
    setAnnotationDiscardRequest,
    pendingAnnotation,
    discardPendingAnnotation,
    activeDrawingOverlayIdRef,
    cancelActiveDrawing,
    setLockedSkipMessage,
    assetMenuAnchor,
    setAssetMenuAnchor,
    selectionMode,
    setSelectionMode,
    setSelectionBox,
  ]);
}
