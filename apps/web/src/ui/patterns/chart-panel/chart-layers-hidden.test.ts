import { describe, expect, it } from "vitest";

import { applyUiPreferencesSnapshot } from "@/ui/lib/ui-preferences-store";
import { readLayersHidden, writeLayersHidden } from "./chart-layers-hidden";

describe("chart layers hidden preference", () => {
  it("shows everything before the user has expressed a preference", () => {
    expect(readLayersHidden()).toBe(false);
  });

  it("round-trips the preference", () => {
    writeLayersHidden(true);
    expect(readLayersHidden()).toBe(true);
    writeLayersHidden(false);
    expect(readLayersHidden()).toBe(false);
  });

  it("extracts hidden boolean and falls back on malformed payloads", () => {
    applyUiPreferencesSnapshot({ chart_layer_view: { sourceFilter: "manual", hidden: true } });
    expect(readLayersHidden()).toBe(true);
    applyUiPreferencesSnapshot({ chart_layer_view: { sourceFilter: "llm" } });
    expect(readLayersHidden()).toBe(false);
    applyUiPreferencesSnapshot({ chart_layer_view: "{oops" });
    expect(readLayersHidden()).toBe(false);
    applyUiPreferencesSnapshot({ chart_layer_view: { hidden: "yes" } });
    expect(readLayersHidden()).toBe(false);
  });
});
