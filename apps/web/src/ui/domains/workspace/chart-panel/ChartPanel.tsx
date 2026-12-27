import { lazy, memo, Suspense, useCallback, useRef, useState } from "react";

import type { MessageFact } from "@/ui/lib/gateway-client";
import { ChartPanelView } from "./ChartPanelView";
import { useChartLayerView, writeChartBarSpace } from "./chart-layers-hidden";
import { useRightMarginPercent, writeRightMarginPercent } from "./chart-right-margin";
import { useSelectedAssetAlert } from "./use-selected-asset-alert";

const LazyChartAssetEditorModal = lazy(async () => {
  const mod = await import("./chart-object-editor-modal");
  return { default: mod.ChartAssetEditorModal };
});
import {
  EMPTY_ASSETS,
  EMPTY_INSTANCES,
  EMPTY_PREFERENCES,
  EMPTY_RECOGNITION_PREVIEWS,
  EMPTY_SUGGESTIONS,
  EMPTY_WINDOW_GAPS,
  type ChartPanelProps,
} from "./chart-types";
import { buildEmptyState, resolveChartModeBadge } from "./chart-utils";
import { useBoxSelection } from "./use-box-selection";
import { useChartContextFade } from "./use-chart-context-fade";
import { useChartDrawingSession } from "./use-chart-drawing-session";
import { useChartAssetContextMenu } from "./use-chart-object-context-menu";
import { useChartOverlaySync } from "./use-chart-overlay-sync";
import { useChartViewportFocus } from "./use-chart-viewport-focus";
import { useChartPanelEscape } from "./use-chart-panel-escape";
import { actionFeedbackId, useChartPanelFeedback } from "./use-chart-panel-feedback";
import { useChartPanelAssetActions } from "./use-chart-panel-object-actions";
import { useChartPanelSeries } from "./use-chart-panel-series";
import { useChartScrollHint } from "./use-chart-scroll-hint";
import { useChartShortcuts } from "./use-chart-shortcuts";
import { useChartStageFreeze } from "./use-chart-stage-freeze";
import { useChartStreamLiveness } from "./use-chart-stream-liveness";
import { useKlineChartRuntime } from "./use-kline-chart-runtime";
import { useOverlayMove } from "./use-overlay-move";

