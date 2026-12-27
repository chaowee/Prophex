import { useCallback, useEffect, useMemo, useRef, useState } from "react";

import { GatewayRequestError } from "@/ui/lib/gateway-client";
import { useT } from "@/ui/lib/i18n/ui-language";
import { logger } from "@/ui/lib/logger";
import type { MarketDownloadScope } from "@/ui/lib/market-data-entry";
import { useVisibilityIntervalPoll } from "@/ui/lib/use-polling";
import { useOptionalNotify } from "@/ui/notifications/notification-contract";
import {
  isMarketDownloadFinished,
  loadActiveMarketDataDownload,
  loadMarketDataCoverage,
  loadMarketDataDownload,
  type MarketDataCoverageResponse,
  type MarketDownloadJobResponse,
} from "@/ui/domains/settings/market-data-client";

import type { SidebarMarketDataStatus } from "./app-sidebar-parts";
import { summarizeMarketDataReadiness, useMarketDataOnboardingDismissed } from "./market-data-readiness";

const BACKGROUND_POLL_INTERVAL_MS = 2_000;

export function useGlobalMarketDataState({
  gatewayConnected,
  marketLiveReady,
  watchlistSymbols,
}: {
  gatewayConnected: boolean | null;
  marketLiveReady: boolean;
  watchlistSymbols: readonly string[];
}) {
  const t = useT();
  const notify = useOptionalNotify();
  const onboardingDismissed = useMarketDataOnboardingDismissed();

  const [coverage, setCoverage] = useState<MarketDataCoverageResponse[] | null>(null);
  const [activeJob, setActiveJob] = useState<MarketDownloadJobResponse | null>(null);
  const [modalOpen, setModalOpen] = useState(false);
  const [modalFocusSymbol, setModalFocusSymbol] = useState<string | null>(null);
  const [modalInitialScope, setModalInitialScope] = useState<MarketDownloadScope>("all");
  const [startingQuickWarmup, setStartingQuickWarmup] = useState(false);
  const [marketDataVersion, setMarketDataVersion] = useState(0);

  const wasRunningJobIdRef = useRef<string | null>(null);
  const coverageRequestRef = useRef<AbortController | null>(null);

  const watchlistSignature = useMemo(() => [...watchlistSymbols].sort().join(","), [watchlistSymbols]);

  const refreshCoverage = useCallback(async () => {
    coverageRequestRef.current?.abort();
    const request = new AbortController();
    coverageRequestRef.current = request;
    try {
      const items = await loadMarketDataCoverage({ signal: request.signal });
      if (coverageRequestRef.current !== request) return;
      setCoverage(items);
    } catch (error: unknown) {
      if (request.signal.aborted) return;
      logger.warn("global market data coverage check failed", { error: String(error) });
    } finally {
      if (coverageRequestRef.current === request) {
        coverageRequestRef.current = null;
      }
    }
  }, []);

  useEffect(
    () => () => {
      coverageRequestRef.current?.abort();
      coverageRequestRef.current = null;
    },
    [],
  );

  // 网关连通且存在自选时探测覆盖情况；自选列表增删时重新核对。
  useEffect(() => {
    if (gatewayConnected !== true || watchlistSignature === "") {
      if (watchlistSignature === "") setCoverage(null);
      return;
    }
    void refreshCoverage();
  }, [gatewayConnected, refreshCoverage, watchlistSignature]);

  // 网关连通时探测一次是否有在跑的后台下载（如刷新页面后立即接续左下角进度显示）。
  useEffect(() => {
    if (gatewayConnected !== true || watchlistSignature === "") return;
    const request = new AbortController();
    void loadActiveMarketDataDownload({ signal: request.signal })
      .then((running) => {
        if (request.signal.aborted) return;
        if (running !== null) {
          setActiveJob((current) => (current && !isMarketDownloadFinished(current.status) ? current : running));
        }
      })
      .catch((error: unknown) => {
        if (request.signal.aborted) return;
        logger.warn("global active market download discovery failed", { error: String(error) });
      });
    return () => {
      request.abort();
    };
  }, [gatewayConnected, watchlistSignature]);

  const readiness = useMemo(() => summarizeMarketDataReadiness(coverage, activeJob), [activeJob, coverage]);
  const activeJobId = activeJob?.job_id ?? null;

  // 弹窗关闭后由全局控制器继续轮询在跑任务，确保侧栏底轨实时更新并在终态发出通知。
  useVisibilityIntervalPoll({
    active: readiness.jobRunning && !modalOpen && activeJobId !== null,
    intervalMs: BACKGROUND_POLL_INTERVAL_MS,
    resetKey: activeJobId,
    poll: async (isDisposed) => {
      if (!activeJobId) return;
      try {
        const next = await loadMarketDataDownload(activeJobId);
        if (!isDisposed()) setActiveJob(next);
      } catch (error: unknown) {
        if (isDisposed()) return;
        if (error instanceof GatewayRequestError && error.status === 404) {
          setActiveJob(null);
          return;
        }
        logger.warn("global market download poll failed", { error: String(error), job_id: activeJobId });
      }
    },
  });

  // 跟踪由运行态转入终态的单次结算：刷新覆盖、驱动研究态势舱重算，并播报全局结果。
  useEffect(() => {
    if (!activeJob) return;
    if (!isMarketDownloadFinished(activeJob.status)) {
      wasRunningJobIdRef.current = activeJob.job_id;
      return;
    }
    if (wasRunningJobIdRef.current !== activeJob.job_id) return;
    wasRunningJobIdRef.current = null;
    void refreshCoverage();
    setMarketDataVersion((v) => v + 1);
    if (activeJob.status === "done") {
      const failedCount = activeJob.entries.filter((entry) => entry.status === "failed" || entry.error !== null).length;
      if (failedCount === 0) {
        notify?.success(t("本地行情预热已完成。"), { key: "market-data-download" });
      } else {
        notify?.error(t("行情下载已结束，其中 {count} 段拉取失败，可在行情库查看详情。", { count: failedCount }), {
          key: "market-data-download",
        });
      }
    } else if (activeJob.status === "failed") {
      notify?.error(t("本地行情下载失败，可在行情库查看失败段详情。"), { key: "market-data-download" });
    }
  }, [activeJob, notify, refreshCoverage, t]);

  const showOnboardingStrip =
    gatewayConnected === true &&
    marketLiveReady &&
    readiness.isColdWatchlist &&
    !onboardingDismissed &&
    !readiness.jobRunning;

  const coverageChecked = coverage !== null;
  const sidebarStatus = useMemo<SidebarMarketDataStatus>(
    () => ({
      coverageChecked,
      isColdWatchlist: readiness.isColdWatchlist,
      hasUnwarmedSymbols: readiness.hasUnwarmedSymbols,
      coldCount: readiness.coldSymbols.length,
      jobRunning: readiness.jobRunning,
      doneSegments: readiness.doneSegments,
      totalSegments: readiness.totalSegments,
      runningSegment: readiness.runningSegment,
    }),
    [coverageChecked, readiness],
  );

  return {
    coverage,
    setCoverage,
    activeJob,
    setActiveJob,
    readiness,
    sidebarStatus,
    showOnboardingStrip,
    startingQuickWarmup,
    setStartingQuickWarmup,
    marketDataVersion,
    modalOpen,
    setModalOpen,
    modalFocusSymbol,
    setModalFocusSymbol,
    modalInitialScope,
    setModalInitialScope,
  };
}
