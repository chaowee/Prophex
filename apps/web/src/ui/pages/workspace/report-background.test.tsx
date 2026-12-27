import { render, screen, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import { ReportBackground } from "./report-background";
import type { ReportRecordResponse } from "@/ui/domains/report/report-client";

const report: ReportRecordResponse = {
  report_id: "r1",
  task_id: "t1",
  symbol: "BTCUSDT",
  status: "completed",
  output_language: "zh-CN",
  created_at: "2026-10-23T00:00:00Z",
  updated_at: "2026-10-23T00:00:00Z",
  document_no: null,
  content_scope: null,
  summary: null,
  digest: null,
  structured_levels: null,
  price_ladder: [],
  signal_events: [],
  persona_views: [],
  execution_plans: null,
  segment_context: null,
  timeframe_alignment: null,
  position_result: null,
  quality_score: null,
  quality_issues: [],
  data_quality: null,
  reference: null,
  partial_reason: null,
  failed_stage: null,
  degraded_stages: [],
  provenance: null,
  live_price: null,
  live_price_at: null,
  older_report_id: null,
  newer_report_id: null,
  strategic_anchor_id: null,
  strategic_anchor_title: null,
  strategic_anchor_bias: null,
  strategic_tension: null,
  user_decision: null,
  derivatives_context: {
    funding_observation_window: "recent_3_settlements",
    open_interest_observation_windows: {},
    premium_observation_window: "1h_x_24",
    funding_rate: "0.00001265",
    funding_rate_change_bps: "+0.3bps",
    open_interest_horizons: {},
    premium_index: "-0.00033697",
    premium_index_trend: "rising",
    premium_index_24h_change_bps: "-4.5bps",
    global_long_short_ratio: "2.5984",
    global_long_short_ratio_window_percentile: "98",
    top_trader_long_short_position_ratio: "1.6845",
    top_trader_long_short_position_ratio_window_percentile: "47",
    taker_buy_sell_ratio_1h: "1.2931",
    taker_buy_sell_ratio_1h_window_percentile: "86",
    crowding_low_pct: "3",
    crowding_high_pct: "97",
    sentiment_collection_status: "complete",
    symbol: "",
    collected_at: "",
    funding_rate_previous: null,
    funding_rate_24h_mean: null,
    funding_rate_24h_change_bps: null,
    open_interest: null,
    open_interest_previous: null,
    open_interest_change_pct: null,
    coin_open_interest: null,
    coin_open_interest_previous: null,
    coin_open_interest_change_pct: null,
    coin_open_interest_horizons: {},
    spot_perp_context: null,
    price_change_horizons: {},
    global_long_short_ratio_previous: null,
    top_trader_long_short_account_ratio: null,
    taker_buy_sell_ratio: null,
    mark_price: null,
    index_price: null,
    premium_index_24h_mean: null,
    global_long_short_ratio_change_pct: null,
    taker_buy_sell_ratio_change_pct: null,
    funding_window_mean: null,
    open_interest_window_mean: null,
    global_long_short_ratio_window_mean: null,
    taker_buy_sell_ratio_window_mean: null,
    sentiment_direction: "bullish",
    sentiment_direction_capped: false,
    realized_vol_percentile: null,
    crowding_volatility_regime: null,
    crowding_state: null,
    crowding_basis: null,
    crowding_sample_size: null,
    sentiment_data_completeness: null,
    sentiment_missing_sources: [],
    sentiment_wait_ms: null,
    sentiment_evidence: [],
    sentiment_debug: {},
  },
  sentiment_states: {
    crowding_state: "crowded_longs",
    positioning_state: "divergent",
    leverage_regime: "short_buildup",
    flow_state: "balanced",
    classified_by: "Sentiment",
  },
};

describe("ReportBackground", () => {
  it("charts five sentiment readings and keeps the four states", () => {
    const { container } = render(<ReportBackground report={report} />);

    // 读数/状态是「情绪与背景」h3 下的 h4，不再跳到 h6。
    expect(screen.getByRole("heading", { level: 4, name: "读数" })).toBeTruthy();
    expect(screen.getByRole("heading", { level: 4, name: "状态" })).toBeTruthy();
    // 五行固定顺序：费率/溢价是零轴条，三个比是分位轨道。
    expect(screen.getByText("资金费率")).toBeTruthy();
    expect(screen.getByText("溢价指数")).toBeTruthy();
    expect(screen.getByText("全局多空比")).toBeTruthy();
    expect(screen.getByText("大户持仓比")).toBeTruthy();
    expect(screen.getByText("主动买卖比(1h)")).toBeTruthy();
    expect(
      within(screen.getByTestId("report-sentiment-row-funding")).getByTestId("report-sentiment-fill"),
    ).toBeTruthy();
    expect(
      within(screen.getByTestId("report-sentiment-row-premium")).getByTestId("report-sentiment-fill"),
    ).toBeTruthy();
    expect(screen.getByText("+0.001265%")).toBeTruthy();
    expect(screen.getByText("较上期 +0.3bps")).toBeTruthy();
    expect(screen.getByText("-0.0337%")).toBeTruthy();
    expect(screen.getByText("上行 · 24h -4.5bps")).toBeTruthy();
    expect(screen.getByText("2.60")).toBeTruthy();
    expect(screen.getByText("98 分位")).toBeTruthy();
    expect(screen.getByText("1.68")).toBeTruthy();
    expect(screen.getByText("47 分位")).toBeTruthy();
    expect(screen.getByText("1.29")).toBeTruthy();
    expect(screen.getByText("86 分位")).toBeTruthy();
    const global = screen.getByTestId("report-sentiment-row-global");
    expect(within(global).getByTestId("report-sentiment-band").getAttribute("width")).toBe("94");
    expect(within(global).getByTestId("report-sentiment-marker").getAttribute("data-outside")).toBe("true");
    const top = screen.getByTestId("report-sentiment-row-top");
    expect(within(top).getByTestId("report-sentiment-band").getAttribute("width")).toBe("60");
    const taker = screen.getByTestId("report-sentiment-row-taker");
    expect(within(taker).getByTestId("report-sentiment-band").getAttribute("width")).toBe("70");
    expect(within(taker).getByTestId("report-sentiment-marker").getAttribute("data-outside")).toBe("true");
    expect(screen.getByTestId("report-sentiment-state-crowding_state").textContent).toBe("多头拥挤");
    expect(container.querySelector(".report-background__row--risk")).toBeTruthy();
    expect(screen.queryByText("情绪数据完整")).toBeNull();
    expect(screen.queryByTestId("report-sentiment-coin-oi")).toBeNull();
    expect(screen.queryByTestId("report-sentiment-spot-perp")).toBeNull();
  });

  it("renders coin-denominated OI change and spot-vs-perp orderflow when present, and omits unavailable spot flow", () => {
    const withMicrostructure: ReportRecordResponse = {
      ...report,
      derivatives_context: {
        ...report.derivatives_context!,
        coin_open_interest_change_pct: "+3.20%",
        spot_perp_context: {
          spot_available: true,
          timeframe: "1h",
          window_bars: 12,
          spot_taker_buy_ratio: "0.5800",
          perp_taker_buy_ratio: "0.4900",
          taker_buy_spread: "+0.0900",
          spot_to_perp_volume_ratio: "0.42",
          flow_divergence_state: "spot_leading_buy",
        },
      },
    };
    const { rerender } = render(<ReportBackground report={withMicrostructure} />);

    expect(screen.getByText("币本位持仓变化")).toBeTruthy();
    expect(screen.getByTestId("report-sentiment-coin-oi").textContent).toBe("+3.20%");

    expect(screen.getByText("期现订单流")).toBeTruthy();
    expect(screen.getByTestId("report-sentiment-spot-perp").textContent).toBe("现货领买 · 现/期量比 0.42");

    rerender(
      <ReportBackground
        report={{
          ...report,
          derivatives_context: {
            ...report.derivatives_context!,
            spot_perp_context: {
              spot_available: false,
              timeframe: "1h",
              flow_divergence_state: "unavailable",
              window_bars: null,
              spot_taker_buy_ratio: null,
              perp_taker_buy_ratio: null,
              taker_buy_spread: null,
              spot_to_perp_volume_ratio: null,
            },
          },
        }}
      />,
    );
    expect(screen.queryByTestId("report-sentiment-spot-perp")).toBeNull();
  });

  it("says a missing percentile instead of drawing a marker", () => {
    const partial: ReportRecordResponse = {
      ...report,
      derivatives_context: {
        ...report.derivatives_context!,
        global_long_short_ratio: null,
        global_long_short_ratio_window_percentile: null,
      },
    };
    render(<ReportBackground report={partial} />);

    const row = screen.getByTestId("report-sentiment-row-global");
    expect(row.textContent).toContain("--");
    expect(row.textContent).toContain("分位未取到");
    expect(within(row).queryByTestId("report-sentiment-marker")).toBeNull();
  });
});
