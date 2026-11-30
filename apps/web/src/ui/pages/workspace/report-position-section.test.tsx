import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import { ReportDataRail } from "./report-rail-sections";
import type { ReportPositionResult } from "./report-client";

const ACTIONABLE_POSITION: ReportPositionResult = {
  bias: "long",
  entry_price_hint: "60000",
  stop_loss_hint: "58800",
  target_price_hint: "63600",
  risk_per_unit: "1200",
  rr: "3",
  watch_only_reason: null,
  account_capital: "10000",
  risk_per_trade: "2",
  max_loss_amount: "200",
  suggested_notional: "10000",
  suggested_size: "0.1666",
  summary: "BTCUSDT 偏多参考仓位",
};

const WATCH_ONLY_POSITION: ReportPositionResult = {
  ...ACTIONABLE_POSITION,
  bias: "neutral",
  watch_only_reason: "no directional bias",
  suggested_notional: "0",
  suggested_size: "0",
};

describe("ReportPositionSection", () => {
  it("renders capital, risk cap and suggested size when position sizing is actionable", () => {
    render(
      <ReportDataRail
        hasPosition
        issues={[]}
        levels={null}
        plans={null}
        position={ACTIONABLE_POSITION}
        quality={undefined}
        signals={[]}
      />,
    );

    expect(screen.getByText("仓位换算")).toBeTruthy();
    expect(screen.getByText("本次本金")).toBeTruthy();
    expect(screen.getByText("2%")).toBeTruthy();
    expect(screen.getByText("200.00 USDT")).toBeTruthy();
    expect(screen.getByText("0.1666")).toBeTruthy();
    expect(screen.getAllByText("10,000.00 USDT")).toHaveLength(2);
  });

  it("explains why sizing is watch-only instead of printing placeholder zeros", () => {
    render(
      <ReportDataRail
        hasPosition
        issues={[]}
        levels={null}
        plans={null}
        position={WATCH_ONLY_POSITION}
        quality={undefined}
        signals={[]}
      />,
    );

    expect(screen.getByText("本次结论无方向偏向，不生成建议仓位。")).toBeTruthy();
    expect(screen.queryByText("建议数量")).toBeNull();
    expect(screen.queryByText("建议名义仓位")).toBeNull();
  });
});
