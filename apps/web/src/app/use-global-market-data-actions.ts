import { useCallback, type Dispatch, type SetStateAction } from "react";

import { formatErrorFact, gatewayErrorFact } from "@/ui/lib/gateway-client";
import { useT } from "@/ui/lib/i18n/ui-language";
import type { MarketDownloadScope, OpenMarketDataOptions } from "@/ui/lib/market-data-entry";
import { useOptionalNotify } from "@/ui/notifications/notification-contract";
import {
  CORE_WARMUP_TIMEFRAMES,
  downloadConflictJobId,
  isMarketDownloadFinished,
  loadMarketDataDownload,
  resolveCoreWarmupTimeframes,
  startMarketDataDownload,
  type MarketDataCoverageResponse,
  type MarketDownloadJobResponse,
} from "@/ui/domains/settings/market-data-client";

import { writeMarketDataOnboardingDismissed, type MarketDataReadinessSummary } from "./market-data-readiness";

export function useGlobalMarketDataActions({
  coverage,
  setCoverage,
  setActiveJob,
  setModalOpen,
  setModalFocusSymbol,
  setModalInitialScope,
  startingQuickWarmup,
  setStartingQuickWarmup,
  watchlistSymbols,
  selectedSymbolId,
  readiness,
}: {
  coverage: MarketDataCoverageResponse[] | null;
  setCoverage: Dispatch<SetStateAction<MarketDataCoverageResponse[] | null>>;
  setActiveJob: Dispatch<SetStateAction<MarketDownloadJobResponse | null>>;
  setModalOpen: Dispatch<SetStateAction<boolean>>;
  setModalFocusSymbol: Dispatch<SetStateAction<string | null>>;
  setModalInitialScope: Dispatch<SetStateAction<MarketDownloadScope>>;
  startingQuickWarmup: boolean;
  setStartingQuickWarmup: Dispatch<SetStateAction<boolean>>;
  watchlistSymbols: readonly string[];
  selectedSymbolId: string;
  readiness: MarketDataReadinessSummary;
}) {
  const t = useT();
  const notify = useOptionalNotify();

  const openModal = useCallback(
    (options?: OpenMarketDataOptions) => {
      setModalFocusSymbol(options?.focusSymbol !== undefined ? options.focusSymbol : selectedSymbolId || null);
      setModalInitialScope(options?.scope ?? "all");
      setModalOpen(true);
    },
    [selectedSymbolId, setModalFocusSymbol, setModalInitialScope, setModalOpen],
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
    [
      coverage,
      notify,
      openModal,
      readiness.jobRunning,
      setActiveJob,
      setStartingQuickWarmup,
      startingQuickWarmup,
      t,
      watchlistSymbols,
    ],
  );

  const dismissOnboarding = useCallback(() => {
    writeMarketDataOnboardingDismissed(true);
  }, []);

  const handleModalJobChange = useCallback(
    (job: MarketDownloadJobResponse | null) => {
      setActiveJob((current) => {
        if (job === null) {
          // 弹窗探测未见在跑任务时，若当前也没有在跑任务则同步为 null，否则保留已到终态的记录避免闪烁。
          return current && !isMarketDownloadFinished(current.status) ? null : current;
        }
        return job;
      });
    },
    [setActiveJob],
  );

  const handleModalCoverageChange = useCallback(
    (items: MarketDataCoverageResponse[] | null) => {
      setCoverage(items);
    },
    [setCoverage],
  );

  return { openModal, startQuickWarmup, dismissOnboarding, handleModalJobChange, handleModalCoverageChange };
}
