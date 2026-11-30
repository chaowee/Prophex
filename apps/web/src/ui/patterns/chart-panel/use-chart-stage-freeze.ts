/**
 * 右栏宽度过渡期间冻结图表 stage。
 *
 * 右栏 360↔680 的宽度过渡仍在 CSS 里跑，但图表 canvas 不在过渡中逐帧 resize：
 * - 展开：stage 固定为过渡前宽度，右侧被 chart panel 裁掉；transitionend 后释放并重排一次。
 * - 收起：stage 固定为最终宽度（当前 + chatPanelWidth − railWidth），起点 resize 一次，
 * 随后 chart panel 变宽逐步露出；结束时释放，尺寸已一致时不再 resize。
 *
 * KLineCharts v10 内部也有 ResizeObserver；冻结的是 stage 本身，所以两套 observer
 * 都看不到宽度变化。释放时由 resize observer 做一次自然重排，app 侧另有 getSize 去重。
 */

import { useCallback, useEffect, useLayoutEffect, useRef, type RefObject } from "react";

import { parseMotionDuration, prefersReducedMotion } from "@/ui/lib/motion";

const FALLBACK_DELTA = 320;
const RELEASE_GRACE_MS = 120;

function readRailDelta(): number {
  const styles = getComputedStyle(document.documentElement);
  const chat = Number.parseFloat(styles.getPropertyValue("--chat-panel-width"));
  const rail = Number.parseFloat(styles.getPropertyValue("--rail-width"));
  return Number.isFinite(chat) && Number.isFinite(rail) && chat > rail ? chat - rail : FALLBACK_DELTA;
}

export function useChartStageFreeze({
  stageRef,
  isActive,
  railExpanded,
  railTransitionEndToken,
}: {
  stageRef: RefObject<HTMLDivElement | null>;
  isActive: boolean;
  railExpanded: boolean;
  railTransitionEndToken: number;
}) {
  const previousExpandedRef = useRef(railExpanded);
  const tokenRef = useRef(railTransitionEndToken);
  const frozenRef = useRef(false);
  const timerRef = useRef<number | null>(null);

  const clearTimer = useCallback(() => {
    if (timerRef.current !== null) {
      window.clearTimeout(timerRef.current);
      timerRef.current = null;
    }
  }, []);

  const release = useCallback(() => {
    clearTimer();
    const stage = stageRef.current;
    if (stage !== null && frozenRef.current) {
      stage.style.width = "";
      stage.style.alignSelf = "";
      delete stage.dataset.chartRailFrozen;
    }
    frozenRef.current = false;
  }, [clearTimer, stageRef]);

  const armFallback = useCallback(
    (stage: HTMLElement) => {
      const duration = parseMotionDuration(getComputedStyle(stage).getPropertyValue("--motion-duration-shape")) || 420;
      timerRef.current = window.setTimeout(release, duration + RELEASE_GRACE_MS);
    },
    [release],
  );

  useLayoutEffect(() => {
    const wasExpanded = previousExpandedRef.current;
    if (wasExpanded === railExpanded) return;
    previousExpandedRef.current = railExpanded;

    const stage = stageRef.current;
    if (stage === null || !isActive || prefersReducedMotion()) return;
    // 连续快速切换时保留最初冻结宽度；只在最终 transitionend/兜底时释放。
    if (frozenRef.current) {
      clearTimer();
      armFallback(stage);
      return;
    }

    const current = Math.round(stage.getBoundingClientRect().width);
    if (current <= 0 || stage.getBoundingClientRect().height <= 0) return;
    const target = railExpanded ? current : current + readRailDelta();
    stage.style.width = `${target}px`;
    stage.style.alignSelf = "flex-start";
    stage.dataset.chartRailFrozen = "true";
    frozenRef.current = true;
    armFallback(stage);
  }, [armFallback, clearTimer, isActive, railExpanded, stageRef]);

  useLayoutEffect(() => {
    if (railTransitionEndToken === tokenRef.current) return;
    tokenRef.current = railTransitionEndToken;
    release();
  }, [railTransitionEndToken, release]);

  useEffect(() => {
    if (isActive) return;
    release();
  }, [isActive, release]);

  useEffect(
    () => () => {
      clearTimer();
      const stage = stageRef.current;
      if (stage !== null) {
        stage.style.width = "";
        stage.style.alignSelf = "";
        delete stage.dataset.chartRailFrozen;
      }
      frozenRef.current = false;
    },
    [clearTimer, stageRef],
  );
}
