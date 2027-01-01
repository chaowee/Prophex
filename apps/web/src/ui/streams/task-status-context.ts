import { createContext, useContext } from "react";
import type { Dispatch, SetStateAction } from "react";

/** 工作台任务这一格的粗粒度状态（`idle` / 运行中 / 取消中 / 恢复中 / 降级）。 */
export type WorkspaceTaskStatus = "idle" | "running" | "cancelling" | "recovering" | "degraded";

// 这个 context 是工作台状态的**粗粒度侧信道**（挂起/运行中/失败/完成），刻意与内侧细粒度的
// 分析进度条解耦：进度条直接消费 task events 逐步渲染，不因为给一个 tab 的入口充血就去同步
// 这套粗状态，反过来也一样。改一边不会强行带动另一边。
interface TaskStatusContextValue {
  status: WorkspaceTaskStatus;
  setStatus: Dispatch<SetStateAction<WorkspaceTaskStatus>>;
}

export const TaskStatusContext = createContext<TaskStatusContextValue | null>(null);

function useTaskStatus(): TaskStatusContextValue {
  const ctx = useContext(TaskStatusContext);
  if (!ctx) throw new Error("useTaskStatus must be used within TaskStatusProvider");
  return ctx;
}

export function useTaskStatusUpdater(): Dispatch<SetStateAction<WorkspaceTaskStatus>> {
  return useTaskStatus().setStatus;
}

export function useOptionalTaskStatus(): WorkspaceTaskStatus {
  return useContext(TaskStatusContext)?.status ?? "idle";
}
