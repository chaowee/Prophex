import { useMemo, useRef } from "react";

import { usePriceAlerts } from "@/ui/lib/alerts-client";
import type { MarketSymbolsResponseItem } from "@/ui/domains/workspace/market-client";
import { useT } from "@/ui/lib/i18n/ui-language";
import { useFlip } from "@/ui/lib/use-flip";

import { SymbolCard } from "./app-sidebar-parts";
import { useWatchlistReorder } from "./use-watchlist-reorder";

const NOOP_REORDER = () => undefined;

interface SidebarSymbolListProps {
  filteredSymbols: MarketSymbolsResponseItem[];
  searchQuery: string;
  selectedSymbolId: string;
  onSelectSymbol: (symbol: string) => void;
  onRemoveSymbol: (symbol: string) => void;
  removingSymbols: Set<string>;
  showQuotes: boolean;
  isAdding: boolean;
  isReordering?: boolean;
  onReorderSymbols?: (symbols: string[]) => void;
  watchlistPending?: boolean;
}

export function SidebarSymbolList({
  filteredSymbols,
  searchQuery,
  selectedSymbolId,
  onSelectSymbol,
  onRemoveSymbol,
  removingSymbols,
  showQuotes,
  isAdding,
  isReordering = false,
  onReorderSymbols,
  watchlistPending = false,
}: SidebarSymbolListProps) {
  const t = useT();
  // 列表换位：增删/过滤导致行位置变化时，既有卡以换位弹簧滑到位、新卡从 blur 现形。
  const symbolListRef = useRef<HTMLDivElement | null>(null);
  const filteredSymbolNames = useMemo(() => filteredSymbols.map((item) => item.symbol), [filteredSymbols]);
  const filteredSymbolsKey = useMemo(() => filteredSymbolNames.join(","), [filteredSymbolNames]);
  useFlip(symbolListRef, filteredSymbolsKey, ".symbol-card", (node) => node.dataset.symbol ?? "");
  // 过滤中的列表只是完整列表的一个子序列，拖动它没法表达"隐藏项该留在哪"；增删/排序
  // 在飞时顺序也还不是一个稳定事实。这三种时候不提供排序入口。
  const reorderEnabled =
    onReorderSymbols !== undefined &&
    filteredSymbols.length > 1 &&
    !isAdding &&
    !isReordering &&
    removingSymbols.size === 0 &&
    searchQuery.trim() === "";
  const reorder = useWatchlistReorder({
    symbols: filteredSymbolNames,
    enabled: reorderEnabled,
    onReorder: onReorderSymbols ?? NOOP_REORDER,
  });
  const priceAlerts = usePriceAlerts();
  const alertStateBySymbol = useMemo(() => {
    const map = new Map<string, "triggered" | "armed">();
    for (const item of priceAlerts) {
      if ((item.status === "triggered" || item.status === "triggered_offline") && !item.acknowledged) {
        map.set(item.symbol, "triggered");
      } else if (item.status === "armed" && !map.has(item.symbol)) {
        map.set(item.symbol, "armed");
      }
    }
    return map;
  }, [priceAlerts]);

  return (
    <div className="sidebar__section">
      <div
        ref={symbolListRef}
        className="symbol-list"
        role="group"
        aria-label={t("交易对列表")}
        aria-describedby={reorderEnabled ? "watchlist-order-hint" : undefined}
      >
        {reorderEnabled ? (
          // 键盘路径的说明：原生拖动对键盘不可达，Alt+↑/↓ 是同一件事的替代入口。
          <span className="sr-only" id="watchlist-order-hint">
            {t("拖动交易对可调整顺序；聚焦后按 Alt+方向键也能移动。")}
          </span>
        ) : null}
        {filteredSymbols.length > 0 ? (
          filteredSymbols.map((item) => (
            <SymbolCard
              key={item.symbol}
              item={item}
              alertState={alertStateBySymbol.get(item.symbol)}
              isSelected={selectedSymbolId === item.symbol}
              onSelect={onSelectSymbol}
              onRemove={onRemoveSymbol}
              isRemoving={removingSymbols.has(item.symbol)}
              showQuotes={showQuotes}
              isReorderEnabled={reorderEnabled}
              isDragging={reorder.draggingSymbol === item.symbol}
              dropEdge={reorder.dropTarget?.symbol === item.symbol ? reorder.dropTarget.edge : null}
              onDragStart={reorder.handleDragStart}
              onDragOver={reorder.handleDragOver}
              onDrop={reorder.handleDrop}
              onDragEnd={reorder.handleDragEnd}
              onMoveByKey={reorder.moveByKeyboard}
            />
          ))
        ) : watchlistPending ? (
          // 左栏说自选列表自己的加载态；主内容区不再重复这句话，只负责工作台能做什么。
          // 沿用文字 shimmer，不画骨架屏——骨架屏会承诺一张还不存在的图。
          <div className="sidebar-empty">
            <strong className="shimmer-text">{t("正在读取自选列表…")}</strong>
          </div>
        ) : (
          <div className="sidebar-empty">
            {/* 「一个都没有」与「筛掉了」是两件事：前者说暂无，后者不能那么说——
                用户会以为自选被清空了（实机就因此以为删除不可用）。 */}
            <strong>{searchQuery.trim() ? t("没有匹配的交易对") : t("暂无自选交易对")}</strong>
            {searchQuery.trim() ? null : <span>{t("从上方搜索并添加交易对。")}</span>}
          </div>
        )}
      </div>
    </div>
  );
}
