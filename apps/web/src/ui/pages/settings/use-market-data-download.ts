import { useCallback, useEffect, useMemo, useRef, useState } from "react";

import { GatewayRequestError, gatewayErrorFact, type ErrorFact } from "@/ui/lib/gateway-client";
import { logger } from "@/ui/lib/logger";
import type { MarketDownloadScope } from "@/ui/lib/market-data-entry";
import {
  MARKET_DATA_BARS_MAX,
  MARKET_DATA_BARS_MIN,
  cancelMarketDataDownload,
  downloadConflictJobId,
  isMarketDownloadFinished,
  loadActiveMarketDataDownload,
  loadMarketDataCoverage,
  loadMarketDataDownload,
  resolveCoreWarmupTimeframes,
  startMarketDataDownload,
  type MarketDataCoverageResponse,
  type MarketDataDepth,
  type MarketDataDepthPreset,
  type MarketDownloadJobResponse,
} from "./market-data-client";

/** 与任务轮询同一个节奏（2s）：下载是分钟级的长任务，这个频率够新，也不会把日志刷爆。 */
const DOWNLOAD_POLL_INTERVAL_MS = 2_000;

/** 深度选择：三个预设 + 自定义根数。`null` = **没选**，不是"默认值"。 */
export type DepthSelection = MarketDataDepthPreset | "custom";

/** 周期档位：`core` = 常用大周期快速预热（1h/4h/1d/1w），`all` = 全部周期（含细分钟线）。 */
export type MarketDownloadTimeframeTier = "core" | "all";

export interface UseMarketDataDownloadOptions {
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
  const [coverage, setCoverage] = useState<MarketDataCoverageResponse[] | null>(null);
  const [coverageLoading, setCoverageLoading] = useState(false);
  const [coverageError, setCoverageError] = useState<ErrorFact | null>(null);
  const [scope, setScope] = useState<MarketDownloadScope>(initialScope === "focus" && focusSymbol ? "focus" : "all");
  const [timeframeTier, setTimeframeTier] = useState<MarketDownloadTimeframeTier>("core");
  const [depthSelection, setDepthSelection] = useState<DepthSelection | null>(null);
  const [customBars, setCustomBars] = useState("");
  const [job, setJob] = useState<MarketDownloadJobResponse | null>(null);
  // "这次没读到有没有在跑的下载"——它不是错误，也不是"没有在跑的"。
  const [activeJobUnknown, setActiveJobUnknown] = useState(false);
  const [starting, setStarting] = useState(false);
  const [adoptedJobId, setAdoptedJobId] = useState<string | null>(null);
  const [cancelling, setCancelling] = useState(false);
  const [cancelRequested, setCancelRequested] = useState(false);
  const [actionError, setActionError] = useState<ErrorFact | null>(null);
  const [syncError, setSyncError] = useState<ErrorFact | null>(null);
  const [syncing, setSyncing] = useState(false);
  const [pollingActive, setPollingActive] = useState(false);
  const coverageRequestRef = useRef<AbortController | null>(null);
  const activeJobRequestRef = useRef<AbortController | null>(null);
  const openedRef = useRef(false);
  const refreshedJobRef = useRef<string | null>(null);
  const onJobChangeRef = useRef(onJobChange);
  const onCoverageChangeRef = useRef(onCoverageChange);
  onJobChangeRef.current = onJobChange;
  onCoverageChangeRef.current = onCoverageChange;

  const check = useCallback(async () => {
    coverageRequestRef.current?.abort();
    const request = new AbortController();
    coverageRequestRef.current = request;
    setCoverageLoading(true);
    setCoverageError(null);
    try {
      const items = await loadMarketDataCoverage({ signal: request.signal });
      if (coverageRequestRef.current !== request) return;
      setCoverage(items);
      onCoverageChangeRef.current?.(items);
    } catch (error) {
      if (coverageRequestRef.current !== request) return;
      setCoverageError(gatewayErrorFact(error, "行情数据覆盖情况"));
    } finally {
      if (coverageRequestRef.current === request) {
        coverageRequestRef.current = null;
        setCoverageLoading(false);
      }
    }
  }, []);

  // 关掉浮层就把深度选择清空：下次打开仍是"未选择"，这是"不设默认"的落点。
  useEffect(() => {
    if (open) return;
    setDepthSelection(null);
    setCustomBars("");
    setAdoptedJobId(null);
  }, [open]);

  useEffect(
    () => () => {
      coverageRequestRef.current?.abort();
      coverageRequestRef.current = null;
      activeJobRequestRef.current?.abort();
      activeJobRequestRef.current = null;
    },
    [],
  );

