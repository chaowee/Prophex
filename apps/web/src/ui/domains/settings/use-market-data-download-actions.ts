import { useCallback, useState, type Dispatch, type SetStateAction } from "react";

import { gatewayErrorFact, type ErrorFact } from "@/ui/lib/gateway-client";
import {
  cancelMarketDataDownload,
  downloadConflictJobId,
  isMarketDownloadFinished,
  loadMarketDataDownload,
  startMarketDataDownload,
  type MarketDownloadJobResponse,
} from "./market-data-client";
import type { MarketDataStartOutcome, MarketDataStartRequest } from "./market-data-runtime-contract";

export function useMarketDataDownloadActions({
  activeJobId,
  adoptOrTrackJob,
  setSyncError,
  setCancelRequested,
}: {
  activeJobId: string | null;
  adoptOrTrackJob: (next: MarketDownloadJobResponse) => void;
  setSyncError: Dispatch<SetStateAction<ErrorFact | null>>;
  setCancelRequested: Dispatch<SetStateAction<boolean>>;
}) {
  const [starting, setStarting] = useState(false);
  const [cancelling, setCancelling] = useState(false);
  const [adoptedJobId, setAdoptedJobId] = useState<string | null>(null);
  const [actionError, setActionError] = useState<ErrorFact | null>(null);
  const [syncing, setSyncing] = useState(false);

  const startDownload = useCallback(
    async (request: MarketDataStartRequest): Promise<MarketDataStartOutcome> => {
      setStarting(true);
      setActionError(null);
      setSyncError(null);
      setAdoptedJobId(null);
      try {
        const next = await startMarketDataDownload(request);
        adoptOrTrackJob(next);
        return { kind: "started", job: next };
      } catch (error: unknown) {
        const conflictJobId = downloadConflictJobId(error);
        if (conflictJobId !== null) {
          try {
            const running = await loadMarketDataDownload(conflictJobId);
            setAdoptedJobId(conflictJobId);
            adoptOrTrackJob(running);
            return { kind: "adopted", job: running };
          } catch (adoptError: unknown) {
            setActionError(gatewayErrorFact(adoptError, "下载进度"));
            return { kind: "failed", error: adoptError };
          }
        }
        setActionError(gatewayErrorFact(error, "行情数据下载"));
        return { kind: "failed", error };
      } finally {
        setStarting(false);
      }
    },
    [adoptOrTrackJob, setSyncError],
  );

  const cancelDownload = useCallback(async () => {
    if (!activeJobId) return;
    setCancelling(true);
    setActionError(null);
    try {
      const next = await cancelMarketDataDownload(activeJobId);
      setCancelRequested(!isMarketDownloadFinished(next.status));
      adoptOrTrackJob(next);
    } catch (error: unknown) {
      setActionError(gatewayErrorFact(error, "取消下载"));
    } finally {
      setCancelling(false);
    }
  }, [activeJobId, adoptOrTrackJob, setCancelRequested]);

  const syncNow = useCallback(async () => {
    if (!activeJobId) return;
    setSyncing(true);
    try {
      const next = await loadMarketDataDownload(activeJobId);
      adoptOrTrackJob(next);
    } catch (error: unknown) {
      setSyncError(gatewayErrorFact(error, "下载进度"));
    } finally {
      setSyncing(false);
    }
  }, [activeJobId, adoptOrTrackJob, setSyncError]);

  const clearAdopted = useCallback(() => setAdoptedJobId(null), []);

  return {
    starting,
    cancelling,
    adoptedJobId,
    actionError,
    syncing,
    startDownload,
    cancelDownload,
    syncNow,
    clearAdopted,
  };
}
