import { useEffect, useState } from "react";

import type { AnalysisProgressStep } from "@/ui/domains/analysis/analysis-progress-steps";
import { AnalysisProgressSteps } from "@/ui/domains/analysis/analysis-progress-steps";
import { useT } from "@/ui/lib/i18n/ui-language";
import { formatProgressNote, formatStageLabel } from "@/ui/lib/presentation";
import { usePollScheduler } from "@/ui/lib/use-polling";
import { Button } from "@/ui/primitives/button";

import { AnalysisProgressClock } from "./AnalysisProgressClock";
import { AnalysisProgressEvents } from "./AnalysisProgressEvents";
import { formatDegradedSummary } from "./analysis-progress-format";
import type { RuntimeEventResponse, TaskResponse } from "@/ui/domains/workspace/task-client";
import { formatTaskElapsed, resolveTaskTotalElapsed, resolveVisibleTaskElapsed } from "./utils";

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
  const scheduler = usePollScheduler();
  const t = useT();
  const isQueued = task.status === "queued";
  const isFailed = task.status === "failed";
  const isLiveTimer =
    isQueued || task.status === "running" || (task.status === "cancelled" && task.finished_at === null);
  const [nowMs, setNowMs] = useState(() => Date.now());
  useEffect(() => {
    if (!isLiveTimer) return;
    setNowMs(Date.now());
    // 耗时读数是本地界面时钟，不随网关离线暂停。
    return scheduler.scheduleInterval(
      () => {
        setNowMs(Date.now());
      },
      1_000,
      { pauseWhenHidden: true, pauseWhenGatewayOffline: false, runOnResume: true },
    );
  }, [isLiveTimer, scheduler, task.stage_progress.current_started_at, task.started_at]);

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
      <AnalysisProgressClock
        completedStepCount={completedStepCount}
        degradedSummary={degradedSummary}
        isQueued={isQueued}
        lastCompletedLabel={task.stage_progress.last_completed_label}
        queuedWaitLabel={queuedWaitLabel}
        startedAt={task.started_at}
        totalElapsedLabel={totalElapsedLabel}
        totalStepCount={progressSteps.length}
        visibleElapsed={visibleElapsed}
      />
      <AnalysisProgressEvents
        onRetryTaskEvents={onRetryTaskEvents}
        taskEvents={taskEvents}
        taskEventsSuffix={taskEventsSuffix}
        taskEventsUnavailable={taskEventsUnavailable}
      />
    </div>
  );
}
