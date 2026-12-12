import { useState } from "react";

import type { OpenMarketDataOptions } from "@/ui/lib/market-data-entry";
import { useT } from "@/ui/lib/i18n/ui-language";
import { Button } from "@/ui/primitives/button";

export interface ResearchCockpitWarmupConfig {
  marketLiveReady: boolean;
  showGlobalColdStrip: boolean;
  coldSymbols: readonly string[];
  jobRunning: boolean;
  startingQuickWarmup: boolean;
  onQuickWarmup?: (symbols?: readonly string[]) => void;
  onDismissGlobal?: () => void;
  onOpenMarketData?: (options?: OpenMarketDataOptions) => void;
}
export interface ResearchWarmupBannerProps extends Omit<ResearchCockpitWarmupConfig, "coldSymbols"> {
  symbol: string;
  symbolNeedsHistory: boolean;
}

/**
 * 研究态势舱顶部非模态行情预热条：仅在行情连通且无后台下载时出现，不拦截首屏阅读。
 * 全局冷库走持久化忽略，单标的薄历史走当前会话按标的临时收起。
 */
export function ResearchWarmupBanner({
  symbol,
  marketLiveReady,
  jobRunning,
  showGlobalColdStrip,
  symbolNeedsHistory,
  startingQuickWarmup,
  onQuickWarmup,
  onDismissGlobal,
  onOpenMarketData,
}: ResearchWarmupBannerProps) {
  const t = useT();
  const [dismissedSymbols, setDismissedSymbols] = useState<string[]>([]);

  if (!marketLiveReady || jobRunning || !onOpenMarketData) return null;

  if (showGlobalColdStrip && onQuickWarmup && onDismissGlobal) {
    return (
      <div className="research-warmup-banner" data-testid="research-warmup-banner" role="status">
        <span>
          {t("本地行情尚未预热，预热 1 年常用周期（1h/4h/1d/1w）即可解锁大盘筹码地形、历史基率与多周期分析。")}
        </span>
        <div className="research-warmup-banner__actions">
          <Button size="dense" variant="solid" disabled={startingQuickWarmup} onClick={() => onQuickWarmup()}>
            {startingQuickWarmup ? t("启动中…") : t("快速预热")}
          </Button>
          <Button
            size="dense"
            variant="quiet"
            disabled={startingQuickWarmup}
            onClick={() => onOpenMarketData({ focusSymbol: symbol, scope: "all" })}
          >
            {t("行情库")}
          </Button>
          <Button size="dense" variant="quiet" onClick={onDismissGlobal}>
            {t("暂不提示")}
          </Button>
        </div>
      </div>
    );
  }

  if (!symbolNeedsHistory || dismissedSymbols.includes(symbol)) return null;

  return (
    <div className="research-warmup-banner" data-testid="research-warmup-banner" role="status">
      <span>{t("{symbol} 本地长周期历史不足，预热 1 年常用周期即可呈现完整筹码与历史基率。", { symbol })}</span>
      <div className="research-warmup-banner__actions">
        {onQuickWarmup ? (
          <Button size="dense" variant="solid" disabled={startingQuickWarmup} onClick={() => onQuickWarmup([symbol])}>
            {startingQuickWarmup ? t("启动中…") : t("预热 {symbol}", { symbol })}
          </Button>
        ) : null}
        <Button
          size="dense"
          variant="quiet"
          disabled={startingQuickWarmup}
          onClick={() => onOpenMarketData({ focusSymbol: symbol, scope: "focus" })}
        >
          {t("行情库")}
        </Button>
        <Button
          size="dense"
          variant="quiet"
          onClick={() => setDismissedSymbols((prev) => (prev.includes(symbol) ? prev : [...prev, symbol]))}
        >
          {t("关闭")}
        </Button>
      </div>
    </div>
  );
}