export const ChartPanel = memo(function ChartPanel({
  data: dataGroup,
  objects = {},
  indicators = {},
  interaction = {},
}: ChartPanelProps) {
  const {
    symbol,
    points,
    timeframe = "1h",
    timeframeLabel,
    dataTimeframe = null,
    dataSymbol = null,
    dataSource,
    loadFailed = false,
    statusMessage = null,
    noticeMessage = null,
    noticeTone = "info",
    streamStatusLabel = null,
    streamConnected = false,
    marketAvailable = null,
    isActive = true,
    railExpanded = false,
    railTransitionEndToken = 0,
    language = "zh-CN",
    timezone = "Asia/Shanghai",
    isLoading = false,
    isLoadingLevels = false,
    isLoadingHistory = false,
    returnToLatestToken = 0,
    historyUnlockToken = 0,
    warmupShortfall = 0,
    streamLastEventAt = null,
    windowGaps = EMPTY_WINDOW_GAPS,
    gapSourceUnavailable = false,
    suppressPersistentSourceBadge = false,
  } = dataGroup;
  const {
    assets = EMPTY_ASSETS,
    preferences = EMPTY_PREFERENCES,
    onCreateAsset,
    onUpdateAsset,
    onCommitMove,
    onDeleteAsset,
    onDeleteAssets,
    onSavePreference,
    onUndo,
    onRedo,
    canUndo = false,
    canRedo = false,
    onRetrySave,
    retryingSave = false,
    saveError = null,
    assetSaveStates = {},
  } = objects;
  const {
    indicatorInstances = EMPTY_INSTANCES,
    onIndicatorsChange,
    suggestions = EMPTY_SUGGESTIONS,
    planBoxSuggestions = EMPTY_SUGGESTIONS,
    planBoxSuppression = null,
    recognitionPreviews = EMPTY_RECOGNITION_PREVIEWS,
  } = indicators;
  const {
    onViewportFollowingChange,
    viewportFocusRequest = null,
    onLoadOlderBars,
    hasNewerBars = false,
    hasTrimmedRightEdge = false,
    onLoadNewerBars,
    onOpenMarketData,
  } = interaction;
  const [selectedAssetIds, setSelectedAssetIds] = useState<Set<string>>(() => new Set());
  const layerView = useChartLayerView();
  const layersHidden = layerView.hidden;
  const rightMarginPercent = useRightMarginPercent();
  const updateSelection = useCallback((next: Set<string>) => setSelectedAssetIds(next), []);
  const [selectionMode, setSelectionMode] = useState(false);
  const [lockedSkipMessage, setLockedSkipMessage] = useState<MessageFact | null>(null);

  const { dataIsStale, effectiveData, parsedData, klineData, dataPricePrecision, dataVolumePrecision, loadOlderBars } =
    useChartPanelSeries({
      data: points,
      dataSymbol,
      dataTimeframe,
      symbol,
      timeframe,
      onLoadOlderBars,
    });

  const showScrollHint = useChartScrollHint({
    contextKey: `${symbol}:${timeframe}`,
    hasData: effectiveData.length > 0,
    canLoadOlder: Boolean(onLoadOlderBars),
  });

  const handleIndicatorPaneHeightChange = useCallback(
    (indicatorId: string, height: number) => {
      if (!onIndicatorsChange) return;
      const current = indicatorInstances.find((item) => item.id === indicatorId);
      if (!current || current.paneHeight === height) return;
      onIndicatorsChange(
        indicatorInstances.map((item) => (item.id === indicatorId ? { ...item, paneHeight: height } : item)),
      );
    },
    [indicatorInstances, onIndicatorsChange],
  );

  const runtime = useKlineChartRuntime({
    dataPricePrecision,
    dataVolumePrecision,
    hasNewerBars,
    hasTrimmedRightEdge,
    barSpace: layerView.barSpace,
    onBarSpaceChange: writeChartBarSpace,
    yAxisMode: layerView.yAxisMode,
    onIndicatorPaneHeightChange: handleIndicatorPaneHeightChange,
    instances: indicatorInstances,
    isActive,
    klineData,
    language,
    loadNewerBars: onLoadNewerBars,
    loadOlderBars,
    onViewportFollowingChange,
    returnToLatestToken,
    historyUnlockToken,
    rightMarginPercent,
    onRightMarginChange: writeRightMarginPercent,
    symbol,
    timeframe,
    timezone,
  });
  const { chartRef, chartVersion, containerRef, indicatorError, overlaySignaturesRef } = runtime;
  const stageRef = useRef<HTMLDivElement | null>(null);
  useChartStageFreeze({ stageRef, isActive, railExpanded, railTransitionEndToken });
  useChartContextFade({ symbol, dataSymbol, hasData: klineData.length > 0, timeframe, containerRef });

  const {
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
  } = useChartPanelAssetActions({
    chartRef,
    chartVersion,
    containerRef,
    assets,
    selectedAssetIds,
    timeframe,
    pricePrecision: dataPricePrecision,
    layersHidden,
    updateSelection,
    onCreateAsset,
    onUpdateAsset,
    onDeleteAsset,
    onDeleteAssets,
    setNotice: setLockedSkipMessage,
  });

  const { assetMenuAnchor, setAssetMenuAnchor, openAssetMenu, closeAssetMenu, noteOverlayInteract, clearAssetContext } =
    useChartAssetContextMenu({
      containerRef,
      updateSelection,
      selectedAssetIds,
    });

  const { recoveredMessage, streamDelaySeconds, streamIsStale } = useChartStreamLiveness({
    streamConnected,
    streamLastEventAt,
  });
  const resolvedTimeframeLabel = timeframeLabel || timeframe;
  const emptyState = buildEmptyState({
    dataIsStale,
    dataSource,
    isLoading,
    marketAvailable,
    parsedCount: parsedData.length,
    resolvedTimeframeLabel,
    loadFailed,
    statusMessage,
  });
  const { label: modeBadgeLabel, tone: modeBadgeTone } = resolveChartModeBadge({
    streamStatusLabel,
    streamIsStale,
    streamDelaySeconds,
    isLoading,
    dataSource,
    marketAvailable,
    hasData: parsedData.length > 0,
    suppressPersistentSourceBadge,
  });

  const finishSelection = useCallback(() => setSelectionMode(false), []);
  const {
    onPointerCancel: onSelectionPointerCancel,
    onPointerDown: onSelectionPointerDown,
    onPointerMove: onSelectionPointerMove,
    onPointerUp: onSelectionPointerUp,
    selectionBox,
    setSelectionBox,
  } = useBoxSelection({
    chartRef,
    layersHidden,
    assets,
    onComplete: finishSelection,
    points: parsedData,
    selectedAssetIds,
    setNotice: setLockedSkipMessage,
    updateSelection,
    timeframe,
  });

  const { gestures, gestureVersion } = useOverlayMove({
    onCommitMove,
    pricePrecision: dataPricePrecision,
    timeframe,
    assets,
    chartRef,
    setNotice: setLockedSkipMessage,
  });

  useChartOverlaySync({
    chartRef,
    chartVersion,
    gestures,
    gestureVersion,
    layersHidden,
    magnetMode: layerView.magnetMode,
    assets,
    overlaySignaturesRef,
    parsedData,
    updateSelection,
    onAssetContextMenu: openAssetMenu,
    onOverlayInteract: noteOverlayInteract,
    suggestions,
    planBoxSuggestions,
    planBoxSuppression,
    recognitionPreviews,
    timeframe,
  });

  useChartViewportFocus({
    chartRef,
    parsedData,
    viewportFocusRequest,
    assets,
    layersHidden,
    onUpdateAsset,
    updateSelection,
  });

  const session = useChartDrawingSession({
    chartRef,
    containerRef,
    layerView,
    pricePrecision: dataPricePrecision,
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
  });

  useChartPanelEscape({
    isActive,
    containerRef,
    annotationDiscardRequest: session.annotationDiscardRequest,
    setAnnotationDiscardRequest: session.setAnnotationDiscardRequest,
    pendingAnnotation: session.pendingAnnotation,
    discardPendingAnnotation: session.discardPendingAnnotation,
    activeDrawingOverlayIdRef: session.activeDrawingOverlayIdRef,
    cancelActiveDrawing: session.cancelActiveDrawing,
    setLockedSkipMessage,
    assetMenuAnchor,
    setAssetMenuAnchor,
    selectionMode,
    setSelectionMode,
    setSelectionBox: (box) => setSelectionBox(box),
  });

  useChartShortcuts({
    isActive,
    containerRef,
    selectedCount: selectedAssetIds.size,
    onDeleteSelected: deleteSelectedAssets,
    onUndo,
    onRedo,
    activateTool: session.activateTool,
  });

  const handleFeedbackDismiss = useCallback(
    (id: string) => {
      if (lockedSkipMessage && id === actionFeedbackId(lockedSkipMessage)) setLockedSkipMessage(null);
    },
    [lockedSkipMessage],
  );

  const feedback = useChartPanelFeedback({
    activeTool: session.activeTool,
    drawingStep: session.drawingStep,
    indicatorError,
    isLoadingHistory,
    isLoadingLevels,
    lockedSkipMessage,
    modeBadgeLabel,
    modeBadgeTone,
    noticeMessage,
    noticeTone,
    onCancelDrawing: session.cancelActiveDrawing,
    onRetrySave,
    recoveredMessage,
    retryingSave,
    saveError,
    warmupShortfall,
    assetSaveStates,
    showScrollHint,
  });

  const [everEditorOpened, setEverEditorOpened] = useState(false);
  if (editorAsset !== null && !everEditorOpened) setEverEditorOpened(true);

  const { selectedAssetAlertArmed, toggleSelectedAssetAlert } = useSelectedAssetAlert({
    selectedAsset,
    symbol,
    timeframe,
    klineData,
    dataPricePrecision,
    setNotice: setLockedSkipMessage,
  });

  return (
    <>
      <ChartPanelView
        market={{
          symbol,
          timeframe,
          resolvedTimeframeLabel,
          timezone,
          indicatorInstances,
          onIndicatorsChange,
          windowGaps,
          gapSourceUnavailable,
          streamConnected,
          onOpenMarketData,
        }}
        canvas={{
          activeTool: session.activeTool,
          containerRef,
          stageRef,
          emptyState,
          magnetMode: layerView.magnetMode,
          onToggleMagnetMode: session.toggleMagnetMode,
          lockDrawing: layerView.lockDrawing,
          onToggleLockDrawing: session.toggleLockDrawing,
          rememberedDrawerTools: layerView.drawerTools,
          onCreateAsset: session.createAsset,
          onClearCanvas: clearCanvas,
          onUndo,
          onRedo,
          canUndo,
          canRedo,
          yAxisMode: layerView.yAxisMode,
          onToggleYAxisMode: session.toggleYAxisMode,
          onResetYAxisAutoScale: session.resetYAxisAutoScale,
        }}
        layers={{
          layersHidden,
          layerCount: assets.length,
          assets,
          hasAssets: assets.length > 0,
          onToggleLayersHidden: session.toggleLayersHidden,
          onLocateAsset: locateAsset,
          onToggleAssetHidden: toggleAssetHidden,
          onToggleAssetLock: toggleAssetLockByItem,
          onDeleteAssetItem: deleteAssetByItem,
        }}
        selection={{
          selectionMode,
          selectionBox,
          hasSelection: selectedAssetIds.size > 0,
          onToggleSelection: session.toggleSelection,
          onPointerDown: onSelectionPointerDown,
          onPointerMove: onSelectionPointerMove,
          onPointerUp: onSelectionPointerUp,
          onPointerCancel: onSelectionPointerCancel,
          onDeleteSelected: deleteSelectedAssets,
        }}
        selectedAsset={{
          asset: selectedAsset,
          saveState: selectedAsset ? (assetSaveStates[selectedAsset.asset_id] ?? null) : null,
          alertArmed: selectedAssetAlertArmed,
          onToggleAlert: toggleSelectedAssetAlert,
          toolbarAnchor: assetToolbarAnchor,
          menuAnchor: assetMenuAnchor,
          onCloseMenu: closeAssetMenu,
          onClearContext: clearAssetContext,
          onOpenEditor: openAssetEditor,
          onDuplicate: duplicateSelectedAsset,
          onToggleLock: toggleSelectedAssetLock,
          onToggleTimeframeScope: toggleSelectedAssetTimeframeScope,
          onDelete: deleteSelectedAsset,
        }}
        annotation={{
          pending: session.pendingAnnotation,
          discardRequest: session.annotationDiscardRequest,
          onConfirmDiscard: session.confirmDiscardAnnotation,
          onCancelDiscard: session.continueAnnotation,
          onSubmit: session.submitAnnotation,
          onCancel: session.discardPendingAnnotation,
          onDiscard: session.discardEmptyAnnotation,
        }}
        feedback={{
          model: feedback,
          onDismiss: handleFeedbackDismiss,
        }}
      />
      {everEditorOpened ? (
        <Suspense fallback={null}>
          <LazyChartAssetEditorModal
            object={editorAsset}
            timeframe={timeframe}
            onOpenChange={(open) => {
              if (!open) closeAssetEditor();
            }}
            onSubmit={submitAssetEditor}
          />
        </Suspense>
      ) : null}
    </>
  );
});
