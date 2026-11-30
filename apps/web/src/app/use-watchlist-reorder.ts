import { type DragEvent, useCallback, useRef, useState } from "react";

export type WatchlistDropEdge = "before" | "after";

interface WatchlistDropTarget {
  symbol: string;
  edge: WatchlistDropEdge;
}

/**
 * 把 `symbol` 放到 `target` 的前面或后面，返回新顺序。
 *
 * 返回 `null` 表示"这次拖放没有产生新顺序"（放到自己身上、目标不在列表里、
 * 或者算出来的顺序与原顺序一致）——调用方据此不发请求，避免一次没发生的变化
 * 被写成一次成功的写入。
 */
export function moveSymbol(
  symbols: readonly string[],
  symbol: string,
  target: string,
  edge: WatchlistDropEdge,
): string[] | null {
  if (symbol === target) return null;
  const from = symbols.indexOf(symbol);
  const to = symbols.indexOf(target);
  if (from < 0 || to < 0) return null;
  const next = symbols.slice();
  next.splice(from, 1);
  // 先移除再落位：目标在原数组里位于被拖者之后时，它的下标要前移一位。
  const insertion = from < to ? to - 1 : to;
  next.splice(edge === "after" ? insertion + 1 : insertion, 0, symbol);
  return next.every((value, index) => value === symbols[index]) ? null : next;
}

interface UseWatchlistReorderOptions {
  /** 当前显示的顺序。拖动只在未过滤的完整列表上启用，所以它就是整张列表。 */
  symbols: string[];
  enabled: boolean;
  onReorder: (symbols: string[]) => void;
}

/**
 * 自选行的拖放状态与键盘移动。
 *
 * 拖动本身走原生 HTML5 drag：主按钮是拖源（它覆盖了整张卡的大部分面积），卡片是
 * 放置目标；拖到卡片的上下半区决定落点。键盘路径是主按钮上的 Alt+↑/↓——原生拖放
 * 对键盘不可达，而列表顺序是用户数据，不能只留给鼠标。
 */
export function useWatchlistReorder({ symbols, enabled, onReorder }: UseWatchlistReorderOptions) {
  const [draggingSymbol, setDraggingSymbol] = useState<string | null>(null);
  const [dropTarget, setDropTarget] = useState<WatchlistDropTarget | null>(null);
  const draggingRef = useRef<string | null>(null);
  const symbolsRef = useRef(symbols);
  const enabledRef = useRef(enabled);
  const onReorderRef = useRef(onReorder);
  symbolsRef.current = symbols;
  enabledRef.current = enabled;
  onReorderRef.current = onReorder;

  const reset = useCallback(() => {
    draggingRef.current = null;
    setDraggingSymbol(null);
    setDropTarget(null);
  }, []);

  const handleDragStart = useCallback((event: DragEvent<HTMLElement>, symbol: string) => {
    if (!enabledRef.current || symbolsRef.current.length < 2) {
      event.preventDefault();
      return;
    }
    draggingRef.current = symbol;
    setDraggingSymbol(symbol);
    setDropTarget(null);
    event.dataTransfer.effectAllowed = "move";
    event.dataTransfer.setData("text/plain", symbol);
    // 默认拖影只是一个按钮；用整张卡更接近被拿起来的东西。
    const card = event.currentTarget.closest(".symbol-card");
    if (card instanceof HTMLElement && typeof event.dataTransfer.setDragImage === "function") {
      event.dataTransfer.setDragImage(card, 16, 16);
    }
  }, []);

  const handleDragOver = useCallback((event: DragEvent<HTMLElement>, symbol: string) => {
    if (!enabledRef.current) {
      setDropTarget((current) => (current === null ? current : null));
      return;
    }
    const dragged = draggingRef.current;
    if (!dragged || dragged === symbol) {
      setDropTarget((current) => (current === null ? current : null));
      return;
    }
    event.preventDefault();
    event.dataTransfer.dropEffect = "move";
    const rect = event.currentTarget.getBoundingClientRect();
    const edge: WatchlistDropEdge = event.clientY > rect.top + rect.height / 2 ? "after" : "before";
    setDropTarget((current) => (current?.symbol === symbol && current.edge === edge ? current : { symbol, edge }));
  }, []);

  const handleDrop = useCallback(
    (event: DragEvent<HTMLElement>, symbol: string) => {
      if (!enabledRef.current) {
        reset();
        return;
      }
      const dragged = draggingRef.current;
      if (!dragged) return;
      event.preventDefault();
      const rect = event.currentTarget.getBoundingClientRect();
      const edge: WatchlistDropEdge = event.clientY > rect.top + rect.height / 2 ? "after" : "before";
      const next = moveSymbol(symbolsRef.current, dragged, symbol, edge);
      reset();
      if (next) onReorderRef.current(next);
    },
    [reset],
  );

  const moveByKeyboard = useCallback((symbol: string, delta: -1 | 1) => {
    if (!enabledRef.current) return;
    const current = symbolsRef.current;
    const from = current.indexOf(symbol);
    const to = from + delta;
    if (from < 0 || to < 0 || to >= current.length) return;
    const next = current.slice();
    next.splice(from, 1);
    next.splice(to, 0, symbol);
    onReorderRef.current(next);
  }, []);

  return {
    draggingSymbol,
    dropTarget,
    handleDragStart,
    handleDragOver,
    handleDrop,
    handleDragEnd: reset,
    moveByKeyboard,
  };
}
