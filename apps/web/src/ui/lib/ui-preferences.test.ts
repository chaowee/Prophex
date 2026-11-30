import { beforeEach, describe, expect, it, vi } from "vitest";

vi.mock("./ui-preferences-client", () => ({
  loadUiPreferences: vi.fn(),
  saveUiPreference: vi.fn(),
}));

import { saveUiPreference } from "./ui-preferences-client";
import { writeUiPreference } from "./ui-preferences";
import {
  applyUiPreferencesSnapshot,
  markUiPreferencesDegraded,
  markUiPreferencesReady,
  readUiPreferenceRaw,
  uiPreferencesLoadState,
} from "./ui-preferences-store";

const saveMock = vi.mocked(saveUiPreference);

beforeEach(() => {
  saveMock.mockReset();
});

describe("ui preference writes", () => {
  it("updates the snapshot immediately and queues the gateway write once ready", async () => {
    markUiPreferencesReady();
    saveMock.mockResolvedValue(undefined);

    writeUiPreference("chart_right_margin", { percent: 25 });

    expect(readUiPreferenceRaw("chart_right_margin")).toEqual({ percent: 25 });
    await vi.waitFor(() => expect(saveMock).toHaveBeenCalledWith("chart_right_margin", { percent: 25 }));
  });

  it("keeps an unsaved local value when a later server snapshot arrives", async () => {
    markUiPreferencesReady();
    saveMock.mockRejectedValue(new Error("offline"));

    writeUiPreference("chart_right_margin", { percent: 42 });
    await Promise.resolve();
    applyUiPreferencesSnapshot({ chart_right_margin: { percent: 5 } });

    expect(readUiPreferenceRaw("chart_right_margin")).toEqual({ percent: 42 });
  });

  it("does not clear dirty protection when an earlier write resolves while a newer write is queued", async () => {
    markUiPreferencesReady();
    let resolveFirst!: () => void;
    let resolveSecond!: () => void;
    saveMock
      .mockImplementationOnce(
        () =>
          new Promise<void>((resolve) => {
            resolveFirst = resolve;
          }),
      )
      .mockImplementationOnce(
        () =>
          new Promise<void>((resolve) => {
            resolveSecond = resolve;
          }),
      );

    writeUiPreference("chart_right_margin", { percent: 15 });
    writeUiPreference("chart_right_margin", { percent: 35 });

    await vi.waitFor(() => expect(saveMock).toHaveBeenCalledTimes(1));
    resolveFirst();
    await vi.waitFor(() => expect(saveMock).toHaveBeenCalledTimes(2));

    applyUiPreferencesSnapshot({ chart_right_margin: { percent: 5 } });
    expect(readUiPreferenceRaw("chart_right_margin")).toEqual({ percent: 35 });

    resolveSecond();
    await Promise.resolve();
  });

  it("keeps degraded-state writes volatile so fallback values never overwrite the server", async () => {
    // 数据丢失形态的防线：本轮读失败（degraded）后，watchlist 落地 / mount 回显那批
    // 自动写会把默认值 PUT 回去覆盖服务器真值——degraded 期间一切写只留在内存。
    markUiPreferencesDegraded();
    saveMock.mockResolvedValue(undefined);

    writeUiPreference("workspace_view", { version: 1, symbol: "BTCUSDT", chartTimeframe: "1h" });

    expect(saveMock).not.toHaveBeenCalled();
    expect(readUiPreferenceRaw("workspace_view") as { symbol: string }).toEqual({
      version: 1,
      symbol: "BTCUSDT",
      chartTimeframe: "1h",
    });

    // 心跳重读成功（ready）后，服务器真值整包生效——兜底值不会留下来。
    applyUiPreferencesSnapshot({ workspace_view: { version: 1, symbol: "ETHUSDT", chartTimeframe: "4h" } });
    expect(readUiPreferenceRaw("workspace_view") as { symbol: string }).toEqual({
      version: 1,
      symbol: "ETHUSDT",
      chartTimeframe: "4h",
    });
    expect(uiPreferencesLoadState()).toBe("degraded");
  });
});
