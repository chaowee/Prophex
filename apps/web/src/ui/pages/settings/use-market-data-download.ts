import { useCallback, useEffect, useMemo, useRef, useState } from "react";

import type { MarketDownloadScope } from "@/ui/lib/market-data-entry";
import type { MarketDataCoverageResponse, MarketDownloadJobResponse } from "@/ui/domains/settings/market-data-client";

import {
  resolveMarketDataDownloadSelection,
  type DepthSelection,
  type MarketDownloadTimeframeTier,
} from "./market-data-download-selection";
import { useMarketDataDownloadCoverage } from "./use-market-data-download-coverage";
import { useMarketDataDownloadJob } from "./use-market-data-download-job";
import { useMarketDataDownloadStart } from "./use-market-data-download-start";

interface UseMarketDataDownloadOptions {
  open: boolean;
  focusSymbol?: string | null;
  initialScope?: MarketDownloadScope;
  onJobChange?: (job: MarketDownloadJobResponse | null) => void;
  onCoverageChange?: (coverage: MarketDataCoverageResponse[] | null) => void;
}

/**
 * 行情数据的覆盖检查与下载（设置页「行情数据」浮层的状态机）。
 *
 * 三条口径都来自后端的既有决定，这里只是如实照做：
 * 1. **深度不设默认**：每次打开浮层都是"未选择"，`开始下载`在选之前不可用（2026-09-14 决定）；
 * 2. **下载按交易对全周期**：一个 symbol 一次覆盖其全部周期，所以周期不需要用户再选一遍；
 * 3. **取数失败照抄上游原话**：段上的 `error` 与网关原话逐字显示，这里不做任何翻译或归纳。
 *
 * 另有一条来自网关的闸门：同一时刻只允许一个下载在跑。再点「开始下载」会拿到 **409**，那不是
 * 失败——网关把在跑的那个 `job_id` 一并给了，于是这里**接管**它：切到那个任务继续按 2s 轮询，
 * 屏幕上显示的是**真实在跑的那一个**，而不是一句"启动失败"。
 *
 * 接管之外还有一条更常见的路：**job id 只活在这个 hook 里**，而离开设置页会把整个 `SettingsPage`
 * 卸载，于是重进设置页时这里是从零开始的。**每次打开浮层**问一次网关"现在有没有下载在跑"就能把在跑的
 * 那个接回来——这是**发现**，不是接管（那句"本次没有开始新的下载"说的是用户点了「开始下载」
 * 却拿到 409 的情形，用在这里就是一句谎话），所以它只写快照、不写 `adoptedJobId`。
 */
export function useMarketDataDownload({
  open,
  focusSymbol = null,
  initialScope = "all",
  onJobChange,
  onCoverageChange,
}: UseMarketDataDownloadOptions) {
  const [scope, setScope] = useState<MarketDownloadScope>(initialScope === "focus" && focusSymbol ? "focus" : "all");
  const [timeframeTier, setTimeframeTier] = useState<MarketDownloadTimeframeTier>("core");
  const [depthSelection, setDepthSelection] = useState<DepthSelection | null>(null);
  const [customBars, setCustomBars] = useState("");
  const openedRef = useRef(false);

  const coverageState = useMarketDataDownloadCoverage({ onCoverageChange });
  const { coverage, coverageLoading, coverageError, check } = coverageState;
  const jobState = useMarketDataDownloadJob({ open, check, onJobChange });
  const {
    job,
    setJob,
    activeJobUnknown,
    starting,
    setStarting,
    adoptedJobId,
    setAdoptedJobId,
    cancelling,
    cancelRequested,
    actionError,
    setActionError,
    syncError,
    setSyncError,
    syncing,
    setPollingActive,
    onJobChangeRef,
    askActiveJob,
    syncNow,
    cancel,
  } = jobState;

  // 关掉浮层就把深度选择清空：下次打开仍是"未选择"，这是"不设默认"的落点。
  useEffect(() => {
    if (open) return;
    setDepthSelection(null);
    setCustomBars("");
    setAdoptedJobId(null);
  }, [open, setAdoptedJobId]);

  // 每次浮层由关变开时同步重查覆盖情况与在跑下载任务，保证与本机磁盘真实占用对齐。
  useEffect(() => {
    if (!open) {
      openedRef.current = false;
      return;
    }
    if (openedRef.current) return;
    openedRef.current = true;
    setScope(initialScope === "focus" && focusSymbol ? "focus" : "all");
    setTimeframeTier("core");
    askActiveJob();
    void check();
  }, [askActiveJob, check, focusSymbol, initialScope, open]);

  const selection = useMemo(
    () =>
      resolveMarketDataDownloadSelection({
        coverage,
        focusSymbol,
        scope,
        timeframeTier,
        depthSelection,
        customBars,
        job,
        starting,
        cancelling,
        adoptedJobId,
      }),
    [adoptedJobId, cancelling, coverage, customBars, depthSelection, focusSymbol, job, scope, starting, timeframeTier],
  );

  const start = useMarketDataDownloadStart({
    depth: selection.depth,
    symbols: selection.symbols,
    timeframes: selection.timeframes,
    setStarting,
    setActionError,
    setSyncError,
    setAdoptedJobId,
    setJob,
    onJobChangeRef,
    setPollingActive,
  });

  const selectDepth = useCallback((next: DepthSelection) => setDepthSelection(next), []);

  return {
    actionError,
    activeJobUnknown,
    adoptedRunningJob: selection.adoptedRunningJob,
    allTimeframeCount: selection.allTimeframes.length,
    canScopeFocus: selection.canScopeFocus,
    canStart: selection.canStart,
    cancel,
    cancelRequested,
    check,
    coverage,
    coverageError,
    coverageLoading,
    customBars,
    customBarsValid: selection.customBarsValid,
    depth: selection.depth,
    depthSelection,
    hasExtendedTimeframes: selection.hasExtendedTimeframes,
    job,
    jobRunning: selection.jobRunning,
    scope: selection.effectiveScope,
    selectDepth,
    selectScope: setScope,
    selectTimeframeTier: setTimeframeTier,
    start,
    starting,
    cancelling,
    symbolCount: selection.symbols.length,
    syncError,
    syncNow,
    syncing,
    timeframeCount: selection.timeframes.length,
    timeframeTier: selection.effectiveTimeframeTier,
    updateCustomBars: setCustomBars,
  };
}
