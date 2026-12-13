import { useCallback, useEffect, useRef } from "react";

import { GatewayRequestError } from "@/ui/lib/gateway-client";
import { logger } from "@/ui/lib/logger";

export interface UseVisibilityIntervalPollOptions {
  active: boolean;
  intervalMs: number;
  /** 启动时是否先立刻执行一次轮询（如分析任务首次进入运行态）。 */
  immediate?: boolean;
  /** 轮询目标切换键（如任务 ID 变化时重置定时器与在飞保护）。 */
  resetKey?: unknown;
  /** 执行一次轮询；由调用方在异步完成前检查 `isDisposed()` 以避免卸载后写状态。 */
  poll: (isDisposed: () => boolean) => Promise<void> | void;
}

/**
 * 页面可见性感知的防重入轮询：切到后台标签页时暂停定时器，切回前景时立刻补查一次，
 * 并保证同一时刻最多一条请求在飞。
 */
export function useVisibilityIntervalPoll({
  active,
  intervalMs,
  immediate = false,
  resetKey,
  poll,
}: UseVisibilityIntervalPollOptions): void {
  const pollRef = useRef(poll);
  pollRef.current = poll;

  useEffect(() => {
    if (!active) return;
    let disposed = false;
    let inFlight = false;
    const isDisposed = () => disposed;
    const runOnce = () => {
      if (inFlight || disposed) return;
      inFlight = true;
      void Promise.resolve()
        .then(() => pollRef.current(isDisposed))
        .catch((error: unknown) => {
          logger.warn("visibility interval poll threw", { error: String(error) });
        })
        .finally(() => {
          inFlight = false;
        });
    };
    if (immediate) runOnce();
    const timer = window.setInterval(() => {
      if (typeof document !== "undefined" && document.visibilityState === "hidden") return;
      runOnce();
    }, intervalMs);
    const onVisible = () => {
      if (document.visibilityState === "visible") runOnce();
    };
    document.addEventListener("visibilitychange", onVisible);
    return () => {
      disposed = true;
      document.removeEventListener("visibilitychange", onVisible);
      window.clearInterval(timer);
    };
  }, [active, immediate, intervalMs, resetKey]);
}

export interface UseBackoffJobPollerOptions<T> {
  backoffMs: readonly [number, ...number[]];
  fetchJob: (jobId: string, signal: AbortSignal) => Promise<T>;
  isTerminal: (job: T) => boolean;
  onUpdate: (job: T) => void;
  onTerminal: (job: T) => void | Promise<void>;
  onNotFound: (jobId: string) => void;
  onPollErrorChange?: (hasError: boolean) => void;
}

/**
 * 带代际序号、AbortController 与阶梯退避的后台任务轮询器。
 * 遇到 404 时立即停表并触发 `onNotFound`；其它瞬态错误按 `backoffMs` 退避重试。
 */
export function useBackoffJobPoller<T>(options: UseBackoffJobPollerOptions<T>) {
  const mountedRef = useRef(true);
  const timerRef = useRef<number | null>(null);
  const abortRef = useRef<AbortController | null>(null);
  const generationRef = useRef(0);
  const backoffIndexRef = useRef(0);
  const optionsRef = useRef(options);
  optionsRef.current = options;

  const stopPolling = useCallback(() => {
    generationRef.current += 1;
    if (timerRef.current !== null) {
      window.clearTimeout(timerRef.current);
      timerRef.current = null;
    }
    abortRef.current?.abort();
    abortRef.current = null;
  }, []);

  useEffect(() => {
    mountedRef.current = true;
    return () => {
      mountedRef.current = false;
      stopPolling();
    };
  }, [stopPolling]);

  const startPolling = useCallback(
    (jobId: string) => {
      stopPolling();
      const generation = generationRef.current;
      backoffIndexRef.current = 0;

      const scheduleNext = (delayMs: number) => {
        if (!mountedRef.current || generationRef.current !== generation) return;
        timerRef.current = window.setTimeout(() => {
          void pollOnce();
        }, delayMs);
      };

      const pollOnce = async () => {
        if (!mountedRef.current || generationRef.current !== generation) return;
        const controller = new AbortController();
        abortRef.current = controller;
        const { backoffMs, fetchJob, isTerminal, onUpdate, onTerminal, onNotFound, onPollErrorChange } =
          optionsRef.current;
        let terminalJob: T | null = null;
        try {
          const next = await fetchJob(jobId, controller.signal);
          if (!mountedRef.current || generationRef.current !== generation) return;
          backoffIndexRef.current = 0;
          onPollErrorChange?.(false);
          onUpdate(next);
          if (isTerminal(next)) {
            stopPolling();
            terminalJob = next;
          } else {
            scheduleNext(backoffMs[0]);
          }
        } catch (error) {
          if (controller.signal.aborted || !mountedRef.current || generationRef.current !== generation) return;
          if (error instanceof GatewayRequestError && error.status === 404) {
            stopPolling();
            onPollErrorChange?.(false);
            onNotFound(jobId);
            return;
          }
          onPollErrorChange?.(true);
          const nextIndex = Math.min(backoffIndexRef.current + 1, backoffMs.length - 1);
          backoffIndexRef.current = nextIndex;
          scheduleNext(backoffMs[nextIndex] ?? backoffMs[0]);
          return;
        }
        if (terminalJob !== null) {
          try {
            await onTerminal(terminalJob);
          } catch (error: unknown) {
            logger.warn("job poller terminal callback failed", { jobId, error: String(error) });
          }
        }
      };

      scheduleNext(optionsRef.current.backoffMs[0]);
    },
    [stopPolling],
  );

  return { mountedRef, startPolling, stopPolling };
}
