import { useCallback, useEffect, useMemo, useRef, useState } from "react";

import { gatewayErrorFact, keyFact, type ErrorFact } from "@/ui/lib/gateway-client";
import { logger } from "@/ui/lib/logger";
import { useBackoffJobPoller } from "@/ui/lib/use-polling";
import { useOptionalNotify } from "@/ui/notifications/notification-contract";
import {
  isMarketDownloadFinished,
  loadActiveMarketDataDownload,
  loadMarketDataDownload,
  type MarketDownloadJobResponse,
} from "./market-data-client";
import type { MarketDataRuntime } from "./market-data-runtime-contract";
import { useEarliestProbeRunner } from "./use-earliest-probe-runner";
import { useMarketDataCoverageState } from "./use-market-data-coverage-state";
import { useMarketDataDownloadActions } from "./use-market-data-download-actions";

const DOWNLOAD_POLL_BACKOFF_MS = [2_000, 3_000, 5_000, 8_000] as const;

interface UseMarketDataRuntimeOptions {
  enabled: boolean;
  watchlistSignature?: string;
  emitNotifications?: boolean;
}

export function useMarketDataRuntime({
  enabled,
  watchlistSignature,
  emitNotifications = false,
}: UseMarketDataRuntimeOptions): MarketDataRuntime {
  const notify = useOptionalNotify();
  const clearOnEmpty = watchlistSignature !== undefined && watchlistSignature === "";
  const { coverage, coverageLoading, coverageError, refreshCoverage } = useMarketDataCoverageState({ clearOnEmpty });

  const [activeJob, setActiveJob] = useState<MarketDownloadJobResponse | null>(null);
  const [activeJobUnknown, setActiveJobUnknown] = useState(false);
  const [cancelRequested, setCancelRequested] = useState(false);
  const [syncError, setSyncError] = useState<ErrorFact | null>(null);
  const [marketDataVersion, setMarketDataVersion] = useState(0);

  const activeJobRequestRef = useRef<AbortController | null>(null);
  const activeJobRef = useRef<MarketDownloadJobResponse | null>(null);
  activeJobRef.current = activeJob;
  const settledJobIdRef = useRef<string | null>(null);

  const notifyStorageMutated = useCallback(async () => {
    setMarketDataVersion((v) => v + 1);
    await refreshCoverage();
  }, [refreshCoverage]);

  const earliestProbe = useEarliestProbeRunner(() => {
    void notifyStorageMutated();
  });

  const handleTerminal = useCallback(
    async (finished: MarketDownloadJobResponse) => {
      setCancelRequested(false);
      if (settledJobIdRef.current === finished.job_id) return;
      settledJobIdRef.current = finished.job_id;
      setMarketDataVersion((v) => v + 1);
      await refreshCoverage();
      if (!emitNotifications || !notify) return;
      if (finished.status === "done") {
        const failedCount = finished.entries.filter((e) => e.status === "failed" || e.error !== null).length;
        notify[failedCount === 0 ? "success" : "error"](
          failedCount === 0
            ? keyFact("本地行情预热已完成。")
            : keyFact("行情下载已结束，其中 {count} 段拉取失败，可在行情库查看详情。", { count: failedCount }),
          { key: "market-data-download" },
        );
      } else if (finished.status === "failed") {
        notify.error(keyFact("本地行情下载失败，可在行情库查看失败段详情。"), { key: "market-data-download" });
      }
    },
    [emitNotifications, notify, refreshCoverage],
  );

  const { startPolling, stopPolling } = useBackoffJobPoller<MarketDownloadJobResponse>({
    backoffMs: DOWNLOAD_POLL_BACKOFF_MS,
    fetchJob: (jobId, signal) => loadMarketDataDownload(jobId, { signal }),
    isTerminal: (job) => isMarketDownloadFinished(job.status),
    onUpdate: (next) => {
      setActiveJob(next);
      setSyncError(null);
    },
    onTerminal: handleTerminal,
    onNotFound: (_jobId, error) => {
      setActiveJob(null);
      setCancelRequested(false);
      setSyncError(gatewayErrorFact(error ?? new Error("download not found"), "下载进度"));
    },
    onPollError: (error) => {
      setSyncError(gatewayErrorFact(error, "下载进度"));
    },
  });

  const adoptOrTrackJob = useCallback(
    (next: MarketDownloadJobResponse) => {
      setActiveJob(next);
      setSyncError(null);
      if (isMarketDownloadFinished(next.status)) {
        stopPolling();
        void handleTerminal(next);
      } else {
        startPolling(next.job_id);
      }
    },
    [handleTerminal, startPolling, stopPolling],
  );

  const askActiveJob = useCallback(() => {
    activeJobRequestRef.current?.abort();
    const request = new AbortController();
    activeJobRequestRef.current = request;
    void loadActiveMarketDataDownload({ signal: request.signal })
      .then((running) => {
        if (request.signal.aborted) return;
        setActiveJobUnknown(false);
        if (running === null) {
          const tracked = activeJobRef.current;
          if (tracked && !isMarketDownloadFinished(tracked.status)) {
            // 活跃查询返回空可能意味着刚在后端完结；补查一次终态，避免丢弃结算与通知。
            void loadMarketDataDownload(tracked.job_id, { signal: request.signal })
              .then((settled) => {
                if (request.signal.aborted) return;
                adoptOrTrackJob(settled);
              })
              .catch(() => {
                if (request.signal.aborted) return;
                setActiveJob((current) => (current?.job_id === tracked.job_id ? null : current));
                stopPolling();
                setCancelRequested(false);
              });
            return;
          }
          setActiveJob((current) => (current && !isMarketDownloadFinished(current.status) ? null : current));
          stopPolling();
          setCancelRequested(false);
          return;
        }
        setActiveJob((current) => (current && !isMarketDownloadFinished(current.status) ? current : running));
        if (!isMarketDownloadFinished(running.status)) startPolling(running.job_id);
      })
      .catch((error: unknown) => {
        if (request.signal.aborted) return;
        setActiveJobUnknown(true);
        logger.warn("active market download discovery failed", { error: String(error) });
      });
  }, [adoptOrTrackJob, startPolling, stopPolling]);

  useEffect(
    () => () => {
      activeJobRequestRef.current?.abort();
      activeJobRequestRef.current = null;
    },
    [],
  );

  useEffect(() => {
    if (!enabled) return;
    void refreshCoverage();
    askActiveJob();
  }, [askActiveJob, enabled, refreshCoverage, watchlistSignature]);

  const actions = useMarketDataDownloadActions({
    activeJobId: activeJob?.job_id ?? null,
    adoptOrTrackJob,
    setSyncError,
    setCancelRequested,
  });

  return useMemo(
    () => ({
      coverage,
      coverageLoading,
      coverageError,
      activeJob,
      activeJobUnknown,
      cancelRequested,
      syncError,
      earliestProbe: earliestProbe.batch,
      marketDataVersion,
      refreshCoverage,
      askActiveJob,
      startEarliestProbe: earliestProbe.start,
      cancelEarliestProbe: earliestProbe.cancel,
      notifyStorageMutated,
      ...actions,
    }),
    [
      actions,
      activeJob,
      activeJobUnknown,
      askActiveJob,
      cancelRequested,
      coverage,
      coverageError,
      coverageLoading,
      earliestProbe.batch,
      earliestProbe.cancel,
      earliestProbe.start,
      marketDataVersion,
      notifyStorageMutated,
      refreshCoverage,
      syncError,
    ],
  );
}
