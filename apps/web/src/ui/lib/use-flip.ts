import { useLayoutEffect, useRef, type RefObject } from "react";

import { parseMotionDuration, prefersReducedMotion } from "./motion";

/**
 * 列表换位/插入动画：`key` 变化时重测列表里每个 `selector` 子元素的位置——
 * 既有元素从旧位置按 `--motion-duration-flip` 弹簧滑到新位置；新出现的元素按
 * `--motion-duration-labelIn` 从 blur 现形。
 * `offsetTop`/`offsetLeft` 不含 transform，飞行中的位移不会污染下一次测量。
 * `contextKey` 变化时丢弃旧坐标基准，避免跨交易对滑入。
 */
export function useFlip(
  list: RefObject<HTMLElement | null>,
  key: string,
  selector: string,
  id: (node: HTMLElement) => string,
  contextKey = "",
  axis: "y" | "x" = "y",
) {
  const tops = useRef<Map<string, number> | null>(null);
  const contextRef = useRef(contextKey);
  const idRef = useRef(id);
  idRef.current = id;
  useLayoutEffect(() => {
    const contextChanged = contextRef.current !== contextKey;
    contextRef.current = contextKey;
    if (contextChanged) tops.current = null;
    const container = list.current;
    if (!container) return;
    const next = new Map<string, number>();
    const canAnimate = typeof container.animate === "function";
    const moving = canAnimate && tops.current !== null && !prefersReducedMotion();
    const styles = getComputedStyle(container);
    const moveDuration = parseMotionDuration(styles.getPropertyValue("--motion-duration-flip")) || 190;
    const moveEasing = styles.getPropertyValue("--motion-easing-flip").trim() || "ease";
    const enterDuration = parseMotionDuration(styles.getPropertyValue("--motion-duration-labelIn")) || 220;
    const enterEasing = styles.getPropertyValue("--motion-easing-labelIn").trim() || "ease-out";
    for (const node of container.querySelectorAll<HTMLElement>(selector)) {
      const name = idRef.current(node);
      const position = axis === "x" ? node.offsetLeft - container.offsetLeft : node.offsetTop;
      next.set(name, position);
      if (!moving) continue;
      const before = tops.current?.get(name);
      if (before === undefined) {
        node.animate(
          [
            { opacity: 0, filter: "blur(4px)" },
            { opacity: 1, filter: "blur(0)" },
          ],
          {
            duration: enterDuration,
            easing: enterEasing,
          },
        );
      } else if (Math.abs(before - position) > 0.5) {
        const offset = before - position;
        node.animate(
          [{ transform: axis === "x" ? `translateX(${offset}px)` : `translateY(${offset}px)` }, { transform: "none" }],
          { duration: moveDuration, easing: moveEasing },
        );
      }
    }
    tops.current = next;
  }, [axis, contextKey, key, list, selector]);
}
