import { useEffect, useRef, type RefObject } from "react";

export type PopoverDismissReason = "outside" | "escape";

interface UsePopoverDismissOptions {
  /** 是否启用外部点击与 Escape 监听。 */
  enabled?: boolean;
  /** 视为浮层内部的容器列表（面板、触发器或外层包装节点）。 */
  insideRefs: ReadonlyArray<RefObject<HTMLElement | null>>;
  /** 关闭回调，附带关闭原因（`outside` / `escape`）。 */
  onDismiss: (reason: PopoverDismissReason) => void;
  /** Escape 是否在捕获阶段监听（用于需要优先于父层快捷键处理时）。 */
  escapeCapture?: boolean;
  /** Escape 时是否同时 `stopPropagation()`。 */
  stopEscapePropagation?: boolean;
  /** Escape 时是否只放行满足条件的按键事件（例如焦点位于指定容器内）。 */
  shouldHandleEscape?: (event: KeyboardEvent) => boolean;
  /** Escape 关闭后归还焦点的触发器（可选）。 */
  returnFocusRef?: RefObject<HTMLElement | null>;
}

/**
 * 统一的轻量浮层关闭 Hook：点击外部或按下 Escape 时触发关闭。
 * 供图表工具浮层、行情新鲜度浮层、研究页顶栏菜单与对话上下文容量环共用。
 */
export function usePopoverDismiss({
  enabled = true,
  insideRefs,
  onDismiss,
  escapeCapture = false,
  stopEscapePropagation = false,
  shouldHandleEscape,
  returnFocusRef,
}: UsePopoverDismissOptions): void {
  const insideRefsRef = useRef(insideRefs);
  const onDismissRef = useRef(onDismiss);
  const shouldHandleEscapeRef = useRef(shouldHandleEscape);
  const returnFocusRefRef = useRef(returnFocusRef);

  useEffect(() => {
    insideRefsRef.current = insideRefs;
    onDismissRef.current = onDismiss;
    shouldHandleEscapeRef.current = shouldHandleEscape;
    returnFocusRefRef.current = returnFocusRef;
  });

  useEffect(() => {
    if (!enabled) return;
    const onPointerDown = (event: PointerEvent) => {
      const target = event.target as Node | null;
      if (target === null) return;
      for (const ref of insideRefsRef.current) {
        if (ref.current?.contains(target)) return;
      }
      onDismissRef.current("outside");
    };
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key !== "Escape") return;
      if (shouldHandleEscapeRef.current && !shouldHandleEscapeRef.current(event)) return;
      event.preventDefault();
      if (stopEscapePropagation) event.stopPropagation();
      onDismissRef.current("escape");
      returnFocusRefRef.current?.current?.focus();
    };
    document.addEventListener("pointerdown", onPointerDown);
    document.addEventListener("keydown", onKeyDown, escapeCapture);
    return () => {
      document.removeEventListener("pointerdown", onPointerDown);
      document.removeEventListener("keydown", onKeyDown, escapeCapture);
    };
  }, [enabled, escapeCapture, stopEscapePropagation]);
}
