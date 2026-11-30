import type { ReactNode } from "react";

import { AnalysisOfflineCard } from "@/ui/domains/analysis/analysis-offline-card";
import { PENDING_MARKET_NOTICE } from "@/ui/lib/market-notices";
import type { MarketSourceState } from "@/ui/lib/market-source-state";

import type { resolveCanvasSurface } from "./workspace-canvas-surface";

type CanvasSurface = ReturnType<typeof resolveCanvasSurface>;

/**
 * 工作台中栏的连接门与离线状态卡推导。
 * 从 WorkspacePage 拆出，保持主页面容器职责聚焦且留足行数预算余量。
 */
export function buildWorkspaceOfflineCard({
  canvasGateClosed,
  canvasSurface,
  marketSource,
  retryInFlight,
  onRetry,
}: {
  canvasGateClosed: boolean;
  canvasSurface: CanvasSurface;
  marketSource: MarketSourceState;
  retryInFlight: boolean;
  onRetry: () => void;
}): ReactNode {
  const gateCard = canvasGateClosed ? (
    marketSource.kind === "unknown" ? (
      <AnalysisOfflineCard pending detail={null} title={marketSource.card.title} />
    ) : marketSource.kind === "unconfirmed" ? (
      <AnalysisOfflineCard
        detail={marketSource.card.detail}
        isRetrying={retryInFlight}
        onRetry={onRetry}
        title={marketSource.card.title}
      />
    ) : marketSource.kind === "degraded" || marketSource.kind === "down" ? (
      <AnalysisOfflineCard
        cause={marketSource.card.cause}
        causeHint={marketSource.card.hint}
        detail={marketSource.card.detail}
        isRetrying={retryInFlight}
        onRetry={marketSource.card.canRetry ? onRetry : undefined}
        title={marketSource.card.title}
      />
    ) : (
      <AnalysisOfflineCard pending detail={null} title={PENDING_MARKET_NOTICE.title} />
    )
  ) : null;

  return (
    gateCard ??
    (canvasSurface === "waiting" && marketSource.kind === "unknown" ? (
      <AnalysisOfflineCard detail={marketSource.card.detail} title={marketSource.card.title} />
    ) : canvasSurface === "down" && (marketSource.kind === "down" || marketSource.kind === "degraded") ? (
      <AnalysisOfflineCard
        cause={marketSource.card.cause}
        causeHint={marketSource.card.hint}
        detail={marketSource.card.detail}
        isRetrying={retryInFlight}
        onRetry={marketSource.card.canRetry ? onRetry : undefined}
        title={marketSource.kind === "degraded" ? marketSource.card.title : undefined}
      />
    ) : null)
  );
}
