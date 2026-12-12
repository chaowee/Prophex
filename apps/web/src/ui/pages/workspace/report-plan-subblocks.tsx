import { ChevronRight } from "lucide-react";

import type { OutputLanguage } from "@/generated/gateway-contracts";
import { translate, useT } from "@/ui/lib/i18n/ui-language";
import { formatDirectionLabel, formatTimeframeLabel } from "@/ui/lib/presentation";

import type { ReportExecutionPlan, ReportExecutionPlans, ReportPlanMap } from "./report-client";
import { formatReportNumber, formatReportRange, parseReportPriceRange } from "./report-numbers";
import { isPlanAwaitingTrigger, resolveRestingWatchPlan, resolveSelectedExecutionPlan } from "./report-plan-box";
import { planStopLevel } from "./report-plan-levels";
import {
  formatCurrentPricingState,
  formatPlanGrade,
  formatPlanSetup,
  formatPlanTargetRole,
  formatPlanTargetSource,
  formatPlanTriggerState,
} from "./report-quality-labels";
import { formatRrTag } from "./report-structure-labels";

function parseFinitePrice(raw: string | null | undefined): number | null {
  if (!raw) return null;
  const num = Number(raw.replace(/,/g, "").trim());
  return Number.isFinite(num) && num > 0 ? num : null;
}

function isOutsideZone(candidate: ReportExecutionPlan): boolean {
  const live = parseFinitePrice(candidate.current_price);
  if (live === null || !candidate.entry_zone) return false;
  const bounds = parseReportPriceRange(candidate.entry_zone);
  if (!bounds) return false;
  const low = Number(bounds[0]);
  const high = Number(bounds[1]);
  if (!Number.isFinite(low) || !Number.isFinite(high)) return false;
  return live < low * 0.995 || live > high * 1.005;
}

/** 结合新字段与旧报告价格事实，诚实判定候选方案在分析时现价下的可执行状态。 */
function candidateLiveStatusLabel(candidate: ReportExecutionPlan, language: OutputLanguage): string {
  const triggerLabel = formatPlanTriggerState(candidate.trigger_state, language);
  if (triggerLabel) return triggerLabel;
  const gradeLabel = formatPlanGrade(candidate.grade, language);
  if (candidate.status !== "actionable") return gradeLabel;

  const explicitState = formatCurrentPricingState(candidate.current_pricing_state, language);
  if (explicitState) {
    if (candidate.current_pricing_state === "stop_breached" || candidate.current_pricing_state === "target_reached") {
      return explicitState;
    }
    return translate("{status}（{reason}）", language, { status: explicitState, reason: gradeLabel });
  }

  const live = parseFinitePrice(candidate.current_price);
  const stop = parseFinitePrice(planStopLevel(candidate));
  const target = parseFinitePrice(candidate.selected_target ?? candidate.targets[0]);
  if (live !== null) {
    if (
      stop !== null &&
      ((candidate.direction === "long" && live <= stop) || (candidate.direction === "short" && live >= stop))
    ) {
      return formatCurrentPricingState("stop_breached", language) ?? gradeLabel;
    }
    if (
      target !== null &&
      ((candidate.direction === "long" && live >= target) || (candidate.direction === "short" && live <= target))
    ) {
      return formatCurrentPricingState("target_reached", language) ?? gradeLabel;
    }
    if (candidate.current_grade === "watch") {
      return translate("{status}（{reason}）", language, {
        status: formatPlanGrade("watch", language),
        reason: gradeLabel,
      });
    }
  }

  return isOutsideZone(candidate) ? `${gradeLabel}` : gradeLabel;
}

