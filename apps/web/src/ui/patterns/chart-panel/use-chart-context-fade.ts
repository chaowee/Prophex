import { useLayoutEffect, useRef, type RefObject } from "react";

import { parseMotionDuration, prefersReducedMotion } from "@/ui/lib/motion";

/**
 * 换交易对时给**图表区域**一次淡入：动效只挂在信息变化的最小承载者上。
 *
 * 三条边界：
 * - 只动 `.chart-panel__stage`（画布与画布内浮层），不碰工具条 / 工具轨 / 右栏；
 * - 等**新交易对自己的数据**第一次可画时才播——只看 `symbol` 变化会在「正在加载图表」
 * 白底覆盖层上播，等新图落地时动画已经结束，等于没播；
 * - 首挂载与切周期不播；reduced-motion / 无 WAAPI 环境直接跳过。
 *
 * 时长缓动读 `--motion-duration-veilIn` / `--motion-easing-veilIn`，只做 opacity，
 * 不做位移或 blur——整层 blur 正是 要移除的东西。
 */
export function useChartContextFade(input: {
  symbol: string;
  /** 载荷自报的 symbol：它等于 `symbol` 才说明数据属于这一次上下文。 */
  dataSymbol: string | null;
  /** 当前是否已有可画的 K 线。 */
  hasData: boolean;
  /** 换周期不算换上下文：它清掉一次尚未兑现的换标的淡入。 */
  timeframe: string;
  containerRef: RefObject<HTMLDivElement | null>;
}) {
  const { symbol, dataSymbol, hasData, timeframe, containerRef } = input;
  const lastSymbolRef = useRef(symbol);
  const lastTimeframeRef = useRef(timeframe);
  const pendingRef = useRef(false);
  const animationRef = useRef<Animation | null>(null);

  useLayoutEffect(() => {
    if (lastSymbolRef.current !== symbol) {
      lastSymbolRef.current = symbol;
      pendingRef.current = true;
    } else if (lastTimeframeRef.current !== timeframe) {
      // 换标的的数据还没到，用户先换了周期：这次淡入不再对应"新交易对落地"。
      pendingRef.current = false;
    }
    lastTimeframeRef.current = timeframe;
    if (!pendingRef.current) return;
    if (prefersReducedMotion()) {
      pendingRef.current = false;
      return;
    }
    if (dataSymbol !== symbol || !hasData) return;
    pendingRef.current = false;
    const stage = containerRef.current?.closest<HTMLElement>(".chart-panel__stage");
    if (!stage || typeof stage.animate !== "function") return;
    const styles = getComputedStyle(stage);
    const duration = parseMotionDuration(styles.getPropertyValue("--motion-duration-veilIn")) || 140;
    const easing = styles.getPropertyValue("--motion-easing-veilIn").trim() || "ease-out";
    animationRef.current?.cancel();
    animationRef.current = stage.animate([{ opacity: 0 }, { opacity: 1 }], { duration, easing });
  }, [containerRef, dataSymbol, hasData, symbol, timeframe]);
}
