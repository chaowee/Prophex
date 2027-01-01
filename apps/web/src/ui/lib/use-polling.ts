import { useCallback, useEffect, useRef } from "react";

import { GatewayRequestError } from "@/ui/lib/gateway-client";
import { logger } from "@/ui/lib/logger";

/** 网关在线态事件：`detail` 为 `true` / `false` / `null`（未知）。由网关状态控制器派发。 */
export const GATEWAY_STATUS_EVENT = "prophex:gateway-status";

export interface PollScheduleOptions {
  /** 页面隐藏时暂停，回到前台后立即补跑一次。默认 true。 */
  pauseWhenHidden?: boolean;
  /** 网关明确离线时暂停，恢复在线后立即补跑一次。默认 true。 */
  pauseWhenGatewayOffline?: boolean;
  /** 暂停恢复后是否立即执行一次待跑任务。默认 true。 */
  runOnResume?: boolean;
}

interface IntervalPollScheduleOptions extends PollScheduleOptions {
  /** 启动时是否立刻执行一次（如分析任务首次进入运行态）。 */
  immediate?: boolean;
}

export interface PollScheduler {
  /** 反复执行 `callback`，直到取消；返回取消函数。 */
  scheduleInterval(callback: () => void, intervalMs: number, options?: IntervalPollScheduleOptions): () => void;
  /** 延迟执行一次 `callback`，直到取消；返回取消函数。 */
  scheduleTimeout(callback: () => void, delayMs: number, options?: PollScheduleOptions): () => void;
  /** 取消本调度器名下的全部定时任务。 */
  cancelAll(): void;
}

interface ResolvedPollScheduleOptions {
  pauseWhenHidden: boolean;
  pauseWhenGatewayOffline: boolean;
  runOnResume: boolean;
}

interface ScheduledTask {
  kind: "interval" | "timeout";
  callback: () => void;
  intervalMs: number;
  delayMs: number;
  options: ResolvedPollScheduleOptions;
  timer: number | null;
  paused: boolean;
  canceled: boolean;
  immediate: boolean;
}

type PauseChangeReason = "visibility" | "gateway" | "reset";

let gatewayOnline: boolean | null = null;
let pauseBridgeBound = false;
const pauseSubscribers = new Set<(reason: PauseChangeReason) => void>();

function isDocumentHidden(): boolean {
  return typeof document !== "undefined" && document.visibilityState === "hidden";
}

function notifyPauseChange(reason: PauseChangeReason): void {
  for (const subscriber of [...pauseSubscribers]) subscriber(reason);
}

function setGatewayOnline(next: boolean | null): void {
  if (gatewayOnline === next) return;
  gatewayOnline = next;
  notifyPauseChange("gateway");
}

function ensurePauseBridge(): void {
  if (pauseBridgeBound || typeof window === "undefined") return;
  pauseBridgeBound = true;
  window.addEventListener(GATEWAY_STATUS_EVENT, (event) => {
    const detail = (event as CustomEvent<unknown>).detail;
    setGatewayOnline(typeof detail === "boolean" ? detail : null);
  });
  window.addEventListener("prophex:test-reset", () => {
    gatewayOnline = null;
    notifyPauseChange("reset");
  });
  if (typeof document !== "undefined") {
    document.addEventListener("visibilitychange", () => notifyPauseChange("visibility"));
  }
}

if (typeof window !== "undefined") ensurePauseBridge();

function resolveOptions(options: PollScheduleOptions): ResolvedPollScheduleOptions {
  return {
    pauseWhenHidden: options.pauseWhenHidden ?? true,
    pauseWhenGatewayOffline: options.pauseWhenGatewayOffline ?? true,
    runOnResume: options.runOnResume ?? true,
  };
}

class PollSchedulerImpl implements PollScheduler {
  private readonly tasks = new Set<ScheduledTask>();
  private subscribed = false;
  private readonly handlePauseChange = (reason: PauseChangeReason): void => this.reconcile(reason);

