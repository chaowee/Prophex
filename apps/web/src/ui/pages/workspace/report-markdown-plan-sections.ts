import { type OutputLanguage, type PlanRulingState } from "@/generated/gateway-contracts";
import { translate } from "@/ui/lib/i18n/ui-language";
import { formatDirectionLabel, formatTimeframeLabel } from "@/ui/lib/presentation";
import type { ExecutionPlan, ExecutionPlans, PlanMap } from "@/generated/gateway-response-contracts";
import type { ReportRecordResponse } from "@/ui/domains/report/report-client";
import { wrapMarkdownStrong } from "@/ui/domains/report/report-emphasis-parse";
import { formatReportNumber, formatReportRange, formatSignedR } from "@/ui/domains/report/report-numbers";
import type { OutcomeLoadState } from "./ReportOutcomeSection";
import { formatReportOutcomeStatus } from "./report-outcome-labels";
import {
  isPlanAwaitingTrigger,
  resolveExecutionRulingState,
  resolveRestingWatchPlan,
  resolveSelectedExecutionPlan,
} from "./report-plan-box";
import { planStopLevel } from "./report-plan-levels";
import {
  formatPlanGrade,
  formatPlanMapNote,
  formatPlanRulingState,
  formatPlanSetup,
  formatPlanTargetRole,
  formatPlanTargetSource,
  formatPlanTriggerState,
  formatWatchReason,
} from "./report-quality-labels";
import { formatPlanStructureDowngrade, formatPositionWatchReason, formatRrTag } from "./report-structure-labels";

function appendPlanEntryLines(
  planLines: string[],
  plan: ExecutionPlan | null | undefined,
  planMap: PlanMap | null | undefined,
  ruling: PlanRulingState,
  isResting: boolean,
  awaiting: boolean,
  language: OutputLanguage,
): void {
  if (!plan) return;
  const setup = formatPlanSetup(plan.setup, language);
  const stop = planMap?.stop_loss ?? planStopLevel(plan);
  const downgrade = formatPlanStructureDowngrade(plan.structure_penalty, language);
  const headerLead = isResting
    ? translate("裁决置空立即执行 · 右侧观察预案：", language)
    : translate("本次选定：", language);
  const gradeKey = isResting ? translate("预案状态", language) : translate("参考价评级", language);
  const gradeVal = isResting
    ? `${formatPlanRulingState("resting_watch", language)} · ${formatPlanGrade(plan.grade, language)}`
    : formatPlanGrade(plan.grade, language);
  planLines.push(
    `- ${wrapMarkdownStrong(headerLead)}${formatDirectionLabel(plan.direction, language)}${setup ? ` · ${setup}` : ""}`,
    `- **${translate("裁决状态", language)}**: ${formatPlanRulingState(ruling, language)}`,
    `- **${gradeKey}**: ${gradeVal}`,
    `- **${translate(awaiting ? "观察区" : "入场区", language)}**: ${formatReportRange(plan.entry_zone)}`,
    `- **${translate(awaiting ? "暂定失效位" : "止损", language)}**: ${formatReportNumber(stop)}`,
  );
  if (downgrade) planLines.push(`- ${downgrade}`);
  if (planMap?.targets.length) {
    for (const target of planMap.targets) {
      const role = formatPlanTargetRole(target.role, language) ?? target.role;
      const source = formatPlanTargetSource(target.source, language);
      const tf = target.timeframe ? formatTimeframeLabel(target.timeframe, language) : null;
      const sourceMeta = [source, tf].filter(Boolean).join(" · ");
      const rr = !awaiting && target.rr ? ` · ${formatRrTag(target.rr, language)}` : "";
      planLines.push(`- **${role}**: ${formatReportNumber(target.price)}${sourceMeta ? ` (${sourceMeta})` : ""}${rr}`);
    }
  } else if (plan.targets.length) {
    planLines.push(
      `- **${translate("目标", language)}**: ${plan.targets.map((p) => formatReportNumber(p)).join(" / ")}${!awaiting && plan.rr ? ` · ${formatRrTag(plan.rr, language)}` : ""}`,
    );
  }
  if (planMap?.notes?.length) {
    planLines.push(`- ${planMap.notes.map((n) => formatPlanMapNote(n, language)).join(" ")}`);
  }
  if (plan.status !== "actionable" && plan.watch_only_reason) {
    planLines.push(`- ${formatWatchReason(plan.watch_only_reason, language)}`);
  }
}

