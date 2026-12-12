import { memo, useRef, useState, useSyncExternalStore } from "react";
import { ChevronDown } from "lucide-react";

import { useT, useUiLanguage } from "@/ui/lib/i18n/ui-language";
import { formatTimeframeLabel } from "@/ui/lib/presentation";
import { Button } from "@/ui/primitives/button";
import { OverlayPresence } from "@/ui/primitives/overlay-presence/OverlayPresence";
import type { StreamStatus } from "@/ui/streams/market-stream-context";

import { PRIMARY_TIMEFRAME_OPTIONS, timeframeOptionLabel, type MarketTimeframe } from "./constants";
import type { MarketFreshnessPopoverContent } from "./market-freshness";
import { MarketFreshnessPopover } from "./MarketFreshnessPopover";
import type { LivePriceStore } from "./use-market-symbol-detail";

const EMPTY_LIVE_PRICE_STORE: LivePriceStore = {
  subscribe: () => () => undefined,
  getSnapshot: () => null,
};

const MarketToolbarQuoteValue = memo(function MarketToolbarQuoteValue({
  livePriceStore,
  fallbackPrice,
}: {
  livePriceStore?: LivePriceStore;
  fallbackPrice: string | null;
}) {
  const store = livePriceStore ?? EMPTY_LIVE_PRICE_STORE;
  const streamedPrice = useSyncExternalStore(store.subscribe, store.getSnapshot, store.getSnapshot);
  return <strong>{streamedPrice ?? fallbackPrice ?? "--"}</strong>;
});

interface WorkspaceMarketToolbarProps {
  symbol: string;
  /** 常驻新鲜度读数（`resolveMarketFreshnessDisplay` 的主文案）。 */
  freshness: string;
  /** 悬停完整排障说明；缺省与 `freshness` 一致。 */
  freshnessTooltip?: string;
  /** 是否处于降级/受阻等需关注状态（用警告令牌色承担语义，不增加容器高度）。 */
  freshnessAttention?: boolean;
  /** 有明确连接/代理成因时提供点击排障浮层。 */
  freshnessPopover?: MarketFreshnessPopoverContent | null;
  price: string | null;
  livePriceStore?: LivePriceStore;
  timeframe: MarketTimeframe;
  hasNewerBars: boolean;
  isLoading: boolean;
  /** 行情源受阻、快照降级或单次拉取失败时提供就地「重试」闭环。 */
  canRetryMarket: boolean;
  isRetryingMarket?: boolean;
  streamStatus: StreamStatus;
  onReturnToLatest: () => void;
  onRetryMarket: () => void;
  onResubscribeStream: () => void;
  onTimeframeChange: (timeframe: MarketTimeframe) => void;
  onOpenTimeframeCatalog: () => void;
}

