import type { MarketSourceState } from "@/ui/lib/market-source-state";

/**
 * 画布这一面此刻该是哪一种形态。
 *
 * - `waiting`：还没有任何行情载荷、请求确实在飞 —— 那是等待，不是故障。
 * - `down`：有结论说源不可用、这一轮又真的没有图可画 —— 那是唯一一种故障形态。
 * - `ready`：其余一律画图。源不可达但本地库有窗口时仍属 ready（载荷自报 `cached`），
 *   不把已经能看的东西藏起来；源的事交给通知条与徽章说。
 */
type CanvasSurface = "waiting" | "down" | "ready";

export function resolveCanvasSurface(input: {
  marketSource: MarketSourceState;
  hasMarketPayload: boolean;
  isLoading: boolean;
  hasChartPoints: boolean;
}): CanvasSurface {
  const { marketSource, hasMarketPayload, isLoading, hasChartPoints } = input;
  if (marketSource.kind === "unknown" && !hasMarketPayload && isLoading) return "waiting";
  if ((marketSource.kind === "down" || marketSource.kind === "degraded") && !hasChartPoints && !isLoading) {
    return "down";
  }
  return "ready";
}
