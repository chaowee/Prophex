import type { OutputLanguage } from "@/generated/gateway-contracts";
import { translate } from "@/ui/lib/i18n/ui-language";
import type { ExecutionPlan } from "@/generated/gateway-response-contracts";
import { formatCurrentPricingState, formatPlanGrade } from "./report-quality-labels";
import { formatRrTag } from "./report-structure-labels";

export function reportTimeValue(
  plan: ExecutionPlan,
  language: OutputLanguage,
  { isRestingMode, isConditionalAwaiting }: { isRestingMode: boolean; isConditionalAwaiting: boolean },
): string | null {
  if (isConditionalAwaiting) return null;
  const pricingAlert = formatCurrentPricingState(plan.current_pricing_state, language);
  if (pricingAlert) return pricingAlert;
  // 右侧观察模式下终审已否决按现价市价成交：绝不展示幽灵现价 RR。
  if (isRestingMode) return null;
  if (plan.current_grade) {
    const grade = formatPlanGrade(plan.current_grade, language);
    return plan.current_rr ? `${grade} · ${formatRrTag(plan.current_rr, language)}` : grade;
  }
  if (plan.current_price) return translate("不在风险带内", language);
  return null;
}
