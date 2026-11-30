import { describe, expect, it } from "vitest";

import { applyUiPreferencesSnapshot, readUiPreferenceRaw } from "@/ui/lib/ui-preferences-store";

import { parseWorkspaceView, readWorkspaceView, writeWorkspaceView } from "./workspace-view";

describe("workspace view preference", () => {
  it("falls back to the first-load view when the saved value is missing or invalid", () => {
    expect(readWorkspaceView()).toEqual({ version: 1, symbol: "", chartTimeframe: "1h" });
    expect(parseWorkspaceView({ version: 1, symbol: "BTCUSDT", chartTimeframe: "5m" })).toBeNull();
    expect(parseWorkspaceView({ version: 9, symbol: "BTCUSDT", chartTimeframe: "4h" })).toBeNull();
  });

  it("writes symbol and timeframe without dropping the other half", () => {
    applyUiPreferencesSnapshot({
      workspace_view: { version: 1, symbol: "ETHUSDT", chartTimeframe: "4h" },
    });

    writeWorkspaceView({ symbol: "SOLUSDT" });
    expect(readUiPreferenceRaw("workspace_view")).toEqual({
      version: 1,
      symbol: "SOLUSDT",
      chartTimeframe: "4h",
    });

    writeWorkspaceView({ chartTimeframe: "1d" });
    expect(readUiPreferenceRaw("workspace_view")).toEqual({
      version: 1,
      symbol: "SOLUSDT",
      chartTimeframe: "1d",
    });
  });
});