  scheduleInterval(callback: () => void, intervalMs: number, options: IntervalPollScheduleOptions = {}): () => void {
    ensurePauseBridge();
    const task = this.addTask({
      kind: "interval",
      callback,
      intervalMs,
      delayMs: 0,
      options: resolveOptions(options),
      timer: null,
      paused: false,
      canceled: false,
      immediate: options.immediate ?? false,
    });
    return () => this.cancel(task);
  }

  scheduleTimeout(callback: () => void, delayMs: number, options: PollScheduleOptions = {}): () => void {
    ensurePauseBridge();
    const task = this.addTask({
      kind: "timeout",
      callback,
      intervalMs: 0,
      delayMs,
      options: resolveOptions(options),
      timer: null,
      paused: false,
      canceled: false,
      immediate: false,
    });
    return () => this.cancel(task);
  }

  cancelAll(): void {
    for (const task of [...this.tasks]) this.cancel(task);
  }

  private addTask(task: ScheduledTask): ScheduledTask {
    this.tasks.add(task);
    this.ensureSubscribed();
    this.activate(task, true);
    return task;
  }

  private ensureSubscribed(): void {
    if (this.subscribed) return;
    this.subscribed = true;
    pauseSubscribers.add(this.handlePauseChange);
  }

  private maybeUnsubscribe(): void {
    if (this.tasks.size > 0 || !this.subscribed) return;
    this.subscribed = false;
    pauseSubscribers.delete(this.handlePauseChange);
  }

  private isPaused(task: ScheduledTask): boolean {
    return (
      (task.options.pauseWhenHidden && isDocumentHidden()) ||
      (task.options.pauseWhenGatewayOffline && gatewayOnline === false)
    );
  }

  private activate(task: ScheduledTask, initial: boolean): void {
    if (task.canceled) return;
    if (this.isPaused(task)) {
      task.paused = true;
      return;
    }
    task.paused = false;
    if (task.kind === "interval") {
      if ((initial && task.immediate) || (!initial && task.options.runOnResume)) {
        task.immediate = false;
        task.callback();
        if (task.canceled) return;
      }
      this.startInterval(task);
      return;
    }
    if (initial || !task.options.runOnResume) {
      this.startTimeout(task);
      return;
    }
    this.finishTimeout(task);
  }

  private reconcile(reason: PauseChangeReason): void {
    for (const task of [...this.tasks]) {
      if (task.canceled) continue;
      if (this.isPaused(task)) {
        if (!task.paused) {
          task.paused = true;
          this.clearTimer(task);
        }
        continue;
      }
      if (task.paused) {
        this.activate(task, false);
        continue;
      }
      // 页面可见性事件可能没赶上隐藏那一边（例如测试直接改 visibilityState）：
      // 回到前台仍按约定补跑一次，与原先各模块自己的 visible 监听一致。
      if (
        reason === "visibility" &&
        task.kind === "interval" &&
        task.options.pauseWhenHidden &&
        task.options.runOnResume
      ) {
        task.callback();
      }
    }
  }

  private startInterval(task: ScheduledTask): void {
    if (task.canceled || task.timer !== null) return;
    task.timer = window.setInterval(() => {
      if (task.canceled) return;
      if (this.isPaused(task)) {
        task.paused = true;
        this.clearTimer(task);
        return;
      }
      task.callback();
    }, task.intervalMs);
  }

  private startTimeout(task: ScheduledTask): void {
    if (task.canceled || task.timer !== null) return;
    task.timer = window.setTimeout(() => {
      if (task.canceled) return;
      task.timer = null;
      if (this.isPaused(task)) {
        task.paused = true;
        return;
      }
      this.removeTask(task);
      task.callback();
    }, task.delayMs);
  }

  private finishTimeout(task: ScheduledTask): void {
    if (task.canceled) return;
    this.clearTimer(task);
    this.removeTask(task);
    task.callback();
  }

  private clearTimer(task: ScheduledTask): void {
    if (task.timer === null) return;
    if (task.kind === "interval") window.clearInterval(task.timer);
    else window.clearTimeout(task.timer);
    task.timer = null;
  }

