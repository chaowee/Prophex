import { useEffect } from "react";
import type { RefObject } from "react";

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
  useEffect(() => {
    if (!enabled) return;
    const onPointerDown = (event: PointerEvent) => {
      const target = event.target as Node | null;
      if (target === null) return;
      if (panelRef.current?.contains(target)) return;
      if (triggerRef.current?.contains(target)) return;
      onDismiss("outside");
    };
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key !== "Escape") return;
      event.preventDefault();
      onDismiss("escape");
    };
    document.addEventListener("pointerdown", onPointerDown);
    document.addEventListener("keydown", onKeyDown);
    return () => {
      document.removeEventListener("pointerdown", onPointerDown);
      document.removeEventListener("keydown", onKeyDown);
    };
  }, [enabled, onDismiss, panelRef, triggerRef]);
}
