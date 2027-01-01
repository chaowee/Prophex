import type { TaskResponse } from "./task-client";

export interface TacticalTaskSettlement {
  symbol: string;
  taskId: string;
  reportId: string | null;
  status: TaskResponse["status"];
  version: number;
}

/**
 * 壳层战术分析运行时契约（与 `GlobalResearchRuntime` 对等）。
 * 按 `symbol` 维护全部标的的启动、运行、取消与后台轮询生命周期，避免切标的/切页/卸载时丢失追踪。
 */
export interface TacticalTaskRuntime {
  tasksBySymbol: Readonly<Record<string, TaskResponse>>;
  activeSymbols: readonly string[];
  startingSymbols: ReadonlySet<string>;
  cancellingTaskIds: ReadonlySet<string>;
  lastSettled: TacticalTaskSettlement | null;
  registerTask: (task: TaskResponse) => void;
  clearSymbolTask: (symbol: string) => void;
  setSymbolStarting: (symbol: string, active: boolean) => void;
  setTaskCancelling: (taskId: string, active: boolean) => void;
}
