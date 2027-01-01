import {
  INVALIDATION_LEVEL_PLAN_BASIS,
  OBSERVATION_ZONE_PLAN_BASIS,
  type OutputLanguage,
} from "@/generated/gateway-contracts";
import { translate, useT, useUiLanguage } from "@/ui/lib/i18n/ui-language";
import { formatReportNumber, formatReportRange } from "@/ui/domains/report/report-numbers";

import { CandidateMenuDetails } from "./report-plan-subblocks";
import { ReportPositionSection } from "./report-position-section";
import type {
  ExecutionPlan,
  ExecutionPlans,
  PlanMap,
  ReportPositionResult,
  StructuredLevels,
} from "@/generated/gateway-response-contracts";
import {
  PlanArmAction,
  PlanDetailLevelRows,
  PlanEntryLedger,
  PlanSelectionLine,
  PlanStandbyBlock,
  PlanStructureNotes,
  type LevelRow,
} from "./report-plan-block-parts";
import { reportTimeValue } from "./report-plan-block-model";
import {
  isPlanAwaitingTrigger,
  resolveExecutionRulingState,
  resolveRestingWatchPlan,
  resolveSelectedExecutionPlan,
} from "./report-plan-box";
import { planStopLevel } from "./report-plan-levels";
import { formatPlanGrade, formatPlanRulingState } from "./report-quality-labels";
import { formatPlanStructureDowngrade } from "./report-structure-labels";
import type { AnalysisTimeframe } from "@/generated/gateway-contracts";
import { usePriceAlerts } from "@/ui/lib/alerts-client";
import { usePlanAlertArming } from "@/ui/domains/workspace/use-plan-alert-arming";
import { parseReportPriceRange } from "@/ui/domains/report/report-numbers";
import { armedPlanAlertRoles, armPlanAlerts, planAlertsArmed, requiredPlanAlertRoles } from "./report-plan-alerts";

/**
 * 结构价位：只保留真正与当前方案不同源/不同值的行。
 * basis 明说是执行方案派生就不重复；无 basis 时按格式化后的值去重。
 */
function structuredLevelRows(
  levels: StructuredLevels | null | undefined,
  plans: ExecutionPlans,
  extraPlan: ExecutionPlan | null,
  extraMap: PlanMap | null,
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

function resolvePlanTicketState(
  plans: ExecutionPlans,
  levels: StructuredLevels | null | undefined,
  language: OutputLanguage,
) {
  const rulingState = resolveExecutionRulingState(plans);
  const selected = resolveSelectedExecutionPlan(plans, { fallbackToFirstSlot: true });
  const resting = !selected ? resolveRestingWatchPlan(plans) : null;
  const activePlan = selected?.plan ?? resting?.plan ?? null;
  const activeMap = selected?.planMap ?? resting?.planMap ?? null;
  const isRestingMode = !selected && Boolean(resting);
  const structured = structuredLevelRows(levels, plans, resting?.plan ?? null, resting?.planMap ?? null, language);
  return { rulingState, activePlan, activeMap, isRestingMode, structured };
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
  plans: ExecutionPlans;
  levels: StructuredLevels | null | undefined;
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
  const { rulingState, activePlan, activeMap, isRestingMode, structured } = resolvePlanTicketState(
    plans,
    levels,
    language,
  );
  const isConditionalAwaiting = isPlanAwaitingTrigger(activePlan, activeMap);
  const resolvedStop = activeMap?.stop_loss ?? planStopLevel(activePlan);
  const entryBounds = activePlan ? parseReportPriceRange(activePlan.entry_zone, activePlan.entry_price_hint) : null;
  const stopText = resolvedStop?.replace(/,/g, "").trim() ?? "";
  const stopValue = stopText ? Number(stopText) : Number.NaN;
  const hasInvalidationAlert = Number.isFinite(stopValue) && stopValue > 0;
  const armedRoles = armedPlanAlertRoles(alerts, reportId);
  const requiredRoles = requiredPlanAlertRoles(hasInvalidationAlert);
  const planArmed = planAlertsArmed(alerts, reportId, requiredRoles);
  const canArmPlan = Boolean(
    symbol && reportId && entryBounds && activePlan && (activePlan.status === "actionable" || isRestingMode),
  );
  const {
    arming,
    armError,
    handleArm: handleArmPlan,
  } = usePlanAlertArming({
    canArm: canArmPlan,
    planArmed,
    resetKey: activePlan?.plan_id,
    executeArm: async () => {
      if (!activePlan || !symbol || !reportId || !entryBounds) return;
      const tf = (activeMap?.management_timeframe ?? timeframe ?? "1h") as AnalysisTimeframe;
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
    },
  });

  if (!activePlan) {
    return <PlanStandbyBlock plans={plans} structured={structured} livePrice={livePrice} livePriceAt={livePriceAt} />;
  }

  const reportTime = reportTimeValue(activePlan, language, { isRestingMode, isConditionalAwaiting });
  const downgradeCopy = formatPlanStructureDowngrade(activePlan.structure_penalty, language);
  const gradeDisplay = isRestingMode
    ? `${formatPlanRulingState("resting_watch", language)} · ${formatPlanGrade(activePlan.grade, language)}`
    : formatPlanGrade(activePlan.grade, language);

  return (
    <div
      className="report-plan-block"
      data-ruling-state={rulingState}
      data-testid={isRestingMode ? "report-plan-resting-banner" : undefined}
    >
      <PlanSelectionLine activePlan={activePlan} isRestingMode={isRestingMode} />
      <PlanEntryLedger
        activePlan={activePlan}
        resolvedStop={resolvedStop}
        isRestingMode={isRestingMode}
        isConditionalAwaiting={isConditionalAwaiting}
      />
      <PlanDetailLevelRows
        activePlan={activePlan}
        activeMap={activeMap}
        gradeDisplay={gradeDisplay}
        isRestingMode={isRestingMode}
        livePrice={livePrice}
        livePriceAt={livePriceAt}
        reportTime={reportTime}
      />
      <PlanStructureNotes
        activeMap={activeMap}
        activePlan={activePlan}
        downgradeCopy={downgradeCopy}
        isConditionalAwaiting={isConditionalAwaiting}
        isRestingMode={isRestingMode}
        structured={structured}
      />
      <CandidateMenuDetails language={language} plans={plans} />
      {position ? (
        <div className="report-page__rail-group report-page__rail-group--divided">
          <h5>{t("仓位换算")}</h5>
          <ReportPositionSection position={position} />
        </div>
      ) : null}
      <PlanArmAction
        armError={armError}
        arming={arming}
        canArmPlan={canArmPlan}
        hasInvalidationAlert={hasInvalidationAlert}
        isRestingMode={isRestingMode}
        onArm={() => void handleArmPlan()}
        planArmed={planArmed}
      />
    </div>
  );
}
