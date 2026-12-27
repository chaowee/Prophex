import { fireEvent, renderHook } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import { useChartShortcuts } from "./use-chart-shortcuts";

function mountChart() {
  document.body.innerHTML = "";
  const panel = document.createElement("div");
  panel.className = "chart-panel";
  const container = document.createElement("div");
  container.tabIndex = 0;
  panel.append(container);
  document.body.append(panel);
  container.focus();
  return { current: container };
}

afterEach(() => {
  document.body.innerHTML = "";
});

describe("useChartShortcuts", () => {
  it("deletes the selection, undoes and redoes while the chart has focus", () => {
    const containerRef = mountChart();
    const onDelete = vi.fn();
    const onUndo = vi.fn();
    const onRedo = vi.fn();
    renderHook(() =>
      useChartShortcuts({
        isActive: true,
        containerRef,
        selectedCount: 1,
        onDeleteSelected: onDelete,
        onUndo,
        onRedo,
        activateTool: vi.fn(),
      }),
    );

    fireEvent.keyDown(window, { key: "Delete" });
    fireEvent.keyDown(window, { key: "z", ctrlKey: true });
    fireEvent.keyDown(window, { key: "y", ctrlKey: true });

    expect(onDelete).toHaveBeenCalledTimes(1);
    expect(onUndo).toHaveBeenCalledTimes(1);
    expect(onRedo).toHaveBeenCalledTimes(1);
  });

  it("starts a tool from its letter", () => {
    const containerRef = mountChart();
    const activateTool = vi.fn();
    renderHook(() =>
      useChartShortcuts({
        isActive: true,
        containerRef,
        selectedCount: 0,
        onDeleteSelected: vi.fn(),
        onUndo: vi.fn(),
        onRedo: vi.fn(),
        activateTool,
      }),
    );

    fireEvent.keyDown(window, { key: "h" });
    expect(activateTool).toHaveBeenCalledWith("horizontal_line", false);
  });

  it("does not fire while typing, while the body has focus, or without a selection", () => {
    const containerRef = mountChart();
    const onDelete = vi.fn();
    const activateTool = vi.fn();
    renderHook(() =>
      useChartShortcuts({
        isActive: true,
        containerRef,
        selectedCount: 0,
        onDeleteSelected: onDelete,
        onUndo: vi.fn(),
        onRedo: vi.fn(),
        activateTool,
      }),
    );

    fireEvent.keyDown(window, { key: "Delete" });
    expect(onDelete).not.toHaveBeenCalled();

    const input = document.createElement("input");
    containerRef.current?.append(input);
    input.focus();
    fireEvent.keyDown(input, { key: "h" });
    expect(activateTool).not.toHaveBeenCalled();

    (document.activeElement as HTMLElement | null)?.blur();
    fireEvent.keyDown(window, { key: "h" });
    expect(activateTool).not.toHaveBeenCalled();
  });
});
