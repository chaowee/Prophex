import { act, renderHook } from "@testing-library/react";
import type { RefObject } from "react";
import { afterEach, describe, expect, it, vi } from "vitest";

import { useChartStageFreeze } from "./use-chart-stage-freeze";

function stageRef(width: number): { ref: RefObject<HTMLDivElement | null>; stage: HTMLDivElement } {
  const stage = document.createElement("div");
  Object.defineProperty(stage, "getBoundingClientRect", {
    configurable: true,
    value: () => ({ width, height: 400, top: 0, left: 0, right: width, bottom: 400, x: 0, y: 0, toJSON: () => ({}) }),
  });
  document.body.appendChild(stage);
  return { ref: { current: stage }, stage };
}

function renderFreeze(ref: RefObject<HTMLDivElement | null>, initialExpanded = false) {
  return renderHook(
    ({ expanded, token }) =>
      useChartStageFreeze({ stageRef: ref, isActive: true, railExpanded: expanded, railTransitionEndToken: token }),
    { initialProps: { expanded: initialExpanded, token: 0 } },
  );
}

afterEach(() => {
  document.body.innerHTML = "";
  vi.unstubAllGlobals();
});

describe("useChartStageFreeze", () => {
  it("freezes the stage at its pre-transition width when opening", () => {
    const { ref, stage } = stageRef(800);
    const { rerender } = renderFreeze(ref);

    act(() => rerender({ expanded: true, token: 0 }));
    expect(stage.style.width).toBe("800px");
    expect(stage.dataset.chartRailFrozen).toBe("true");

    act(() => rerender({ expanded: true, token: 1 }));
    expect(stage.style.width).toBe("");
    expect(stage.dataset.chartRailFrozen).toBeUndefined();
  });

  it("freezes at the final width when closing, so the chart can be revealed", () => {
    const { ref, stage } = stageRef(500);
    const { rerender } = renderFreeze(ref, true);

    act(() => rerender({ expanded: false, token: 0 }));
    expect(stage.style.width).toBe("820px");
    expect(stage.dataset.chartRailFrozen).toBe("true");

    act(() => rerender({ expanded: false, token: 1 }));
    expect(stage.style.width).toBe("");
  });

  it("skips freezing under reduced motion", () => {
    vi.stubGlobal("matchMedia", () => ({ matches: true }));
    const { ref, stage } = stageRef(800);
    const { rerender } = renderFreeze(ref);

    act(() => rerender({ expanded: true, token: 0 }));
    expect(stage.style.width).toBe("");
  });
});
