import { useEffect, useState, type Dispatch, type SetStateAction } from "react";

import type { PollScheduler } from "@/ui/lib/use-polling";
import { loadActiveTask, type TaskResponse } from "@/ui/domains/workspace/task-client";
import { TASK_GATEWAY_POLL_OPTIONS, TASK_PROBE_RETRY_MS, TASK_PROBE_UNCONFIRMED } from "./workspace-task-constants";

export function useWorkspaceTaskProbe({
  selectedSymbolId,
  setTask,
  scheduler,
}: {
  selectedSymbolId: string;
  setTask: Dispatch<SetStateAction<TaskResponse | null>>;
  scheduler: PollScheduler;
}) {
  const [taskProbeSymbol, setTaskProbeSymbol] = useState<string | null>(null);
  const [taskProbeNotice, setTaskProbeNotice] = useState<string | null>(null);

  useEffect(() => {
    setTaskProbeNotice(null);
  }, [selectedSymbolId]);

  useEffect(() => {
    let disposed = false;
    let retryTimer: (() => void) | null = null;

    const probe = () => {
      retryTimer?.();
      retryTimer = null;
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
          retryTimer = scheduler.scheduleTimeout(probe, TASK_PROBE_RETRY_MS, TASK_GATEWAY_POLL_OPTIONS);
        });
    };

    probe();
    return () => {
      disposed = true;
      retryTimer?.();
      retryTimer = null;
    };
  }, [scheduler, selectedSymbolId, setTask]);

  return { taskProbeSymbol, taskProbeNotice };
}
