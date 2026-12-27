import { render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import { IndicatorCheckTable } from "./IndicatorCheckTable";
import type { DebugIndicatorsResponse } from "@/generated/gateway-response-contracts";
import type { IndicatorCheckState } from "./use-indicator-check";

function okData(overrides: Partial<DebugIndicatorsResponse> = {}): DebugIndicatorsResponse {
  return {
    symbol: "BTCUSDT",
    timeframe: "1h",
    indicator_mode: "preset",
    candle_count: 600,
    last_bar_ts: "2026-07-19T04:00:00Z",
    ready_count: 26,
    warming_up_count: 0,
    indicators: {},
    coverage: [],
    ...overrides,
  };
}

function state(overrides: Partial<IndicatorCheckState> = {}): IndicatorCheckState {
  return {
    data: null,
    isLoading: false,
    error: null,
    errorRetryable: false,
    retry: vi.fn(),
    ...overrides,
  };
}

describe("IndicatorCheckTable", () => {
  it("dates the audited bar and reports all-ready status when warmup is satisfied", () => {
    render(<IndicatorCheckTable state={state({ data: okData({ last_bar_ts: "2026-07-19T04:00:00Z" }) })} />);

    const meta = screen.getByText(/^本地精算/);
    expect(meta.textContent).toContain("600 根 K 线");
    expect(meta.textContent).toContain("截至");
    expect(meta.textContent).toContain("全部就绪");
  });

  it("highlights warming-up indicators and reports their required bar count", () => {
    render(
      <IndicatorCheckTable
        state={state({
          data: okData({
            candle_count: 300,
            ready_count: 1,
            warming_up_count: 1,
            indicators: {
              ema12: {
                value: 82715.3,
                previous_value: 82690.1,
                min_value: 79200.0,
                max_value: 83100.5,
                valid_bars: 289,
                warmup_bars: 12,
                status: "ready",
              },
              ma540: {
                value: null,
                previous_value: null,
                min_value: null,
                max_value: null,
                valid_bars: 0,
                warmup_bars: 540,
                status: "warming_up",
              },
            },
          }),
        })}
      />,
    );

    const meta = screen.getByText(/^本地精算/);
    expect(meta.textContent).toContain("300 根 K 线");
    expect(meta.textContent).toContain("1 项预热不足");
    expect(meta.textContent).not.toContain("全部就绪");

    expect(screen.getByText("82715.30")).toBeTruthy();
    expect(screen.getByText("82690.10")).toBeTruthy();
    expect(screen.getByText("79200.00 – 83100.50")).toBeTruthy();
    expect(screen.getByText("289/300 根")).toBeTruthy();

    const warnCell = screen.getByText("预热不足（需 540 根）");
    expect(warnCell.className).toContain("debug-panel__status--warn");
    expect(warnCell.closest("tr")?.className).toContain("debug-panel__row--warn");
  });

  it("announces a retryable failure as an alert with an in-place retry", () => {
    const retry = vi.fn();
    render(
      <IndicatorCheckTable
        state={state({ error: "本地行情库还没有 BTCUSDT 1h 的 K 线。", errorRetryable: true, retry })}
      />,
    );

    expect(screen.getByRole("alert").textContent).toContain("本地行情库还没有 BTCUSDT 1h 的 K 线。");
    screen.getByTestId("indicator-check-retry").click();
    expect(retry).toHaveBeenCalledTimes(1);
  });

  it("gives no retry when the gateway route is absent", () => {
    render(
      <IndicatorCheckTable state={state({ error: "指标检查不可用：这台网关没有这条接口。", errorRetryable: false })} />,
    );

    expect(screen.getByRole("alert").textContent).toContain("这台网关没有这条接口");
    expect(screen.queryByTestId("indicator-check-retry")).toBeNull();
  });

  it("says it is loading rather than showing nothing", () => {
    render(<IndicatorCheckTable state={state({ isLoading: true })} />);

    expect(screen.getByText("加载中…")).toBeTruthy();
  });
});
