import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import type { LevelKind } from "@/generated/gateway-contracts";
import type { MarketLevel } from "@/ui/domains/workspace/chart-panel/chart-types";
import type { LaneFacts, LaneFactsCollection, ObjectiveFactsSignal } from "@/ui/domains/workspace/facts-client";
import { ObjectiveFactsPanel } from "./ObjectiveFactsPanel";

const TIMEFRAMES = [
  { timeframe: "1h", role: "main" },
  { timeframe: "4h", role: "reference" },
] as const;

function level(kind: LevelKind, price: string, state: string | null = null): MarketLevel {
  return {
    kind,
    price,
    time: "2026-10-20T00:00:00Z",
    window_start: "2026-10-01T00:00:00Z",
    window_end: "2026-10-20T00:00:00Z",
    window_bars: 600,
    value_area_pct: 0.71,
    state,
  };
}

function signals(active: ObjectiveFactsSignal["name"]): ObjectiveFactsSignal[] {
  const items: ObjectiveFactsSignal[] = [
    { name: "inside_bar", active: false, direction: "none" },
    { name: "outside_bar", active: false, direction: "none" },
    { name: "long_upper_wick", active: false, direction: "none" },
    { name: "long_lower_wick", active: true, direction: "none" },
    { name: "close_near_high", active: false, direction: "none" },
    { name: "close_near_low", active: false, direction: "none" },
    { name: "bullish_engulfing", active: false, direction: "up" },
    { name: "bearish_engulfing", active: false, direction: "down" },
    { name: "doji", active: false, direction: "none" },
  ];
  return items.map((signal) => (signal.name === active ? { ...signal, active: true } : signal));
}

function lane(timeframe: string, poc: string, active: ObjectiveFactsSignal["name"]): LaneFacts {
  return {
    timeframe,
    asOf: "2026-10-20T00:00:00Z",
    dataSource: "live",
    levels: [level("poc", poc), level("vah", "110", "migrated"), level("val", "90")],
    unavailableLevels: [],
    signals: signals(active),
  };
}

function facts(over: Partial<LaneFactsCollection> = {}): LaneFactsCollection {
  return {
    lanes: new Map([
      ["1h", lane("1h", "100", "long_lower_wick")],
      ["4h", lane("4h", "102", "bullish_engulfing")],
    ]),
    unavailable: [],
    loading: false,
    error: null,
    ...over,
  };
}

describe("ObjectiveFactsPanel", () => {
  it("shows the analysis main timeframe as flat rows and a signal grid", () => {
    const { container } = render(<ObjectiveFactsPanel facts={facts()} timeframes={TIMEFRAMES} />);

    expect(screen.getByRole("button", { name: "1小时 · 主" }).getAttribute("aria-pressed")).toBe("true");
    expect(screen.getByText("背景周期")).toBeTruthy();
    expect(container.querySelector(".objective-facts__readouts")).toBeTruthy();
    expect(screen.getByRole("region", { name: "关键位" })).toBeTruthy();
    expect(screen.getByRole("region", { name: "末根 K 线" })).toBeTruthy();
    expect(screen.getByText("关键位")).toBeTruthy();
    expect(screen.getByText("窗口 600 根 · 价值区 71%")).toBeTruthy();
    expect(screen.getByText("POC")).toBeTruthy();
    expect(screen.getByText("100")).toBeTruthy();
    expect(screen.getByText("价值区上沿")).toBeTruthy();
    expect(screen.getByText("110")).toBeTruthy();
    expect(screen.getByText("已迁移")).toBeTruthy();
    expect(screen.getByText("长下影")).toBeTruthy();
    expect(screen.getByText("内包")).toBeTruthy();
    expect(screen.queryByText("内包 ·")).toBeNull();
    expect(screen.getByLabelText("长下影 成立")).toBeTruthy();
    expect(screen.getByLabelText("内包 不成立")).toBeTruthy();
    expect(
      screen.getByText(
        (_, element) => element?.tagName === "P" && /截至 .+ · 1小时 · 实时/.test(element.textContent ?? ""),
      ),
    ).toBeTruthy();
    expect(screen.getByText(/当前读数；分析运行时会重新取快照/)).toBeTruthy();
    expect(screen.queryByRole("button", { name: "钉住" })).toBeNull();
    expect(screen.queryByRole("button", { name: "定位" })).toBeNull();
    expect(container.querySelector('[class*="chart-suggestion-rail"]')).toBeNull();
  });

  it("switches to a reference timeframe read-only", () => {
    render(<ObjectiveFactsPanel facts={facts()} timeframes={TIMEFRAMES} />);

    fireEvent.click(screen.getByRole("button", { name: "4小时 · 参考" }));
    expect(screen.getByText(/4小时 · 实时/)).toBeTruthy();
    expect(screen.getByText("102")).toBeTruthy();
    expect(screen.queryByRole("button", { name: "钉住" })).toBeNull();
  });

  it("does not claim nine signals when this read returned none", () => {
    const empty = lane("1h", "100", "long_lower_wick");
    empty.signals = [];
    render(<ObjectiveFactsPanel facts={facts({ lanes: new Map([["1h", empty]]) })} timeframes={TIMEFRAMES} />);

    expect(screen.getByRole("region", { name: "末根 K 线" }).textContent).toContain("未读到");
    expect(screen.getByText("这一次没有读到末根信号。")).toBeTruthy();
  });

  it("says which timeframe could not be read instead of showing an empty table", () => {
    render(
      <ObjectiveFactsPanel
        facts={facts({
          lanes: new Map([["1h", lane("1h", "100", "long_lower_wick")]]),
          unavailable: ["4h"],
        })}
        timeframes={TIMEFRAMES}
      />,
    );

    expect(screen.getByText("未读到的档：4小时。")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "4小时 · 参考" }));
    expect(screen.getByText(/这一档这一次取不到背景/)).toBeTruthy();
  });
});
