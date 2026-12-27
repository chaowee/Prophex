import { act, renderHook, waitFor } from "@testing-library/react";
import { factText } from "@/ui/testing/error-fact-assertions";
import { beforeEach, describe, expect, it, vi } from "vitest";

import type { ChartAsset, ChartAssetDraft } from "@/ui/domains/workspace/chart-panel";
import type { ChartAssetCreateDraft } from "@/ui/domains/workspace/chart-objects-client";
import { GatewayRequestError } from "@/ui/lib/gateway-client";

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

function assetFor(symbol: string): ChartAsset {
  return {
    ...draft,
    asset_id: `${symbol}-line`,
    symbol,
    created_at: "2026-07-23T10:00:00Z",
    updated_at: "2026-07-23T10:00:00Z",
  };
}

describe("useChartAssets", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    mocks.load.mockResolvedValue([]);
    mocks.loadPreferences.mockResolvedValue([]);
    mocks.restore.mockImplementation(async (assetId: string) => ({
      ...assetFor("BTCUSDT"),
      asset_id: assetId,
    }));
  });

  it('reports a failed initial load as "not read", not as a save failure with a bogus retry', async () => {
    mocks.load.mockRejectedValueOnce(new Error("offline"));

    const { result } = renderHook(() => useChartAssets("BTCUSDT"));
    await waitFor(() => expect(mocks.load).toHaveBeenCalledWith("BTCUSDT"));
    await waitFor(() => expect(factText(result.current.chartAssetNotice?.message)).toContain("没读到"));
    // 这一句是失败：语气是分档的依据，通知条那一格据此压过状态句。
    expect(result.current.chartAssetNotice?.tone).toBe("error");

    // 「重试保存」那一格只留给真的有待重试保存的失败：把读失败塞进去会让按钮点了只擦掉提示。
    expect(result.current.chartAssetSaveError).toBeNull();
    expect(result.current.chartAssets).toEqual([]);
  });

  it("does not allow an old symbol save to populate the new symbol session", async () => {
    let resolveCreate: ((value: ChartAsset) => void) | undefined;
    mocks.create.mockImplementation(
      () =>
        new Promise<ChartAsset>((resolve) => {
          resolveCreate = resolve;
        }),
    );

    const { result, rerender } = renderHook(({ symbol }) => useChartAssets(symbol), {
      initialProps: { symbol: "BTCUSDT" },
    });
    await waitFor(() => expect(mocks.load).toHaveBeenCalledWith("BTCUSDT"));
    act(() => result.current.createChartAsset(draft));
    await waitFor(() =>
      expect(mocks.create).toHaveBeenCalledWith(
        "BTCUSDT",
        // POST 载荷剥离服务端生成字段（created_at/updated_at/symbol），但**带上本地 id**：
        // 服务端若另发 id，撤销/重做会打到一个不存在的对象上。
        expect.objectContaining(draft),
      ),
    );
    const [sentSymbol, sentDraft] = mocks.create.mock.calls.at(-1) ?? [];
    expect(sentSymbol).toBe("BTCUSDT");
    expect(typeof sentDraft.asset_id).toBe("string");
    expect(sentDraft.asset_id.length).toBeGreaterThan(0);
    expect(sentDraft).not.toHaveProperty("created_at");
    expect(sentDraft).not.toHaveProperty("updated_at");

    rerender({ symbol: "ETHUSDT" });
    await waitFor(() => expect(mocks.load).toHaveBeenCalledWith("ETHUSDT"));
    await act(async () => resolveCreate?.(assetFor("BTCUSDT")));

    expect(result.current.chartAssets).toEqual([]);
  });

  it("undoes and redoes a create against the same server id it sent", async () => {
    mocks.create.mockImplementation(
      async (symbol: string, sent: ChartAssetCreateDraft): Promise<ChartAsset> => ({
        ...sent,
        symbol,
        created_at: "2026-07-23T10:00:00Z",
        updated_at: "2026-07-23T10:00:00Z",
      }),
    );
    const { result } = renderHook(() => useChartAssets("BTCUSDT"));
    await waitFor(() => expect(mocks.load).toHaveBeenCalledWith("BTCUSDT"));
    act(() => result.current.createChartAsset(draft));
    await waitFor(() => expect(mocks.create).toHaveBeenCalledTimes(1));
    const sentId = (mocks.create.mock.calls[0]?.[1] as ChartAssetCreateDraft).asset_id;
    await waitFor(() => expect(result.current.chartAssets[0]?.asset_id).toBe(sentId));
    await act(async () => {
      result.current.undoChartCommand();
      await Promise.resolve();
    });
    await waitFor(() => expect(mocks.delete).toHaveBeenCalledWith(sentId));
    expect(result.current.chartAssets).toEqual([]);
    await act(async () => {
      result.current.redoChartCommand();
      await Promise.resolve();
    });
    // 重做恢复的是**同一个** asset_id：服务端那次删除是软删除，正路是 restore，不是另建一条。
    await waitFor(() => expect(mocks.restore).toHaveBeenCalledWith(sentId));
    expect(mocks.create).toHaveBeenCalledTimes(1);
    expect(result.current.chartAssets[0]?.asset_id).toBe(sentId);
  });
  it("keeps global tool preference writes serial while changing symbols", async () => {
    let resolveFirst:
      | ((value: { tool: string; style: Record<string, unknown>; updated_at: string }) => void)
      | undefined;
    mocks.savePreference
      .mockImplementationOnce(
        () =>
          new Promise((resolve) => {
            resolveFirst = resolve;
          }),
      )
      .mockResolvedValueOnce({
        tool: "horizontal_line",
        style: { color: "#22c55e" },
        updated_at: "2026-08-04T00:00:00Z",
      });
    const { result, rerender } = renderHook(({ symbol }) => useChartAssets(symbol), {
      initialProps: { symbol: "BTCUSDT" },
    });
    await waitFor(() => expect(mocks.load).toHaveBeenCalledWith("BTCUSDT"));

    act(() => result.current.saveChartPreference("horizontal_line", { color: "#2563eb" }));
    await waitFor(() => expect(mocks.savePreference).toHaveBeenCalledTimes(1));
    rerender({ symbol: "ETHUSDT" });
    await waitFor(() => expect(mocks.load).toHaveBeenCalledWith("ETHUSDT"));
    act(() => result.current.saveChartPreference("horizontal_line", { color: "#22c55e" }));
    expect(mocks.savePreference).toHaveBeenCalledTimes(1);

    await act(async () =>
      resolveFirst?.({
        tool: "horizontal_line",
        style: { color: "#2563eb" },
        updated_at: "2026-08-04T00:00:00Z",
      }),
    );
    await waitFor(() => expect(mocks.savePreference).toHaveBeenCalledTimes(2));
    expect(mocks.savePreference.mock.calls[1]).toEqual(["horizontal_line", { color: "#22c55e" }]);
  });

  it("does not let an older preference response overwrite a newer style draft", async () => {
    let resolveFirst:
      | ((value: { tool: string; style: Record<string, unknown>; updated_at: string }) => void)
      | undefined;
    mocks.savePreference
      .mockImplementationOnce(
        () =>
          new Promise((resolve) => {
            resolveFirst = resolve;
          }),
      )
      .mockResolvedValueOnce({
        tool: "horizontal_line",
        style: { color: "#22c55e" },
        updated_at: "2026-08-04T00:00:01Z",
      });
    const { result } = renderHook(() => useChartAssets("BTCUSDT"));
    await waitFor(() => expect(mocks.loadPreferences).toHaveBeenCalled());

    act(() => result.current.saveChartPreference("horizontal_line", { color: "#2563eb" }));
    act(() => result.current.saveChartPreference("horizontal_line", { color: "#22c55e" }));
    expect(result.current.chartPreferences[0]?.style).toEqual({ color: "#22c55e" });
    await waitFor(() => expect(mocks.savePreference).toHaveBeenCalledTimes(1));

    await act(async () =>
      resolveFirst?.({
        tool: "horizontal_line",
        style: { color: "#2563eb" },
        updated_at: "2026-08-04T00:00:00Z",
      }),
    );
    await waitFor(() => expect(mocks.savePreference).toHaveBeenCalledTimes(2));
    expect(result.current.chartPreferences[0]?.style).toEqual({ color: "#22c55e" });
  });

  it("retries a failed preference with the latest successfully saved style", async () => {
    mocks.savePreference
      .mockRejectedValueOnce(new Error("offline"))
      .mockResolvedValueOnce({
        tool: "horizontal_line",
        style: { color: "#22c55e" },
        updated_at: "2026-08-06T00:00:00Z",
      })
      .mockResolvedValueOnce({
        tool: "horizontal_line",
        style: { color: "#22c55e" },
        updated_at: "2026-08-06T00:00:01Z",
      });
    const { result } = renderHook(() => useChartAssets("BTCUSDT"));
    await waitFor(() => expect(mocks.loadPreferences).toHaveBeenCalled());

    act(() => result.current.saveChartPreference("horizontal_line", { color: "#2563eb" }));
    await waitFor(() => expect(factText(result.current.chartAssetSaveError)).toContain("图层工作区"));
    act(() => result.current.saveChartPreference("horizontal_line", { color: "#22c55e" }));
    await waitFor(() => expect(mocks.savePreference).toHaveBeenCalledTimes(2));

    act(() => result.current.retryChartAssetSave());
    await waitFor(() => expect(mocks.savePreference).toHaveBeenCalledTimes(3));
    expect(mocks.savePreference.mock.calls[2]).toEqual(["horizontal_line", { color: "#22c55e" }]);
  });

  it("records a multi-object update as one undoable command", async () => {
    const first = assetFor("BTCUSDT");
    const second = {
      ...assetFor("BTCUSDT"),
      asset_id: "BTCUSDT-line-2",
      anchors: [{ time: "2026-07-23T10:00:00Z", price: "101" }],
    };
    mocks.load.mockResolvedValue([first, second]);
    const { result } = renderHook(() => useChartAssets("BTCUSDT"));
    await waitFor(() => expect(result.current.chartAssets).toHaveLength(2));

    await act(async () => {
      result.current.updateChartAssets([
        { ...first, note: "改 A" },
        { ...second, note: "改 B" },
      ]);
      await Promise.resolve();
    });
    expect(result.current.chartAssets.map((item) => item.note)).toEqual(["改 A", "改 B"]);
    await act(async () => {
      result.current.undoChartCommand();
      await Promise.resolve();
    });
    expect(result.current.chartAssets.map((item) => item.note)).toEqual([undefined, undefined]);
  });

  it("keeps a failed save retryable after a later save succeeds", async () => {
    mocks.create.mockRejectedValueOnce(new Error("offline"));
    mocks.savePreference.mockResolvedValue({
      tool: "horizontal_line",
      style: {},
      updated_at: "2026-07-23T10:00:00Z",
    });
    const { result } = renderHook(() => useChartAssets("BTCUSDT"));
    await waitFor(() => expect(mocks.load).toHaveBeenCalled());

    act(() => result.current.createChartAsset(draft));
    await waitFor(() => expect(factText(result.current.chartAssetSaveError)).toContain("图层工作区"));
    act(() => result.current.saveChartPreference("horizontal_line", {}));
    await waitFor(() => expect(mocks.savePreference).toHaveBeenCalled());
    expect(factText(result.current.chartAssetSaveError)).toContain("图层工作区");

    mocks.create.mockResolvedValue(assetFor("BTCUSDT"));
    act(() => result.current.retryChartAssetSave());
    await waitFor(() => expect(mocks.create).toHaveBeenCalledTimes(2));
  });

  it("keeps a failed object update retryable after a newer update succeeds", async () => {
    const object = assetFor("BTCUSDT");
    mocks.load.mockResolvedValue([object]);
    mocks.update.mockRejectedValueOnce(new Error("offline")).mockResolvedValueOnce(object);
    const { result } = renderHook(() => useChartAssets("BTCUSDT"));
    await waitFor(() => expect(result.current.chartAssets).toHaveLength(1));

    act(() => result.current.updateChartAsset({ ...object, note: "第一次改" }));
    await waitFor(() => expect(factText(result.current.chartAssetSaveError)).toContain("图层工作区"));
    act(() => result.current.updateChartAsset({ ...object, note: "第二次改" }));
    await waitFor(() => expect(mocks.update).toHaveBeenCalledTimes(2));
    expect(factText(result.current.chartAssetSaveError)).toContain("图层工作区");

    act(() => result.current.retryChartAssetSave());
    await waitFor(() => expect(mocks.update).toHaveBeenCalledTimes(3));
    expect(mocks.update.mock.calls[2]?.[0].note).toBe("第二次改");
    await waitFor(() => expect(result.current.chartAssetSaveError).toBeNull());
  });

  it("stashes a failed save on symbol switch and restores it for retry when returning", async () => {
    mocks.create.mockRejectedValueOnce(new Error("offline")).mockResolvedValueOnce(assetFor("BTCUSDT"));
    const { result, rerender } = renderHook(({ symbol }) => useChartAssets(symbol), {
      initialProps: { symbol: "BTCUSDT" },
    });
    await waitFor(() => expect(mocks.load).toHaveBeenCalledWith("BTCUSDT"));
    act(() => result.current.createChartAsset(draft));
    await waitFor(() => expect(factText(result.current.chartAssetSaveError)).toContain("图层工作区"));

    rerender({ symbol: "ETHUSDT" });
    await waitFor(() => expect(result.current.chartAssetSaveError).toBeNull());
    expect(factText(result.current.chartAssetNotice?.message)).toContain("1 处改动没保存成功");
    expect(result.current.chartAssetNotice?.tone).toBe("error");

    rerender({ symbol: "BTCUSDT" });
    await waitFor(() => expect(factText(result.current.chartAssetSaveError)).toContain("图层工作区"));
    act(() => result.current.retryChartAssetSave());
    await waitFor(() => expect(mocks.create).toHaveBeenCalledTimes(2));
    await waitFor(() => expect(result.current.chartAssetSaveError).toBeNull());
    expect(result.current.chartAssets).toHaveLength(1);
  });

  it("uses a Gateway-normalized asset response when that edit is still current", async () => {
    const object = assetFor("BTCUSDT");
    mocks.load.mockResolvedValue([object]);
    mocks.update.mockResolvedValue({
      ...object,
      note: "人工补充",
      updated_at: "2026-08-05T00:00:00Z",
    });
    const { result } = renderHook(() => useChartAssets("BTCUSDT"));
    await waitFor(() => expect(result.current.chartAssets).toHaveLength(1));

    act(() => result.current.updateChartAsset({ ...object, note: "人工补充" }));

    await waitFor(() => expect(result.current.chartAssets[0]?.note).toBe("人工补充"));
  });

  it("does not let an older Gateway response overwrite a newer optimistic edit", async () => {
    const object: ChartAsset = { ...assetFor("BTCUSDT"), version: 1 };
    let resolveFirst: ((value: ChartAsset) => void) | undefined;
    mocks.load.mockResolvedValue([object]);
    mocks.update
      .mockImplementationOnce(
        () =>
          new Promise<ChartAsset>((resolve) => {
            resolveFirst = resolve;
          }),
      )
      .mockResolvedValueOnce({ ...object, note: "第二次编辑", version: 3, updated_at: "2026-08-05T00:00:01Z" });
    const { result } = renderHook(() => useChartAssets("BTCUSDT"));
    await waitFor(() => expect(result.current.chartAssets).toHaveLength(1));

    act(() => result.current.updateChartAsset({ ...object, note: "第一次编辑" }));
    act(() => result.current.updateChartAsset({ ...object, note: "第二次编辑" }));
    await waitFor(() => expect(mocks.update).toHaveBeenCalledTimes(1));
    await act(async () => resolveFirst?.({ ...object, note: "第一次编辑", version: 2 }));

    await waitFor(() => expect(mocks.update).toHaveBeenCalledTimes(2));
    // 第二笔仍带调用方手里的旧快照（version 1）；PATCH 必须取服务端已确认的 2，否则撞 409。
    expect(mocks.update.mock.calls[1]?.[0]).toMatchObject({ note: "第二次编辑", version: 2 });
    expect(result.current.chartAssets[0]?.note).toBe("第二次编辑");
    expect(result.current.chartAssets[0]?.version).toBe(3);
  });

  it("keeps another member retryable when a batch update partially fails", async () => {
    const first = assetFor("BTCUSDT");
    const second = { ...assetFor("BTCUSDT"), asset_id: "BTCUSDT-line-2" };
    mocks.load.mockResolvedValue([first, second]);
    mocks.update.mockResolvedValueOnce(first).mockRejectedValueOnce(new Error("offline")).mockResolvedValueOnce(first);
    const { result } = renderHook(() => useChartAssets("BTCUSDT"));
    await waitFor(() => expect(result.current.chartAssets).toHaveLength(2));

    act(() =>
      result.current.updateChartAssets([
        { ...first, note: "改 A" },
        { ...second, note: "改 B" },
      ]),
    );
    await waitFor(() => expect(factText(result.current.chartAssetSaveError)).toContain("图层工作区"));
    act(() => result.current.updateChartAsset({ ...first, note: "再改 A" }));
    await waitFor(() => expect(mocks.update).toHaveBeenCalledTimes(3));
    expect(factText(result.current.chartAssetSaveError)).toContain("图层工作区");

    act(() => result.current.retryChartAssetSave());
    await waitFor(() => expect(mocks.update).toHaveBeenCalledTimes(4));
  });

  it("rolls back an optimistic create when persistence fails", async () => {
    mocks.create.mockRejectedValueOnce(new Error("offline"));
    const { result } = renderHook(() => useChartAssets("BTCUSDT"));
    await waitFor(() => expect(mocks.load).toHaveBeenCalled());

    act(() => result.current.createChartAsset(draft));
    await waitFor(() => expect(factText(result.current.chartAssetSaveError)).toContain("图层工作区"));
    expect(result.current.chartAssets).toEqual([]);
  });

  it("rolls back an optimistic update when persistence fails", async () => {
    const object = assetFor("BTCUSDT");
    mocks.load.mockResolvedValue([object]);
    mocks.update.mockRejectedValueOnce(new Error("offline"));
    const { result } = renderHook(() => useChartAssets("BTCUSDT"));
    await waitFor(() => expect(result.current.chartAssets).toHaveLength(1));

    act(() => result.current.updateChartAsset({ ...object, note: "临时修改" }));
    await waitFor(() => expect(factText(result.current.chartAssetSaveError)).toContain("图层工作区"));
    expect(result.current.chartAssets[0]?.note).toBe(object.note);
  });
  it("restores an optimistic deletion when persistence fails", async () => {
    const object = assetFor("BTCUSDT");
    mocks.load.mockResolvedValue([object]);
    mocks.delete.mockRejectedValueOnce(new Error("offline"));
    const { result } = renderHook(() => useChartAssets("BTCUSDT"));
    await waitFor(() => expect(result.current.chartAssets).toHaveLength(1));

    act(() => result.current.deleteChartAsset(object.asset_id));
    await waitFor(() => expect(factText(result.current.chartAssetSaveError)).toContain("图层工作区"));
    expect(result.current.chartAssets).toEqual([object]);
  });

  it("marks a 409 update as conflict and refreshes the server version without retrying", async () => {
    const object = assetFor("BTCUSDT");
    const serverAsset = { ...object, note: "服务器版本" };
    mocks.load.mockResolvedValueOnce([object]).mockResolvedValueOnce([serverAsset]);
    mocks.update.mockRejectedValueOnce(new GatewayRequestError("conflict", { status: 409, kind: "server" }));
    const { result } = renderHook(() => useChartAssets("BTCUSDT"));
    await waitFor(() => expect(result.current.chartAssets).toHaveLength(1));

    act(() => result.current.updateChartAsset({ ...object, note: "本地版本" }));
    await waitFor(() => expect(mocks.load).toHaveBeenCalledTimes(2));
    await waitFor(() => expect(result.current.chartAssetSaveStates[object.asset_id]).toBe("conflict"));

    expect(result.current.chartAssets[0]?.note).toBe("服务器版本");
    // 「保存中/已保存」这两条通知删除时，`chartAssetSaveStatus` / `chartAssetSavePendingCount`
    // 也一并从本 hook 的暴露面上摘掉了（界面不再显示保存进展，留着就是没人读的状态）。
    // 冲突这条路仍然被钉住：上面的 `chartAssetSaveStates === "conflict"` 就是界面读的那份状态，
    // 再加下面两条「没有被当成失败、也不会被重试」。
    expect(result.current.chartAssetSaveError).toBeNull();
    await act(async () => {
      result.current.retryChartAssetSave();
      await new Promise((resolve) => setTimeout(resolve, 20));
    });
    expect(mocks.update).toHaveBeenCalledTimes(1);
  });

  it("refuses to delete locked layers and reports how many were skipped", async () => {
    const locked = { ...assetFor("BTCUSDT"), asset_id: "BTCUSDT-locked", style: { locked: true } };
    const free = { ...assetFor("BTCUSDT"), asset_id: "BTCUSDT-free" };
    mocks.load.mockResolvedValue([locked, free]);
    const { result } = renderHook(() => useChartAssets("BTCUSDT"));
    await waitFor(() => expect(result.current.chartAssets).toHaveLength(2));

    await act(async () => {
      result.current.deleteChartAssets(["BTCUSDT-locked", "BTCUSDT-free"]);
      await Promise.resolve();
    });

    // 四条删除路径（工具条垃圾桶 / 删除所选 / Delete 键 / 清空画布）都汇聚到 removeMany，
    // 因此守卫只在这一处：锁定的留下，未锁定的删掉，并如实说明跳过了几个。
    expect(result.current.chartAssets.map((item) => item.asset_id)).toEqual(["BTCUSDT-locked"]);
    expect(factText(result.current.chartAssetNotice?.message)).toContain("1 个已锁定图层未删除");
    expect(mocks.delete).toHaveBeenCalledTimes(1);
    expect(mocks.delete).toHaveBeenCalledWith("BTCUSDT-free");
  });

  it("deletes nothing and says so when every target is locked", async () => {
    const locked = { ...assetFor("BTCUSDT"), asset_id: "BTCUSDT-locked", style: { locked: true } };
    mocks.load.mockResolvedValue([locked]);
    const { result } = renderHook(() => useChartAssets("BTCUSDT"));
    await waitFor(() => expect(result.current.chartAssets).toHaveLength(1));

    await act(async () => {
      result.current.deleteChartAssets(["BTCUSDT-locked"]);
      await Promise.resolve();
    });

    expect(result.current.chartAssets).toHaveLength(1);
    expect(factText(result.current.chartAssetNotice?.message)).toBe("已锁定 1 个图层，未删除。");
    expect(mocks.delete).not.toHaveBeenCalled();
  });
});
