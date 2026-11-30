import { describe, expect, it, vi } from "vitest";

import { loadUiPreferences, saveUiPreference } from "./ui-preferences-client";

describe("ui preferences client", () => {
  it("maps the gateway records into one keyed snapshot", async () => {
    const fetchMock = vi.fn().mockResolvedValue(
      new Response(
        JSON.stringify({
          items: [
            { key: "chart_right_margin", payload: { percent: 20 }, updated_at: "2026-11-14T00:00:00+00:00" },
            {
              key: "chat_tabs",
              payload: { version: 1, tabs: [], activeId: null },
              updated_at: "2026-11-14T00:00:00+00:00",
            },
          ],
          total: 2,
        }),
        { status: 200 },
      ),
    );
    vi.stubGlobal("fetch", fetchMock);

    await expect(loadUiPreferences()).resolves.toEqual({
      chart_right_margin: { percent: 20 },
      chat_tabs: { version: 1, tabs: [], activeId: null },
    });
  });

  it("writes one key with the preference envelope", async () => {
    const fetchMock = vi
      .fn()
      .mockResolvedValue(new Response(JSON.stringify({ data: { key: "chart_layer_view" } }), { status: 200 }));
    vi.stubGlobal("fetch", fetchMock);

    await saveUiPreference("chart_layer_view", { hidden: true });

    const [path, init] = fetchMock.mock.calls[0]!;
    expect(path).toContain("/api/v1/ui-preferences/chart_layer_view");
    expect(init).toMatchObject({
      method: "PUT",
      body: JSON.stringify({ payload: { hidden: true } }),
    });
  });
});
