import { vi } from "vitest";

import type { PositionGroup } from "@/ui/domains/trading-profile/trading-profile-types";

/** 本次分析仓位输入的测试桩：默认空本金、风险 5%、未启用。 */
export function makePositionGroup(overrides: Partial<PositionGroup> = {}): PositionGroup {
  const riskText = overrides.riskPerTrade ?? "5";
  const parsedRisk = Number(riskText.trim());
  const defaultRiskNumber =
    /^\d+(?:\.\d+)?$/.test(riskText.trim()) && Number.isFinite(parsedRisk) && parsedRisk > 0 && parsedRisk <= 100
      ? parsedRisk
      : null;
  return {
    accountCapital: "",
    setAccountCapital: vi.fn(),
    riskPerTrade: "5",
    riskNumber: defaultRiskNumber,
    setRiskPerTrade: vi.fn(),
    defaultRisk: "5",
    riskDefaultMissing: false,
    state: "empty",
    enabled: false,
    clear: vi.fn(),
    ...overrides,
  };
}
