import { memo, type DragEvent } from "react";
import { X } from "lucide-react";

import type { MarketSymbolsResponseItem } from "@/ui/pages/workspace/market-client";
import { useT, useUiLanguage } from "@/ui/lib/i18n/ui-language";
import { formatTimeframeLabel } from "@/ui/lib/presentation";
import { Button } from "@/ui/primitives/button";
import { IconButton } from "@/ui/primitives/icon-button";

import { buildSidebarSummary, modelRuntimeDotTone } from "./app-utils";
import { useSymbolLiveQuote } from "./live-quote-store";
import type { WatchlistDropEdge } from "./use-watchlist-reorder";

export interface SidebarMarketDataStatus {
  coverageChecked: boolean;
  isColdWatchlist: boolean;
  hasUnwarmedSymbols: boolean;
  coldCount: number;
  jobRunning: boolean;
  doneSegments: number;
  totalSegments: number;
  runningSegment: { symbol: string; timeframe: string } | null;
}

export function SidebarRuntime({
  gatewayConnected,
  gatewayFailureReason,
  modelLabel,
  marketData,
  onOpenMarketData,
}: {
  gatewayConnected: boolean | null;
  gatewayFailureReason: "auth" | "unreachable" | null;
  modelLabel: string;
  marketData?: SidebarMarketDataStatus;
  onOpenMarketData?: () => void;
}) {
  const t = useT();
  const language = useUiLanguage();
  const gatewayLabel =
    gatewayConnected === null
      ? t("网关连接中…")
      : gatewayConnected
        ? t("网关已连接")
        : gatewayFailureReason === "auth"
          ? t("网关鉴权失败（本地 token）")
          : t("网关离线");
  const gatewayTone = gatewayConnected === null ? "muted" : gatewayConnected ? "ok" : "error";
  const modelTone = modelRuntimeDotTone(modelLabel);

  const marketDataDisplay = (() => {
    if (!marketData) {
      return {
        tone: "muted" as const,
        label: t("行情库"),
        title: t("检查本地行情覆盖与下载历史"),
      };
    }
    if (marketData.jobRunning) {
      const label =
        marketData.totalSegments > 0
          ? t("同步中 {done}/{total}", { done: marketData.doneSegments, total: marketData.totalSegments })
          : t("同步中…");
      const title = marketData.runningSegment
        ? t("正在下载 {symbol} {timeframe}，点击查看进度或取消", {
            symbol: marketData.runningSegment.symbol,
            timeframe: formatTimeframeLabel(marketData.runningSegment.timeframe, language),
          })
        : t("正在后台同步本地行情，点击查看进度");
      return { tone: "ok" as const, label, title };
    }
    if (marketData.isColdWatchlist) {
      return {
        tone: "warn" as const,
        label: t("行情未预热"),
        title: t("自选标的尚未下载长周期历史，点击打开行情库"),
      };
    }
    const tone = marketData.coverageChecked && !marketData.hasUnwarmedSymbols ? ("ok" as const) : ("muted" as const);
    const title =
      marketData.coldCount > 0
        ? t("{count} 个自选尚未预热长周期历史，点击管理本地行情库", { count: marketData.coldCount })
        : t("检查本地行情覆盖与下载历史");
    return { tone, label: t("行情库"), title };
  })();

  return (
    <div className="sidebar-runtime-inline">
      <span className="sidebar-runtime-inline__item">
        <span aria-hidden="true" className={`sidebar-runtime__dot sidebar-runtime__dot--${gatewayTone}`} />
        <span>{gatewayLabel}</span>
      </span>
      <span className="sidebar-runtime-inline__item">
        <span aria-hidden="true" className={`sidebar-runtime__dot sidebar-runtime__dot--${modelTone}`} />
        <span>{t(modelLabel)}</span>
      </span>
      {onOpenMarketData ? (
        <button
          type="button"
          className="sidebar-runtime-inline__item sidebar-runtime-inline__trigger tabular-nums"
          aria-haspopup="dialog"
          data-testid="sidebar-market-data-trigger"
          title={marketDataDisplay.title}
          onClick={onOpenMarketData}
        >
          <span aria-hidden="true" className={`sidebar-runtime__dot sidebar-runtime__dot--${marketDataDisplay.tone}`} />
          <span>{marketDataDisplay.label}</span>
        </button>
      ) : null}
    </div>
  );
}

export function SidebarWarmupCard({
  starting,
  onQuickWarmup,
  onOpenModal,
  onDismiss,
}: {
  starting: boolean;
  onQuickWarmup: () => void;
  onOpenModal: () => void;
  onDismiss: () => void;
}) {
  const t = useT();
  return (
    <section className="sidebar__warmup-card" data-testid="sidebar-warmup-card" aria-label={t("本地行情预热建议")}>
      <div className="sidebar__warmup-head">
        <strong>{t("本地行情未预热")}</strong>
        <IconButton
          icon={<X size={12} strokeWidth={2} />}
          label={t("暂不提示")}
          size="dense"
          variant="subtle"
          onClick={() => onDismiss()}
        />
      </div>
      <p className="sidebar__warmup-copy">{t("预热 1 年常用周期（1h/4h/1d/1w），解锁大结构与研究筹码。")}</p>
      <div className="sidebar__warmup-actions">
        <Button size="dense" variant="solid" disabled={starting} onClick={() => onQuickWarmup()}>
          {starting ? t("启动中…") : t("快速预热")}
        </Button>
        <Button size="dense" variant="quiet" disabled={starting} onClick={() => onOpenModal()}>
          {t("自定义")}
        </Button>
      </div>
    </section>
  );
}

