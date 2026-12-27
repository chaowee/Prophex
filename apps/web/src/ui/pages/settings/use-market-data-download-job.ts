import { useCallback, useEffect, useRef, useState } from "react";

import { GatewayRequestError, gatewayErrorFact, type ErrorFact } from "@/ui/lib/gateway-client";
import { logger } from "@/ui/lib/logger";
import { useVisibilityIntervalPoll } from "@/ui/lib/use-polling";
import {
  cancelMarketDataDownload,
  isMarketDownloadFinished,
  loadActiveMarketDataDownload,
  loadMarketDataDownload,
  type MarketDownloadJobResponse,
} from "@/ui/domains/settings/market-data-client";

/** 与任务轮询同一个节奏（2s）：下载是分钟级的长任务，这个频率够新，也不会把日志刷爆。 */
const DOWNLOAD_POLL_INTERVAL_MS = 2_000;

export function useMarketDataDownloadJob({
  open,
  check,
  onJobChange,
}: {
  open: boolean;
  check: () => Promise<void>;
  onJobChange?: (job: MarketDownloadJobResponse | null) => void;
}) {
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
  const activeJobRequestRef = useRef<AbortController | null>(null);
  const refreshedJobRef = useRef<string | null>(null);
  const onJobChangeRef = useRef(onJobChange);
  onJobChangeRef.current = onJobChange;

  useEffect(
    () => () => {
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
          setJob((current) => (current && !isMarketDownloadFinished(current.status) ? null : current));
          setPollingActive(false);
          setCancelRequested(false);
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

  // 「取消只是请求」这句话的在场时间：从点下「取消下载」到任务真的到终态。`cancelling` 只覆盖
  // "请求这一趟"（请求回来时任务往往还在 running），用它当开关会让这句话在最成立的时候消失。
  useEffect(() => {
    if (job !== null && isMarketDownloadFinished(job.status)) setCancelRequested(false);
  }, [job]);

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
  const shouldPollDownload =
    open &&
    polledJobId !== null &&
    polledJobStatus !== null &&
    pollingActive &&
    !isMarketDownloadFinished(polledJobStatus);
  useVisibilityIntervalPoll({
    active: shouldPollDownload,
    intervalMs: DOWNLOAD_POLL_INTERVAL_MS,
    resetKey: polledJobId,
    poll: async (isDisposed) => {
      if (!polledJobId) return;
      try {
        const next = await loadMarketDataDownload(polledJobId);
        if (isDisposed()) return;
        setJob(next);
        onJobChangeRef.current?.(next);
        setSyncError(null);
        if (isMarketDownloadFinished(next.status)) setPollingActive(false);
      } catch (error: unknown) {
        if (isDisposed()) return;
        setSyncError(gatewayErrorFact(error, "下载进度"));
        if (error instanceof GatewayRequestError && error.status === 404) {
          setJob(null);
          onJobChangeRef.current?.(null);
          setPollingActive(false);
          setCancelRequested(false);
        }
      }
    },
  });

  // 任务到终态后重查一次覆盖：列表上的"覆盖跨度/缺口/占用"是这次下载的结果，
  // 不重查就是在给用户看下载前的旧账。
  useEffect(() => {
    if (!job || !isMarketDownloadFinished(job.status)) return;
    if (refreshedJobRef.current === job.job_id) return;
    refreshedJobRef.current = job.job_id;
    void check();
  }, [check, job]);

  return {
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
    pollingActive,
    setPollingActive,
    onJobChangeRef,
    askActiveJob,
    syncNow,
    cancel,
  };
}
