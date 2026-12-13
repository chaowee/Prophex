import { useCallback, useEffect, useMemo, useRef, useState } from "react";

import { formatErrorFact, GatewayRequestError, gatewayErrorFact } from "@/ui/lib/gateway-client";
import { useT } from "@/ui/lib/i18n/ui-language";
import { logger } from "@/ui/lib/logger";
import type { MarketDownloadScope, OpenMarketDataOptions } from "@/ui/lib/market-data-entry";
import { useVisibilityIntervalPoll } from "@/ui/lib/use-polling";
import { useOptionalNotify } from "@/ui/notifications/notification-contract";
import {
  CORE_WARMUP_TIMEFRAMES,
  downloadConflictJobId,
  isMarketDownloadFinished,
  loadActiveMarketDataDownload,
  loadMarketDataCoverage,
  loadMarketDataDownload,
  resolveCoreWarmupTimeframes,
  startMarketDataDownload,
  type MarketDataCoverageResponse,
  type MarketDownloadJobResponse,
} from "@/ui/pages/settings/market-data-client";

import type { SidebarMarketDataStatus } from "./app-sidebar-parts";
import {
  summarizeMarketDataReadiness,
  useMarketDataOnboardingDismissed,
  writeMarketDataOnboardingDismissed,
  type MarketDataReadinessSummary,
} from "./market-data-readiness";

const BACKGROUND_POLL_INTERVAL_MS = 2_000;

export interface UseGlobalMarketDataOptions {
  gatewayConnected: boolean | null;
  marketLiveReady: boolean;
  watchlistSymbols: readonly string[];
  selectedSymbolId: string;
}

export interface GlobalMarketDataState {
  coverage: MarketDataCoverageResponse[] | null;
  activeJob: MarketDownloadJobResponse | null;
  readiness: MarketDataReadinessSummary;
  sidebarStatus: SidebarMarketDataStatus;
  showOnboardingStrip: boolean;
  startingQuickWarmup: boolean;
  marketDataVersion: number;
  modalOpen: boolean;
  modalFocusSymbol: string | null;
  modalInitialScope: MarketDownloadScope;
  setModalOpen: (open: boolean) => void;
  openModal: (options?: OpenMarketDataOptions) => void;
  startQuickWarmup: (targetSymbols?: readonly string[]) => Promise<void>;
  dismissOnboarding: () => void;
  handleModalJobChange: (job: MarketDownloadJobResponse | null) => void;
  handleModalCoverageChange: (coverage: MarketDataCoverageResponse[] | null) => void;
}

/**
 * 全站单一本地行情库控制器：管理全局 MarketDataModal、后台下载轮询、冷启动未预热检测与一键快速预热。
 * 位于 AppShellView 内部，确保可直接向 NotificationProvider 播报完成与失败通知。
 */
export function useGlobalMarketData({
  gatewayConnected,
  marketLiveReady,
  watchlistSymbols,
  selectedSymbolId,
}: UseGlobalMarketDataOptions): GlobalMarketDataState {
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

  const openModal = useCallback(
    (options?: OpenMarketDataOptions) => {
      setModalFocusSymbol(options?.focusSymbol !== undefined ? options.focusSymbol : selectedSymbolId || null);
      setModalInitialScope(options?.scope ?? "all");
      setModalOpen(true);
    },
    [selectedSymbolId],
  );

  const startQuickWarmup = useCallback(
    async (targetSymbols?: readonly string[]) => {
      if (startingQuickWarmup) return;
      if (readiness.jobRunning) {
        openModal();
        return;
      }
      const symbols =
        targetSymbols && targetSymbols.length > 0
          ? [...targetSymbols]
          : coverage && coverage.length > 0
            ? coverage.map((item) => item.symbol)
            : [...watchlistSymbols];
      if (symbols.length === 0) return;

      const availableTimeframes: string[] = [];
      for (const item of coverage ?? []) {
        if (!symbols.includes(item.symbol)) continue;
        for (const entry of item.timeframes) {
          if (!availableTimeframes.includes(entry.timeframe)) availableTimeframes.push(entry.timeframe);
        }
      }
      const timeframes =
        availableTimeframes.length > 0 ? resolveCoreWarmupTimeframes(availableTimeframes) : [...CORE_WARMUP_TIMEFRAMES];

      setStartingQuickWarmup(true);
      try {
        const next = await startMarketDataDownload({ symbols, timeframes, depth: { preset: "1y" } });
        setActiveJob(next);
        notify?.success(t("已开始后台预热 1 年常用周期，可在左下角随时查看进度。"), {
          key: "market-data-download",
        });
      } catch (error: unknown) {
        const conflictJobId = downloadConflictJobId(error);
        if (conflictJobId !== null) {
          try {
            const running = await loadMarketDataDownload(conflictJobId);
            setActiveJob(running);
            notify?.success(t("已接管后台运行中的行情下载任务。"), { key: "market-data-download" });
            return;
          } catch (adoptError: unknown) {
            notify?.error(formatErrorFact(gatewayErrorFact(adoptError, "下载进度")), {
              key: "market-data-download",
            });
            return;
          }
        }
        notify?.error(formatErrorFact(gatewayErrorFact(error, "行情数据下载")), {
          key: "market-data-download",
        });
      } finally {
        setStartingQuickWarmup(false);
      }
    },
    [coverage, notify, openModal, readiness.jobRunning, startingQuickWarmup, t, watchlistSymbols],
  );

  const dismissOnboarding = useCallback(() => {
    writeMarketDataOnboardingDismissed(true);
  }, []);

  const handleModalJobChange = useCallback((job: MarketDownloadJobResponse | null) => {
    setActiveJob((current) => {
      if (job === null) {
        // 弹窗探测未见在跑任务时，若当前也没有在跑任务则同步为 null，否则保留已到终态的记录避免闪烁。
        return current && !isMarketDownloadFinished(current.status) ? null : current;
      }
      return job;
    });
  }, []);

  const handleModalCoverageChange = useCallback((items: MarketDataCoverageResponse[] | null) => {
    setCoverage(items);
  }, []);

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

  return useMemo(
    () => ({
      coverage,
      activeJob,
      readiness,
      sidebarStatus,
      showOnboardingStrip,
      startingQuickWarmup,
      marketDataVersion,
      modalOpen,
      modalFocusSymbol,
      modalInitialScope,
      setModalOpen,
      openModal,
      startQuickWarmup,
      dismissOnboarding,
      handleModalJobChange,
      handleModalCoverageChange,
    }),
    [
      activeJob,
      coverage,
      dismissOnboarding,
      handleModalCoverageChange,
      handleModalJobChange,
      marketDataVersion,
      modalFocusSymbol,
      modalInitialScope,
      modalOpen,
      openModal,
      readiness,
      sidebarStatus,
      showOnboardingStrip,
      startQuickWarmup,
      startingQuickWarmup,
    ],
  );
}
