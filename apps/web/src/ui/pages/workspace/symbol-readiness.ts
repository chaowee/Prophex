import type { MarketDataSource } from "@/generated/gateway-contracts";
import { formatStageLabel } from "@/ui/lib/presentation";

import type { MarketSymbolsResponseItem } from "@/ui/domains/workspace/market-client";
import type { TaskResponse } from "@/ui/domains/workspace/task-client";
import { isActiveTask } from "./workspace-controller-utils";

/**
 * 一个交易对的「分析就绪态」。
 *
 * 换标的时任务探测与行情详情都要重新问；它们回来之前，若由各组件各自解释，「待启动 + 可开始」
 * 会先翻成「正在确认 + 灰按钮」，几十毫秒后再翻回来——这就是快速闪烁。就绪态不能由各个
 * 组件各自解释，必须由这一处合并：
 *
 * fresh task / probe ─┐
 * running-task cache ─┼─→ buildSymbolReadiness ─→ statusLabel / canStart / hint
 * watchlist seed ─┤
 * fresh detail ─┘
 *
 * 自选快照是**种子**，不是权威：它让换标的的第一帧就与侧栏说同一句话；probe/detail 回来后
 * 覆盖它。只有 running 的任务会进 cache（切走再切回时按钮不能误放开）；行情不做缓存，
 * 避免市场恢复后按钮被旧的 cached 状态卡住。
 */
export type SymbolReadinessSeed = {
  symbol: string;
  /** 与自选列表同一份任务状态词表；不从别处再抄一遍。 */
  analysisStatus: MarketSymbolsResponseItem["analysis_status"];
  dataSource: MarketDataSource;
  marketAvailable: boolean;
};

type TaskReadiness =
  | { kind: "unknown"; notice: string | null }
  | { kind: "idle" }
  | { kind: "active"; task: TaskResponse | null }
  | { kind: "terminal"; task: TaskResponse };

type MarketReadiness = MarketDataSource | "unknown";

type ReadinessHint = { kind: "market" } | { kind: "task_probe_failed"; notice: string };

export type SymbolReadiness = {
  task: TaskReadiness;
  market: MarketReadiness;
  statusLabel: string;
  canStart: boolean;
  hint: ReadinessHint | null;
};

export interface SymbolReadinessInput {
  symbol: string;
  seed: SymbolReadinessSeed | null;
  /** 这个交易对先前探到的 in-flight 任务（切走再切回时仍在跑的那个）；只由 hook 的 cache 提供。 */
  cachedActiveTask: TaskResponse | null;
  task: TaskResponse | null;
  taskConfirmed: boolean;
  taskProbeNotice: string | null;
  /** 详情载荷只取 symbol 与 data_source 两个标量：live tick 改的是 price，不该触发重算。 */
  detailSymbol: string | null;
  detailDataSource: MarketDataSource | null;
  marketSourceDown: boolean;
}

function taskStatusCopy(task: TaskResponse): string {
  // 任务状态 → 面板状态行文案；与后端任务状态词表一一对应。
  if (task.status === "queued") return "排队中";
  if (task.status === "running")
    return task.stage_progress.current_label ? formatStageLabel(task.stage_progress.current_label) : "分析执行中";
  if (task.status === "completed") return "分析已完成";
  if (task.status === "cancelled") {
    if (task.finished_at === null) return "正在取消";
    if (task.error === "queue_timeout") return "排队等待超时，请重新发起";
    return "分析已取消";
  }
  if (task.status === "failed") return "分析失败，请检查「模型设置」与「数据」。";
  // 没见过这个状态串：不替网关下"失败"这个结论（§2 占位值不冒充结论）。
  return "任务状态读不出：网关给的状态不认识。";
}

function resolveTask(input: SymbolReadinessInput): TaskReadiness {
  const { symbol, task, taskConfirmed, taskProbeNotice, seed, cachedActiveTask } = input;
  if (task && task.symbol === symbol) {
    return isActiveTask(task) ? { kind: "active", task } : { kind: "terminal", task };
  }
  // probe 答过了——包括"没有进行中的任务"这个答语。
  if (taskConfirmed) return { kind: "idle" };
  // probe 失败是真实结论：压过 seed/cache，不拿旧状态冒充"还在确认"。
  if (taskProbeNotice) return { kind: "unknown", notice: taskProbeNotice };
  if (cachedActiveTask && cachedActiveTask.symbol === symbol && isActiveTask(cachedActiveTask)) {
    return { kind: "active", task: cachedActiveTask };
  }
  // 自选快照说这个币在跑：哪怕 task 详情还没到，也不能先把按钮放开。
  if (seed?.analysisStatus === "running") return { kind: "active", task: null };
  if (seed) return { kind: "idle" };
  return { kind: "unknown", notice: null };
}

function resolveMarket(input: SymbolReadinessInput): MarketReadiness {
  if (input.marketSourceDown) return "unavailable";
  if (input.detailSymbol === input.symbol && input.detailDataSource) return input.detailDataSource;
  if (input.seed) {
    if (input.seed.dataSource === "live" && input.seed.marketAvailable) return "live";
    if (input.seed.dataSource === "cached") return "cached";
    return "unavailable";
  }
  return "unknown";
}

function taskStatusLabel(task: TaskReadiness): string {
  if (task.kind === "unknown") return "正在确认任务状态…";
  if (task.kind === "idle") return "待启动";
  if (task.kind === "active") return task.task ? taskStatusCopy(task.task) : "分析执行中";
  return taskStatusCopy(task.task);
}

export function buildSymbolReadiness(input: SymbolReadinessInput): SymbolReadiness {
  // 自选快照必须属于当前 symbol；渲染交错时宁可回到 unknown，也不拿上一个币的种子。
  const seed = input.seed?.symbol === input.symbol ? input.seed : null;
  const normalized = { ...input, seed };
  const task = resolveTask(normalized);
  const market = resolveMarket(normalized);
  // 任务在跑时不解释"为什么不能开始"——原因就是它自己在跑；其余情况按
  // 行情 > 任务探测失败 的优先级给出唯一提示（仓位非法由工作台本地叠加）。
  let hint: ReadinessHint | null = null;
  if (task.kind !== "active") {
    if (market !== "live") hint = { kind: "market" };
    else if (task.kind === "unknown" && task.notice) hint = { kind: "task_probe_failed", notice: task.notice };
  }
  return {
    task,
    market,
    statusLabel: taskStatusLabel(task),
    canStart: (task.kind === "idle" || task.kind === "terminal") && market === "live",
    hint,
  };
}
