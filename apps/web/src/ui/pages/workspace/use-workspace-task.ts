import { useCallback, useEffect, useRef, type SetStateAction } from "react";

import { logger } from "@/ui/lib/logger";
import { usePollScheduler } from "@/ui/lib/use-polling";
import { useTaskStatusUpdater } from "@/ui/streams/task-status-context";
import { loadTaskEvents, type TaskResponse } from "@/ui/domains/workspace/task-client";
import type { TacticalTaskRuntime } from "@/ui/domains/workspace/tactical-task-runtime-contract";
import { useTacticalTaskRuntime } from "@/ui/domains/workspace/use-tactical-task-runtime";
import { useTaskEvents } from "./use-task-events";
import { isActiveTask, toWorkspaceTaskStatus } from "./workspace-controller-utils";
import { useWorkspaceTaskPolling } from "./use-workspace-task-polling";
import { useWorkspaceTaskProbe } from "./use-workspace-task-probe";

/**
 * 工作台当前标的任务视图：消费壳层单一 `TacticalTaskRuntime`，负责前台过程事件流、
 * 首次活跃探测以及终态报告落地回调（`onTaskSettled`）。
 */
export function useWorkspaceTask({
  selectedSymbolId,
  tacticalRuntime,
  onTaskSettled,
}: {
  selectedSymbolId: string;
  tacticalRuntime?: TacticalTaskRuntime;
  onTaskSettled: (reportId: string, status: TaskResponse["status"]) => void;
}) {
  const scheduler = usePollScheduler();
  const setTaskStatus = useTaskStatusUpdater();
  const fallbackRuntime = useTacticalTaskRuntime({
    focusedSymbolId: selectedSymbolId,
    foregroundMounted: !tacticalRuntime,
  });
  const runtime = tacticalRuntime ?? fallbackRuntime;
  const runtimeRef = useRef(runtime);
  runtimeRef.current = runtime;

  const selectedSymbolRef = useRef(selectedSymbolId);
  selectedSymbolRef.current = selectedSymbolId;
  const symbolTask = runtime.tasksBySymbol[selectedSymbolId] ?? null;
  const currentTaskIdRef = useRef<string | null>(null);
  currentTaskIdRef.current = symbolTask?.task_id ?? null;

  const setTask = useCallback((action: SetStateAction<TaskResponse | null>) => {
    const activeRuntime = runtimeRef.current;
    const symbol = selectedSymbolRef.current;
    const current = activeRuntime.tasksBySymbol[symbol] ?? null;
    const next = typeof action === "function" ? action(current) : action;
    if (next === null) {
      activeRuntime.clearSymbolTask(symbol);
    } else {
      activeRuntime.registerTask(next);
    }
  }, []);

  const setIsStarting = useCallback((active: boolean, symbol = selectedSymbolRef.current) => {
    runtimeRef.current.setSymbolStarting(symbol, active);
  }, []);

  const setIsCancelling = useCallback((active: boolean, taskId?: string) => {
    if (taskId) runtimeRef.current.setTaskCancelling(taskId, active);
  }, []);

  const { taskEvents, taskEventsUnavailable, sinceSeqRef, resetForTask, absorb, markUnavailable } = useTaskEvents();
  const isStarting = runtime.startingSymbols.has(selectedSymbolId);
  const isCancelling = Boolean(symbolTask && runtime.cancellingTaskIds.has(symbolTask.task_id));

  const { taskProbeSymbol, taskProbeNotice } = useWorkspaceTaskProbe({ selectedSymbolId, setTask, scheduler });
  const { taskPollNotice, eventsPollInFlightRef } = useWorkspaceTaskPolling({
    selectedSymbolId,
    task: symbolTask,
    setTask,
    resetForTask,
    absorb,
    markUnavailable,
    sinceSeqRef,
    scheduler,
  });
  const settledTaskIdRef = useRef<string | null>(null);
  const failedEventsTaskIdRef = useRef<string | null>(null);
  const hasAnyActive = runtime.activeSymbols.length > 0 || runtime.startingSymbols.size > 0;

  useEffect(() => {
    const currentStatus = toWorkspaceTaskStatus(symbolTask);
    setTaskStatus(currentStatus === "running" || hasAnyActive ? "running" : currentStatus);
  }, [hasAnyActive, setTaskStatus, symbolTask]);

  useEffect(() => () => setTaskStatus("idle"), [setTaskStatus]);

  useEffect(() => {
    resetForTask();
    settledTaskIdRef.current = null;
    failedEventsTaskIdRef.current = null;
  }, [resetForTask, selectedSymbolId]);

  useEffect(() => {
    if (
      symbolTask &&
      !isActiveTask(symbolTask) &&
      symbolTask.report_id &&
      (symbolTask.status === "completed" || symbolTask.status === "failed" || symbolTask.status === "cancelled") &&
      settledTaskIdRef.current !== symbolTask.task_id
    ) {
      settledTaskIdRef.current = symbolTask.task_id;
      onTaskSettled(symbolTask.report_id, symbolTask.status);
    }
  }, [onTaskSettled, symbolTask]);

  useEffect(() => {
    if (!symbolTask || symbolTask.status !== "failed" || failedEventsTaskIdRef.current === symbolTask.task_id) {
      return;
    }
    const failedTaskId = symbolTask.task_id;
    failedEventsTaskIdRef.current = failedTaskId;
    let disposed = false;
    void Promise.resolve(loadTaskEvents(failedTaskId, sinceSeqRef.current))
      .then((items) => {
        if (!disposed && Array.isArray(items)) absorb(items);
      })
      .catch(() => {
        if (!disposed) markUnavailable();
      });
    return () => {
      disposed = true;
    };
  }, [absorb, markUnavailable, sinceSeqRef, symbolTask]);

  const retryTaskEvents = useCallback(() => {
    const id = symbolTask && (isActiveTask(symbolTask) || symbolTask.status === "failed") ? symbolTask.task_id : null;
    if (id === null || eventsPollInFlightRef.current) return;
    const requestSymbol = selectedSymbolRef.current;
    eventsPollInFlightRef.current = true;
    void loadTaskEvents(id, sinceSeqRef.current)
      .then((items) => {
        if (selectedSymbolRef.current !== requestSymbol || currentTaskIdRef.current !== id) return;
        absorb(items);
      })
      .catch((error: unknown) => {
        logger.debug("retry task events failed", { taskId: id, error: String(error) });
      })
      .finally(() => {
        eventsPollInFlightRef.current = false;
      });
  }, [absorb, eventsPollInFlightRef, sinceSeqRef, symbolTask]);

  return {
    task: symbolTask,
    setTask,
    registerTask: runtime.registerTask,
    isStarting,
    setIsStarting,
    isCancelling,
    setIsCancelling,
    group: {
      task: symbolTask,
      taskConfirmed: taskProbeSymbol === selectedSymbolId,
      taskProbeNotice,
      taskPollNotice,
      taskEvents,
      taskEventsUnavailable,
      retryTaskEvents,
      isStarting,
      isCancelling,
      isRunning: isActiveTask(symbolTask),
    },
  };
}
