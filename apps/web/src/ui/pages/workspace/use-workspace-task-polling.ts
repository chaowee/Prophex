import { useEffect, useRef, useState, type Dispatch, type MutableRefObject, type SetStateAction } from "react";

import type { PollScheduler } from "@/ui/lib/use-polling";
import {
  loadTask,
  loadTaskEvents,
  type RuntimeEventResponse,
  type TaskResponse,
} from "@/ui/domains/workspace/task-client";
import { isActiveTask } from "./workspace-controller-utils";
import { TASK_GATEWAY_POLL_OPTIONS, TASK_POLL_INTERVAL_MS, TASK_POLL_UNCONFIRMED } from "./workspace-task-constants";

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
  const [taskPollNotice, setTaskPollNotice] = useState<string | null>(null);
  const eventsPollInFlightRef = useRef(false);

  useEffect(() => {
    setTaskPollNotice(null);
    eventsPollInFlightRef.current = false;
  }, [selectedSymbolId]);

  useEffect(() => {
    // 任务到终态或消失后清除"同步失败"提示。
    if (!task || !isActiveTask(task)) setTaskPollNotice(null);
  }, [task]);

  const activeTaskId = task && isActiveTask(task) ? task.task_id : null;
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
    const cancelPoll = scheduler.scheduleInterval(refreshTask, TASK_POLL_INTERVAL_MS, {
      ...TASK_GATEWAY_POLL_OPTIONS,
      immediate: true,
    });
    return () => {
      disposed = true;
      eventsPollInFlightRef.current = false;
      cancelPoll();
    };
  }, [activeTaskId, absorb, markUnavailable, resetForTask, scheduler, selectedSymbolId, setTask, sinceSeqRef]);

  return { taskPollNotice, eventsPollInFlightRef };
}
