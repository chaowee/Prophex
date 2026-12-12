import { X } from "lucide-react";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";

import { formatErrorFact } from "@/ui/lib/gateway-client";
import { useT } from "@/ui/lib/i18n/ui-language";
import { OverlayPresence } from "@/ui/primitives/overlay-presence/OverlayPresence";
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
  const [dismissedIds, setDismissedIds] = useState<string[]>([]);
  const [queueOpen, setQueueOpen] = useState(false);
  const queueRef = useRef<HTMLDivElement | null>(null);
  const queueToggleRef = useRef<HTMLButtonElement | null>(null);
  const onDismissRef = useRef(onDismiss);
  onDismissRef.current = onDismiss;

  const allItems = useMemo(() => {
    const base = feedback.items.length > 0 ? feedback.items : feedback.primary ? [feedback.primary] : [];
    return base;
  }, [feedback.items, feedback.primary]);

  const activeIdsKey = useMemo(() => allItems.map((item) => item.id).join("|"), [allItems]);

  useEffect(() => {
    const liveIds = new Set(allItems.map((item) => item.id));
    setDismissedIds((current) => {
      const next = current.filter((id) => liveIds.has(id));
      return next.length === current.length ? current : next;
    });
  }, [activeIdsKey, allItems]);

  const visibleItems = useMemo(
    () => allItems.filter((item) => !dismissedIds.includes(item.id)),
    [allItems, dismissedIds],
  );
  const primary = visibleItems[0] ?? null;
  const queuedItems = visibleItems.slice(1);
  const primaryId = primary?.id ?? null;
  const primaryDismissAfterMs = primary?.dismissAfterMs ?? null;

  const handleDismissItem = useCallback((id: string) => {
    setDismissedIds((current) => (current.includes(id) ? current : [...current, id]));
    onDismissRef.current?.(id);
  }, []);

  useEffect(() => {
    if (primaryId === null || primaryDismissAfterMs === null) return;
    const timer = window.setTimeout(() => {
      handleDismissItem(primaryId);
    }, primaryDismissAfterMs);
    return () => window.clearTimeout(timer);
  }, [handleDismissItem, primaryDismissAfterMs, primaryId]);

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
              aria-haspopup="dialog"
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
              onClick={() => handleDismissItem(primary.id)}
            >
              <X aria-hidden="true" size={12} />
            </button>
          ) : null}
        </div>
        <OverlayPresence open={queueOpen}>
          {queueOpen ? (
            <div
              aria-label={t("排队通知列表")}
              className="chart-panel__feedback-queue"
              data-chart-popover=""
              data-overlay-surface=""
              data-testid="chart-feedback-queue"
              ref={queueRef}
              role="region"
            >
              {queuedItems.map((item) => (
                <div className="chart-panel__feedback-queue-item" key={item.id}>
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
                  {!item.id.startsWith("drawing:") ? (
                    <button aria-label={t("关闭通知")} type="button" onClick={() => handleDismissItem(item.id)}>
                      <X aria-hidden="true" size={11} />
                    </button>
                  ) : null}
                </div>
              ))}
            </div>
          ) : null}
        </OverlayPresence>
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
