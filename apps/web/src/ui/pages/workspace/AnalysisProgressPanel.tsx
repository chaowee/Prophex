import { useEffect, useState } from "react";
import { ChevronRight } from "lucide-react";
import type { AnalysisProgressStep } from "@/ui/domains/analysis/analysis-progress-steps";
import { AnalysisProgressSteps } from "@/ui/domains/analysis/analysis-progress-steps";
import { tWarn, useT } from "@/ui/lib/i18n/ui-language";
import { formatClockTime, formatEventAction, formatProgressNote, formatStageLabel } from "@/ui/lib/presentation";
import { Button } from "@/ui/primitives/button";

import { DEGRADATION_REASON_LABELS } from "./report-provenance-labels";
import type { RuntimeEventResponse, TaskResponse } from "./task-client";
import { formatTaskElapsed, resolveTaskTotalElapsed, resolveVisibleTaskElapsed } from "./utils";

const MAX_VISIBLE_EVENTS = 12;

function formatEventTime(value: string) {
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return "--";
  return formatClockTime(date);
}

function eventStageId(payload: Record<string, unknown> | undefined): string | undefined {
  return typeof payload?.stage_id === "string" ? payload.stage_id : undefined;
}

function eventNote(payload: Record<string, unknown> | undefined): string | undefined {
  return typeof payload?.note === "string" && payload.note ? payload.note : undefined;
}

/** 降级原因码 → 中文。未知码原样带出来，不替网关编一个原因。 */
function formatDegradationReason(reason: string): string {
  return reason
    .split(",")
    .map((code) => code.trim())
    .filter(Boolean)
    .map((code) => tWarn(DEGRADATION_REASON_LABELS[code] ?? tWarn("原因码 {code}", { code })))
    .join(" · ");
}

/** 输入降级与内容降级分开数：前者是数据没拿到，后者是输出被兜底。 */
function formatDegradedSummary(input: number, content: number): string {
  const parts: string[] = [];
  if (input > 0) parts.push(tWarn("{count} 步输入降级", { count: input }));
  if (content > 0) parts.push(tWarn("{count} 步内容降级", { count: content }));
  return parts.length ? tWarn("其中 {parts}", { parts: parts.join(" · ") }) : "";
}

/** 补数可见化：根数账由网关随 `backfill_detail` 带来，原样渲染——
    它是账目不是枚举，不走 note 映射；没有它的回退读 note。 */
function eventDetail(payload: Record<string, unknown> | undefined): string | undefined {
  if (typeof payload?.backfill_detail === "string" && payload.backfill_detail) {
    return payload.backfill_detail;
  }
  if (typeof payload?.reason === "string" && payload.reason) {
    return formatDegradationReason(payload.reason);
  }
  const note = eventNote(payload);
  return note === undefined ? undefined : (formatProgressNote(note) ?? undefined);
}

interface AnalysisProgressPanelProps {
  task: TaskResponse;
  progressSteps: AnalysisProgressStep[];
  completedStepCount: number;
  degradedInputCount: number;
  degradedContentCount: number;
  elapsed: string;
  totalElapsed: number | null;
  taskEventsSuffix: string;
  taskEvents: RuntimeEventResponse[];
  /** 过程事件这一次**没读到**（与"读到了，确实没有事件"分开）。 */
  taskEventsUnavailable?: boolean;
  cancellationPending: boolean;
  isCancelling: boolean;
  onCancel: () => void;
  /** 「过程事件这次没读到」那行旁边的就地重试：没有它那一行只能等下一次轮询。 */
  onRetryTaskEvents?: () => void;
}

