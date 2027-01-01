import type { RefObject } from "react";

import { usePopoverDismiss } from "@/ui/lib/use-popover-dismiss";
import type { ChartPopoverDismissReason } from "./chart-panel-view-types";

type Options = {
  /** 面板自己的根：落点在它里面一律不算"点别处"。 */
  panelRef: RefObject<HTMLElement | null>;
  /** 打开它的那枚触发器。 */
  triggerRef: RefObject<HTMLElement | null>;
  onDismiss: (reason: ChartPopoverDismissReason) => void;
  enabled?: boolean;
};

/**
 * 控制栏浮层与其它就地浮层的退出：点外面、按 Escape。
 */
export function useChartPopoverDismiss({ panelRef, triggerRef, onDismiss, enabled = true }: Options) {
  usePopoverDismiss({
    enabled,
    insideRefs: [panelRef, triggerRef],
    onDismiss,
  });
}
