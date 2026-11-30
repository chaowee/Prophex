import { act, renderHook } from "@testing-library/react";
import type { DragEvent } from "react";
import { describe, expect, it, vi } from "vitest";

import { useWatchlistReorder } from "./use-watchlist-reorder";

const SYMBOLS = ["BTCUSDT", "SOLUSDT", "ETHUSDT"];

function dragTransfer(): DataTransfer {
  const store = new Map<string, string>();
  return {
    effectAllowed: "none",
    dropEffect: "none",
    setData: (type: string, value: string) => store.set(type, value),
    getData: (type: string) => store.get(type) ?? "",
    setDragImage: vi.fn(),
  } as unknown as DataTransfer;
}

/** 拖源：dragStart 只用到 `closest` 去找整张卡。 */
const SOURCE = { closest: () => null } as unknown as EventTarget & HTMLElement;

/** 放置目标：jsdom 不排布局，给一段固定高度让上下半区可判。 */
const CARD = {
  getBoundingClientRect: () => ({ top: 0, height: 40 }),
} as unknown as EventTarget & HTMLElement;

function dragEvent(currentTarget: EventTarget & HTMLElement, clientY = 100): DragEvent<HTMLElement> {
  return {
    currentTarget,
    clientY,
    dataTransfer: dragTransfer(),
    preventDefault: vi.fn(),
  } as unknown as DragEvent<HTMLElement>;
}

describe("useWatchlistReorder", () => {
  it("drags a symbol to after the row under the pointer", () => {
    const onReorder = vi.fn();
    const { result } = renderHook(() => useWatchlistReorder({ symbols: SYMBOLS, enabled: true, onReorder }));

    act(() => result.current.handleDragStart(dragEvent(SOURCE), "ETHUSDT"));
    expect(result.current.draggingSymbol).toBe("ETHUSDT");

    act(() => result.current.handleDragOver(dragEvent(CARD), "BTCUSDT"));
    expect(result.current.dropTarget).toEqual({ symbol: "BTCUSDT", edge: "after" });

    act(() => result.current.handleDrop(dragEvent(CARD), "BTCUSDT"));
    expect(onReorder).toHaveBeenCalledWith(["BTCUSDT", "ETHUSDT", "SOLUSDT"]);
    expect(result.current.draggingSymbol).toBeNull();
    expect(result.current.dropTarget).toBeNull();
  });

  it("drags a symbol to before the row under the pointer", () => {
    const onReorder = vi.fn();
    const { result } = renderHook(() => useWatchlistReorder({ symbols: SYMBOLS, enabled: true, onReorder }));

    act(() => result.current.handleDragStart(dragEvent(SOURCE), "ETHUSDT"));
    act(() => result.current.handleDragOver(dragEvent(CARD, 0), "BTCUSDT"));
    expect(result.current.dropTarget).toEqual({ symbol: "BTCUSDT", edge: "before" });
    act(() => result.current.handleDrop(dragEvent(CARD, 0), "BTCUSDT"));

    expect(onReorder).toHaveBeenCalledWith(["ETHUSDT", "BTCUSDT", "SOLUSDT"]);
  });

  it("does not write an order when the row is dropped on itself", () => {
    const onReorder = vi.fn();
    const { result } = renderHook(() => useWatchlistReorder({ symbols: SYMBOLS, enabled: true, onReorder }));

    act(() => result.current.handleDragStart(dragEvent(SOURCE), "BTCUSDT"));
    act(() => result.current.handleDrop(dragEvent(CARD), "BTCUSDT"));

    expect(onReorder).not.toHaveBeenCalled();
    expect(result.current.dropTarget).toBeNull();
  });

  it("moves the focused row with a keyboard delta", () => {
    const onReorder = vi.fn();
    const { result } = renderHook(() => useWatchlistReorder({ symbols: SYMBOLS, enabled: true, onReorder }));

    act(() => result.current.moveByKeyboard("BTCUSDT", 1));
    expect(onReorder).toHaveBeenCalledWith(["SOLUSDT", "BTCUSDT", "ETHUSDT"]);

    act(() => result.current.moveByKeyboard("ETHUSDT", -1));
    expect(onReorder).toHaveBeenCalledWith(["BTCUSDT", "ETHUSDT", "SOLUSDT"]);
  });

  it("does nothing when sorting is disabled", () => {
    const onReorder = vi.fn();
    const { result } = renderHook(() => useWatchlistReorder({ symbols: SYMBOLS, enabled: false, onReorder }));
    const start = dragEvent(SOURCE);

    act(() => result.current.handleDragStart(start, "ETHUSDT"));
    act(() => result.current.moveByKeyboard("BTCUSDT", 1));

    expect(start.preventDefault).toHaveBeenCalled();
    expect(result.current.draggingSymbol).toBeNull();
    expect(onReorder).not.toHaveBeenCalled();
  });

  it("aborts and resets an active drag when sorting becomes disabled before drop", () => {
    const onReorder = vi.fn();
    const { result, rerender } = renderHook(
      ({ enabled }: { enabled: boolean }) => useWatchlistReorder({ symbols: SYMBOLS, enabled, onReorder }),
      { initialProps: { enabled: true } },
    );

    act(() => result.current.handleDragStart(dragEvent(SOURCE), "ETHUSDT"));
    act(() => result.current.handleDragOver(dragEvent(CARD), "BTCUSDT"));
    expect(result.current.dropTarget).toEqual({ symbol: "BTCUSDT", edge: "after" });

    rerender({ enabled: false });
    act(() => result.current.handleDragOver(dragEvent(CARD), "BTCUSDT"));
    expect(result.current.dropTarget).toBeNull();

    act(() => result.current.handleDrop(dragEvent(CARD), "BTCUSDT"));
    expect(onReorder).not.toHaveBeenCalled();
    expect(result.current.draggingSymbol).toBeNull();
  });
});
