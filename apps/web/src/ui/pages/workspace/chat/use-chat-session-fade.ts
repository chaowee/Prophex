/** 切会话/新建会话时给消息区一次 140ms 的 opacity 进入。
 *
 * 面板本身在首次打开时已经有 dock 的 `veil-in`；这里跳过首次挂载，只在 active
 * session 真正变化后播放。等投影落地（`!isLoadingMessages`）再播，避免旧内容先淡出、
 * 新内容还没到；不引入 blur/位移，避免整块区域闪烁（教训）。
 */

import { useEffect, useRef, type RefObject } from "react";

import { parseMotionDuration, prefersReducedMotion } from "@/ui/lib/motion";

export function useChatSessionFade({
  containerRef,
  activeSessionId,
  isLoadingMessages,
  isVisible,
}: {
  containerRef: RefObject<HTMLElement | null>;
  activeSessionId: string | null;
  isLoadingMessages: boolean;
  isVisible: boolean;
}) {
  const previousRef = useRef<string | null | undefined>(undefined);
  const pendingRef = useRef(false);
  const animationRef = useRef<Animation | null>(null);

  useEffect(() => {
    if (previousRef.current === undefined) {
      previousRef.current = activeSessionId;
      return;
    }
    if (previousRef.current === activeSessionId) return;
    previousRef.current = activeSessionId;
    pendingRef.current = activeSessionId !== null;
  }, [activeSessionId]);

  useEffect(() => {
    if (!pendingRef.current || isLoadingMessages || !isVisible || activeSessionId === null) return;
    pendingRef.current = false;
    const element = containerRef.current;
    if (element === null || typeof element.animate !== "function" || prefersReducedMotion()) return;
    const styles = getComputedStyle(element);
    const duration = parseMotionDuration(styles.getPropertyValue("--motion-duration-veilIn")) || 140;
    const easing = styles.getPropertyValue("--motion-easing-veilIn").trim() || "ease-out";
    animationRef.current?.cancel();
    animationRef.current = element.animate([{ opacity: 0 }, { opacity: 1 }], { duration, easing });
  }, [activeSessionId, containerRef, isLoadingMessages, isVisible]);

  useEffect(
    () => () => {
      animationRef.current?.cancel();
      animationRef.current = null;
    },
    [],
  );
}