  private removeTask(task: ScheduledTask): void {
    this.tasks.delete(task);
    this.maybeUnsubscribe();
  }

  private cancel(task: ScheduledTask): void {
    if (task.canceled) return;
    task.canceled = true;
    this.clearTimer(task);
    this.removeTask(task);
  }
}

/** 创建一个可统一取消、共享可见性与网关在线态暂停的调度器。 */
export function createPollScheduler(): PollScheduler {
  return new PollSchedulerImpl();
}

/** 组件级的共享调度器；卸载时取消本组件名下的全部定时任务。 */
export function usePollScheduler(): PollScheduler {
  const schedulerRef = useRef<PollScheduler | null>(null);
  if (schedulerRef.current === null) schedulerRef.current = createPollScheduler();
  const scheduler = schedulerRef.current;
  useEffect(() => () => scheduler.cancelAll(), [scheduler]);
  return scheduler;
}

interface UseVisibilityIntervalPollOptions {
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
 * 页面可见性感知的防重入轮询：切到后台标签页或网关离线时暂停定时器，回到前景/在线时立刻补查一次，
 * 并保证同一时刻最多一条请求在飞。
 */
export function useVisibilityIntervalPoll({
  active,
  intervalMs,
  immediate = false,
  resetKey,
  poll,
}: UseVisibilityIntervalPollOptions): void {
  const scheduler = usePollScheduler();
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
    const cancel = scheduler.scheduleInterval(runOnce, intervalMs, {
      immediate,
      pauseWhenHidden: true,
      pauseWhenGatewayOffline: true,
      runOnResume: true,
    });
    return () => {
      disposed = true;
      cancel();
    };
  }, [active, immediate, intervalMs, resetKey, scheduler]);
}

interface UseBackoffJobPollerOptions<T> {
  backoffMs: readonly [number, ...number[]];
  fetchJob: (jobId: string, signal: AbortSignal) => Promise<T>;
  isTerminal: (job: T) => boolean;
  onUpdate: (job: T) => void;
  onTerminal: (job: T) => void | Promise<void>;
  onNotFound: (jobId: string, error?: unknown) => void;
  onPollErrorChange?: (hasError: boolean) => void;
  onPollError?: (error: unknown) => void;
}

/**
 * 带代际序号、AbortController 与阶梯退避的后台任务轮询器。
 * 遇到 404 时立即停表并触发 `onNotFound`；其它瞬态错误按 `backoffMs` 退避重试。
 * 页面隐藏或网关离线时由共享调度器暂停，恢复后立即补查。
 */
export function useBackoffJobPoller<T>(options: UseBackoffJobPollerOptions<T>) {
  const scheduler = usePollScheduler();
  const mountedRef = useRef(true);
  const cancelTimerRef = useRef<(() => void) | null>(null);
  const abortRef = useRef<AbortController | null>(null);
  const generationRef = useRef(0);
  const backoffIndexRef = useRef(0);
  const optionsRef = useRef(options);
  optionsRef.current = options;

  const stopPolling = useCallback(() => {
    generationRef.current += 1;
    cancelTimerRef.current?.();
    cancelTimerRef.current = null;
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
        cancelTimerRef.current?.();
        cancelTimerRef.current = scheduler.scheduleTimeout(
          () => {
            cancelTimerRef.current = null;
            void pollOnce();
          },
          delayMs,
          { pauseWhenHidden: true, pauseWhenGatewayOffline: true, runOnResume: true },
        );
      };

      const pollOnce = async () => {
        if (!mountedRef.current || generationRef.current !== generation) return;
        const controller = new AbortController();
        abortRef.current = controller;
        const { backoffMs, fetchJob, isTerminal, onUpdate, onTerminal, onNotFound, onPollErrorChange, onPollError } =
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
            onNotFound(jobId, error);
            return;
          }
          onPollErrorChange?.(true);
          onPollError?.(error);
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
    [scheduler, stopPolling],
  );

  return { mountedRef, startPolling, stopPolling };
}
