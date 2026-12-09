import { X } from "lucide-react";
import { useCallback, useEffect, useRef, useState } from "react";

import { formatErrorFact } from "@/ui/lib/gateway-client";
import { useT } from "@/ui/lib/i18n/ui-language";
import type { ChartFeedbackItem, ChartFeedbackModel } from "./chart-feedback";
import type { ChartPopoverDismissReason } from "./chart-panel-view-types";
import { useChartPopoverDismiss } from "./use-chart-popover-dismiss";

type ChartFeedbackLayerProps = {
  feedback: ChartFeedbackModel;
  /** 一条"一次性"消息到期后的回调：拥有它的状态应当被清掉，而不是只藏起来。 */
  onDismiss?: (id: string) => void;
};

function itemClassName(item: ChartFeedbackItem) {
  return [
    "chart-panel__feedback",
    `chart-panel__feedback--${item.tone}`,
    `chart-panel__feedback--${item.placement}`,
    item.id.startsWith("drawing:") ? "chart-panel__feedback--drawing" : "",
  ]
    .filter(Boolean)
    .join(" ");
}

export function ChartFeedbackLayer({ feedback, onDismiss }: ChartFeedbackLayerProps) {
  const t = useT();
  const [dismissedId, setDismissedId] = useState<string | null>(null);
  const [queueOpen, setQueueOpen] = useState(false);
  const queueRef = useRef<HTMLDivElement | null>(null);
  const queueToggleRef = useRef<HTMLButtonElement | null>(null);
  const feedbackPrimary = feedback.primary;
  const primary = feedbackPrimary?.id === dismissedId ? null : feedbackPrimary;
  const queuedItems = feedback.items.filter((item) => item.id !== primary?.id);
  const primaryId = feedbackPrimary?.id ?? null;
  const primaryDismissAfterMs = feedbackPrimary?.dismissAfterMs ?? null;
  // 用 ref 持有回调：让它进依赖会导致计时器每次渲染都重排，消息永远不到期。
  const onDismissRef = useRef(onDismiss);
  onDismissRef.current = onDismiss;

  useEffect(() => {
    if (primaryId === null || primaryDismissAfterMs === null) {
      setDismissedId(null);
      return;
    }
    setDismissedId((current) => (current === primaryId ? current : null));
    const timer = window.setTimeout(() => {
      setDismissedId(primaryId);
      onDismissRef.current?.(primaryId);
    }, primaryDismissAfterMs);
    return () => window.clearTimeout(timer);
  }, [primaryDismissAfterMs, primaryId]);

  useEffect(() => {
    if (!queuedItems.length || !primary) setQueueOpen(false);
  }, [primary, queuedItems.length]);

  const dismissQueue = useCallback((reason: ChartPopoverDismissReason) => {
    setQueueOpen(false);
    if (reason === "escape") queueToggleRef.current?.focus();
  }, []);

  useChartPopoverDismiss({
    panelRef: queueRef,
    triggerRef: queueToggleRef,
    onDismiss: dismissQueue,
    enabled: queueOpen && Boolean(primary),
  });

  if (!primary) return null;
  const announcementMode = primary.announce ?? (primary.tone === "error" ? "assertive" : "polite");
  return (
    <div className="chart-panel__feedback-layer" data-testid="chart-feedback-layer">
      <div
        className={`chart-panel__feedback-stack chart-panel__feedback-stack--${primary.placement}${primary.id.startsWith("drawing:") ? " chart-panel__feedback-stack--drawing" : ""}`}
      >
        <div className={itemClassName(primary)} data-testid="chart-feedback-primary">
          <span aria-hidden="true" className="chart-panel__feedback-message">
            {formatErrorFact(primary.message)}
          </span>
          {queuedItems.length ? (
            <button
              aria-expanded={queueOpen}
              aria-label={t("还有 {count} 条通知", { count: queuedItems.length })}
              className="chart-panel__feedback-queue-toggle"
              ref={queueToggleRef}
              type="button"
              onClick={() => setQueueOpen((open) => !open)}
            >
              +{queuedItems.length}
            </button>
          ) : null}
          {primary.action ? (
            <button
              aria-label={primary.action.busy ? t("{label}中", { label: primary.action.label }) : primary.action.label}
              aria-busy={primary.action.busy || undefined}
              className="chart-panel__feedback-action"
              disabled={primary.action.busy}
              type="button"
              onClick={primary.action.onClick}
            >
              {primary.action.busy ? t("{label}中", { label: primary.action.label }) : primary.action.label}
            </button>
          ) : null}
          {!primary.id.startsWith("drawing:") ? (
            <button
              aria-label={t("关闭通知")}
              className="chart-panel__feedback-action"
              data-testid="chart-feedback-dismiss"
              type="button"
              onClick={() => {
                setDismissedId(primary.id);
                onDismissRef.current?.(primary.id);
              }}
            >
              <X aria-hidden="true" size={12} />
            </button>
          ) : null}
        </div>
        {queueOpen ? (
          <div
            className="chart-panel__feedback-queue"
            data-chart-popover=""
            data-testid="chart-feedback-queue"
            ref={queueRef}
          >
            {queuedItems.map((item) => (
              <div className="chart-panel__feedback-queue-item" key={item.id}>
                {/* 排队那几条**不**在下面的 live region 里（那里只有 primary），所以这里不能
                    `aria-hidden`——否则点开"+N 条通知"后，辅助技术读到的是空区域，而屏幕上有字。 */}
                <span>{formatErrorFact(item.message)}</span>
                {item.action ? (
                  <button
                    aria-busy={item.action.busy || undefined}
                    disabled={item.action.busy}
                    type="button"
                    onClick={item.action.onClick}
                  >
                    {item.action.busy ? t("{label}中", { label: item.action.label }) : item.action.label}
                  </button>
                ) : null}
              </div>
            ))}
          </div>
        ) : null}
      </div>
      {announcementMode ? (
        <div
          aria-atomic="true"
          aria-live={announcementMode}
          className="chart-panel__feedback-live"
          role={announcementMode === "assertive" ? "alert" : "status"}
        >
          {formatErrorFact(primary.message)}
        </div>
      ) : null}
    </div>
  );
}
