import { useCallback, useEffect, useRef, useState } from "react";

import { logger } from "@/ui/lib/logger";
import { usePollScheduler } from "@/ui/lib/use-polling";
import { useTaskStatusUpdater } from "@/ui/streams/task-status-context";
import { loadTaskEvents, type TaskResponse } from "@/ui/domains/workspace/task-client";
import { useTaskEvents } from "./use-task-events";
import { isActiveTask, toWorkspaceTaskStatus } from "./workspace-controller-utils";
import { useWorkspaceTaskPolling } from "./use-workspace-task-polling";
import { useWorkspaceTaskProbe } from "./use-workspace-task-probe";

/**
 * 分析任务域：探测进行中的任务、轮询它的进度与过程事件、启动/取消那两个在飞旗标。
 *
 * 它与报告域只有一条接触面——任务落地时说"这份报告该重读了"（`onTaskSettled`），
 * 报告缓存长什么样、列表怎么刷新都不归它管。
 */
export function useWorkspaceTask({
  selectedSymbolId,
  onTaskSettled,
}: {
  selectedSymbolId: string;
  /** 任务到终态且写出了报告：作废那格详情并重读列表；完成态自动切往报告页签呈现新报告。 */
  onTaskSettled: (reportId: string, status: TaskResponse["status"]) => void;
}) {
  const scheduler = usePollScheduler();
  const setTaskStatus = useTaskStatusUpdater();
  const [task, setTask] = useState<TaskResponse | null>(null);
  const selectedSymbolRef = useRef(selectedSymbolId);
  selectedSymbolRef.current = selectedSymbolId;
  const currentTaskIdRef = useRef<string | null>(null);
  currentTaskIdRef.current = task?.task_id ?? null;
  // 过程事件那份状态在 `use-task-events`：累积上限、切任务清空，以及"这次没读到"那个独立旗标。
  const { taskEvents, taskEventsUnavailable, sinceSeqRef, resetForTask, absorb, markUnavailable } = useTaskEvents();
  const [startingSymbols, setStartingSymbols] = useState<Set<string>>(() => new Set());
  const [cancellingTaskIds, setCancellingTaskIds] = useState<Set<string>>(() => new Set());
  const isStarting = startingSymbols.has(selectedSymbolId);
  const isCancelling = Boolean(task && cancellingTaskIds.has(task.task_id));

  const setIsStarting = useCallback((active: boolean, symbol = selectedSymbolRef.current) => {
    setStartingSymbols((current) => {
      if (active === current.has(symbol)) return current;
      const next = new Set(current);
      if (active) next.add(symbol);
      else next.delete(symbol);
      return next;
    });
  }, []);

  const setIsCancelling = useCallback((active: boolean, taskId?: string) => {
    const resolvedId = taskId ?? "";
    if (!resolvedId) return;
    setCancellingTaskIds((current) => {
      if (active === current.has(resolvedId)) return current;
      const next = new Set(current);
      if (active) next.add(resolvedId);
      else next.delete(resolvedId);
      return next;
    });
  }, []);

  const { taskProbeSymbol, taskProbeNotice } = useWorkspaceTaskProbe({ selectedSymbolId, setTask, scheduler });
  const { taskPollNotice, eventsPollInFlightRef } = useWorkspaceTaskPolling({
    selectedSymbolId,
    task,
    setTask,
    resetForTask,
    absorb,
    markUnavailable,
    sinceSeqRef,
    scheduler,
  });
  const settledTaskIdRef = useRef<string | null>(null);
  const failedEventsTaskIdRef = useRef<string | null>(null);

  useEffect(() => {
    setTaskStatus(toWorkspaceTaskStatus(task));
  }, [setTaskStatus, task]);

  useEffect(() => {
    setTask(null);
    resetForTask();
    settledTaskIdRef.current = null;
    failedEventsTaskIdRef.current = null;
  }, [resetForTask, selectedSymbolId]);

  useEffect(() => {
    if (
      task &&
      task.symbol === selectedSymbolId &&
      !isActiveTask(task) &&
      task.report_id &&
      (task.status === "completed" || task.status === "failed" || task.status === "cancelled") &&
      settledTaskIdRef.current !== task.task_id
    ) {
      settledTaskIdRef.current = task.task_id;
      onTaskSettled(task.report_id, task.status);
    }
  }, [onTaskSettled, selectedSymbolId, task]);

  useEffect(() => {
    if (
      !task ||
      task.symbol !== selectedSymbolId ||
      task.status !== "failed" ||
      failedEventsTaskIdRef.current === task.task_id
    ) {
      return;
    }
    const failedTaskId = task.task_id;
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
  }, [absorb, markUnavailable, selectedSymbolId, sinceSeqRef, task]);

  /**
   * 过程事件那行「这次没读到」的就地重试。
   *
   * 轮询每 `TASK_POLL_INTERVAL_MS` 本来就会再试一次，但失败期间那一行**没有任何出路**，
   * 而"再问一次"恰恰是最常见的处置。失败时什么都不做：那一格的旗标本来就还立着（`absorb` 成功才清它）。
   */
  const retryTaskEvents = useCallback(() => {
    const id = task && (isActiveTask(task) || task.status === "failed") ? task.task_id : null;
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
  }, [absorb, eventsPollInFlightRef, sinceSeqRef, task]);

  return {
    task,
    setTask,
    isStarting,
    setIsStarting,
    isCancelling,
    setIsCancelling,
    group: {
      task,
      taskConfirmed: taskProbeSymbol === selectedSymbolId,
      taskProbeNotice,
      taskPollNotice,
      taskEvents,
      taskEventsUnavailable,
      retryTaskEvents,
      isStarting,
      isCancelling,
      isRunning: isActiveTask(task),
    },
  };
}
