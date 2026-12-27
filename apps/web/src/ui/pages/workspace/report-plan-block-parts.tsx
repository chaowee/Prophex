import { Bell, Check } from "lucide-react";

import { useT, useUiLanguage } from "@/ui/lib/i18n/ui-language";
import { formatDirectionLabel, formatTimeframeLabel, formatTimestampOrDash } from "@/ui/lib/presentation";
import { Button } from "@/ui/primitives/button/Button";

import { LevelRows } from "./report-level-rows";
import { CandidateMenuDetails, PlanTargetLadderTable } from "./report-plan-subblocks";
import type { ExecutionPlan, ExecutionPlans, PlanMap } from "@/generated/gateway-response-contracts";
import { formatReportNumber, formatReportRange } from "@/ui/domains/report/report-numbers";
import {
  formatPlanMapAlignment,
  formatPlanMapNote,
  formatPlanRulingState,
  formatPlanSetup,
  formatPlanTargetSource,
  formatPlanTriggerState,
  formatWatchReason,
} from "./report-quality-labels";

export type LevelRow = { label: string; value: string };

function formatDirectionStampClass(direction: string | null | undefined): string {
  if (direction === "long") return "report-page__dir-stamp report-page__dir-stamp--bull";
  if (direction === "short") return "report-page__dir-stamp report-page__dir-stamp--bear";
  return "report-page__dir-stamp report-page__dir-stamp--neutral";
}

function resolveArmButtonLabel(
  t: ReturnType<typeof useT>,
  planArmed: boolean,
  isRestingMode: boolean,
  hasInvalidationAlert: boolean,
): string {
  if (planArmed) {
    if (isRestingMode) return hasInvalidationAlert ? t("已设防观察区与失效提醒") : t("已设防观察区提醒");
    return hasInvalidationAlert ? t("已设防入场与失效提醒") : t("已设防入场提醒");
  }
  if (isRestingMode) return hasInvalidationAlert ? t("一键设防观察区与失效提醒") : t("一键设防观察区提醒");
  return hasInvalidationAlert ? t("一键设防入场与失效提醒") : t("一键设防入场提醒");
}

export function PlanStandbyBlock({
  plans,
  structured,
  livePrice,
  livePriceAt,
}: {
  plans: ExecutionPlans;
  structured: LevelRow[];
  livePrice?: string | null;
  livePriceAt?: string | null;
}) {
  const t = useT();
  const language = useUiLanguage();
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
              {[formatReportNumber(livePrice), formatTimestampOrDash(livePriceAt ?? null)].filter(Boolean).join(" · ")}
            </dd>
          </div>
        </dl>
      ) : null}
      {structured.length > 0 ? <LevelRows rows={structured} /> : null}
      <CandidateMenuDetails language={language} plans={plans} />
    </div>
  );
}

export function PlanSelectionLine({
  activePlan,
  isRestingMode,
}: {
  activePlan: ExecutionPlan;
  isRestingMode: boolean;
}) {
  const t = useT();
  const language = useUiLanguage();
  const setup = formatPlanSetup(activePlan.setup, language);
  return (
    <p className="report-plan-block__selection">
      {isRestingMode ? t("裁决置空立即执行 · 右侧观察预案：") : t("本次选定：")}
      <strong className={formatDirectionStampClass(activePlan.direction)}>
        <span aria-hidden="true" className="report-page__dir-dot" />
        {formatDirectionLabel(activePlan.direction, language)}
      </strong>
      {setup ? ` · ${setup}` : null}
    </p>
  );
}

export function PlanEntryLedger({
  activePlan,
  resolvedStop,
  isRestingMode,
  isConditionalAwaiting,
}: {
  activePlan: ExecutionPlan;
  resolvedStop: string | null | undefined;
  isRestingMode: boolean;
  isConditionalAwaiting: boolean;
}) {
  const t = useT();
  return (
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
  );
}

export function PlanDetailLevelRows({
  activePlan,
  activeMap,
  livePrice,
  livePriceAt,
  reportTime,
  gradeDisplay,
  isRestingMode,
}: {
  activePlan: ExecutionPlan;
  activeMap: PlanMap | null;
  livePrice?: string | null;
  livePriceAt?: string | null;
  reportTime: string | null;
  gradeDisplay: string;
  isRestingMode: boolean;
}) {
  const t = useT();
  const language = useUiLanguage();
  return (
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
  );
}

export function PlanArmAction({
  canArmPlan,
  arming,
  armError,
  planArmed,
  isRestingMode,
  hasInvalidationAlert,
  onArm,
}: {
  canArmPlan: boolean;
  arming: boolean;
  armError: string | null;
  planArmed: boolean;
  isRestingMode: boolean;
  hasInvalidationAlert: boolean;
  onArm: () => void;
}) {
  const t = useT();
  if (!canArmPlan) return null;
  return (
    <div className="report-plan-block__actions">
      <Button
        data-testid="arm-report-plan-alerts"
        disabled={arming || planArmed}
        leadingIcon={planArmed ? <Check aria-hidden="true" size={13} /> : <Bell aria-hidden="true" size={13} />}
        onClick={onArm}
        size="dense"
        variant="quiet"
      >
        {resolveArmButtonLabel(t, planArmed, isRestingMode, hasInvalidationAlert)}
      </Button>
      {armError ? (
        <p className="report-page__note" role="alert" data-testid="report-plan-arm-error">
          {armError}
        </p>
      ) : null}
    </div>
  );
}

export function PlanStructureNotes({
  downgradeCopy,
  activeMap,
  activePlan,
  structured,
  isRestingMode,
  isConditionalAwaiting,
}: {
  downgradeCopy: string | null;
  activeMap: PlanMap | null;
  activePlan: ExecutionPlan;
  structured: LevelRow[];
  isRestingMode: boolean;
  isConditionalAwaiting: boolean;
}) {
  const t = useT();
  const language = useUiLanguage();
  return (
    <>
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
    </>
  );
}
