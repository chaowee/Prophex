import type { Chart, KLineData } from "klinecharts";
import { useState, useRef, type Dispatch, type MutableRefObject, type RefObject, type SetStateAction } from "react";

import type { OlderBarsLoader } from "./chart-engine-bridge";
import { DEFAULT_BAR_SPACE } from "./chart-layers-hidden";
import type { RuntimeOptions } from "./kline-chart-runtime-types";

export interface KlineChartState {
  containerRef: RefObject<HTMLDivElement | null>;
  chartRef: MutableRefObject<Chart | null>;
  dataRef: MutableRefObject<KLineData[]>;
  loadOlderBarsRef: MutableRefObject<OlderBarsLoader | undefined>;
  loadNewerBarsRef: MutableRefObject<((onSettled?: () => void) => void) | undefined>;
  hasNewerBarsRef: MutableRefObject<boolean>;
  hasTrimmedRightEdgeRef: MutableRefObject<boolean>;
  barSpaceRef: MutableRefObject<number>;
  timeframeRef: MutableRefObject<string>;
  viewportFollowingRef: MutableRefObject<((atLatest: boolean) => void) | undefined>;
  lastAtLatestRef: MutableRefObject<boolean | null>;
  rightEdgeLoadPendingRef: MutableRefObject<boolean>;
  lastVisibleRangeRef: MutableRefObject<{ from: number; to: number } | null>;
  forwardPrependedRef: MutableRefObject<boolean>;
  engineExtraBarsRef: MutableRefObject<number>;
  returnToLatestRef: MutableRefObject<boolean>;
  returnRequestedRef: MutableRefObject<boolean>;
  contextRef: MutableRefObject<string>;
  precisionRef: MutableRefObject<{ context: string; price: number; volume: number }>;
  localeRef: MutableRefObject<{ language: string; timezone: string }>;
  barListenersRef: MutableRefObject<Set<(bar: KLineData) => void>>;
  pendingBarsRef: MutableRefObject<KLineData[]>;
  barFrameRef: MutableRefObject<number | null>;
  viewFrameRef: MutableRefObject<number | null>;
  lastResizeSizeRef: MutableRefObject<{ width: number; height: number } | null>;
  wasHiddenRef: MutableRefObject<boolean>;
  overlaySignaturesRef: MutableRefObject<Map<string, string>>;
  streamMetricsRef: MutableRefObject<{ appliedBars: number; elapsedMs: number; windowStartedAt: number }>;
  chartVersion: number;
  setChartVersion: Dispatch<SetStateAction<number>>;
  pricePrecision: number;
  setPricePrecision: Dispatch<SetStateAction<number>>;
}

type KlineChartRefsOptions = Pick<
  RuntimeOptions,
  | "dataPricePrecision"
  | "hasNewerBars"
  | "hasTrimmedRightEdge"
  | "barSpace"
  | "isActive"
  | "language"
  | "loadNewerBars"
  | "loadOlderBars"
  | "onViewportFollowingChange"
  | "timeframe"
  | "timezone"
>;

export function useKlineChartRefs({
  dataPricePrecision,
  hasNewerBars = false,
  hasTrimmedRightEdge = false,
  barSpace = DEFAULT_BAR_SPACE,
  isActive,
  language,
  loadNewerBars,
  loadOlderBars,
  onViewportFollowingChange,
  timeframe,
  timezone,
}: KlineChartRefsOptions): KlineChartState {
  const containerRef = useRef<HTMLDivElement | null>(null);
  const chartRef = useRef<Chart | null>(null);
  const dataRef = useRef<KLineData[]>([]);
  const loadOlderBarsRef = useRef(loadOlderBars);
  loadOlderBarsRef.current = loadOlderBars;
  const loadNewerBarsRef = useRef(loadNewerBars);
  loadNewerBarsRef.current = loadNewerBars;
  const hasNewerBarsRef = useRef(false);
  hasNewerBarsRef.current = hasNewerBars;
  const hasTrimmedRightEdgeRef = useRef(false);
  hasTrimmedRightEdgeRef.current = hasTrimmedRightEdge;
  const barSpaceRef = useRef(barSpace);
  barSpaceRef.current = barSpace;
  const timeframeRef = useRef(timeframe);
  timeframeRef.current = timeframe;
  const viewportFollowingRef = useRef(onViewportFollowingChange);
  viewportFollowingRef.current = onViewportFollowingChange;
  const lastAtLatestRef = useRef<boolean | null>(null);
  const rightEdgeLoadPendingRef = useRef(false);
  const lastVisibleRangeRef = useRef<{ from: number; to: number } | null>(null);
  const forwardPrependedRef = useRef(false);
  const engineExtraBarsRef = useRef(0);
  const returnToLatestRef = useRef(false);
  const returnRequestedRef = useRef(false);
  const contextRef = useRef("");
  const precisionRef = useRef({ context: "", price: 2, volume: 2 });
  const localeRef = useRef({ language, timezone });
  localeRef.current = { language, timezone };
  const barListenersRef = useRef(new Set<(bar: KLineData) => void>());
  const pendingBarsRef = useRef<KLineData[]>([]);
  const barFrameRef = useRef<number | null>(null);
  const viewFrameRef = useRef<number | null>(null);
  const lastResizeSizeRef = useRef<{ width: number; height: number } | null>(null);
  const wasHiddenRef = useRef(!isActive);
  const overlaySignaturesRef = useRef(new Map<string, string>());
  const streamMetricsRef = useRef({ appliedBars: 0, elapsedMs: 0, windowStartedAt: performance.now() });
  const [chartVersion, setChartVersion] = useState(0);
  const [pricePrecision, setPricePrecision] = useState(dataPricePrecision);

  return {
    containerRef,
    chartRef,
    dataRef,
    loadOlderBarsRef,
    loadNewerBarsRef,
    hasNewerBarsRef,
    hasTrimmedRightEdgeRef,
    barSpaceRef,
    timeframeRef,
    viewportFollowingRef,
    lastAtLatestRef,
    rightEdgeLoadPendingRef,
    lastVisibleRangeRef,
    forwardPrependedRef,
    engineExtraBarsRef,
    returnToLatestRef,
    returnRequestedRef,
    contextRef,
    precisionRef,
    localeRef,
    barListenersRef,
    pendingBarsRef,
    barFrameRef,
    viewFrameRef,
    lastResizeSizeRef,
    wasHiddenRef,
    overlaySignaturesRef,
    streamMetricsRef,
    chartVersion,
    setChartVersion,
    pricePrecision,
    setPricePrecision,
  };
}
