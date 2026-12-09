import { beforeEach, describe, expect, it, vi } from "vitest";

import type { PriceAlertItem } from "@/generated/gateway-response-contracts";
import { createPriceAlert } from "@/ui/lib/alerts-client";

import { armedPlanAlertRoles, armPlanAlerts, planAlertsArmed, requiredPlanAlertRoles } from "./report-plan-alerts";

vi.mock("@/ui/lib/alerts-client", () => ({
  createPriceAlert: vi.fn(),
}));

function priceAlert(overrides: Partial<PriceAlertItem> = {}): PriceAlertItem {
  return {
    alert_id: "alert_1",
    symbol: "BTCUSDT",
    timeframe: "1h",
    source_kind: "report_plan",
    report_id: "rpt_1",
    target_role: "entry",
    label: "方案入场区",
    trigger_mode: "touch",
    condition: "enter_zone",
    price_low: "100",
    price_high: "101",
    status: "armed",
    acknowledged: false,
    created_at: "2026-07-19T00:00:00Z",
    updated_at: "2026-07-19T00:00:00Z",
    ...overrides,
  };
}

const armInput = {
  symbol: "BTCUSDT",
  timeframe: "1h" as const,
  reportId: "rpt_1",
  planId: "long_trend",
  direction: "long",
  entryBounds: ["100", "101"] as const,
  stopPrice: "95",
  entryLabel: "方案入场区",
  stopLabel: "方案失效位",
};

describe("report plan alert roles", () => {
  beforeEach(() => {
    vi.mocked(createPriceAlert).mockReset();
    vi.mocked(createPriceAlert).mockResolvedValue(priceAlert());
  });

  it("treats a plan with a stop as armed only when both entry and invalidation are armed", () => {
    const entryOnly = [priceAlert()];

    expect(armedPlanAlertRoles(entryOnly, "rpt_1")).toEqual(new Set(["entry"]));
    expect(planAlertsArmed(entryOnly, "rpt_1", requiredPlanAlertRoles(true))).toBe(false);
    expect(planAlertsArmed(entryOnly, "rpt_1", requiredPlanAlertRoles(false))).toBe(true);
  });

  it("ignores alerts that belong to another report or are no longer armed", () => {
    const alerts = [priceAlert({ report_id: "rpt_2" }), priceAlert({ alert_id: "alert_2", status: "triggered" })];

    expect(armedPlanAlertRoles(alerts, "rpt_1")).toEqual(new Set());
  });

  it("does not recreate an entry alert that is already armed", async () => {
    await armPlanAlerts({ ...armInput, armedRoles: new Set(["entry"]) });

    expect(createPriceAlert).toHaveBeenCalledTimes(1);
    expect(vi.mocked(createPriceAlert).mock.calls[0]?.[0]).toMatchObject({
      target_role: "invalidation",
      price_low: "95",
      condition: "cross_down",
    });
  });

  it("creates nothing when every required alert is already armed", async () => {
    await armPlanAlerts({ ...armInput, armedRoles: new Set(["entry", "invalidation"]) });

    expect(createPriceAlert).not.toHaveBeenCalled();
  });
});
