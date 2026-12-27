import { useT } from "@/ui/lib/i18n/ui-language";
import { formatStageLabel } from "@/ui/lib/presentation";

import { formatEventTime } from "./analysis-progress-format";

interface AnalysisProgressClockProps {
  isQueued: boolean;
  queuedWaitLabel: string;
  completedStepCount: number;
  totalStepCount: number;
  visibleElapsed: string;
  totalElapsedLabel: string;
  lastCompletedLabel: string | null | undefined;
  startedAt: string | null | undefined;
  degradedSummary: string;
}

export function AnalysisProgressClock({
  isQueued,
  queuedWaitLabel,
  completedStepCount,
  totalStepCount,
  visibleElapsed,
  totalElapsedLabel,
  lastCompletedLabel,
  startedAt,
  degradedSummary,
}: AnalysisProgressClockProps) {
  const t = useT();
  return (
    <p className="analysis-progress__clock">
      <span>
        {isQueued ? queuedWaitLabel : t("{done}/{total} 已完成", { done: completedStepCount, total: totalStepCount })}
      </span>
      <span>·</span>
      <span>
        {t("当前耗时")} {visibleElapsed}
      </span>
      <span>·</span>
      <span>
        {t("总耗时")} {totalElapsedLabel}
      </span>
      {lastCompletedLabel ? (
        <>
          <span>·</span>
          <span>{t("最近完成：{stage}", { stage: formatStageLabel(lastCompletedLabel) })}</span>
        </>
      ) : null}
      {startedAt ? (
        <>
          <span>·</span>
          <span>{t("开始于 {time}", { time: formatEventTime(startedAt) })}</span>
        </>
      ) : null}
      {degradedSummary ? (
        <>
          <span>·</span>
          <span>{degradedSummary}</span>
        </>
      ) : null}
    </p>
  );
}
