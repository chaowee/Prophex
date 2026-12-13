import { useCallback, useEffect, useRef, useState } from "react";

import { zhKey } from "@/ui/lib/i18n/ui-language";
import { logger } from "@/ui/lib/logger";
import { useTaskStatusUpdater } from "@/ui/streams/task-status-context";
import { loadActiveTask, loadTask, loadTaskEvents, type TaskResponse } from "./task-client";
import { useTaskEvents } from "./use-task-events";
import { isActiveTask, toWorkspaceTaskStatus } from "./workspace-controller-utils";

const TASK_POLL_INTERVAL_MS = 2_000;

/**
 * 任务状态的两句"没问到"：它们是**可恢复**的读数，恢复了就该自己撤掉。
 *
 * 只写不清会让"无法确认是否有进行中的分析任务。"一直挂在开始按钮下方，而同一屏的状态行
 * 还在说「正在确认任务状态…」——两个说法互相打脸，且"开始分析"永久灰着没有出路。
 * 清的时候只清**自己那一句**（兄弟写者共用一个槽位），并且只进灰态提示，不占顶部告警槽。
 */
const TASK_PROBE_UNCONFIRMED = zhKey("无法确认是否有进行中的分析任务。");
const TASK_POLL_UNCONFIRMED = zhKey("无法同步任务状态。");
/** 一次探测失败后的重试间隔：网关刚启动/短暂抖动不该让「开始分析」永久灰着。 */
const TASK_PROBE_RETRY_MS = 5_000;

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
  const setTaskStatus = useTaskStatusUpdater();
  const [task, setTask] = useState<TaskResponse | null>(null);
  const [taskProbeSymbol, setTaskProbeSymbol] = useState<string | null>(null);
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
  // 探测失败与轮询失败是两种状态：探测失败说明"这一格还没确认"，落在开始按钮下方；
  // 轮询失败说明"正在跑的任务状态没同步上"，必须落在运行中的进度旁边，不能因为
  // `taskConfirmed` 已经是 true 就消失。任务到终态/消失时轮询句自己撤掉。
  const [taskProbeNotice, setTaskProbeNotice] = useState<string | null>(null);
  const [taskPollNotice, setTaskPollNotice] = useState<string | null>(null);
  const settledTaskIdRef = useRef<string | null>(null);
  const failedEventsTaskIdRef = useRef<string | null>(null);

  useEffect(() => {
    setTaskStatus(toWorkspaceTaskStatus(task));
  }, [setTaskStatus, task]);

  useEffect(() => {
    setTask(null);
    resetForTask();
    setTaskProbeNotice(null);
    setTaskPollNotice(null);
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

  useEffect(() => {
    let disposed = false;
    let retryTimer: ReturnType<typeof setTimeout> | null = null;

    const probe = () => {
      void loadActiveTask(selectedSymbolId)
        .then((activeTask) => {
          if (disposed) return;
          // "问过这一格"与"答说有任务"是两件事：没有进行中任务也是一个答语，
          // 而读取还在飞/还没开始时什么都不知道——那不能读成「待启动」。
          setTaskProbeSymbol(selectedSymbolId);
          if (activeTask?.symbol === selectedSymbolId) setTask(activeTask);
          // 答上来了，上一轮那句"没能确认"就过时了（只清自己那一句）。
          setTaskProbeNotice((current) => (current === TASK_PROBE_UNCONFIRMED ? null : current));
        })
        // 失败不能写进行情/报告的错误位（会挤掉真实错误），但也不能什么都不说：
        // 一次正在跑的分析会因此从界面上消失、"开始分析"恢复可点。这里只补一句
        // "没能确认"，且**不覆盖已有错误**（函数式更新，current 非空就保持原样）。
        // 网关短暂抖动后必须能自己回来：否则 taskConfirmed 永远为 false，开始分析按钮永久灰着。
        .catch(() => {
          if (disposed) return;
          setTaskProbeNotice((current) => current ?? TASK_PROBE_UNCONFIRMED);
          retryTimer = setTimeout(probe, TASK_PROBE_RETRY_MS);
        });
    };

    probe();
    return () => {
      disposed = true;
      if (retryTimer) clearTimeout(retryTimer);
    };
  }, [selectedSymbolId]);

  useEffect(() => {
    // 任务到终态或消失后，"同步失败"不再是一条该留在运行态旁边的提示。
    if (!task || !isActiveTask(task)) setTaskPollNotice(null);
  }, [task]);

  const activeTaskId = task && isActiveTask(task) ? task.task_id : null;
  const eventsPollInFlightRef = useRef(false);
  useEffect(() => {
    if (!activeTaskId) return;
    let disposed = false;
    let taskInFlight = false;
    eventsPollInFlightRef.current = false;
    resetForTask();
    const refreshTask = () => {
      if (!taskInFlight) {
        taskInFlight = true;
        void loadTask(activeTaskId)
          .then((nextTask) => {
            if (disposed || nextTask.symbol !== selectedSymbolId) return;
            setTask(nextTask);
            setTaskPollNotice((current) => (current === TASK_POLL_UNCONFIRMED ? null : current));
          })
          .catch(() => {
            if (!disposed) setTaskPollNotice((current) => current ?? TASK_POLL_UNCONFIRMED);
          })
          .finally(() => {
            taskInFlight = false;
          });
      }
      if (!eventsPollInFlightRef.current) {
        eventsPollInFlightRef.current = true;
        void loadTaskEvents(activeTaskId, sinceSeqRef.current)
          .then((items) => {
            if (disposed) return;
            absorb(items);
          })
          .catch(() => {
            if (!disposed) markUnavailable();
          })
          .finally(() => {
            eventsPollInFlightRef.current = false;
          });
      }
    };
    refreshTask();
    const interval = window.setInterval(() => {
      if (typeof document !== "undefined" && document.visibilityState === "hidden") return;
      refreshTask();
    }, TASK_POLL_INTERVAL_MS);
    const onVisible = () => {
      if (document.visibilityState === "visible") refreshTask();
    };
    document.addEventListener("visibilitychange", onVisible);
    return () => {
      disposed = true;
      eventsPollInFlightRef.current = false;
      document.removeEventListener("visibilitychange", onVisible);
      window.clearInterval(interval);
    };
  }, [activeTaskId, onTaskSettled, selectedSymbolId, resetForTask, absorb, markUnavailable, sinceSeqRef]);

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
  }, [absorb, sinceSeqRef, task]);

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
