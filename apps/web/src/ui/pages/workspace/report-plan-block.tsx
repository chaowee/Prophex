import { useEffect, useState } from "react";
import { Bell, Check } from "lucide-react";

import {
  INVALIDATION_LEVEL_PLAN_BASIS,
  OBSERVATION_ZONE_PLAN_BASIS,
  type AnalysisTimeframe,
  type OutputLanguage,
} from "@/generated/gateway-contracts";
import { usePriceAlerts } from "@/ui/lib/alerts-client";
import { formatErrorFact, gatewayErrorFact } from "@/ui/lib/gateway-client";
import { translate, useT, useUiLanguage } from "@/ui/lib/i18n/ui-language";
import { formatDirectionLabel, formatTimeframeLabel, formatTimestampOrDash } from "@/ui/lib/presentation";
import { Button } from "@/ui/primitives/button/Button";

import { LevelRows } from "./report-level-rows";
import { armedPlanAlertRoles, armPlanAlerts, planAlertsArmed, requiredPlanAlertRoles } from "./report-plan-alerts";
import {
  isPlanAwaitingTrigger,
  resolveExecutionRulingState,
  resolveRestingWatchPlan,
  resolveSelectedExecutionPlan,
} from "./report-plan-box";
import { planStopLevel } from "./report-plan-levels";
import { CandidateMenuDetails, PlanTargetLadderTable } from "./report-plan-subblocks";
import { ReportPositionSection } from "./report-position-section";
import type { ReportPositionResult } from "@/generated/gateway-response-contracts";
import type { ReportExecutionPlan, ReportExecutionPlans, ReportPlanMap } from "./report-client";
import { formatReportNumber, formatReportRange, parseReportPriceRange } from "./report-numbers";
import {
  formatCurrentPricingState,
  formatPlanGrade,
  formatPlanMapAlignment,
  formatPlanMapNote,
  formatPlanRulingState,
  formatPlanSetup,
  formatPlanTargetSource,
  formatPlanTriggerState,
  formatWatchReason,
} from "./report-quality-labels";
import { formatPlanStructureDowngrade, formatRrTag } from "./report-structure-labels";

type LevelRow = { label: string; value: string };

