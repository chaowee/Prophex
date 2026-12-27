import { describe, expect, it } from "vitest";

import type { WindowGapReason } from "@/generated/gateway-contracts";
import { summarizeChartGaps } from "@/ui/domains/workspace/chart-panel/chart-gap-model";
import type { WindowCoverage } from "./chart-window-coverage";
import { healRequest, mergeWindow, pendingHoles, windowCoverageOf } from "./chart-window-coverage";
import type { MarketChartResponse } from "@/ui/domains/workspace/market-client";

const HOUR = 3_600_000;
const START = Date.parse("2026-09-24T00:00:00Z");

function iso(hours: number): string {
  return new Date(START + hours * HOUR).toISOString();
}

function response(
  hours: number[],
  missing: Array<{ start: string; missing: number; reason: WindowGapReason }> = [],
  over: Partial<MarketChartResponse> = {},
): MarketChartResponse {
  return {
    symbol: "BTCUSDT",
    timeframe: "1h",
    points: hours.map((hour) => ({
      ts: iso(hour),
      open: "100",
      high: "101",
      low: "99",
      close: "100",
      volume: "1",
      quote_volume: null,
      trade_count: null,
      taker_buy_base_volume: null,
      taker_buy_quote_volume: null,
    })),
    data_source: "live",
    market_available: true,
    status_message: null,
    status_code: null,
    snapshot_at: null,
    refreshed_at: null,
    coverage: { missing },
    ...over,
  };
}

function declared(startHour: number, endHour: number, reason: WindowGapReason) {
  return { start: iso(startHour), missing: endHour - startHour + 1, reason };
}

function shape(coverage: WindowCoverage) {
  return coverage.holes.map((run) => ({
    start: run.start,
    missing: run.missing,
    reason: run.reason,
    declaration: run.declaration,
  }));
}

describe("windowCoverageOf", () => {
  it("把屏上的洞与覆盖它的那条声明配对", () => {
    const coverage = windowCoverageOf(response([0, 1, 3], [declared(2, 2, "pending_fill")]));

    expect(shape(coverage)).toEqual([{ start: iso(2), missing: 1, reason: "pending_fill", declaration: "declared" }]);
  });

  it("声明存在却没覆盖到的段是 undeclared；连声明都没有是 unverified", () => {
    expect(shape(windowCoverageOf(response([0, 1, 3])))).toEqual([
      { start: iso(2), missing: 1, reason: null, declaration: "undeclared" },
    ]);
    expect(shape(windowCoverageOf(response([0, 1, 3], [], { coverage: undefined })))).toEqual([
      { start: iso(2), missing: 1, reason: null, declaration: "unverified" },
    ]);
  });

  it("同一段洞按理由切成多条 run 时，每条都有自己的理由，不再整段变 null", () => {
    const coverage = windowCoverageOf(
      response([0, 1, 4, 5], [declared(2, 2, "beyond_upstream"), declared(3, 3, "pending_fill")]),
    );

    expect(shape(coverage)).toEqual([
      { start: iso(2), missing: 1, reason: "beyond_upstream", declaration: "declared" },
      { start: iso(3), missing: 1, reason: "pending_fill", declaration: "declared" },
    ]);
    expect(summarizeChartGaps(coverage.holes)).toBe("缺 2 根");
    expect(pendingHoles(coverage)).toHaveLength(1);
    expect(pendingHoles(coverage)[0]?.start).toBe(iso(3));
  });

  it("屏上连续时没有任何洞", () => {
    expect(windowCoverageOf(response([0, 1, 2])).holes).toEqual([]);
  });

  it("声明里有点外的一段边界缺口时，它仍然作为游程显示", () => {
    const coverage = windowCoverageOf(response([5, 6], [declared(0, 1, "beyond_upstream")]));

    expect(shape(coverage)).toEqual([
      { start: iso(0), missing: 2, reason: "beyond_upstream", declaration: "declared" },
    ]);
  });
});

describe("mergeWindow", () => {
  it("接得上的两段合起来没有洞", () => {
    const first = mergeWindow(null, response([0, 1, 2]));
    const merged = mergeWindow(first, response([3, 4, 5]));

    expect(merged.points).toHaveLength(6);
    expect(merged.windowCoverage.holes).toEqual([]);
  });

  it("第一份响应里带着声明过的洞时，对账把它记下来", () => {
    const first = mergeWindow(null, response([0, 1, 4], [declared(2, 3, "pending_fill")]));

    expect(shape(first.windowCoverage)).toEqual([
      { start: iso(2), missing: 2, reason: "pending_fill", declaration: "declared" },
    ]);
  });

  it("并入后出现没有声明覆盖的洞时照并，标成 undeclared（不再冻结整窗）", () => {
    const first = mergeWindow(null, response([0, 1]));
    const merged = mergeWindow(first, response([4, 5]));

    expect(merged.points).toHaveLength(4);
    expect(shape(merged.windowCoverage)).toEqual([
      { start: iso(2), missing: 2, reason: null, declaration: "undeclared" },
    ]);
  });

  it("第二段把那段声明清楚之后照并", () => {
    const first = mergeWindow(null, response([0, 1]));
    const merged = mergeWindow(first, response([4, 5], [declared(2, 3, "pending_fill")]));

    expect(merged.points).toHaveLength(4);
    expect(shape(merged.windowCoverage)).toEqual([
      { start: iso(2), missing: 2, reason: "pending_fill", declaration: "declared" },
    ]);
  });

  it("补齐上一份声明过的那一段后，洞随之消失", () => {
    const first = mergeWindow(null, response([0, 1, 4], [declared(2, 3, "pending_fill")]));
    const merged = mergeWindow(first, response([2, 3, 4]));

    expect(merged.points).toHaveLength(5);
    expect(merged.windowCoverage.holes).toEqual([]);
  });

  it("replace 时整窗换掉，不与旧窗口对账", () => {
    const browsing = mergeWindow(null, response([0, 1]));
    const replaced = mergeWindow(browsing, response([100, 101, 102]), { replace: true });

    expect(replaced.points).toHaveLength(3);
    expect(replaced.windowCoverage.holes).toEqual([]);
  });

  it("换了 symbol 就当新窗口（不拿两段不同标的的数据对账）", () => {
    const btc = mergeWindow(null, response([0, 1]));
    const eth = mergeWindow(btc, response([4, 5], [], { symbol: "ETHUSDT" }));

    expect(eth.symbol).toBe("ETHUSDT");
    expect(eth.points).toHaveLength(2);
  });
});

describe("healRequest", () => {
  it("朝最靠右那段可补缺口打，endTime 停在它的末根开盘时间", () => {
    const coverage = windowCoverageOf(
      response([0, 1, 4, 5, 8, 9], [declared(2, 3, "pending_fill"), declared(6, 7, "pending_fill")]),
    );

    const request = healRequest(coverage);

    expect(request?.endTime).toBe(iso(7));
    expect(request?.limit).toBe(122);
  });

  it("没有可补的缺口时不发请求；不可补的那些不驱动重取", () => {
    expect(healRequest(windowCoverageOf(response([0, 1, 4], [declared(2, 3, "beyond_upstream")])))).toBeNull();
    expect(healRequest(windowCoverageOf(response([0, 1])))).toBeNull();
  });

  it("周期映射认不出时用实际点推断出来的网格，不丢声明的根数", () => {
    const coverage = windowCoverageOf(response([0, 1, 4], [declared(2, 3, "pending_fill")], { timeframe: "7m" }));

    const request = healRequest(coverage);
    expect(request?.endTime).toBe(iso(3));
    expect(request?.limit).toBe(122);
  });
});
