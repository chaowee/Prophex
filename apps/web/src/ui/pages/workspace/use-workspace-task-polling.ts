import { useEffect, useRef, useState, type Dispatch, type MutableRefObject, type SetStateAction } from "react";

import { GatewayRequestError, keyFact } from "@/ui/lib/gateway-client";
import type { PollScheduler } from "@/ui/lib/use-polling";
import { useOptionalNotify } from "@/ui/notifications/notification-contract";
import {
  loadTask,
  loadTaskEvents,
  type RuntimeEventResponse,
  type TaskResponse,
} from "@/ui/domains/workspace/task-client";
import { isActiveTask } from "./workspace-controller-utils";
import { TASK_GATEWAY_POLL_OPTIONS, TASK_POLL_INTERVAL_MS, TASK_POLL_UNCONFIRMED } from "./workspace-task-constants";

const TASK_POLL_BACKOFF_MS = [TASK_POLL_INTERVAL_MS, 3_000, 5_000, 8_000] as const;

export function useWorkspaceTaskPolling({
  selectedSymbolId,
  task,
  setTask,
  resetForTask,
  absorb,
  markUnavailable,
  sinceSeqRef,
  scheduler,
}: {
  selectedSymbolId: string;
  task: TaskResponse | null;
  setTask: Dispatch<SetStateAction<TaskResponse | null>>;
  resetForTask: () => void;
  absorb: (items: RuntimeEventResponse[]) => void;
  markUnavailable: () => void;
  sinceSeqRef: MutableRefObject<number>;
  scheduler: PollScheduler;
}) {
  const notify = useOptionalNotify();
  const [taskPollNotice, setTaskPollNotice] = useState<string | null>(null);
  const eventsPollInFlightRef = useRef(false);

  useEffect(() => {
    setTaskPollNotice(null);
    eventsPollInFlightRef.current = false;
  }, [selectedSymbolId]);

  useEffect(() => {
    if (!task || !isActiveTask(task)) setTaskPollNotice(null);
  }, [task]);

  const activeTaskId = task && task.symbol === selectedSymbolId && isActiveTask(task) ? task.task_id : null;
  useEffect(() => {
    if (!activeTaskId) return;
    let disposed = false;
    let backoffIndex = 0;
    let cancelTimer: (() => void) | null = null;
    let taskAbort: AbortController | null = null;
    let eventsAbort: AbortController | null = null;
    eventsPollInFlightRef.current = false;
    resetForTask();

    const scheduleNext = (delayMs: number) => {
      if (disposed) return;
      cancelTimer?.();
      cancelTimer = scheduler.scheduleTimeout(
        () => {
          cancelTimer = null;
          pollOnce();
        },
        delayMs,
        TASK_GATEWAY_POLL_OPTIONS,
      );
    };

    const pollOnce = () => {
      if (disposed) return;
      taskAbort?.abort();
      const nextTaskAbort = new AbortController();
      taskAbort = nextTaskAbort;
      void loadTask(activeTaskId, { signal: nextTaskAbort.signal })
        .then((nextTask) => {
          if (disposed || nextTaskAbort.signal.aborted || nextTask.symbol !== selectedSymbolId) return;
          backoffIndex = 0;
          setTask(nextTask);
          setTaskPollNotice((current) => (current === TASK_POLL_UNCONFIRMED ? null : current));
          if (isActiveTask(nextTask)) {
            scheduleNext(TASK_POLL_BACKOFF_MS[0]);
          }
        })
        .catch((error: unknown) => {
          if (disposed || nextTaskAbort.signal.aborted) return;
          if (error instanceof GatewayRequestError && error.status === 404) {
            disposed = true;
            cancelTimer?.();
            cancelTimer = null;
            resetForTask();
            setTask(null);
            setTaskPollNotice(null);
            notify?.error(keyFact("分析任务已失联（网关可能已重启），请重新发起。"), {
              key: `task-lost:${activeTaskId}`,
              scope: "workspace",
            });
            return;
          }
          setTaskPollNotice((current) => current ?? TASK_POLL_UNCONFIRMED);
          backoffIndex = Math.min(backoffIndex + 1, TASK_POLL_BACKOFF_MS.length - 1);
          scheduleNext(TASK_POLL_BACKOFF_MS[backoffIndex] ?? TASK_POLL_BACKOFF_MS[0]);
        });

      if (!eventsPollInFlightRef.current) {
        eventsPollInFlightRef.current = true;
        eventsAbort?.abort();
        const nextEventsAbort = new AbortController();
        eventsAbort = nextEventsAbort;
        void loadTaskEvents(activeTaskId, sinceSeqRef.current, { signal: nextEventsAbort.signal })
          .then((items) => {
            if (disposed || nextEventsAbort.signal.aborted) return;
            absorb(items);
          })
          .catch(() => {
            if (!disposed && !nextEventsAbort.signal.aborted) markUnavailable();
          })
          .finally(() => {
            eventsPollInFlightRef.current = false;
          });
      }
    };

    pollOnce();
    return () => {
      disposed = true;
      eventsPollInFlightRef.current = false;
      cancelTimer?.();
      cancelTimer = null;
      taskAbort?.abort();
      eventsAbort?.abort();
    };
  }, [activeTaskId, absorb, markUnavailable, notify, resetForTask, scheduler, selectedSymbolId, setTask, sinceSeqRef]);

  return { taskPollNotice, eventsPollInFlightRef };
}