export function PlanTargetLadderTable({
  planMap,
  awaitingTrigger,
  language,
}: {
  planMap: ReportPlanMap;
  awaitingTrigger: boolean;
  language: OutputLanguage;
}) {
  const t = useT();
  if (planMap.targets.length === 0) {
    return (
      <dl className="report-page__level-rows">
        <div>
          <dt>{t("目标")}</dt>
          <dd>--</dd>
        </div>
      </dl>
    );
  }
  const showRrColumn = !awaitingTrigger && planMap.targets.some((item) => Boolean(item.rr));
  return (
    <table className="report-plan-block__target-table">
      <thead>
        <tr>
          <th>{t("档位")}</th>
          <th>{t("目标价")}</th>
          <th>{t("来源")}</th>
          {showRrColumn ? <th>{t("赔率")}</th> : null}
        </tr>
      </thead>
      <tbody>
        {planMap.targets.map((target) => {
          const role = formatPlanTargetRole(target.role, language) ?? target.role;
          const source = formatPlanTargetSource(target.source, language);
          const tfLabel = target.timeframe ? formatTimeframeLabel(target.timeframe, language) : null;
          const sourceMeta = [source, tfLabel].filter(Boolean).join(" · ") || "--";
          const rr = awaitingTrigger ? null : target.rr;
          return (
            <tr key={`${target.role}-${target.price}`}>
              <td>{role}</td>
              <td className="report-plan-block__price">{formatReportNumber(target.price)}</td>
              <td className="report-plan-block__target-source">{sourceMeta}</td>
              {showRrColumn ? (
                <td className={rr ? "report-plan-block__target-rr--active" : undefined}>
                  {rr ? formatRrTag(rr, language) : "--"}
                </td>
              ) : null}
            </tr>
          );
        })}
      </tbody>
    </table>
  );
}

export function CandidateMenuDetails({ plans, language }: { plans: ReportExecutionPlans; language: OutputLanguage }) {
  const t = useT();
  if (!plans.candidates?.length) return null;
  const selectedActive = resolveSelectedExecutionPlan(plans)?.plan ?? null;
  const restingActive = !selectedActive ? (resolveRestingWatchPlan(plans)?.plan ?? null) : null;
  return (
    <details className="report-plan-block__candidates">
      <summary className="report-fold-summary">
        <ChevronRight aria-hidden="true" className="report-fold-chevron" size={12} strokeWidth={2} />
        <span>{t("方案菜单（{count}）", { count: plans.candidates.length })}</span>
        <span className="report-fold-summary__print-hint">{t("可在应用或 HTML 中展开对比")}</span>
      </summary>
      <ul>
        {plans.candidates.map((rawCandidate) => {
          const isSelected = Boolean(rawCandidate.plan_id && rawCandidate.plan_id === plans.selected_plan);
          const isResting = Boolean(
            !isSelected && rawCandidate.plan_id && rawCandidate.plan_id === plans.resting_plan_id,
          );
          const candidate =
            isSelected && selectedActive && selectedActive.plan_id === rawCandidate.plan_id
              ? selectedActive
              : isResting && restingActive && restingActive.plan_id === rawCandidate.plan_id
                ? restingActive
                : rawCandidate;
          const awaiting = isPlanAwaitingTrigger(candidate);
          const baseStatusLabel = candidateLiveStatusLabel(candidate, language);
          const gradeLabel = formatPlanGrade(candidate.grade, language);
          const statusLabel =
            !candidate.trigger_state &&
            candidate.status === "actionable" &&
            baseStatusLabel === gradeLabel &&
            isOutsideZone(candidate)
              ? t("{status}（{reason}）", { status: t("待回踩观察"), reason: gradeLabel })
              : baseStatusLabel;
          const stop = planStopLevel(candidate);
          const displayTarget = candidate.selected_target ?? candidate.targets[0] ?? null;
          const detailParts = [
            candidate.entry_zone ? `${t("入场区")} ${formatReportRange(candidate.entry_zone)}` : null,
            stop ? `${awaiting ? t("暂定失效位") : t("止损")} ${formatReportNumber(stop)}` : null,
            displayTarget ? t("主目标 {price}", { price: formatReportNumber(displayTarget) }) : null,
            !awaiting && candidate.rr ? formatRrTag(candidate.rr, language) : null,
          ].filter((part): part is string => Boolean(part));

          return (
            <li key={candidate.plan_id ?? `${candidate.direction}-${candidate.setup}`}>
              <div className="report-plan-block__candidate-head">
                <strong>
                  {`${formatDirectionLabel(candidate.direction, language)} · ${
                    formatPlanSetup(candidate.setup, language) ?? "--"
                  }`}
                </strong>
                <span>
                  {statusLabel}
                  {isSelected ? ` · ${t("系统选定")}` : isResting ? ` · ${t("右侧观察预案")}` : ""}
                </span>
              </div>
              {detailParts.length > 0 ? (
                <span className="report-plan-block__candidate-levels">{detailParts.join(" · ")}</span>
              ) : null}
            </li>
          );
        })}
      </ul>
    </details>
  );
}
