import { act, renderHook, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import type { ChartAsset, ChartAssetDraft } from "@/ui/domains/workspace/chart-panel";

const mocks = vi.hoisted(() => ({
  create: vi.fn(),
  delete: vi.fn(),
  load: vi.fn(),
  restore: vi.fn(),
  update: vi.fn(),
  loadPreferences: vi.fn(),
  savePreference: vi.fn(),
}));

vi.mock("@/ui/domains/workspace/chart-objects-client", () => ({
  createChartAsset: mocks.create,
  deleteChartAsset: mocks.delete,
  loadChartAssets: mocks.load,
  restoreChartAsset: mocks.restore,
  updateChartAsset: mocks.update,
}));

vi.mock("@/ui/domains/workspace/chart-workspace-client", () => ({
  loadChartPreferences: mocks.loadPreferences,
  saveChartPreference: mocks.savePreference,
}));

import { useChartAssets } from "./use-chart-objects";

const draft: ChartAssetDraft = {
  kind: "horizontal_line",
  anchors: [{ time: "2026-07-23T10:00:00Z", price: "100" }],
  style: {},
  visibility_mode: "all",
  visibility_timeframes: [],
};

describe("useChartAssets coalesced rollback & failed create undo hygiene", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    mocks.loadPreferences.mockResolvedValue([]);
  });

  it("rolls back a coalesced burst of updates all the way to the last server-committed snapshot", async () => {
    const initial: ChartAsset = {
      ...draft,
      asset_id: "line-1",
      symbol: "BTCUSDT",
      note: "已落库基线",
      created_at: "2026-07-23T10:00:00Z",
      updated_at: "2026-07-23T10:00:00Z",
    };
    let rejectFirst!: (reason?: unknown) => void;
    mocks.load.mockResolvedValue([initial]);
    mocks.update
      .mockImplementationOnce(
        () =>
          new Promise<ChartAsset>((_, reject) => {
            rejectFirst = reject;
          }),
      )
      .mockRejectedValueOnce(new Error("offline"));

    const { result } = renderHook(() => useChartAssets("BTCUSDT"));
    await waitFor(() => expect(result.current.chartAssets).toHaveLength(1));

    act(() => {
      result.current.updateChartAsset({ ...initial, note: "未落库中间态" });
    });
    await waitFor(() => expect(mocks.update).toHaveBeenCalledTimes(1));

    act(() => {
      const mid = result.current.chartAssets.find((item) => item.asset_id === "line-1")!;
      result.current.updateChartAsset({ ...mid, note: "未落库终态" });
    });

    await act(async () => {
      rejectFirst(new Error("offline"));
    });

    await waitFor(() =>
      expect(result.current.chartAssets.find((item) => item.asset_id === "line-1")?.note).toBe("已落库基线"),
    );
  });

  it("prunes a failed optimistic create from undoStack so Ctrl+Z does not delete a phantom asset", async () => {
    mocks.load.mockResolvedValue([]);
    mocks.create.mockRejectedValueOnce(new Error("offline"));

    const { result } = renderHook(() => useChartAssets("BTCUSDT"));
    await waitFor(() => expect(mocks.load).toHaveBeenCalled());

    act(() => result.current.createChartAsset(draft));
    await waitFor(() => expect(result.current.chartAssets).toEqual([]));
    expect(result.current.canUndoChartCommand).toBe(false);
    act(() => result.current.undoChartCommand());
    expect(mocks.delete).not.toHaveBeenCalled();
  });
});