  // 问网关"现在有没有下载在跑"。**不能只问一次**：失败过一次之后，那一格会在这页还开着的整段时间里
  // 一直说"这次没读到"，而"这次"早就不指任何东西了。所以浮层每次打开都再问一次，那句话重新有所指。
  // 这一问跟着浮层走、不跟着轮询走：它只服务于面板上那一格，轮询另有自己的启动路径（`start` 与 409 接管）。
  // 失败只留一行日志：问不到 ≠ 没有任务，把它写进错误位或反复重试都是替网关下结论。
  const askActiveJob = useCallback(() => {
    activeJobRequestRef.current?.abort();
    const request = new AbortController();
    activeJobRequestRef.current = request;
    void loadActiveMarketDataDownload({ signal: request.signal })
      .then((active) => {
        if (request.signal.aborted) return;
        // 问到了——答案是"没有在跑的"也是一个结论，它把"问不到"那一格清掉。
        setActiveJobUnknown(false);
        if (active === null) {
          onJobChangeRef.current?.(null);
          return;
        }
        // 函数式更新：这一问在飞的时候用户可能已经自己开了一个下载，**还在跑**的那个不能被旧快照盖掉。
        // 但反过来不成立：手里那个已经到终态的旧任务也不该挡住刚发现的在跑任务——
        // 那样面板明明读到"有下载在跑"，却摆着一张已完成的脸，而"这次没读到"那一格也不会亮
        // （这次问到了，只是被丢了）。
        setJob((current) => (current && !isMarketDownloadFinished(current.status) ? current : active));
        onJobChangeRef.current?.(active);
        // `active` 按契约只回非终态；这里仍按状态推导，不靠契约决定要不要轮询。
        setPollingActive(!isMarketDownloadFinished(active.status));
      })
      .catch((error: unknown) => {
        if (request.signal.aborted) return;
        // 问不到 ≠ 没有任务：不进错误位、不反复重试，只把"这次没读到"那一格立起来给面板说。
        setActiveJobUnknown(true);
        logger.warn("active market data download discovery failed", { error: String(error) });
      });
  }, []);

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

  // 「取消只是请求」这句话的在场时间：从点下「取消下载」到任务真的到终态。`cancelling` 只覆盖
  // "请求这一趟"（请求回来时任务往往还在 running），用它当开关会让这句话在最成立的时候消失。
  useEffect(() => {
    if (job !== null && isMarketDownloadFinished(job.status)) setCancelRequested(false);
  }, [job]);

  const customBarsValue = Number(customBars.trim());
  const customBarsValid =
    customBars.trim() !== "" &&
    Number.isInteger(customBarsValue) &&
    customBarsValue >= MARKET_DATA_BARS_MIN &&
    customBarsValue <= MARKET_DATA_BARS_MAX;
  // 选择 → 请求体的深度：`null` 表示"没选"（不设默认值），自定义根数不合法时也返回 `null`，
  // 于是"开始下载"在语法上就发不出一个非法深度。
  const depth: MarketDataDepth | null = useMemo(
    () =>
      depthSelection === null
        ? null
        : depthSelection === "custom"
          ? customBarsValid
            ? { bars: customBarsValue }
            : null
          : { preset: depthSelection },
    [customBarsValid, customBarsValue, depthSelection],
  );

  const allSymbols = useMemo(() => (coverage ?? []).map((item) => item.symbol), [coverage]);
  const canScopeFocus = Boolean(focusSymbol && allSymbols.length >= 2 && allSymbols.includes(focusSymbol));
  const effectiveScope: MarketDownloadScope = canScopeFocus ? scope : "all";
  const symbols = useMemo(
    () => (effectiveScope === "focus" && focusSymbol ? [focusSymbol] : allSymbols),
    [allSymbols, effectiveScope, focusSymbol],
  );
  const allTimeframes = useMemo(() => {
    const seen: string[] = [];
    const targetSet = new Set(symbols);
    for (const item of coverage ?? []) {
      if (targetSet.size > 0 && !targetSet.has(item.symbol)) continue;
      for (const entry of item.timeframes) {
        if (!seen.includes(entry.timeframe)) seen.push(entry.timeframe);
      }
    }
    return seen;
  }, [coverage, symbols]);
  const coreTimeframes = useMemo(() => resolveCoreWarmupTimeframes(allTimeframes), [allTimeframes]);
  const hasExtendedTimeframes = allTimeframes.length > coreTimeframes.length;
  const effectiveTimeframeTier: MarketDownloadTimeframeTier = hasExtendedTimeframes ? timeframeTier : "all";
  const timeframes = effectiveTimeframeTier === "core" ? coreTimeframes : allTimeframes;
  // 已有任务在跑时不再开新任务：同一时刻只让一个下载在跑，进度才有单一解释。
  // （这是前端的自律；真正的闸门在网关——直接调用方绕不过 409。）
  const jobRunning = job !== null && !isMarketDownloadFinished(job.status);
  const canStart =
    depth !== null && symbols.length > 0 && timeframes.length > 0 && !starting && !cancelling && !jobRunning;
  // 接管的是"另一个在跑的任务"这件事只在那个任务**真的还在跑**时成立：它到终态之后
  // "已有一个下载在跑"就成了一句假话，所以这里按当前进度推导，而不是给提示设一个过期时间。
  const adoptedRunningJob =
    adoptedJobId !== null && job !== null && job.job_id === adoptedJobId && !isMarketDownloadFinished(job.status);