export interface SymbolCardProps {
  item: MarketSymbolsResponseItem;
  alertState?: "triggered" | "armed";
  isSelected: boolean;
  onSelect: (symbol: string) => void;
  onRemove: (symbol: string) => void;
  isRemoving: boolean;
  /** 中栏的连接门：false = 不显示价格，但保留同高的一行（列表不跳动）。 */
  showQuotes: boolean;
  /** 拖动/键盘排序是否可用：过滤中、增删在飞、排序在飞时为 false。 */
  isReorderEnabled: boolean;
  isDragging: boolean;
  dropEdge: WatchlistDropEdge | null;
  onDragStart: (event: DragEvent<HTMLElement>, symbol: string) => void;
  onDragOver: (event: DragEvent<HTMLDivElement>, symbol: string) => void;
  onDrop: (event: DragEvent<HTMLDivElement>, symbol: string) => void;
  onDragEnd: () => void;
  onMoveByKey: (symbol: string, delta: -1 | 1) => void;
}

/**
 * 自选行：实时报价经 `LiveQuoteStore` 按标的细粒度订阅，tick 只触发对应标的卡片更新，
 * 避免牵连整棵应用树与其他自选行。
 */
export const SymbolCard = memo(function SymbolCard({
  item,
  alertState,
  isSelected,
  onSelect,
  onRemove,
  isRemoving,
  showQuotes,
  isReorderEnabled,
  isDragging,
  dropEdge,
  onDragStart,
  onDragOver,
  onDrop,
  onDragEnd,
  onMoveByKey,
}: SymbolCardProps) {
  const t = useT();
  const liveQuote = useSymbolLiveQuote(item.symbol);
  const displayPrice = liveQuote?.price ?? item.price;
  const displayChange24h = liveQuote?.change_24h ?? item.change_24h;
  const summary = buildSidebarSummary(item);
  const className = [
    "symbol-card",
    isSelected ? "is-active" : "",
    isReorderEnabled ? "is-reorderable" : "",
    isDragging ? "is-dragging" : "",
    dropEdge ? `is-drop-${dropEdge}` : "",
  ]
    .filter(Boolean)
    .join(" ");
  return (
    <div
      className={className}
      data-symbol={item.symbol}
      onDragOver={(event) => onDragOver(event, item.symbol)}
      onDrop={(event) => onDrop(event, item.symbol)}
    >
      <button
        type="button"
        className="symbol-card__main"
        aria-current={isSelected ? "true" : undefined}
        draggable={isReorderEnabled}
        onClick={() => onSelect(item.symbol)}
        onDragStart={(event) => onDragStart(event, item.symbol)}
        onDragEnd={onDragEnd}
        onKeyDown={(event) => {
          if (!isReorderEnabled || !event.altKey) return;
          if (event.key === "ArrowUp") {
            event.preventDefault();
            onMoveByKey(item.symbol, -1);
          } else if (event.key === "ArrowDown") {
            event.preventDefault();
            onMoveByKey(item.symbol, 1);
          }
        }}
      >
        <div className="symbol-card__head">
          <div className={isSelected ? "symbol-card__name label-in" : "symbol-card__name"}>
            {item.symbol}
            {alertState ? (
              <span
                aria-label={alertState === "triggered" ? t("有已触发提醒待查看") : t("已设防触价提醒")}
                className={`symbol-card__alert-dot symbol-card__alert-dot--${alertState}`}
                title={alertState === "triggered" ? t("有已触发提醒待查看") : t("已设防触价提醒")}
              />
            ) : null}
          </div>
        </div>
        <div className="symbol-card__market" aria-hidden={showQuotes ? undefined : true}>
          {showQuotes ? (
            <>
              <strong className="symbol-card__price">{displayPrice}</strong>
              <span className="symbol-card__change">24h {displayChange24h}</span>
            </>
          ) : (
            <span className="symbol-card__price">{"\u00A0"}</span>
          )}
        </div>
        {summary ? <div className="symbol-card__summary">{summary}</div> : null}
      </button>
      <IconButton
        className="symbol-card__remove"
        icon={<X size={12} strokeWidth={2} />}
        label={t("移除 {symbol}", { symbol: item.symbol })}
        size="chip"
        variant="subtle"
        onClick={() => void onRemove(item.symbol)}
        disabled={isRemoving}
        aria-busy={isRemoving || undefined}
      />
    </div>
  );
});