function reportTimeValue(
  plan: ReportExecutionPlan,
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

/**
 * 结构价位：只保留真正与当前方案不同源/不同值的行。
 * basis 明说是执行方案派生就不重复；无 basis 时按格式化后的值去重。
 */
function structuredLevelRows(
  levels: Record<string, string | null> | null | undefined,
  plans: ReportExecutionPlans,
  extraPlan: ReportExecutionPlan | null,
  extraMap: ReportPlanMap | null,
  language: OutputLanguage,
): LevelRow[] {
  if (!levels) return [];
  const planValues = new Set<string>();
  const planMapStop = plans.plan_map?.stop_loss ?? extraMap?.stop_loss;
  for (const plan of [plans.long_plan, plans.short_plan, extraPlan]) {
    if (!plan) continue;
    planValues.add(formatReportRange(plan.entry_zone));
    const stop = planMapStop || planStopLevel(plan);
    if (stop) planValues.add(formatReportNumber(stop));
  }
  const rows: LevelRow[] = [];
  const zone = levels.observation_zone ? formatReportRange(levels.observation_zone) : null;
  if (zone && levels.observation_zone_basis !== OBSERVATION_ZONE_PLAN_BASIS && !planValues.has(zone)) {
    rows.push({ label: translate("观察区", language), value: zone });
  }
  const invalidation = levels.invalidation_level ? formatReportNumber(levels.invalidation_level) : null;
  if (
    invalidation &&
    levels.invalidation_level_basis !== INVALIDATION_LEVEL_PLAN_BASIS &&
    !planValues.has(invalidation)
  ) {
    rows.push({ label: translate("失效位", language), value: invalidation });
  }
  return rows;
}

/**
 * 战术执行票据（三态诚实展示）：
 * - `actionable_selected`：展示激活执行方案、目标阶梯表、一键设防与（若有）仓位换算；
 * - `resting_watch`：明确声明终审置空立即执行，仅展示右侧条件观察预案与观察带设防；
 * - `standby`：明确声明无合格执行或挂单预案，保持空仓观望。
 */
export function SelectedPlanBlock({
  plans,
  levels,
  position,
  livePrice,
  livePriceAt,
  symbol,
  reportId,
  timeframe,
}: {
  plans: ReportExecutionPlans;
  levels: Record<string, string | null> | null | undefined;
  position?: ReportPositionResult | null;
  livePrice?: string | null;
  livePriceAt?: string | null;
  symbol?: string;
  reportId?: string;
  timeframe?: string | null;
}) {
  const t = useT();
  const language = useUiLanguage();
  const alerts = usePriceAlerts();
  const [arming, setArming] = useState(false);
  const [armError, setArmError] = useState<string | null>(null);

  const rulingState = resolveExecutionRulingState(plans);
  const selected = resolveSelectedExecutionPlan(plans, { fallbackToFirstSlot: true });
  const resting = !selected ? resolveRestingWatchPlan(plans) : null;
  const activePlan = selected?.plan ?? resting?.plan ?? null;
  const activeMap = selected?.planMap ?? resting?.planMap ?? null;
  const isRestingMode = !selected && Boolean(resting);
  const structured = structuredLevelRows(levels, plans, resting?.plan ?? null, resting?.planMap ?? null, language);
  useEffect(() => {
    setArmError(null);
  }, [activePlan?.plan_id]);

  if (!activePlan) {
    return (
      <div className="report-plan-block" data-testid="report-plan-standby-banner">
        <p className="report-plan-block__selection">
          <strong>{formatPlanRulingState("standby", language)}</strong>
        </p>
        <p className="report-plan-block__watch">{t("当前无满足赔率门槛的执行或挂单预案，保持空仓观望。")}</p>
        {livePrice ? (
          <dl className="report-page__level-rows">
            <div>
              <dt>{t("分析时现价")}</dt>
              <dd>
                {[formatReportNumber(livePrice), formatTimestampOrDash(livePriceAt ?? null)]
                  .filter(Boolean)
                  .join(" · ")}
              </dd>
            </div>
          </dl>
        ) : null}
        {structured.length > 0 ? <LevelRows rows={structured} /> : null}
        <CandidateMenuDetails language={language} plans={plans} />
      </div>
    );
  }

  const isConditionalAwaiting = isPlanAwaitingTrigger(activePlan, activeMap);
  const setup = formatPlanSetup(activePlan.setup, language);
  const reportTime = reportTimeValue(activePlan, language, { isRestingMode, isConditionalAwaiting });
  const downgradeCopy = formatPlanStructureDowngrade(activePlan.rationale, language);
  const resolvedStop = activeMap?.stop_loss ?? planStopLevel(activePlan);
  const entryBounds = parseReportPriceRange(activePlan.entry_zone, activePlan.entry_price_hint);
  const armedRoles = armedPlanAlertRoles(alerts, reportId);
  const stopText = resolvedStop?.replace(/,/g, "").trim() ?? "";
  const stopValue = stopText ? Number(stopText) : Number.NaN;
  const hasInvalidationAlert = Number.isFinite(stopValue) && stopValue > 0;
  const requiredRoles = requiredPlanAlertRoles(hasInvalidationAlert);
  const planArmed = planAlertsArmed(alerts, reportId, requiredRoles);
  const canArmPlan = Boolean(
    symbol && reportId && entryBounds && (activePlan.status === "actionable" || isRestingMode),
  );

  const handleArmPlan = async () => {
    if (!symbol || !reportId || !entryBounds || arming || planArmed) return;
    setArming(true);
    setArmError(null);
    const tf = (activeMap?.management_timeframe ?? timeframe ?? "1h") as AnalysisTimeframe;
    try {
      await armPlanAlerts({
        symbol,
        timeframe: tf,
        reportId,
        planId: activePlan.plan_id,
        direction: activePlan.direction,
        entryBounds,
        stopPrice: resolvedStop,
        entryLabel: isRestingMode ? t("右侧观察区") : t("方案入场区"),
        stopLabel: t("方案失效位"),
        armedRoles,
      });
    } catch (error) {
      setArmError(formatErrorFact(gatewayErrorFact(error, "方案设防")));
    } finally {
      setArming(false);
    }
  };

  const dirStampClass =
    activePlan.direction === "long"
      ? "report-page__dir-stamp report-page__dir-stamp--bull"
      : activePlan.direction === "short"
        ? "report-page__dir-stamp report-page__dir-stamp--bear"
        : "report-page__dir-stamp report-page__dir-stamp--neutral";
  const gradeDisplay = isRestingMode
    ? `${formatPlanRulingState("resting_watch", language)} · ${formatPlanGrade(activePlan.grade, language)}`
    : formatPlanGrade(activePlan.grade, language);

  return (
    <div
      className="report-plan-block"
      data-ruling-state={rulingState}
      data-testid={isRestingMode ? "report-plan-resting-banner" : undefined}
    >
      <p className="report-plan-block__selection">
        {isRestingMode ? t("裁决置空立即执行 · 右侧观察预案：") : t("本次选定：")}
        <strong className={dirStampClass}>
          <span aria-hidden="true" className="report-page__dir-dot" />
          {formatDirectionLabel(activePlan.direction, language)}
        </strong>
        {setup ? ` · ${setup}` : null}
      </p>

      <div className="report-ticket-ledger">
        <div className="report-ticket-ledger__cell">
          <span className="report-ticket-ledger__label">
            {isRestingMode || isConditionalAwaiting ? t("观察区") : t("入场区")}
          </span>
          <span className="report-ticket-ledger__value">{formatReportRange(activePlan.entry_zone)}</span>
        </div>
        <div className="report-ticket-ledger__cell report-ticket-ledger__cell--stop">
          <span className="report-ticket-ledger__label">{isConditionalAwaiting ? t("暂定失效位") : t("止损")}</span>
          <span className="report-ticket-ledger__value">{formatReportNumber(resolvedStop)}</span>
        </div>
      </div>

      <dl className="report-page__level-rows">
        <div>
          <dt>{isRestingMode ? t("预案状态") : t("参考价评级")}</dt>
          <dd>{gradeDisplay}</dd>
        </div>
        {livePrice || reportTime ? (
          <div>
            <dt>{livePrice ? t("分析时现价") : t("报告时")}</dt>
            <dd>
              {[
                livePrice ? formatReportNumber(livePrice) : null,
                livePrice ? formatTimestampOrDash(livePriceAt ?? null) : null,
                reportTime,
              ]
                .filter(Boolean)
                .join(" · ") || "--"}
            </dd>
          </div>
        ) : null}
        {activePlan.trigger_price || activePlan.trigger_state ? (
          <div>
            <dt>{t("触发")}</dt>
            <dd>
              {[
                activePlan.trigger_price ? formatReportNumber(activePlan.trigger_price) : null,
                formatPlanTriggerState(activePlan.trigger_state, language),
              ]
                .filter(Boolean)
                .join(" · ") || "--"}
            </dd>
          </div>
        ) : null}
        {activeMap && (activeMap.objective_timeframe || activeMap.alignment !== "unknown") ? (
          <div>
            <dt>{t("周期关系")}</dt>
            <dd>
              {[
                activeMap.objective_timeframe ? formatTimeframeLabel(activeMap.objective_timeframe, language) : null,
                activeMap.alignment !== "unknown" ? formatPlanMapAlignment(activeMap.alignment, language) : null,
              ]
                .filter(Boolean)
                .join(" · ") || "--"}
            </dd>
          </div>
        ) : null}
        {!activeMap ? (
          <>
            <div>
              <dt>{t("目标")}</dt>
              <dd>
                {activePlan.targets.length
                  ? activePlan.targets.map((target, index) => {
                      const ref = activePlan.target_refs?.find((item) => item.price === target);
                      const source = formatPlanTargetSource(ref?.source, language);
                      return (
                        <span key={`${index}-${target}`}>
                          {index > 0 ? <span className="report-plan-block__meta"> / </span> : null}
                          {target === activePlan.selected_target ? (
                            <strong className="report-plan-block__price report-plan-block__price--selected">
                              {formatReportNumber(target)}
                            </strong>
                          ) : (
                            <span className="report-plan-block__price">{formatReportNumber(target)}</span>
                          )}
                          {source ? <span className="report-plan-block__meta">{source}</span> : null}
                        </span>
                      );
                    })
                  : "--"}
              </dd>
            </div>
            <div>
              <dt>{t("盈亏比")}</dt>
              <dd>{activePlan.rr ?? "--"}</dd>
            </div>
          </>
        ) : null}
      </dl>
      {activeMap ? (
        <PlanTargetLadderTable awaitingTrigger={isConditionalAwaiting} language={language} planMap={activeMap} />
      ) : null}
      {downgradeCopy ? (
        <p className="report-page__note" data-testid="report-plan-downgrade">
          {downgradeCopy}
        </p>
      ) : null}
      {activeMap?.notes?.length ? (
        <p className="report-page__note">
          {activeMap.notes.map((note) => formatPlanMapNote(note, language)).join(" ")}
        </p>
      ) : null}
      {activePlan.status !== "actionable" && activePlan.watch_only_reason ? (
        <p className="report-plan-block__watch">{formatWatchReason(activePlan.watch_only_reason, language)}</p>
      ) : null}
      {structured.length ? (
        <div className="report-page__rail-group report-page__rail-group--divided">
          <h5>{t("结构价位")}</h5>
          <p className="report-page__note">
            {isRestingMode ? t("系统独立结构边界，与上方预案不同源。") : t("系统独立结构边界，与上方方案不同源。")}
          </p>
          <LevelRows rows={structured} />
        </div>
      ) : null}
      <CandidateMenuDetails language={language} plans={plans} />
      {position ? (
        <div className="report-page__rail-group report-page__rail-group--divided">
          <h5>{t("仓位换算")}</h5>
          <ReportPositionSection position={position} />
        </div>
      ) : null}
      {canArmPlan ? (
        <div className="report-plan-block__actions">
          <Button
            data-testid="arm-report-plan-alerts"
            disabled={arming || planArmed}
            leadingIcon={planArmed ? <Check aria-hidden="true" size={13} /> : <Bell aria-hidden="true" size={13} />}
            onClick={() => void handleArmPlan()}
            size="dense"
            variant="quiet"
          >
            {planArmed
              ? isRestingMode
                ? hasInvalidationAlert
                  ? t("已设防观察区与失效提醒")
                  : t("已设防观察区提醒")
                : hasInvalidationAlert
                  ? t("已设防入场与失效提醒")
                  : t("已设防入场提醒")
              : isRestingMode
                ? hasInvalidationAlert
                  ? t("一键设防观察区与失效提醒")
                  : t("一键设防观察区提醒")
                : hasInvalidationAlert
                  ? t("一键设防入场与失效提醒")
                  : t("一键设防入场提醒")}
          </Button>
          {armError ? (
            <p className="report-page__note" role="alert" data-testid="report-plan-arm-error">
              {armError}
            </p>
          ) : null}
        </div>
      ) : null}
    </div>
  );
}
