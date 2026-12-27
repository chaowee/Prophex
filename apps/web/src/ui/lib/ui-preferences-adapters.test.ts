import { describe, expect, it } from "vitest";

import { applyUiPreferencesSnapshot } from "@/ui/lib/ui-preferences-store";
import { readIndicatorPreference } from "@/ui/domains/workspace/chart-panel/chart-panel-runtime";
import { readLayersHidden } from "@/ui/domains/workspace/chart-panel/chart-layers-hidden";
import { readRightMarginPercent } from "@/ui/domains/workspace/chart-panel/chart-right-margin";
import { loadChatTabs } from "@/ui/pages/workspace/chat/chat-tab-storage";

describe("ui preference adapters", () => {
  it("reads validated preferences from the gateway snapshot", () => {
    applyUiPreferencesSnapshot({
      chart_layer_view: { hidden: true },
      chart_right_margin: { percent: 12 },
      chart_indicators: [{ id: "volume-1", type: "volume", params: [5, 10] }],
      chat_tabs: { version: 1, tabs: [], activeId: null },
    });

    expect(readLayersHidden()).toBe(true);
    expect(readRightMarginPercent()).toBe(12);
    expect(readIndicatorPreference()).toEqual([{ id: "volume-1", type: "volume", params: [5, 10] }]);
    expect(loadChatTabs()).toEqual({ version: 1, tabs: [], activeId: null });
  });
});
