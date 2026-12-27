import { renderHook } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import {
  useChartPanelDataProps,
  useChartPanelIndicatorProps,
  useChartPanelInteractionProps,
  useChartPanelObjectProps,
} from "./use-chart-panel-props";
import { formatErrorFact } from "@/ui/lib/gateway-client";

type DataInput = Parameters<typeof useChartPanelDataProps>[0];
type ObjectSlice = Parameters<typeof useChartPanelObjectProps>[0];
type IndicatorInput = Parameters<typeof useChartPanelIndicatorProps>[0];
type InteractionInput = Parameters<typeof useChartPanelInteractionProps>[0];

function chartWindow(overrides: Record<string, unknown> = {}) {
  return {
    symbol: "BTCUSDT",
    timeframe: "1h",
    data_source: "live",
    market_available: true,
    status_message: null,
    status_code: null,
    points: [{ ts: "2026-07-19T00:00:00Z", open: "100", high: "102", low: "99", close: "100", volume: "12" }],
    ...overrides,
  } as unknown as NonNullable<DataInput["market"]["chart"]>;
}

function dataInput(overrides: Partial<DataInput> = {}): DataInput {
  return {
    selectedSymbolId: "BTCUSDT",
    chartPoints: chartWindow().points,
    market: {
      chart: chartWindow(),
      timeframe: "1h",
      isLoading: false,
      isLoadingHistory: false,
      historyUnlockToken: 2,
      warmupShortfall: 3,
      streamStatus: "connected",
      streamLastEventAt: "2026-07-19T00:00:00Z",
      marketError: null,
      chartRefreshMessage: null,
    },
    marketUnavailable: false,
    detailAvailable: true,
    isActive: true,
    railExpanded: false,
    railTransitionEndToken: 1,
    language: "zh-CN",
    timezone: "Asia/Shanghai",
    workspaceNotice: { message: { kind: "key", zh: "图层工作区这次没读到" }, tone: "error" },
    isLoadingLevels: false,
    returnToLatestToken: 4,
    windowGaps: [],
    gapSourceUnavailable: false,
    ...overrides,
  };
}

describe("useChartPanelDataProps", () => {
  it("assembles the data group and keeps the memoized group identity stable", () => {
    const input = dataInput();
    const { result, rerender } = renderHook((props: DataInput) => useChartPanelDataProps(props), {
      initialProps: input,
    });

    expect(result.current).toMatchObject({
      symbol: "BTCUSDT",
      timeframe: "1h",
      dataSource: "live",
      dataSymbol: "BTCUSDT",
      dataTimeframe: "1h",
      loadFailed: false,
      marketAvailable: true,
      streamConnected: true,
      isLoadingLevels: false,
      historyUnlockToken: 2,
      warmupShortfall: 3,
      returnToLatestToken: 4,
      suppressPersistentSourceBadge: true,
      gapSourceUnavailable: false,
      noticeTone: "error",
    });
    expect(result.current.points).toHaveLength(1);

    const first = result.current;
    rerender(input);
    expect(result.current).toBe(first);
  });

  it("distinguishes a failed first fetch from a failed refresh with bars on screen", () => {
    const failure = { kind: "key", zh: "行情更新失败" } as const;
    const empty = renderHook(() =>
      useChartPanelDataProps(
        dataInput({
          chartPoints: [],
          market: { ...dataInput().market, chart: chartWindow({ points: [] }), chartRefreshMessage: failure },
        }),
      ),
    );
    expect(empty.result.current.loadFailed).toBe(true);
    expect(empty.result.current.statusMessage).toBe(formatErrorFact(failure));

    const withBars = renderHook(() =>
      useChartPanelDataProps(
        dataInput({
          market: { ...dataInput().market, chartRefreshMessage: failure },
        }),
      ),
    );
    expect(withBars.result.current.loadFailed).toBe(false);
    expect(withBars.result.current.statusMessage).toBe(formatErrorFact(failure));
  });

  it("returns the market availability conclusion from diagnostics", () => {
    const noChart = dataInput({
      marketUnavailable: true,
      detailAvailable: null,
      market: {
        ...dataInput().market,
        chart: chartWindow({ market_available: null }),
      },
    });
    const unavailable = renderHook(() => useChartPanelDataProps(noChart));
    expect(unavailable.result.current.marketAvailable).toBe(false);

    const unknown = renderHook(() => useChartPanelDataProps({ ...noChart, marketUnavailable: null }));
    expect(unknown.result.current.marketAvailable).toBeNull();
  });
});