/** 画布上方的行情工具条：身份 + 常驻读数 + 当期入口；固定高度，不新增行。 */
export function WorkspaceMarketToolbar({
  symbol,
  freshness,
  freshnessTooltip,
  freshnessAttention = false,
  freshnessPopover = null,
  price,
  livePriceStore,
  timeframe,
  hasNewerBars,
  isLoading,
  canRetryMarket,
  isRetryingMarket = false,
  streamStatus,
  onReturnToLatest,
  onRetryMarket,
  onResubscribeStream,
  onTimeframeChange,
  onOpenTimeframeCatalog,
}: WorkspaceMarketToolbarProps) {
  const t = useT();
  const language = useUiLanguage();
  const [isPopoverOpen, setIsPopoverOpen] = useState(false);
  const freshnessTriggerRef = useRef<HTMLButtonElement | null>(null);
  const isPrimaryTimeframe = PRIMARY_TIMEFRAME_OPTIONS.some((option) => option.id === timeframe);
  const retryBusy = isRetryingMarket;
  const popoverOpen = isPopoverOpen && freshnessPopover !== null;
  const freshnessClassName = freshnessAttention
    ? "market-toolbar__freshness market-toolbar__freshness--attention"
    : "market-toolbar__freshness";
  const freshnessDotTone = freshnessAttention ? "warn" : streamStatus === "connected" ? "live" : "neutral";
  return (
    <section className="market-panel--terminal" aria-label={t("行情摘要")}>
      <div className="market-toolbar">
        <div className="market-toolbar__identity">
          <h3>{symbol}</h3>
          {/* 状态读数（`aria-live`）与回程/重试入口同一行：工具条保持固定高度契约。 */}
          <div className="market-toolbar__freshness-row">
            <span
              aria-hidden="true"
              className={`market-toolbar__freshness-dot market-toolbar__freshness-dot--${freshnessDotTone}`}
            />
            {freshnessPopover ? (
              <button
                aria-expanded={popoverOpen}
                aria-haspopup="dialog"
                aria-live="polite"
                className={`${freshnessClassName} market-toolbar__freshness--trigger`}
                data-testid="market-freshness"
                onClick={() => setIsPopoverOpen((open) => !open)}
                ref={freshnessTriggerRef}
                title={freshnessTooltip ?? freshness}
                type="button"
              >
                <span className="market-toolbar__freshness-text">{freshness}</span>
                <ChevronDown aria-hidden="true" className="market-toolbar__freshness-chevron" size={12} />
              </button>
            ) : (
              <span
                className={freshnessClassName}
                data-testid="market-freshness"
                aria-live="polite"
                title={freshnessTooltip ?? freshness}
              >
                {freshness}
              </span>
            )}
            {hasNewerBars ? (
              <button
                aria-busy={isLoading || undefined}
                className="market-toolbar__freshness-action"
                data-testid="return-to-latest"
                disabled={isLoading}
                onClick={onReturnToLatest}
                type="button"
              >
                {isLoading ? t("正在回到最新") : t("回到最新")}
              </button>
            ) : null}
            {/* 行情源受阻、快照降级或显式取数失败时提供就地重试闭环，切完代理节点可直接恢复。 */}
            {canRetryMarket ? (
              <button
                aria-busy={retryBusy || undefined}
                className="market-toolbar__freshness-action"
                data-testid="retry-market"
                disabled={retryBusy}
                onClick={onRetryMarket}
                type="button"
              >
                {retryBusy ? t("重试中") : t("重试")}
              </button>
            ) : null}
            {streamStatus === "rejected" ? (
              <button
                className="market-toolbar__freshness-action"
                data-testid="resubscribe-stream"
                onClick={onResubscribeStream}
                type="button"
              >
                {t("重新订阅")}
              </button>
            ) : null}
          </div>
        </div>
        <div className="market-toolbar__quote" aria-label={t("当前价格")}>
          <span>{t("现价", undefined, "chart.last_price")}</span>
          <MarketToolbarQuoteValue fallbackPrice={price} livePriceStore={livePriceStore} />
        </div>
        <div className="market-timeframe" aria-label={t("图表周期")}>
          <div className="market-timeframe__row">
            {PRIMARY_TIMEFRAME_OPTIONS.map((option) => (
              <Button
                key={option.id}
                variant={timeframe === option.id ? "solid" : "ghost"}
                size="dense"
                aria-pressed={timeframe === option.id}
                data-testid={`timeframe-${option.id}`}
                onClick={() => onTimeframeChange(option.id)}
              >
                {timeframeOptionLabel(option.id)}
              </Button>
            ))}
            {/* 低频周期进浮层：行内展开会把头部撑成两行、压掉图表约 30px，
                而且那两行读起来既不成列也不按时间接续。 */}
            <Button
              variant={isPrimaryTimeframe ? "ghost" : "solid"}
              size="dense"
              aria-haspopup="dialog"
              aria-pressed={!isPrimaryTimeframe}
              data-testid="timeframe-more"
              trailingIcon={<ChevronDown aria-hidden="true" size={14} />}
              onClick={onOpenTimeframeCatalog}
            >
              {isPrimaryTimeframe ? t("更多") : formatTimeframeLabel(timeframe, language)}
            </Button>
          </div>
        </div>
      </div>
      <OverlayPresence open={Boolean(popoverOpen && freshnessPopover)}>
        {popoverOpen && freshnessPopover ? (
          <MarketFreshnessPopover
            canRetryMarket={canRetryMarket}
            onClose={() => setIsPopoverOpen(false)}
            onRetryMarket={() => {
              setIsPopoverOpen(false);
              onRetryMarket();
            }}
            popover={freshnessPopover}
            retryBusy={retryBusy}
            triggerRef={freshnessTriggerRef}
          />
        ) : null}
      </OverlayPresence>
    </section>
  );
}
