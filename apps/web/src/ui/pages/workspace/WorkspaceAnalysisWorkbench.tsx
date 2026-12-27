import { useEffect, useState } from "react";
import { ChevronDown } from "lucide-react";

import type { ErrorFact } from "@/ui/lib/gateway-client";
import { currentUiLanguage, useT, useUiLanguage } from "@/ui/lib/i18n/ui-language";
import type { PositionGroup } from "@/ui/domains/trading-profile/trading-profile-types";
import { formatTimeframeLabel } from "@/ui/lib/presentation";
import { Button } from "@/ui/primitives/button";
import { EMPTY_INSTANCES, type ChartIndicatorInstance } from "@/ui/domains/workspace/chart-panel/chart-types";
import type { IndicatorSpecPayload } from "@/ui/domains/workspace/chart-panel/chart-panel-runtime";
import { DEFAULT_ANALYSIS_CUSTOM_INDICATORS } from "@/ui/domains/workspace/chart-panel/analysis-indicator-preferences";
import { type AnalysisTimeframe, type IndicatorMode, type IndicatorPresetId } from "@/generated/gateway-contracts";
import { PRIMARY_TIMEFRAME_OPTIONS, timeframeOptionLabel } from "./constants";
import { AnalysisCustomIndicatorsModal } from "./modals/AnalysisCustomIndicatorsModal";
import { AnalysisTimeframeModal } from "./modals/AnalysisTimeframeModal";
import { AnalysisProgressPanel } from "./AnalysisProgressPanel";
import { AnalysisRunSection } from "./AnalysisRunSection";
import { listActiveStrategicAnchors } from "@/ui/domains/research/research-client";
import type { StrategicAnchorCard } from "@/generated/gateway-response-contracts";
import type { ReportRecordResponse } from "@/ui/domains/report/report-client";
import type { SymbolReadiness } from "./symbol-readiness";
import type { RuntimeEventResponse, TaskResponse } from "@/ui/domains/workspace/task-client";
import { buildAnalysisWorkbenchView } from "./analysis-workbench-view";

interface WorkspaceAnalysisTaskProps {
  symbol: string;
  task: TaskResponse | null;
  /** 任务/行情就绪态的唯一出口：状态行、按钮、灰态提示都读它。 */
  readiness: SymbolReadiness;
  /** 行情源因未开系统代理、节点超时或地区受限被阻断时的具体指引（为空则回退通用说明）。 */
  marketBlockHint?: string | null;
  taskEvents: RuntimeEventResponse[];
  /** 过程事件这一次**没读到**（与"读到了，确实没有事件"分开）。 */
  taskEventsUnavailable?: boolean;
  /** 运行中任务轮询失败：显示在进度面板旁，任务到终态后清空。 */
  taskPollNotice?: string | null;
  isStarting: boolean;
  isCancelling: boolean;
  /** 「过程事件这次没读到」那行旁边的就地重试：没有它那一行只能等下一次轮询。 */
  onRetryTaskEvents?: () => void;
  onStart: () => void;
  onCancel: () => void;
}

interface WorkspaceAnalysisConfigProps {
  analysisTimeframe: AnalysisTimeframe;
  reference: ReportRecordResponse | undefined;
  /** 引用的那份报告这次没读到。就地在这行说，出路（重试 / 更换）也在这行里。 */
  referenceError: ErrorFact | null;
  onRetryReference: () => void;
  onAnalysisTimeframeChange: (timeframe: AnalysisTimeframe) => void;
  position: PositionGroup;
  onOpenHistory: () => void;
  onClearHistory: () => void;
}

interface WorkspaceAnalysisIndicatorsProps {
  indicatorMode?: IndicatorMode;
  onIndicatorModeChange?: (mode: IndicatorMode) => void;
  indicatorPreset?: IndicatorPresetId;
  onIndicatorPresetChange?: (preset: IndicatorPresetId) => void;
  customIndicators?: readonly IndicatorSpecPayload[];
  onCustomIndicatorsChange?: (specs: IndicatorSpecPayload[]) => void;
  indicatorInstances?: readonly ChartIndicatorInstance[];
  onOpenTechnicalInputs: () => void;
}

export interface WorkspaceAnalysisWorkbenchProps {
  task: WorkspaceAnalysisTaskProps;
  analysis: WorkspaceAnalysisConfigProps;
  indicators: WorkspaceAnalysisIndicatorsProps;
}

