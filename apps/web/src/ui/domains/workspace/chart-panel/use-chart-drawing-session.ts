import type { Chart } from "klinecharts";
import {
  useCallback,
  useEffect,
  useRef,
  useState,
  type Dispatch,
  type MutableRefObject,
  type SetStateAction,
} from "react";

import type { MessageFact } from "@/ui/lib/gateway-client";

import { resetCandleYAxisAutoScale } from "./chart-axis-scale";
import {
  patchChartLayerView,
  rememberChartDrawerTool,
  writeLayersHidden,
  type ChartLayerViewState,
} from "./chart-layers-hidden";
import { hasRequiredAnchors, isAssetVisible } from "./chart-panel-runtime";
import type {
  AnnotationDiscardRequest,
  ChartAsset,
  ChartPanelObjectsProps,
  ChartToolPreference,
  ParsedChartPoint,
  PendingAnnotation,
} from "./chart-types";
import type { SelectionBoxState } from "./use-box-selection";
import { useDrawingTool } from "./use-drawing-tool";

interface UseChartDrawingSessionOptions {
  chartRef: MutableRefObject<Chart | null>;
  containerRef: MutableRefObject<HTMLDivElement | null>;
  layerView: ChartLayerViewState;
  pricePrecision: number;
  preferences: ChartToolPreference[];
  assets: ChartAsset[];
  parsedData: ParsedChartPoint[];
  symbol: string;
  timeframe: string;
  onCreateAsset?: ChartPanelObjectsProps["onCreateAsset"];
  onSavePreference?: ChartPanelObjectsProps["onSavePreference"];
  setSelectionMode: Dispatch<SetStateAction<boolean>>;
  setSelectedAssetIds: Dispatch<SetStateAction<Set<string>>>;
  setSelectionBox: (value: SelectionBoxState | null) => void;
  setLockedSkipMessage: Dispatch<SetStateAction<MessageFact | null>>;
}

export function useChartDrawingSession({
  chartRef,
  containerRef,
  layerView,
  pricePrecision,
  preferences,
  assets,
  parsedData,
  symbol,
  timeframe,
  onCreateAsset,
  onSavePreference,
  setSelectionMode,
  setSelectedAssetIds,
  setSelectionBox,
  setLockedSkipMessage,
}: UseChartDrawingSessionOptions) {
  const [pendingAnnotation, setPendingAnnotation] = useState<PendingAnnotation | null>(null);
  const [annotationDiscardRequest, setAnnotationDiscardRequest] = useState<AnnotationDiscardRequest | null>(null);
  const annotationTriggerRef = useRef<HTMLElement | null>(null);
  const layersHidden = layerView.hidden;

  const setStringSkipMessage = useCallback(
    (message: string | null) => setLockedSkipMessage(message),
    [setLockedSkipMessage],
  );

  const {
    activeTool,
    drawingStep,
    activeDrawingOverlayIdRef,
    activateTool,
    createAsset,
    confirmDiscardAnnotation,
    cancelActiveDrawing,
    persistDraft,
  } = useDrawingTool({
    chartRef,
    symbol,
    layersHidden,
    magnetMode: layerView.magnetMode,
    lockDrawing: layerView.lockDrawing,
    pricePrecision,
    onRememberDrawerTool: rememberChartDrawerTool,
    preferences,
    pendingAnnotation,
    annotationTriggerRef,
    onCreateAsset,
    onSavePreference,
    setSelectionMode,
    setSelectionBox,
    setLockedSkipMessage: setStringSkipMessage,
    setPendingAnnotation,
    setAnnotationDiscardRequest,
  });

  useEffect(() => {
    if (layersHidden) {
      setSelectedAssetIds((prev) => (prev.size === 0 ? prev : new Set()));
      setSelectionMode(false);
      setSelectionBox(null);
      return;
    }
    setSelectedAssetIds((prev) => {
      if (prev.size === 0) return prev;
      const visibleIds = new Set(
        assets
          .filter(
            (item) =>
              hasRequiredAnchors(item.kind, item.anchors) &&
              (parsedData.length === 0 || isAssetVisible(item, timeframe, parsedData)),
          )
          .map((item) => item.asset_id),
      );
      const filtered = [...prev].filter((id) => visibleIds.has(id));
      return filtered.length === prev.size ? prev : new Set(filtered);
    });
  }, [assets, layersHidden, parsedData, setSelectedAssetIds, setSelectionBox, setSelectionMode, symbol, timeframe]);

  const discardPendingAnnotation = useCallback(() => {
    if (!pendingAnnotation) return;
    setAnnotationDiscardRequest({ tool: null });
  }, [pendingAnnotation]);

  const submitAnnotation = useCallback(
    (note: string) => {
      if (!pendingAnnotation) return;
      persistDraft({ ...pendingAnnotation.draft, note });
      setPendingAnnotation(null);
      containerRef.current?.focus();
    },
    [pendingAnnotation, persistDraft, containerRef],
  );

  const discardEmptyAnnotation = useCallback(() => {
    setPendingAnnotation(null);
    annotationTriggerRef.current?.focus();
  }, []);

  const continueAnnotation = useCallback(() => {
    setAnnotationDiscardRequest(null);
    requestAnimationFrame(() => {
      containerRef.current
        ?.closest(".chart-panel__stage")
        ?.querySelector<HTMLInputElement>(".chart-panel__annotation-input input")
        ?.focus();
    });
  }, [containerRef]);

  const toggleLayersHidden = useCallback(() => writeLayersHidden(!layersHidden), [layersHidden]);

  const toggleMagnetMode = useCallback(() => {
    patchChartLayerView(
      { magnetMode: layerView.magnetMode === "weak_magnet" ? "normal" : "weak_magnet" },
      { userInitiated: true },
    );
  }, [layerView.magnetMode]);

  const toggleLockDrawing = useCallback(() => {
    patchChartLayerView({ lockDrawing: !layerView.lockDrawing }, { userInitiated: true });
  }, [layerView.lockDrawing]);

  const toggleSelection = useCallback(() => {
    if (layersHidden) return;
    setSelectionMode((value) => {
      const next = !value;
      if (next) cancelActiveDrawing();
      return next;
    });
    setSelectionBox(null);
  }, [cancelActiveDrawing, layersHidden, setSelectionBox, setSelectionMode]);

  const toggleYAxisMode = useCallback(() => {
    patchChartLayerView({ yAxisMode: layerView.yAxisMode === "log" ? "normal" : "log" }, { userInitiated: true });
  }, [layerView.yAxisMode]);

  const resetYAxisAutoScale = useCallback(() => {
    if (chartRef.current) resetCandleYAxisAutoScale(chartRef.current);
  }, [chartRef]);

  return {
    activeTool,
    drawingStep,
    activeDrawingOverlayIdRef,
    activateTool,
    createAsset,
    cancelActiveDrawing,
    pendingAnnotation,
    annotationDiscardRequest,
    setAnnotationDiscardRequest,
    confirmDiscardAnnotation,
    continueAnnotation,
    submitAnnotation,
    discardPendingAnnotation,
    discardEmptyAnnotation,
    toggleLayersHidden,
    toggleMagnetMode,
    toggleLockDrawing,
    toggleSelection,
    toggleYAxisMode,
    resetYAxisAutoScale,
  };
}
