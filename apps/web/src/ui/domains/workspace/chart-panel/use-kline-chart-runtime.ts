import { DEFAULT_BAR_SPACE } from "./chart-layers-hidden";
import { DEFAULT_RIGHT_MARGIN_PERCENT } from "./chart-right-margin";
import { useChartIndicatorSync } from "./use-chart-indicator-sync";
import { useChartRightMargin } from "./use-chart-right-margin";
import { useKlineChartDataSync } from "./use-kline-chart-data-sync";
import { useKlineChartLifecycle } from "./use-kline-chart-lifecycle";
import { useKlineChartRefs } from "./use-kline-chart-refs";
import type { KlineChartRuntime, RuntimeOptions } from "./kline-chart-runtime-types";

export function useKlineChartRuntime({
  dataPricePrecision,
  dataVolumePrecision = 2,
  hasNewerBars = false,
  hasTrimmedRightEdge = false,
  barSpace = DEFAULT_BAR_SPACE,
  onBarSpaceChange,
  yAxisMode = "normal",
  onIndicatorPaneHeightChange,
  instances,
  isActive,
  klineData,
  language,
  loadNewerBars,
  loadOlderBars,
  onViewportFollowingChange,
  returnToLatestToken = 0,
  historyUnlockToken = 0,
  rightMarginPercent = DEFAULT_RIGHT_MARGIN_PERCENT,
  onRightMarginChange,
  symbol,
  timeframe,
  timezone,
}: RuntimeOptions): KlineChartRuntime {
  const state = useKlineChartRefs({
    dataPricePrecision,
    hasNewerBars,
    hasTrimmedRightEdge,
    barSpace,
    isActive,
    language,
    loadNewerBars,
    loadOlderBars,
    onViewportFollowingChange,
    timeframe,
    timezone,
  });
  const rightMarginPercentRef = useChartRightMargin({
    chartRef: state.chartRef,
    chartVersion: state.chartVersion,
    percent: rightMarginPercent,
    onChange: onRightMarginChange,
    onBarSpaceChange,
  });
  const indicatorError = useChartIndicatorSync({
    chartRef: state.chartRef,
    chartVersion: state.chartVersion,
    instances,
    pricePrecision: state.pricePrecision,
    onIndicatorPaneHeightChange,
  });

  useKlineChartLifecycle({
    state,
    rightMarginPercentRef,
    language,
    timezone,
    yAxisMode,
    isActive,
    historyUnlockToken,
  });
  useKlineChartDataSync({
    state,
    rightMarginPercentRef,
    dataPricePrecision,
    dataVolumePrecision,
    hasNewerBars,
    hasTrimmedRightEdge,
    klineData,
    symbol,
    timeframe,
    returnToLatestToken,
  });

  return {
    barListenersRef: state.barListenersRef,
    chartRef: state.chartRef,
    chartVersion: state.chartVersion,
    containerRef: state.containerRef,
    indicatorError,
    overlaySignaturesRef: state.overlaySignaturesRef,
  };
}
