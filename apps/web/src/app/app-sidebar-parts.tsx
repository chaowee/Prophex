import { memo, type DragEvent } from "react";
import { X } from "lucide-react";

import type { MarketSymbolsResponseItem } from "@/ui/pages/workspace/market-client";
import { useT } from "@/ui/lib/i18n/ui-language";
import { IconButton } from "@/ui/primitives/icon-button";

import { buildSidebarSummary } from "./app-utils";
import type { WatchlistDropEdge } from "./use-watchlist-reorder";

export function SidebarRuntime({
  gatewayConnected,
  gatewayFailureReason,
  modelLabel,
}: {
  gatewayConnected: boolean | null;
  gatewayFailureReason: "auth" | "unreachable" | null;
  modelLabel: string;
}) {
  const t = useT();
  const gatewayLabel =
    gatewayConnected === null
      ? t("网关连接中…")
      : gatewayConnected
        ? t("网关已连接")
        : gatewayFailureReason === "auth"
          ? t("网关鉴权失败（本地 token）")
          : t("网关离线");
  return (
    <div className="sidebar-runtime-inline">
      <span className="sidebar-runtime-inline__item">{gatewayLabel}</span>
      <span aria-hidden="true" className="sidebar-runtime-inline__divider">
        /
      </span>
      <span className="sidebar-runtime-inline__item">{t(modelLabel)}</span>
    </div>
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
 * 自选行：报价 tick 只让**价格真的变了**的那一行换身份（`applyStreamQuotes` 对未变的项返回原对象），
 * memo 因此能把其余行的重排停在边界外。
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
              <strong className="symbol-card__price">{item.price}</strong>
              <span className="symbol-card__change">24h {item.change_24h}</span>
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
