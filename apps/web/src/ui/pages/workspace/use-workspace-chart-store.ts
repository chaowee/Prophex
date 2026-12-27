import {
  useCallback,
  useEffect,
  useRef,
  useState,
  type Dispatch,
  type MutableRefObject,
  type SetStateAction,
} from "react";

import type { ErrorFact } from "@/ui/lib/gateway-client";
import type { MarketChartResponse } from "@/ui/domains/workspace/market-client";
import type { StreamStatus } from "@/ui/streams/market-stream-context";
import type { MarketTimeframe } from "./constants";
import { readWorkspaceView, useWorkspaceView, writeWorkspaceView } from "./workspace-view";
import type { ChartWindow } from "./chart-window-coverage";

export interface WorkspaceChartStore {
  timeframe: MarketTimeframe;
  setTimeframe: (next: MarketTimeframe) => void;
  chart: ChartWindow | null;
  setChart: Dispatch<SetStateAction<ChartWindow | null>>;
  isLoading: boolean;
  setIsLoading: Dispatch<SetStateAction<boolean>>;
  isLoadingHistory: boolean;
  setIsLoadingHistory: Dispatch<SetStateAction<boolean>>;
  historyUnlockToken: number;
  setHistoryUnlockToken: Dispatch<SetStateAction<number>>;
  viewportAtLatest: boolean;
  viewportAtLatestRef: MutableRefObject<boolean>;
  setViewportFollowing: (atLatest: boolean) => void;
  hasTrimmedRightEdge: boolean;
  trimmedRightEdgeRef: MutableRefObject<boolean>;
  setHasTrimmedRightEdge: (next: boolean) => void;
  markTrimmedRightEdge: () => void;
  reachedLibraryStart: boolean;
  setReachedLibraryStart: Dispatch<SetStateAction<boolean>>;
  chartPointCountRef: MutableRefObject<number>;
  oldestPointRef: MutableRefObject<{ symbol: string; timeframe: string; ts: string } | null>;
  pointsRef: MutableRefObject<MarketChartResponse["points"]>;
  warmupBarsRef: MutableRefObject<number>;
  sizedWarmupRef: MutableRefObject<number>;
  chartRefreshMessage: ErrorFact | null;
  setChartRefreshMessage: Dispatch<SetStateAction<ErrorFact | null>>;
  chartFailureKindRef: MutableRefObject<"chart" | "history" | null>;
  streamStatus: StreamStatus;
  setStreamStatus: Dispatch<SetStateAction<StreamStatus>>;
  streamLastEventAt: string | null;
  setStreamLastEventAt: Dispatch<SetStateAction<string | null>>;
  chartAdvancedAt: string | null;
  setChartAdvancedAt: Dispatch<SetStateAction<string | null>>;
  chartDataSourceRef: MutableRefObject<MarketChartResponse["data_source"] | undefined>;
}

export function useWorkspaceChartStore(): WorkspaceChartStore {
  const workspaceView = useWorkspaceView();
  const [timeframe, setTimeframeState] = useState<MarketTimeframe>(() => readWorkspaceView().chartTimeframe);
  useEffect(() => {
    setTimeframeState((current) => (current === workspaceView.chartTimeframe ? current : workspaceView.chartTimeframe));
  }, [workspaceView.chartTimeframe]);
  const setTimeframe = useCallback((next: MarketTimeframe) => {
    setTimeframeState(next);
    writeWorkspaceView({ chartTimeframe: next });
  }, []);
  const [chart, setChart] = useState<ChartWindow | null>(null);
  const [isLoading, setIsLoading] = useState(true);
  const [isLoadingHistory, setIsLoadingHistory] = useState(false);
  const [historyUnlockToken, setHistoryUnlockToken] = useState(0);
  const [viewportAtLatest, setViewportAtLatestState] = useState(true);
  const viewportAtLatestRef = useRef(true);
  const [hasTrimmedRightEdge, setHasTrimmedRightEdgeState] = useState(false);
  const trimmedRightEdgeRef = useRef(false);
  const setHasTrimmedRightEdge = useCallback((next: boolean) => {
    trimmedRightEdgeRef.current = next;
    setHasTrimmedRightEdgeState(next);
  }, []);
  const markTrimmedRightEdge = useCallback(() => setHasTrimmedRightEdge(true), [setHasTrimmedRightEdge]);
  const setViewportFollowing = useCallback(
    (atLatest: boolean) => {
      viewportAtLatestRef.current = atLatest;
      if (atLatest) setHasTrimmedRightEdge(false);
      setViewportAtLatestState(atLatest);
    },
    [setHasTrimmedRightEdge],
  );
  const [reachedLibraryStart, setReachedLibraryStart] = useState(false);
  const chartPointCountRef = useRef(0);
  const oldestPointRef = useRef<{ symbol: string; timeframe: string; ts: string } | null>(null);
  const pointsRef = useRef<MarketChartResponse["points"]>([]);
  const warmupBarsRef = useRef(0);
  const sizedWarmupRef = useRef(0);
  const [chartRefreshMessage, setChartRefreshMessage] = useState<ErrorFact | null>(null);
  const chartFailureKindRef = useRef<"chart" | "history" | null>(null);
  const [streamStatus, setStreamStatus] = useState<StreamStatus>("connecting");
  const [streamLastEventAt, setStreamLastEventAt] = useState<string | null>(null);
  const [chartAdvancedAt, setChartAdvancedAt] = useState<string | null>(null);
  const chartDataSourceRef = useRef<MarketChartResponse["data_source"] | undefined>(undefined);
  chartDataSourceRef.current = chart?.data_source;

  return {
    timeframe,
    setTimeframe,
    chart,
    setChart,
    isLoading,
    setIsLoading,
    isLoadingHistory,
    setIsLoadingHistory,
    historyUnlockToken,
    setHistoryUnlockToken,
    viewportAtLatest,
    viewportAtLatestRef,
    setViewportFollowing,
    hasTrimmedRightEdge,
    trimmedRightEdgeRef,
    setHasTrimmedRightEdge,
    markTrimmedRightEdge,
    reachedLibraryStart,
    setReachedLibraryStart,
    chartPointCountRef,
    oldestPointRef,
    pointsRef,
    warmupBarsRef,
    sizedWarmupRef,
    chartRefreshMessage,
    setChartRefreshMessage,
    chartFailureKindRef,
    streamStatus,
    setStreamStatus,
    streamLastEventAt,
    setStreamLastEventAt,
    chartAdvancedAt,
    setChartAdvancedAt,
    chartDataSourceRef,
  };
}
