import type { TaskResponse } from "@/ui/domains/workspace/task-client";

export function formatTaskElapsed(ms: number | null | undefined) {
  const seconds = Math.max(0, Math.floor((ms ?? 0) / 1000));
  return `${String(Math.floor(seconds / 60)).padStart(2, "0")}:${String(seconds % 60).padStart(2, "0")}`;
}

export function resolveVisibleTaskElapsed(
  progress: TaskResponse["stage_progress"] | null | undefined,
  status: TaskResponse["status"] | null | undefined,
  finishedAt?: string | null,
  nowMs = Date.now(),
) {
  if (!progress) return 0;
  const recorded = progress.current_elapsed_ms ?? 0;
  const isTicking = status === "running" || (status === "cancelled" && !finishedAt);
  if (!isTicking || !progress.current_started_at) return recorded;
  const startedAt = Date.parse(progress.current_started_at);
  return Number.isNaN(startedAt) ? recorded : Math.max(recorded, nowMs - startedAt);
}

/**
 * 这次分析的**总耗时**：从任务开始到"现在"（运行中）或到结束（已完成）。
 *
 * 与 `resolveVisibleTaskElapsed` 是两件事：那个是"当前阶段用了多久"，这个是"整件事用了多久"。
 * 排队中的任务没有 `started_at`（网关在晋升为 running 时才写），返回 `null` —— 界面照实念"尚未开始"，
 * 不许把 00:00 冒充成"刚跑完"。
 */
export function resolveTaskTotalElapsed(
  task: Pick<TaskResponse, "started_at" | "finished_at"> | null | undefined,
  nowMs = Date.now(),
) {
  if (!task?.started_at) return null;
  const startedAt = Date.parse(task.started_at);
  if (Number.isNaN(startedAt)) return null;
  const endedAt = task.finished_at ? Date.parse(task.finished_at) : nowMs;
  return Number.isNaN(endedAt) ? null : Math.max(endedAt - startedAt, 0);
}