  const selectDepth = useCallback((selection: DepthSelection) => setDepthSelection(selection), []);

  const start = useCallback(async () => {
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
  }, [depth, symbols, timeframes]);

  const syncNow = useCallback(async () => {
    const jobId = job?.job_id;
    if (!jobId) return;
    setSyncing(true);
    try {
      const next = await loadMarketDataDownload(jobId);
      setJob(next);
      onJobChangeRef.current?.(next);
      setSyncError(null);
      setPollingActive(!isMarketDownloadFinished(next.status));
    } catch (error) {
      setSyncError(gatewayErrorFact(error, "下载进度"));
    } finally {
      setSyncing(false);
    }
  }, [job?.job_id]);

  const cancel = useCallback(async () => {
    const jobId = job?.job_id;
    if (!jobId) return;
    setCancelling(true);
    setActionError(null);
    try {
      // 取消只是请求：返回的是此刻的进度（可能仍在 running），所以这里照常继续轮询，
      // 直到网关把状态改成 cancelled —— 提前显示"已取消"会是一句谎话。
      const next = await cancelMarketDataDownload(jobId);
      setJob(next);
      onJobChangeRef.current?.(next);
      // 请求发出去了、任务还没到终态，这段时间界面上要一直说明"取消只是请求"；
      // 如果这一趟回来时网关已经收了工，那就没什么可说明的了。
      setCancelRequested(!isMarketDownloadFinished(next.status));
      setPollingActive(!isMarketDownloadFinished(next.status));
    } catch (error) {
      setActionError(gatewayErrorFact(error, "取消下载"));
    } finally {
      setCancelling(false);
    }
  }, [job?.job_id]);

  // 轮询：只在"有任务且未到终态"时开表；瞬时网络抖动保留 syncError 提示并继续续轮询，直至任务终态或 404 不存在。
  const polledJobId = job?.job_id ?? null;
  const polledJobStatus = job?.status ?? null;
  useEffect(() => {
    if (!polledJobId || !polledJobStatus || !pollingActive || isMarketDownloadFinished(polledJobStatus)) return;
    let disposed = false;
    let pollInFlight = false;
    const pollOnce = () => {
      if (pollInFlight) return;
      pollInFlight = true;
      void loadMarketDataDownload(polledJobId)
        .then((next) => {
          if (disposed) return;
          setJob(next);
          onJobChangeRef.current?.(next);
          setSyncError(null);
          if (isMarketDownloadFinished(next.status)) setPollingActive(false);
        })
        .catch((error: unknown) => {
          if (disposed) return;
          setSyncError(gatewayErrorFact(error, "下载进度"));
          if (error instanceof GatewayRequestError && error.status === 404) {
            setPollingActive(false);
          }
        })
        .finally(() => {
          pollInFlight = false;
        });
    };
    const interval = window.setInterval(() => {
      if (typeof document !== "undefined" && document.visibilityState === "hidden") return;
      pollOnce();
    }, DOWNLOAD_POLL_INTERVAL_MS);
    const onVisible = () => {
      if (document.visibilityState === "visible") pollOnce();
    };
    document.addEventListener("visibilitychange", onVisible);
    return () => {
      disposed = true;
      document.removeEventListener("visibilitychange", onVisible);
      window.clearInterval(interval);
    };
  }, [polledJobId, polledJobStatus, pollingActive]);

  // 任务到终态后重查一次覆盖：列表上的"覆盖跨度/缺口/占用"是这次下载的结果，
  // 不重查就是在给用户看下载前的旧账。
  useEffect(() => {
    if (!job || !isMarketDownloadFinished(job.status)) return;
    if (refreshedJobRef.current === job.job_id) return;
    refreshedJobRef.current = job.job_id;
    void check();
  }, [check, job]);

  return {
    actionError,
    activeJobUnknown,
    adoptedRunningJob,
    allTimeframeCount: allTimeframes.length,
    canScopeFocus,
    canStart,
    cancel,
    cancelRequested,
    check,
    coverage,
    coverageError,
    coverageLoading,
    customBars,
    customBarsValid,
    depth,
    depthSelection,
    hasExtendedTimeframes,
    job,
    jobRunning,
    scope: effectiveScope,
    selectDepth,
    selectScope: setScope,
    selectTimeframeTier: setTimeframeTier,
    start,
    starting,
    cancelling,
    symbolCount: symbols.length,
    syncError,
    syncNow,
    syncing,
    timeframeCount: timeframes.length,
    timeframeTier: effectiveTimeframeTier,
    updateCustomBars: setCustomBars,
  };
}
