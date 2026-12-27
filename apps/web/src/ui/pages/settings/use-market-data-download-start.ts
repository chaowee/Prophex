import { useCallback, type Dispatch, type MutableRefObject, type SetStateAction } from "react";

import { gatewayErrorFact, type ErrorFact } from "@/ui/lib/gateway-client";
import {
  downloadConflictJobId,
  isMarketDownloadFinished,
  loadMarketDataDownload,
  startMarketDataDownload,
  type MarketDataDepth,
  type MarketDownloadJobResponse,
} from "@/ui/domains/settings/market-data-client";

export function useMarketDataDownloadStart({
  depth,
  symbols,
  timeframes,
  setStarting,
  setActionError,
  setSyncError,
  setAdoptedJobId,
  setJob,
  onJobChangeRef,
  setPollingActive,
}: {
  depth: MarketDataDepth | null;
  symbols: string[];
  timeframes: string[];
  setStarting: Dispatch<SetStateAction<boolean>>;
  setActionError: Dispatch<SetStateAction<ErrorFact | null>>;
  setSyncError: Dispatch<SetStateAction<ErrorFact | null>>;
  setAdoptedJobId: Dispatch<SetStateAction<string | null>>;
  setJob: Dispatch<SetStateAction<MarketDownloadJobResponse | null>>;
  onJobChangeRef: MutableRefObject<((job: MarketDownloadJobResponse | null) => void) | undefined>;
  setPollingActive: Dispatch<SetStateAction<boolean>>;
}) {
  return useCallback(async () => {
    if (depth === null || symbols.length === 0 || timeframes.length === 0) return;
    setStarting(true);
    setActionError(null);
    setSyncError(null);
    try {
      const next = await startMarketDataDownload({ symbols, timeframes, depth });
      setAdoptedJobId(null);
      setJob(next);
      onJobChangeRef.current?.(next);
      setPollingActive(!isMarketDownloadFinished(next.status));
    } catch (error) {
      const runningJobId = downloadConflictJobId(error);
      if (runningJobId === null) {
        setActionError(gatewayErrorFact(error, "行情数据下载"));
        return;
      }
      // 409：网关已经有一个下载在跑，本次没有开始新的。接管它——先把它的此刻进度取回来
      // （不自己编一份进度），之后再走与正常启动完全相同的轮询路径。取不回来才如实报错。
      try {
        const running = await loadMarketDataDownload(runningJobId);
        setAdoptedJobId(runningJobId);
        setJob(running);
        onJobChangeRef.current?.(running);
        setPollingActive(!isMarketDownloadFinished(running.status));
      } catch (adoptError) {
        setActionError(gatewayErrorFact(adoptError, "下载进度"));
      }
    } finally {
      setStarting(false);
    }
  }, [
    depth,
    onJobChangeRef,
    setActionError,
    setAdoptedJobId,
    setJob,
    setPollingActive,
    setStarting,
    setSyncError,
    symbols,
    timeframes,
  ]);
}
