import { useMemo } from "react";

import type { ChartIndicatorInstance } from "@/ui/domains/workspace/chart-panel";
import type {
  ChartPanelDataProps,
  ChartPanelIndicatorsProps,
  ChartPanelInteractionProps,
  ChartPanelObjectsProps,
} from "@/ui/domains/workspace/chart-panel";
import { formatErrorFact, type ErrorFact, type MessageFact } from "@/ui/lib/gateway-client";
import type { StreamStatus } from "@/ui/streams/market-stream-context";
import { resolveMarketAvailability } from "./workspace-controller-utils";
import { resolveChartStatusLabel } from "./market-freshness";
import { formatMarketStatusMessage } from "./workspace-labels";
import type { ChartGapRun } from "@/ui/domains/workspace/chart-panel";
import type { ChartWindow } from "./chart-window-coverage";
import type { MarketTimeframe } from "./constants";
import type { useChartAssets } from "./use-chart-objects";
import type { useWorkspaceMarketData } from "./use-workspace-market-data";
import type { useWorkspaceReportRail } from "./use-workspace-report-rail";
import type { WorkspaceRecognitionGroup } from "./recognition/use-workspace-recognition";

type ChartAssetsSlice = ReturnType<typeof useChartAssets>;
type MarketSlice = ReturnType<typeof useWorkspaceMarketData>;
type ReportRailGroup = ReturnType<typeof useWorkspaceReportRail>["group"];

interface ChartDataMarketSlice {
  chart: ChartWindow | null;
  timeframe: MarketTimeframe;
  isLoading: boolean;
  isLoadingHistory: boolean;
  historyUnlockToken: number;
  warmupShortfall: number;
  streamStatus: StreamStatus;
  streamLastEventAt: string | null;
  marketError: ErrorFact | null;
  chartRefreshMessage: ErrorFact | null;
}

interface ChartInteractionMarketSlice {
  setViewportFollowing: (atLatest: boolean) => void;
  loadOlderBars: MarketSlice["loadOlderBars"];
  hasNewerBars: boolean;
  hasTrimmedRightEdge: boolean;
  loadNewerBars: MarketSlice["loadNewerBars"];
}

export function useChartPanelDataProps({
  selectedSymbolId,
  chartPoints,
  market,
  marketUnavailable,
  detailAvailable,
  isActive,
  railExpanded,
  railTransitionEndToken,
  language,
  timezone,
  workspaceNotice,
  isLoadingLevels,
  returnToLatestToken,
  windowGaps,
  gapSourceUnavailable,
}: {
  selectedSymbolId: string;
  chartPoints: NonNullable<MarketSlice["chart"]>["points"];
  market: ChartDataMarketSlice;
  marketUnavailable: boolean | null;
  detailAvailable: boolean | null | undefined;
  isActive: boolean;
  railExpanded: boolean;
  railTransitionEndToken: number;
  language: string;
  timezone: string;
  workspaceNotice: { message: MessageFact; tone: "error" | "info" } | null;
  isLoadingLevels: boolean;
  returnToLatestToken: number;
  windowGaps: ChartGapRun[];
  gapSourceUnavailable: boolean;
}): ChartPanelDataProps {
  const chart = market.chart;
  const chartDataSource = chart?.data_source;
  const chartSymbol = chart?.symbol;
  const chartTimeframe = chart?.timeframe;
  const marketAvailable = resolveMarketAvailability({
    chartAvailable: chart?.market_available,
    detailAvailable,
    marketUnavailable,
  });
  const loadFailed = market.chartRefreshMessage !== null && (chart?.points.length ?? 0) === 0;
  const statusMessage =
    market.chartRefreshMessage !== null
      ? formatErrorFact(market.chartRefreshMessage)
      : (formatMarketStatusMessage(chart?.status_message ?? null, chart?.status_code) ??
        (market.marketError === null ? null : formatErrorFact(market.marketError)));
  const streamStatusLabel = resolveChartStatusLabel(market.streamStatus);

  return useMemo(
    () => ({
      symbol: selectedSymbolId,
      points: chartPoints,
      timeframe: market.timeframe,
      dataTimeframe: chartTimeframe ?? null,
      dataSymbol: chartSymbol ?? null,
      dataSource: chartDataSource,
      loadFailed,
      statusMessage,
      noticeMessage: workspaceNotice?.message ?? null,
      noticeTone: workspaceNotice?.tone,
      streamStatusLabel,
      streamConnected: market.streamStatus === "connected",
      marketAvailable,
      isActive,
      railExpanded,
      railTransitionEndToken,
      language,
      timezone,
      isLoading: market.isLoading,
      isLoadingLevels,
      isLoadingHistory: market.isLoadingHistory,
      returnToLatestToken,
      historyUnlockToken: market.historyUnlockToken,
      warmupShortfall: market.warmupShortfall,
      streamLastEventAt: market.streamLastEventAt,
      windowGaps,
      gapSourceUnavailable,
      suppressPersistentSourceBadge: true,
    }),
    [
      chartDataSource,
      chartPoints,
      chartSymbol,
      chartTimeframe,
      gapSourceUnavailable,
      isActive,
      isLoadingLevels,
      language,
      loadFailed,
      market.timeframe,
      market.historyUnlockToken,
      market.isLoading,
      market.isLoadingHistory,
      market.streamLastEventAt,
      market.streamStatus,
      market.warmupShortfall,
      marketAvailable,
      railExpanded,
      railTransitionEndToken,
      returnToLatestToken,
      selectedSymbolId,
      statusMessage,
      streamStatusLabel,
      timezone,
      windowGaps,
      workspaceNotice?.message,
      workspaceNotice?.tone,
    ],
  );
}