describe("useChartPanelObjectProps", () => {
  it("maps object actions and state into the objects group", () => {
    const callbacks = {
      createChartAsset: vi.fn(),
      updateChartAsset: vi.fn(),
      commitChartAssetMove: vi.fn(),
      deleteChartAsset: vi.fn(),
      deleteChartAssets: vi.fn(),
      saveChartPreference: vi.fn(),
      undoChartCommand: vi.fn(),
      redoChartCommand: vi.fn(),
      retryChartAssetSave: vi.fn(),
    };
    const slice = {
      chartAssets: [],
      chartPreferences: [],
      ...callbacks,
      canUndoChartCommand: true,
      canRedoChartCommand: false,
      retryingChartAssetSave: false,
      chartAssetSaveError: null,
      chartAssetSaveStates: {},
    } as unknown as ObjectSlice;
    const { result, rerender } = renderHook(() => useChartPanelObjectProps(slice));

    expect(result.current).toMatchObject({
      assets: [],
      preferences: [],
      onCreateAsset: callbacks.createChartAsset,
      onUpdateAsset: callbacks.updateChartAsset,
      onCommitMove: callbacks.commitChartAssetMove,
      onDeleteAsset: callbacks.deleteChartAsset,
      onDeleteAssets: callbacks.deleteChartAssets,
      onSavePreference: callbacks.saveChartPreference,
      onUndo: callbacks.undoChartCommand,
      onRedo: callbacks.redoChartCommand,
      canUndo: true,
      canRedo: false,
      onRetrySave: callbacks.retryChartAssetSave,
    });
    const first = result.current;
    rerender();
    expect(result.current).toBe(first);
  });
});

describe("useChartPanelIndicatorProps", () => {
  it("maps suggestions, plan box and recognition previews into the indicators group", () => {
    const instances = [{ id: "ma-1", type: "ma" as const, params: [5, 20] }];
    const onIndicatorsChange = vi.fn();
    const suggestions = [{ suggestion_key: "s1" }];
    const planBoxSuggestions = [{ suggestion_key: "p1" }];
    const recognitionPreviews = [{ item_id: "rec-1" }];
    const input = {
      indicatorInstances: instances,
      onIndicatorsChange,
      reports: {
        chartPreviewSuggestions: suggestions,
        chartPlanBoxSuggestions: planBoxSuggestions,
        planBoxSuppression: { reportId: "rpt-1", side: "long" },
      },
      recognition: { recognitionPreviews },
    } as unknown as IndicatorInput;
    const { result } = renderHook(() => useChartPanelIndicatorProps(input));

    expect(result.current).toEqual({
      indicatorInstances: instances,
      onIndicatorsChange,
      suggestions,
      planBoxSuggestions,
      planBoxSuppression: { reportId: "rpt-1", side: "long" },
      recognitionPreviews,
    });
  });
});

describe("useChartPanelInteractionProps", () => {
  it("maps viewport, history and market data callbacks into the interaction group", () => {
    const setViewportFollowing = vi.fn();
    const loadOlderBars = vi.fn();
    const loadNewerBars = vi.fn();
    const onOpenMarketData = vi.fn();
    const viewportFocusRequest = { token: 1, startMs: 0, endMs: 1 };
    const input = {
      market: {
        setViewportFollowing,
        loadOlderBars,
        hasNewerBars: true,
        hasTrimmedRightEdge: false,
        loadNewerBars,
      },
      viewportFocusRequest,
      onOpenMarketData,
    } as unknown as InteractionInput;
    const { result } = renderHook(() => useChartPanelInteractionProps(input));

    expect(result.current).toEqual({
      onViewportFollowingChange: setViewportFollowing,
      onLoadOlderBars: loadOlderBars,
      hasNewerBars: true,
      hasTrimmedRightEdge: false,
      onLoadNewerBars: loadNewerBars,
      viewportFocusRequest,
      onOpenMarketData,
    });
  });
});