function buildPlanPositionLines(
  position: NonNullable<ReportRecordResponse["position_result"]>,
  language: OutputLanguage,
) {
  const lines: string[] = [];
  const watchReason = position.watch_only_reason
    ? formatPositionWatchReason(position.watch_only_reason, language)
    : null;
  lines.push(
    `\n### ${translate("仓位换算", language)}\n`,
    `- **${translate("本次本金", language)}**: ${formatReportNumber(position.account_capital)} USDT`,
    `- **${translate("单笔风险", language)}**: ${position.risk_per_trade}%`,
    `- **${translate("最大亏损上限", language)}**: ${formatReportNumber(position.max_loss_amount)} USDT`,
  );
  if (watchReason) {
    lines.push(`- ${watchReason}`);
  } else {
    lines.push(
      `- **${translate("建议数量", language)}**: ${position.suggested_size}`,
      `- **${translate("建议名义仓位", language)}**: ${formatReportNumber(position.suggested_notional)} USDT`,
    );
  }
  return lines;
}

function buildPlanOutcomeLines(
  outcome: Extract<OutcomeLoadState, { kind: "ready" }>["outcome"],
  language: OutputLanguage,
): string[] {
  const realizedR = formatSignedR(outcome.realized_r);
  const unrealizedR = formatSignedR(outcome.unrealized_r);
  const lines = [
    `\n### ${translate("方案实盘核验", language)}\n`,
    `- **${translate("实盘状态", language)}**: ${formatReportOutcomeStatus(outcome.status, language)}`,
    `- **${translate("已核验根数", language)}**: ${outcome.bars_evaluated}`,
  ];
  if (realizedR) lines.push(`- **${translate("达成赔率", language)}**: ${realizedR}`);
  if (unrealizedR) lines.push(`- **${translate("浮动赔率", language)}**: ${unrealizedR}`);
  return lines;
}

function buildPlanCandidatesLines(candidates: ExecutionPlan[], language: OutputLanguage): string[] {
  if (!candidates.length) return [];
  const lines = [`\n### ${translate("方案菜单（{count}）", language, { count: candidates.length })}\n`];
  for (const cand of candidates) {
    const status = formatPlanTriggerState(cand.trigger_state, language) ?? formatPlanGrade(cand.grade, language);
    const stopVal = planStopLevel(cand);
    const meta = [
      cand.entry_zone ? `${translate("入场区", language)} ${formatReportRange(cand.entry_zone)}` : null,
      stopVal ? `${translate("止损", language)} ${formatReportNumber(stopVal)}` : null,
      cand.targets[0] ? translate("主目标 {price}", language, { price: formatReportNumber(cand.targets[0]) }) : null,
    ]
      .filter(Boolean)
      .join(" · ");
    lines.push(
      `- **${formatDirectionLabel(cand.direction, language)} · ${formatPlanSetup(cand.setup, language) ?? "--"}** (${status})${meta ? `: ${meta}` : ""}`,
    );
  }
  return lines;
}

export function buildExecutionPlanSection(
  report: ReportRecordResponse,
  options: { outcomeState?: OutcomeLoadState },
  language: OutputLanguage,
): string | null {
  if (!report.execution_plans) return null;
  const plans: ExecutionPlans = report.execution_plans;
  const ruling = resolveExecutionRulingState(plans);
  const selected = resolveSelectedExecutionPlan(plans, { fallbackToFirstSlot: true });
  const resting = !selected ? resolveRestingWatchPlan(plans) : null;
  const plan = selected?.plan ?? resting?.plan ?? null;
  const planMap = selected?.planMap ?? resting?.planMap ?? null;
  const isResting = !selected && Boolean(resting);
  if (!plan) {
    return `## ${translate("执行方案", language)}\n\n- **${translate("裁决状态", language)}**: ${formatPlanRulingState("standby", language)}\n- ${translate("当前无满足赔率门槛的执行或挂单预案，保持空仓观望。", language)}`;
  }
  const awaiting = isResting || isPlanAwaitingTrigger(plan, planMap);
  const planLines: string[] = [];
  appendPlanEntryLines(planLines, plan, planMap, ruling, isResting, awaiting, language);
  if (report.position_result) {
    planLines.push(...buildPlanPositionLines(report.position_result, language));
  }
  if (options.outcomeState?.kind === "ready" && options.outcomeState.outcome.status !== "not_applicable") {
    planLines.push(...buildPlanOutcomeLines(options.outcomeState.outcome, language));
  }
  planLines.push(...buildPlanCandidatesLines(plans.candidates, language));
  return `## ${translate("执行方案", language)}\n\n${planLines.join("\n")}`;
}