export function useChartPanelObjectProps(chartAssets: ChartAssetsSlice): ChartPanelObjectsProps {
  const {
    chartAssets: assets,
    chartPreferences,
    createChartAsset,
    updateChartAsset,
    commitChartAssetMove,
    deleteChartAsset,
    deleteChartAssets,
    saveChartPreference,
    undoChartCommand,
    redoChartCommand,
    canUndoChartCommand,
    canRedoChartCommand,
    retryChartAssetSave,
    retryingChartAssetSave,
    chartAssetSaveError,
    chartAssetSaveStates,
  } = chartAssets;
  return useMemo(
    () => ({
      assets,
      preferences: chartPreferences,
      onCreateAsset: createChartAsset,
      onUpdateAsset: updateChartAsset,
      onCommitMove: commitChartAssetMove,
      onDeleteAsset: deleteChartAsset,
      onDeleteAssets: deleteChartAssets,
      onSavePreference: saveChartPreference,
      onUndo: undoChartCommand,
      onRedo: redoChartCommand,
      canUndo: canUndoChartCommand,
      canRedo: canRedoChartCommand,
      onRetrySave: retryChartAssetSave,
      retryingSave: retryingChartAssetSave,
      saveError: chartAssetSaveError,
      assetSaveStates: chartAssetSaveStates,
    }),
    [
      assets,
      canRedoChartCommand,
      canUndoChartCommand,
      chartAssetSaveError,
      chartAssetSaveStates,
      chartPreferences,
      commitChartAssetMove,
      createChartAsset,
      deleteChartAsset,
      deleteChartAssets,
      redoChartCommand,
      retryingChartAssetSave,
      retryChartAssetSave,
      saveChartPreference,
      undoChartCommand,
      updateChartAsset,
    ],
  );
}

export function useChartPanelIndicatorProps({
  indicatorInstances,
  onIndicatorsChange,
  reports,
  recognition,
}: {
  indicatorInstances: ChartIndicatorInstance[];
  onIndicatorsChange: (instances: ChartIndicatorInstance[]) => void;
  reports: ReportRailGroup;
  recognition: WorkspaceRecognitionGroup;
}): ChartPanelIndicatorsProps {
  const { chartPreviewSuggestions, chartPlanBoxSuggestions, planBoxSuppression } = reports;
  const { recognitionPreviews } = recognition;
  return useMemo(
    () => ({
      indicatorInstances,
      onIndicatorsChange,
      suggestions: chartPreviewSuggestions,
      planBoxSuggestions: chartPlanBoxSuggestions,
      planBoxSuppression,
      recognitionPreviews,
    }),
    [
      chartPlanBoxSuggestions,
      chartPreviewSuggestions,
      indicatorInstances,
      onIndicatorsChange,
      planBoxSuppression,
      recognitionPreviews,
    ],
  );
}

export function useChartPanelInteractionProps({
  market,
  viewportFocusRequest,
  onOpenMarketData,
}: {
  market: ChartInteractionMarketSlice;
  viewportFocusRequest: WorkspaceRecognitionGroup["viewportFocusRequest"];
  onOpenMarketData?: () => void;
}): ChartPanelInteractionProps {
  const { setViewportFollowing, loadOlderBars, hasNewerBars, hasTrimmedRightEdge, loadNewerBars } = market;
  return useMemo(
    () => ({
      onViewportFollowingChange: setViewportFollowing,
      onLoadOlderBars: loadOlderBars,
      hasNewerBars,
      hasTrimmedRightEdge,
      onLoadNewerBars: loadNewerBars,
      viewportFocusRequest,
      onOpenMarketData,
    }),
    [
      hasNewerBars,
      hasTrimmedRightEdge,
      loadNewerBars,
      loadOlderBars,
      onOpenMarketData,
      setViewportFollowing,
      viewportFocusRequest,
    ],
  );
}