export function WorkspaceAnalysisWorkbench({ task: taskGroup, analysis, indicators }: WorkspaceAnalysisWorkbenchProps) {
  const {
    symbol,
    task,
    readiness,
    marketBlockHint = null,
    taskEvents,
    taskEventsUnavailable,
    taskPollNotice = null,
    isStarting,
    isCancelling,
    onRetryTaskEvents,
    onStart,
    onCancel,
  } = taskGroup;
  const {
    analysisTimeframe,
    reference,
    referenceError,
    onRetryReference,
    onAnalysisTimeframeChange,
    position,
    onOpenHistory,
    onClearHistory,
  } = analysis;
  const {
    indicatorMode = "preset",
    onIndicatorModeChange,
    indicatorPreset = "balanced",
    onIndicatorPresetChange,
    customIndicators = DEFAULT_ANALYSIS_CUSTOM_INDICATORS,
    onCustomIndicatorsChange,
    indicatorInstances = EMPTY_INSTANCES,
    onOpenTechnicalInputs,
  } = indicators;
  const [isTimeframeModalOpen, setIsTimeframeModalOpen] = useState(false);
  const [isCustomIndicatorsOpen, setIsCustomIndicatorsOpen] = useState(false);
  const [activeAnchor, setActiveAnchor] = useState<StrategicAnchorCard | null>(null);
  const language = useUiLanguage();
  useEffect(() => {
    if (!symbol) {
      setActiveAnchor(null);
      return;
    }
    let cancelled = false;
    const loadAnchor = async () => {
      try {
        const items = await listActiveStrategicAnchors(symbol);
        if (!cancelled) setActiveAnchor(items[0] ?? null);
      } catch {
        if (!cancelled) setActiveAnchor(null);
      }
    };
    void loadAnchor();
    return () => {
      cancelled = true;
    };
  }, [symbol]);
  const {
    running,
    cancellationPending,
    elapsed,
    taskEventsSuffix,
    progressSteps,
    degradedInputCount,
    degradedContentCount,
    completedStepCount,
    totalElapsed,
    isPrimaryTimeframe,
  } = buildAnalysisWorkbenchView({
    task,
    taskEvents,
    taskEventsUnavailable,
    analysisTimeframe,
    language,
  });
  const t = useT();
  useEffect(() => {
    if (running) {
      if (isTimeframeModalOpen) setIsTimeframeModalOpen(false);
      if (isCustomIndicatorsOpen) setIsCustomIndicatorsOpen(false);
    }
  }, [isCustomIndicatorsOpen, isTimeframeModalOpen, running]);

  const failedTaskForSymbol = !running && task?.symbol === symbol && task.status === "failed" ? task : null;
  const failedTaskError = failedTaskForSymbol?.error?.trim() || null;
  const showFailedProgress = Boolean(
    failedTaskForSymbol &&
    (failedTaskForSymbol.stage_progress.completed_labels.length > 0 ||
      failedTaskForSymbol.stage_progress.degraded_labels.length > 0 ||
      failedTaskForSymbol.stage_progress.current_label ||
      taskEvents.length > 0 ||
      taskEventsUnavailable),
  );

  return (
    <section className="analysis-workbench">
      <div className="analysis-workbench__head">
        <div className="analysis-workbench__head-line">
          <h3>{t("{symbol} 分析", { symbol: symbol || t("未选择交易对") })}</h3>
          <span className="analysis-workbench__status" aria-live="polite">
            {t(readiness.statusLabel)}
          </span>
        </div>
        {activeAnchor ? (
          <p className="analysis-workbench__anchor-bar" data-testid="analysis-strategic-anchor-bar">
            <span
              aria-hidden="true"
              className={`research-dot research-dot--${activeAnchor.strategic_bias === "bullish" ? "bull" : activeAnchor.strategic_bias === "bearish" ? "bear" : "neutral"}`}
            />
            <span>
              {t("已挂载战略基线：{title}（{bias}）", {
                title: activeAnchor.title,
                bias: activeAnchor.strategic_bias,
              })}
            </span>
          </p>
        ) : null}
      </div>

      <div className="analysis-toolbar">
        <div className="analysis-toolbar__group" data-testid="analysis-timeframe-group">
          <div className="analysis-toolbar__section-head">
            <span className="analysis-toolbar__label">{t("分析周期")}</span>
            <Button
              aria-haspopup="dialog"
              aria-pressed={!isPrimaryTimeframe}
              data-testid="analysis-timeframe-more"
              disabled={running}
              onClick={() => setIsTimeframeModalOpen(true)}
              size="dense"
              trailingIcon={<ChevronDown aria-hidden="true" size={14} />}
              variant={isPrimaryTimeframe ? "ghost" : "solid"}
            >
              {isPrimaryTimeframe ? t("更多") : formatTimeframeLabel(analysisTimeframe, currentUiLanguage())}
            </Button>
          </div>
          <div className="analysis-toolbar__choices" role="group" aria-label={t("分析周期")}>
            {PRIMARY_TIMEFRAME_OPTIONS.map((option) => (
              <Button
                key={option.id}
                aria-pressed={analysisTimeframe === option.id}
                data-testid={`analysis-timeframe-${option.id}`}
                disabled={running}
                onClick={() => onAnalysisTimeframeChange(option.id)}
                size="dense"
                variant={analysisTimeframe === option.id ? "solid" : "ghost"}
              >
                {timeframeOptionLabel(option.id)}
              </Button>
            ))}
          </div>
        </div>

        <AnalysisRunSection
          customIndicators={customIndicators}
          disabled={running}
          indicatorMode={indicatorMode}
          indicatorPreset={indicatorPreset}
          onClearHistory={onClearHistory}
          onIndicatorModeChange={onIndicatorModeChange}
          onIndicatorPresetChange={onIndicatorPresetChange}
          onOpenCustomIndicators={() => setIsCustomIndicatorsOpen(true)}
          onOpenHistory={onOpenHistory}
          onOpenTechnicalInputs={onOpenTechnicalInputs}
          onRetryReference={onRetryReference}
          position={position}
          reference={reference}
          referenceError={referenceError}
        />

        {failedTaskError ? (
          <p className="analysis-workbench__task-error type-body-xs" data-testid="analysis-task-error" role="alert">
            {t("失败原因：{error}", { error: failedTaskError })}
          </p>
        ) : null}

        {(running || showFailedProgress) && task ? (
          <>
            {running && taskPollNotice ? (
              <p className="analysis-workbench__task-sync type-body-xs" role="status">
                {t(taskPollNotice)}
              </p>
            ) : null}
            <AnalysisProgressPanel
              cancellationPending={cancellationPending}
              completedStepCount={completedStepCount}
              degradedContentCount={degradedContentCount}
              degradedInputCount={degradedInputCount}
              elapsed={elapsed}
              isCancelling={isCancelling}
              onCancel={onCancel}
              onRetryTaskEvents={onRetryTaskEvents}
              progressSteps={progressSteps}
              task={task}
              taskEvents={taskEvents}
              taskEventsSuffix={taskEventsSuffix}
              taskEventsUnavailable={taskEventsUnavailable}
              totalElapsed={totalElapsed}
            />
          </>
        ) : null}

        <div className="analysis-toolbar__footer">
          <div className="analysis-workbench__actions">
            <Button
              size="wide"
              onClick={onStart}
              disabled={!readiness.canStart || isStarting || running || position.state === "invalid"}
            >
              {isStarting ? t("正在启动…") : t("开始分析")}
            </Button>
            {!running && !isStarting ? (
              readiness.hint?.kind === "market" ? (
                <span className="analysis-workbench__market-hint" role="status">
                  {marketBlockHint ?? t("实时行情就绪后即可启动分析")}
                </span>
              ) : readiness.hint?.kind === "task_probe_failed" ? (
                <span className="analysis-workbench__market-hint" role="status">
                  {t(readiness.hint.notice)}
                </span>
              ) : null
            ) : null}
          </div>
        </div>
      </div>

      <AnalysisTimeframeModal
        analysisTimeframe={analysisTimeframe}
        disabled={running}
        onAnalysisTimeframeChange={onAnalysisTimeframeChange}
        onOpenChange={setIsTimeframeModalOpen}
        open={isTimeframeModalOpen && !running}
      />
      <AnalysisCustomIndicatorsModal
        chartIndicatorInstances={indicatorInstances}
        disabled={running}
        onCommit={(next) => onCustomIndicatorsChange?.(next)}
        onOpenChange={setIsCustomIndicatorsOpen}
        open={isCustomIndicatorsOpen && !running}
        specs={customIndicators}
      />
    </section>
  );
}
