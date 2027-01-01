import { useEffect } from "react";

import { GatewayRequestError, keyFact } from "@/ui/lib/gateway-client";
import { usePollScheduler } from "@/ui/lib/use-polling";
import { useOptionalNotify } from "@/ui/notifications/notification-contract";
import { loadTask, type TaskResponse } from "./task-client";

const BACKGROUND_POLL_BACKOFF_MS = [2_000, 3_000, 5_000, 8_000] as const;

function isTaskActive(task: TaskResponse | null | undefined): boolean {
  return task?.status === "queued" || task?.status === "running";
}

/** 壳层后台标的轮询：为非前台聚焦标的（或工作台卸载后的全部活跃标的）提供带 AbortSignal 与退避的轮询。 */
export function useTacticalBackgroundPoller({
  backgroundKey,
  registerTask,
  clearSymbolTask,
}: {
  backgroundKey: string;
  registerTask: (task: TaskResponse) => void;
  clearSymbolTask: (symbol: string) => void;
}) {
  const scheduler = usePollScheduler();
  const notify = useOptionalNotify();

  useEffect(() => {
    if (!backgroundKey) return;
    const entries = backgroundKey.split("|").map((pair) => {
      const idx = pair.indexOf(":");
      return { symbol: pair.slice(0, idx), taskId: pair.slice(idx + 1) };
    });
    let disposed = false;
    const controllers = new Map<string, AbortController>();
    const backoffIndices = new Map<string, number>();
    const cancels = new Map<string, () => void>();

    const scheduleOne = (symbol: string, taskId: string, delayMs: number) => {
      if (disposed) return;
      cancels.get(taskId)?.();
      cancels.set(
        taskId,
        scheduler.scheduleTimeout(
          () => {
            if (disposed) return;
            controllers.get(taskId)?.abort();
            const controller = new AbortController();
            controllers.set(taskId, controller);
            void loadTask(taskId, { signal: controller.signal })
              .then((nextTask) => {
                if (disposed || controller.signal.aborted) return;
                backoffIndices.set(taskId, 0);
                registerTask(nextTask);
                if (!isTaskActive(nextTask)) {
                  if (nextTask.status === "failed") {
                    notify?.error(keyFact("{symbol} 后台分析失败。", { symbol }), {
                      key: `bg-task:${taskId}`,
                      scope: "global",
                    });
                  } else if (nextTask.status === "completed") {
                    notify?.success(keyFact("{symbol} 后台分析已完成，切换标的即可查看新报告。", { symbol }), {
                      key: `bg-task:${taskId}`,
                      scope: "global",
                    });
                  }
                  return;
                }
                scheduleOne(symbol, taskId, BACKGROUND_POLL_BACKOFF_MS[0]);
              })
              .catch((error: unknown) => {
                if (disposed || controller.signal.aborted) return;
                if (error instanceof GatewayRequestError && error.status === 404) {
                  clearSymbolTask(symbol);
                  notify?.error(keyFact("{symbol} 后台分析任务已失联（网关可能已重启），请重新发起。", { symbol }), {
                    key: `bg-task:${taskId}`,
                    scope: "global",
                  });
                  return;
                }
                const nextIdx = Math.min((backoffIndices.get(taskId) ?? 0) + 1, BACKGROUND_POLL_BACKOFF_MS.length - 1);
                backoffIndices.set(taskId, nextIdx);
                scheduleOne(symbol, taskId, BACKGROUND_POLL_BACKOFF_MS[nextIdx] ?? BACKGROUND_POLL_BACKOFF_MS[0]);
              });
          },
          delayMs,
          { pauseWhenHidden: true, pauseWhenGatewayOffline: true, runOnResume: true },
        ),
      );
    };

    for (const { symbol, taskId } of entries) {
      scheduleOne(symbol, taskId, BACKGROUND_POLL_BACKOFF_MS[0]);
    }
    return () => {
      disposed = true;
      for (const cancel of cancels.values()) cancel();
      for (const controller of controllers.values()) controller.abort();
    };
  }, [backgroundKey, clearSymbolTask, notify, registerTask, scheduler]);
}
