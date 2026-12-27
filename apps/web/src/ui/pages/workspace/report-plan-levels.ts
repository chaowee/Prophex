import type { ExecutionPlan } from "@/generated/gateway-response-contracts";

/**
 * 方案失效位的唯一读法：`invalidation_level` 是结构读数，`stop_loss` 是它的计算副本。
 *
 * 两者都有时读失效位——与网关 `plan_stop_level` 同序。报告卡、关键位、对比与旧报告的
 * 画布框都必须走这里；各写一遍 `invalidation_level ?? stop_loss` / `stop_loss ??
 * invalidation_level` 就会让同一张方案在两处显示不同止损。
 */
export function planStopLevel(plan: ExecutionPlan | null | undefined): string | null {
  return plan?.invalidation_level || plan?.stop_loss || null;
}
