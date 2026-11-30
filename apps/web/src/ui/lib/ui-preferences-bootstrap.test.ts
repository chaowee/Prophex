import { beforeEach, describe, expect, it, vi } from "vitest";

vi.mock("./ui-preferences-client", () => ({
  loadUiPreferences: vi.fn(),
  saveUiPreference: vi.fn(),
}));

import { loadUiPreferences, saveUiPreference } from "./ui-preferences-client";
import { initializeUiPreferences } from "./ui-preferences-bootstrap";
import { readUiPreferenceRaw, uiPreferencesLoadState } from "./ui-preferences-store";

const loadMock = vi.mocked(loadUiPreferences);
const saveMock = vi.mocked(saveUiPreference);

describe("ui preferences bootstrap", () => {
  beforeEach(() => {
    loadMock.mockReset();
    saveMock.mockReset();
  });

  it("loads the gateway snapshot into memory without firing any write", async () => {
    loadMock.mockResolvedValue({ chart_right_margin: { percent: 20 } });

    await initializeUiPreferences();

    expect(readUiPreferenceRaw("chart_right_margin")).toEqual({ percent: 20 });
    expect(saveMock).not.toHaveBeenCalled();
    expect(uiPreferencesLoadState()).toBe("ready");
  });

  it("marks the store degraded when the gateway read fails", async () => {
    loadMock.mockRejectedValue(new Error("gateway down"));

    await initializeUiPreferences();

    expect(readUiPreferenceRaw("chart_layer_view")).toBeUndefined();
    expect(uiPreferencesLoadState()).toBe("degraded");
  });

  it("coalesces concurrent bootstrap calls into a single request", async () => {
    let resolveLoad!: (value: Record<string, unknown>) => void;
    loadMock.mockImplementation(
      () =>
        new Promise((resolve) => {
          resolveLoad = resolve;
        }),
    );

    const first = initializeUiPreferences();
    const second = initializeUiPreferences();
    expect(loadMock).toHaveBeenCalledTimes(1);
    resolveLoad({ chart_layer_view: { hidden: true } });
    await Promise.all([first, second]);
    expect(readUiPreferenceRaw("chart_layer_view")).toEqual({ hidden: true });
  });
});
