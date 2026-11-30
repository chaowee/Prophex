import { act, renderHook } from "@testing-library/react";
import type { Overlay } from "klinecharts";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { useOverlayMove } from "./use-overlay-move";

const TIMESTAMP = Date.parse("2026-07-24T00:00:00.000Z");

function overlay(price: number): Overlay {
  return { points: [{ timestamp: TIMESTAMP, value: price }] } as unknown as Overlay;
}

function anchors(price: number) {
  return [{ time: "2026-07-24T00:00:00.000Z", price: String(price) }];
}

describe("useOverlayMove", () => {
  beforeEach(() => vi.useFakeTimers());
  afterEach(() => vi.useRealTimers());

  it("commits the final position once, even when the pointer rests before release", () => {
    // 回归：预览曾经把模型改成"最终位置"，松手时再拿最终位置与预览副本比较 → 相等 → 静默不写库。
    // 现在手势期间模型不动，停多久都不影响松手时与按下基线的比较。
    const onCommitMove = vi.fn();
    const { result } = renderHook(() => useOverlayMove({ onCommitMove }));

    act(() => result.current.gestures.begin("line-1", overlay(100)));
    act(() => result.current.gestures.move("line-1", overlay(101)));
    act(() => vi.advanceTimersByTime(5_000));
    act(() => result.current.gestures.end("line-1", overlay(101)));

    expect(onCommitMove).toHaveBeenCalledTimes(1);
    expect(onCommitMove).toHaveBeenCalledWith("line-1", anchors(101));
  });

  it("does not commit a click on an untouched layer", () => {
    const onCommitMove = vi.fn();
    const { result } = renderHook(() => useOverlayMove({ onCommitMove }));

    act(() => result.current.gestures.begin("line-1", overlay(100)));
    act(() => vi.advanceTimersByTime(1_000));
    act(() => result.current.gestures.end("line-1", overlay(100)));

    expect(onCommitMove).not.toHaveBeenCalled();
  });

  it("compares against the press baseline, so moving away and back is not a move", () => {
    const onCommitMove = vi.fn();
    const { result } = renderHook(() => useOverlayMove({ onCommitMove }));

    act(() => result.current.gestures.begin("line-1", overlay(100)));
    act(() => result.current.gestures.move("line-1", overlay(110)));
    act(() => result.current.gestures.move("line-1", overlay(100)));
    act(() => result.current.gestures.end("line-1", overlay(100)));

    expect(onCommitMove).not.toHaveBeenCalled();
  });

  it("commits when the release happens outside the chart", () => {
    // 松手落在工具条/右栏/浏览器外时，klinecharts 按坐标找不到 widget，不会派发 onPressedMoveEnd。
    const onCommitMove = vi.fn();
    const { result } = renderHook(() => useOverlayMove({ onCommitMove }));

    act(() => result.current.gestures.begin("line-1", overlay(100)));
    act(() => result.current.gestures.move("line-1", overlay(102)));
    act(() => {
      window.dispatchEvent(new Event("pointerup"));
      vi.advanceTimersByTime(0);
    });

    expect(onCommitMove).toHaveBeenCalledTimes(1);
    expect(onCommitMove).toHaveBeenCalledWith("line-1", anchors(102));
  });

  it("does not double-commit when the engine end and the window fallback both fire", () => {
    const onCommitMove = vi.fn();
    const { result } = renderHook(() => useOverlayMove({ onCommitMove }));

    act(() => result.current.gestures.begin("line-1", overlay(100)));
    act(() => result.current.gestures.move("line-1", overlay(103)));
    act(() => result.current.gestures.end("line-1", overlay(103)));
    act(() => {
      window.dispatchEvent(new Event("pointerup"));
      vi.advanceTimersByTime(0);
    });

    expect(onCommitMove).toHaveBeenCalledTimes(1);
  });

  it("flushes an in-flight gesture when the panel unmounts", () => {
    const onCommitMove = vi.fn();
    const { result, unmount } = renderHook(() => useOverlayMove({ onCommitMove }));

    act(() => result.current.gestures.begin("line-1", overlay(100)));
    act(() => result.current.gestures.move("line-1", overlay(104)));
    unmount();

    expect(onCommitMove).toHaveBeenCalledTimes(1);
    expect(onCommitMove).toHaveBeenCalledWith("line-1", anchors(104));
  });

  it("settles a lost gesture before starting the next one", () => {
    const onCommitMove = vi.fn();
    const { result } = renderHook(() => useOverlayMove({ onCommitMove }));

    act(() => result.current.gestures.begin("line-1", overlay(100)));
    act(() => result.current.gestures.move("line-1", overlay(105)));
    act(() => result.current.gestures.begin("line-1", overlay(105)));

    expect(onCommitMove).toHaveBeenCalledTimes(1);
    expect(onCommitMove).toHaveBeenCalledWith("line-1", anchors(105));

    act(() => result.current.gestures.end("line-1", overlay(105)));
    expect(onCommitMove).toHaveBeenCalledTimes(1);
  });

  it("exposes the pressed asset synchronously for the overlay sync effect", () => {
    const { result } = renderHook(() => useOverlayMove({}));

    act(() => result.current.gestures.begin("line-1", overlay(100)));
    expect(result.current.gestures.pressedAssetIdRef.current).toBe("line-1");

    act(() => result.current.gestures.end("line-1", overlay(101)));
    expect(result.current.gestures.pressedAssetIdRef.current).toBeNull();
    expect(result.current.gestureVersion).toBe(1);
  });
});