/** 进行中分析的进度与过程事件：阶段 / 进度 / 耗时 / 取消 / 事件折叠。 */
export function AnalysisProgressPanel({
  task,
  progressSteps,
  completedStepCount,
  degradedInputCount,
  degradedContentCount,
  elapsed,
  totalElapsed,
  taskEventsSuffix,
  taskEvents,
  taskEventsUnavailable,
  cancellationPending,
  isCancelling,
  onCancel,
  onRetryTaskEvents,
}: AnalysisProgressPanelProps) {
  const t = useT();
  const isQueued = task.status === "queued";
  const isFailed = task.status === "failed";
  const isLiveTimer =
    isQueued || task.status === "running" || (task.status === "cancelled" && task.finished_at === null);
  const [nowMs, setNowMs] = useState(() => Date.now());
  useEffect(() => {
    if (!isLiveTimer) return;
    setNowMs(Date.now());
    const timer = window.setInterval(() => {
      setNowMs(Date.now());
    }, 1_000);
    return () => window.clearInterval(timer);
  }, [isLiveTimer, task.stage_progress.current_started_at, task.started_at]);

  const visibleElapsed =
    isLiveTimer && task.stage_progress.current_started_at
      ? formatTaskElapsed(resolveVisibleTaskElapsed(task.stage_progress, task.status, task.finished_at, nowMs))
      : elapsed;
  const visibleTotalElapsed =
    isLiveTimer && task.started_at && !task.finished_at ? resolveTaskTotalElapsed(task, nowMs) : totalElapsed;

  // 这两条 note 只是阶段名的另一种说法（「拉取市场快照」/「生成技术事实」）；
  // 其余 note 带有阶段名没有的子步骤或根数账，保留。
  const redundantNote =
    task.stage_progress.current_note === "market_core_loading" ||
    task.stage_progress.current_note === "technical_facts_computing";
  const stageNote = redundantNote ? null : formatProgressNote(task.stage_progress.current_note);
  const queueNote =
    isQueued && task.queue_position !== null ? t("队列第 {position} 位", { position: task.queue_position }) : null;
  const queuedWaitLabel =
    isQueued && task.estimated_wait_seconds !== null && task.estimated_wait_seconds > 0
      ? t("预计等待约 {time}", { time: formatTaskElapsed(task.estimated_wait_seconds * 1000) })
      : t("等待前序任务释放槽位");
  const activeStageLabels = (task.stage_progress.active_labels ?? []).map((item) => item.trim()).filter(Boolean);
  const formattedActiveStages = Array.from(new Set(activeStageLabels.map((item) => formatStageLabel(item))));
  const currentStageText = isQueued
    ? t("排队中")
    : isFailed && formattedActiveStages.length === 0 && !task.stage_progress.current_label
      ? t("已中止")
      : formattedActiveStages.length > 0
        ? formattedActiveStages.join(" · ")
        : formatStageLabel(task.stage_progress.current_label);
  const stageAnimationKey = isQueued
    ? "queued"
    : activeStageLabels.length > 0
      ? activeStageLabels.join("+")
      : (task.stage_progress.current_label ?? task.status);
  const progressPct =
    progressSteps.length > 0 ? Math.min(100, Math.round((completedStepCount / progressSteps.length) * 100)) : 0;
  const degradedSummary = isQueued ? "" : formatDegradedSummary(degradedInputCount, degradedContentCount);
  const subNote = isQueued ? queueNote : stageNote;
  const totalElapsedLabel = visibleTotalElapsed === null ? "--" : formatTaskElapsed(visibleTotalElapsed);
  return (
    <div className="analysis-progress-row">
      <div className="analysis-progress__head">
        <div className="analysis-progress__stage" role="status" aria-live="polite">
          <strong key={stageAnimationKey} className="label-in">
            {currentStageText}
          </strong>
          {subNote ? <em>{subNote}</em> : null}
        </div>
        {isLiveTimer ? (
          <Button
            className="analysis-progress-row__cancel"
            size="dense"
            variant="quiet"
            onClick={onCancel}
            disabled={isCancelling || cancellationPending}
          >
            {isCancelling || cancellationPending ? <span className="shimmer-text">{t("正在取消")}</span> : t("取消")}
          </Button>
        ) : null}
      </div>
      <div className="analysis-progress__meter" aria-hidden="true">
        <div className="analysis-progress__meter-fill" style={{ width: `${progressPct}%` }} />
      </div>
      <AnalysisProgressSteps steps={progressSteps} />
      <p className="analysis-progress__clock">
        <span>
          {isQueued
            ? queuedWaitLabel
            : t("{done}/{total} 已完成", { done: completedStepCount, total: progressSteps.length })}
        </span>
        <span>·</span>
        <span>
          {t("当前耗时")} {visibleElapsed}
        </span>
        <span>·</span>
        <span>
          {t("总耗时")} {totalElapsedLabel}
        </span>
        {task.stage_progress.last_completed_label ? (
          <>
            <span>·</span>
            <span>{t("最近完成：{stage}", { stage: formatStageLabel(task.stage_progress.last_completed_label) })}</span>
          </>
        ) : null}
        {task.started_at ? (
          <>
            <span>·</span>
            <span>{t("开始于 {time}", { time: formatEventTime(task.started_at) })}</span>
          </>
        ) : null}
        {degradedSummary ? (
          <>
            <span>·</span>
            <span>{degradedSummary}</span>
          </>
        ) : null}
      </p>
      <details className="analysis-progress-events">
        <summary className="analysis-progress-events__summary">
          <ChevronRight size={13} strokeWidth={2} className="analysis-progress-events__chevron" aria-hidden="true" />
          <span>{t("过程事件{suffix}", { suffix: taskEventsSuffix })}</span>
        </summary>
        {taskEvents.length > 0 ? (
          <ul className="analysis-progress-events__list">
            {taskEvents.slice(-MAX_VISIBLE_EVENTS).map((event) => {
              const stageId = eventStageId(event.payload);
              const actionLabel = formatEventAction(event.event_type);
              const note = eventDetail(event.payload);
              return (
                <li key={event.seq}>
                  <span>{formatEventTime(event.created_at)}</span>
                  <strong>{stageId ? formatStageLabel(stageId) : actionLabel}</strong>
                  {stageId ? <em>{actionLabel}</em> : null}
                  {note ? <p>{note}</p> : null}
                </li>
              );
            })}
          </ul>
        ) : taskEventsUnavailable ? (
          <p className="analysis-progress-events__empty">
            {t("过程事件这次没读到——这不代表这次分析没有产生事件。")}
            {onRetryTaskEvents ? (
              <Button data-testid="retry-task-events" onClick={onRetryTaskEvents} size="dense" variant="quiet">
                {t("重试")}
              </Button>
            ) : null}
          </p>
        ) : (
          <p className="analysis-progress-events__empty">{t("暂无过程事件")}</p>
        )}
      </details>
    </div>
  );
}
