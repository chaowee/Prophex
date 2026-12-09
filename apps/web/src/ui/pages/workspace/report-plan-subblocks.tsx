import { ChevronRight } from "lucide-react";

import type { OutputLanguage } from "@/generated/gateway-contracts";
import { useT } from "@/ui/lib/i18n/ui-language";
import { formatDirectionLabel, formatTimeframeLabel } from "@/ui/lib/presentation";

import type { ReportExecutionPlan, ReportExecutionPlans, ReportPlanMap } from "./report-client";
import { formatReportNumber, formatReportRange, parseReportPriceRange } from "./report-numbers";
import { planStopLevel } from "./report-plan-levels";
import {
  formatPlanGrade,
  formatPlanSetup,
  formatPlanTargetRole,
  formatPlanTargetSource,
  formatPlanTriggerState,
} from "./report-quality-labels";
import { formatRrTag } from "./report-structure-labels";

function isOutsideZone(candidate: ReportExecutionPlan): boolean {
  if (!candidate.current_price || !candidate.entry_zone) return false;
  const live = Number(candidate.current_price.replace(/,/g, ""));
  if (!Number.isFinite(live) || live <= 0) return false;
  const bounds = parseReportPriceRange(candidate.entry_zone);
  if (!bounds) return false;
  const low = Number(bounds[0]);
  const high = Number(bounds[1]);
  if (!Number.isFinite(low) || !Number.isFinite(high)) return false;
  return live < low * 0.995 || live > high * 1.005;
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
  return (
    <details className="report-plan-block__candidates">
      <summary className="report-fold-summary">
        <ChevronRight aria-hidden="true" className="report-fold-chevron" size={12} strokeWidth={2} />
        <span>{t("方案菜单（{count}）", { count: plans.candidates.length })}</span>
      </summary>
      <ul>
        {plans.candidates.map((candidate) => {
          const isSelected = Boolean(candidate.plan_id && candidate.plan_id === plans.selected_plan);
          const isResting = Boolean(!isSelected && candidate.plan_id && candidate.plan_id === plans.resting_plan_id);
          const triggerLabel = formatPlanTriggerState(candidate.trigger_state, language);
          const gradeLabel = formatPlanGrade(candidate.grade, language);
          const statusLabel =
            triggerLabel ??
            (candidate.status === "actionable" && isOutsideZone(candidate)
              ? t("{status}（{reason}）", { status: t("待回踩观察"), reason: gradeLabel })
              : gradeLabel);
          const stop = planStopLevel(candidate);
          const detailParts = [
            candidate.entry_zone ? `${t("入场区")} ${formatReportRange(candidate.entry_zone)}` : null,
            stop ? `${t("止损")} ${formatReportNumber(stop)}` : null,
            candidate.targets[0] ? t("主目标 {price}", { price: formatReportNumber(candidate.targets[0]) }) : null,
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
