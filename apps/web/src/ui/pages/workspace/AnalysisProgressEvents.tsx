import { ChevronRight } from "lucide-react";

import { useT } from "@/ui/lib/i18n/ui-language";
import { formatEventAction, formatStageLabel } from "@/ui/lib/presentation";
import { Button } from "@/ui/primitives/button";
import type { RuntimeEventResponse } from "@/ui/domains/workspace/task-client";

import { eventDetail, eventStageId, formatEventTime } from "./analysis-progress-format";

const MAX_VISIBLE_EVENTS = 12;

interface AnalysisProgressEventsProps {
  taskEventsSuffix: string;
  taskEvents: RuntimeEventResponse[];
  taskEventsUnavailable?: boolean;
  onRetryTaskEvents?: () => void;
}

export function AnalysisProgressEvents({
  taskEventsSuffix,
  taskEvents,
  taskEventsUnavailable,
  onRetryTaskEvents,
}: AnalysisProgressEventsProps) {
  const t = useT();
  return (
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
  );
}
