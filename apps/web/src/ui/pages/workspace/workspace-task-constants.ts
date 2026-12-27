import { zhKey } from "@/ui/lib/i18n/ui-language";
import type { PollScheduleOptions } from "@/ui/lib/use-polling";

export const TASK_POLL_INTERVAL_MS = 2_000;
export const TASK_GATEWAY_POLL_OPTIONS = {
  pauseWhenHidden: true,
  pauseWhenGatewayOffline: true,
  runOnResume: true,
} satisfies PollScheduleOptions;

/**
 * 任务状态的两句"没问到"：它们是**可恢复**的读数，恢复了就该自己撤掉。
 *
 * 只写不清会让"无法确认是否有进行中的分析任务。"一直挂在开始按钮下方，而同一屏的状态行
 * 还在说「正在确认任务状态…」——两个说法互相打脸，且"开始分析"永久灰着没有出路。
 * 清的时候只清**自己那一句**（兄弟写者共用一个槽位），并且只进灰态提示，不占顶部告警槽。
 */
export const TASK_PROBE_UNCONFIRMED = zhKey("无法确认是否有进行中的分析任务。");
export const TASK_POLL_UNCONFIRMED = zhKey("无法同步任务状态。");
/** 一次探测失败后的重试间隔：网关刚启动/短暂抖动不该让「开始分析」永久灰着。 */
export const TASK_PROBE_RETRY_MS = 5_000;
