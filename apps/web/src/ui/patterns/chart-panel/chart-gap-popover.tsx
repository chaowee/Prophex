import { AlertTriangle, ChevronDown } from "lucide-react";
import { forwardRef, useEffect, useLayoutEffect, useRef, useState, type RefObject } from "react";

import { useT, useUiLanguage } from "@/ui/lib/i18n/ui-language";
import { Button } from "@/ui/primitives/button";
import { groupChartGaps, summarizeChartGaps } from "./chart-gap-model";
import type { ChartPopoverDismissReason } from "./chart-panel-view-types";
import type { ChartGapRun } from "./chart-types";
import { useChartPopoverDismiss } from "./use-chart-popover-dismiss";

type TriggerProps = {
  gaps: readonly ChartGapRun[];
  open: boolean;
  onToggle: () => void;
};

export const ChartGapTrigger = forwardRef<HTMLButtonElement, TriggerProps>(function ChartGapTrigger(
  { gaps, open, onToggle },
  ref,
) {
  const language = useUiLanguage();
  const label = summarizeChartGaps(gaps, language);
  return (
    <Button
      aria-expanded={open}
      aria-haspopup="dialog"
      data-testid="chart-gap-trigger"
      leadingIcon={<AlertTriangle aria-hidden="true" className="chart-panel__gap-icon" size={13} />}
      onClick={onToggle}
      ref={ref}
      size="dense"
      trailingIcon={<ChevronDown aria-hidden="true" size={13} />}
      variant={open ? "solid" : "ghost"}
    >
      <span>{label}</span>
    </Button>
  );
});

type PopoverProps = {
  gaps: readonly ChartGapRun[];
  sourceUnavailable: boolean;
  timezone: string;
  onDismiss: (reason: ChartPopoverDismissReason) => void;
  onOpenMarketData?: () => void;
  triggerRef: RefObject<HTMLButtonElement | null>;
};

export function ChartGapPopover({
  gaps,
  sourceUnavailable,
  timezone,
  onDismiss,
  onOpenMarketData,
  triggerRef,
}: PopoverProps) {
  const t = useT();
  const language = useUiLanguage();
  const rootRef = useRef<HTMLDivElement>(null);
  const [anchorLeft, setAnchorLeft] = useState<number | null>(null);

  useChartPopoverDismiss({ onDismiss, panelRef: rootRef, triggerRef });

  useLayoutEffect(() => {
    const trigger = triggerRef.current;
    const popover = rootRef.current;
    if (!trigger) return;
    const panel = popover?.closest<HTMLElement>(".chart-panel");
    if (panel && popover) {
      const panelRect = panel.getBoundingClientRect();
      const triggerRect = trigger.getBoundingClientRect();
      const desiredLeft = triggerRect.left - panelRect.left;
      const maxLeft = Math.max(8, panelRect.width - popover.offsetWidth - 8);
      setAnchorLeft(Math.max(8, Math.min(desiredLeft, maxLeft)));
      return;
    }
    if (trigger.offsetLeft > 0) {
      setAnchorLeft(trigger.offsetLeft);
    }
  }, [triggerRef]);

  useEffect(() => rootRef.current?.focus(), []);

  const groups = groupChartGaps(gaps, sourceUnavailable, language, timezone);

  return (
    <div
      aria-label={t("K 线缺口明细")}
      className="chart-panel__gap-popover"
      data-chart-popover=""
      data-overlay-surface=""
      data-testid="chart-gap-popover"
      ref={rootRef}
      role="dialog"
      style={anchorLeft !== null ? { left: `${anchorLeft}px` } : undefined}
      tabIndex={-1}
    >
      {groups.map((group) => (
        <div className="chart-panel__gap-group" key={group.reasonKey}>
          <p className="chart-panel__gap-reason">{group.heading}</p>
          <ul className="chart-panel__gap-list">
            {group.items.map((item) => (
              <li className="chart-panel__gap-row" key={item.key}>
                <span className="chart-panel__gap-range">{item.range}</span>
                <span className="chart-panel__gap-count">{item.countLabel}</span>
              </li>
            ))}
          </ul>
        </div>
      ))}
      {onOpenMarketData ? (
        <div className="chart-panel__gap-footer">
          <Button
            size="dense"
            variant="ghost"
            onClick={() => {
              onDismiss("outside");
              onOpenMarketData();
            }}
          >
            {t("管理本地行情数据…")}
          </Button>
        </div>
      ) : null}
    </div>
  );
}
