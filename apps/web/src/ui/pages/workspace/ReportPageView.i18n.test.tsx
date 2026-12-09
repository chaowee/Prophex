import { screen } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

const { loadReportDetail, loadReportOutcome, loadReports } = vi.hoisted(() => ({
  loadReportDetail: vi.fn(),
  loadReportOutcome: vi.fn(),
  loadReports: vi.fn(),
}));

vi.mock("./report-client", () => ({ loadReportDetail, loadReportOutcome, loadReports }));

import { renderWithUiLanguage, expectNoCjk } from "@/ui/testing/i18n-test-helper";

import { ReportPageView } from "./ReportPageView";
import { reportRecord } from "./report-page-view-test-helper";

const ENGLISH_REPORT = reportRecord("rpt_en", {
  output_language: "en-US",
  summary: {
    direction: "long",
    confidence: "80%",
    thesis: "Structure remains constructive while higher lows hold.",
  },
  digest: {
    market_structure: ["Higher lows keep the structure constructive."],
    flow_and_positioning: ["Funding is neutral."],
    ic_verdict: ["Longs argue continuation.", "Bias stays long."],
    execution_and_risk: ["Wait for a pullback.", "A close below support invalidates the setup."],
    historical_comparison_summary: "The prior report was also long.",
  },
  price_ladder: [
    { price: "63500", roles: ["plan_tp1"], distance_pct: 5.83, side: "above" },
    { price: "60000", roles: ["live_price"], distance_pct: 0, side: "at" },
    { price: "57200", roles: ["plan_stop"], distance_pct: -4.67, side: "below" },
  ],
  structured_levels: {
    observation_zone: "57758 – 62202",
    invalidation_level: "55877",
  },
  execution_plans: {
    selected_direction: "long",
    selected_plan: "long_trend",
    long_plan: {
      plan_id: "long_trend",
      direction: "long",
      setup: "trend_continuation",
      entry_zone: "58500 - 59200",
      entry_price_hint: "59200",
      stop_loss: "57200",
      invalidation_level: "57200",
      targets: ["63500"],
      rr: "2.15",
      grade: "B",
      status: "actionable",
      rationale: "Trend setup. Structure downgrade A->B: plan.structure.target_crosses_poc:61200.0000.",
    },
  },
  signal_events: [
    {
      indicator: "rsi",
      category: "momentum",
      direction: "bullish",
      strength: "strong",
      value: "62.5",
      basis: "RSI is above the midline.",
      timeframe: "1h",
    },
  ],
  persona_views: [
    {
      persona: "Technical",
      direction: "bullish",
      confidence: 0.7,
      summary_short: "The trend is intact.",
      key_points: [{ point: "Higher lows hold.", evidence: "1h structure" }],
      risks: ["A close below support invalidates."],
    },
    {
      persona: "Judge",
      direction: "long",
      confidence: 0.75,
      summary_short: "Long thesis carries stronger structural backing.",
      winner: "long",
      selected_plan: "long_trend",
      reasoning: "Spot flow confirms pullback absorption while short arguments lack breakdown confirmation.",
      key_points: [{ point: "Pullback absorbed.", evidence: "market_facts.volume_profile" }],
      risks: ["Break below 57200 invalidates."],
    },
  ],
  quality_score: {
    overall: 82,
    dimensions: { consistency: 80, data_accuracy: 85, actionability: 81 },
  },
  quality_issues: [
    {
      type: "number_audit",
      severity: "warning",
      detail: "A numeric reference needed reconciliation.",
      location: "final_report_digest.execution_and_risk[0]",
    },
  ],
  data_quality: { status: "complete", completeness: 1, missing_sources: [] },
  derivatives_context: {
    funding_observation_window: "recent_3_settlements",
    open_interest_observation_windows: { "5m": "latest_two_points" },
    premium_observation_window: "1h_x_24",
    funding_rate: "0.0001",
    open_interest_horizons: { "5m": "1.2%" },
    premium_index: "0.01",
    premium_index_trend: "rising",
    sentiment_collection_status: "complete",
  },
  sentiment_states: {
    classified_by: "model",
    leverage_regime: "neutral",
    crowding_state: "balanced",
    positioning_state: "balanced",
    flow_state: "balanced",
  },
  segment_context: {
    timeframe: "1h",
    box: { window: 20, lower: "58000", upper: "62000", width_atr: "2.4", touches: 3 },
    location: "inside",
    departure: {
      direction: "long",
      bars: 4,
      atr_multiple: "1.2",
      close_beyond: true,
      retest: "held",
      retest_bars: 2,
    },
    reference_positions: [{ timeframe: "4h", location: "inside" }],
    poc_wall_price: "61200",
    high_volume_zones: [{ range: "59000-60000", share_pct: 44.2 }],
    low_volume_zones: [{ range: "60200-60800", density_ratio: 0.21 }],
  },
  timeframe_alignment: {
    higher: {
      alignment: "aligned_bullish",
      score: 2,
      detail: [{ timeframe: "4h", side: "higher", ema_topology: "bullish", alignment_vs_main: "aligned" }],
    },
    lower: {
      alignment: "mixed",
      score: 1,
      detail: [{ timeframe: "15m", side: "lower", ema_topology: "mixed", alignment_vs_main: "neutral" }],
    },
  },
  provenance: {
    primary_timeframe: "1h",
    reference_timeframes: ["4h", "15m"],
    objective_timeframe: "4h",
    technical_input_keys: ["technical_facts", "derivatives_context"],
    backgrounds: [{ timeframe: "4h", roles: ["analysis_main"], as_of: "2026-09-13T00:00:00Z", data_source: "live" }],
    degradations: [],
    canvas_evidence: {
      entries: [
        {
          asset_id: "asset_1",
          kind: "ray",
          readout: "geometry",
          readout_status: "ok",
          projected: false,
          time_span_collapsed: false,
          anchor_count: 2,
          note: "A trend line.",
          readout_summary: "Price is above the ray.",
          citations: [{ persona: "Technical", via: ["structured"] }],
        },
      ],
      uncited_asset_ids: [],
    },
    recognized_structures: [
      {
        item_id: "rec_en_1",
        category: "classic",
        family: "ascending_triangle",
        direction: "bullish",
        title: "Ascending triangle breakout",
        freshness_label: "Confirmed 2 bars ago",
        reference_price: "60500",
        confluence_note: "Confluent with 20-bar support",
      },
    ],
  },
});

beforeEach(() => {
  vi.resetAllMocks();
  loadReports.mockResolvedValue({ items: [ENGLISH_REPORT], total: 1 });
  loadReportDetail.mockResolvedValue(ENGLISH_REPORT);
  loadReportOutcome.mockResolvedValue({
    report_id: "rpt_en",
    symbol: "BTCUSDT",
    timeframe: "1h",
    status: "tp1_hit",
    invalidation_before_entry: false,
    tp1_reached: true,
    bars_evaluated: 5,
    realized_r: "2.00",
    mfe_r: "2.20",
    mae_r: "-0.30",
    note_code: "stopped_after_tp1",
  });
});

describe("ReportPageView in English", () => {
  it("renders its chrome without Chinese, even when the report has every detail section", async () => {
    const { baseElement } = renderWithUiLanguage(
      <ReportPageView onBack={vi.fn()} onOpenReport={vi.fn()} reportId="rpt_en" symbol="BTCUSDT" />,
      { language: "en-US" },
    );

    expect((await screen.findByTestId("report-thesis")).textContent).toContain("Structure remains constructive");
    expect(screen.getByRole("heading", { name: "Analysis conclusions" })).toBeTruthy();
    expect(screen.getByRole("heading", { name: "Order flow & derivatives positioning" })).toBeTruthy();
    expect(screen.getByRole("heading", { name: "Spatial price ladder" })).toBeTruthy();
    expect(screen.getByRole("heading", { name: "Quality audit" })).toBeTruthy();
    expect(screen.getByRole("heading", { name: "This run's inputs" })).toBeTruthy();
    expectNoCjk(baseElement);
  });

  it("handles singular counts, resting watch, coincident anchor roles, degradations, and strict lang scoping", async () => {
    const complexReport = reportRecord("rpt_en_complex", {
      output_language: "en-US",
      status: "partial",
      degraded_stages: ["sentiment"],
      summary: {
        direction: "long",
        confidence: "未评估",
        thesis: "Price -- consolidating -- respects 60,000 support.",
      },
      price_ladder: [
        { price: "60000", roles: ["live_price", "plan_entry", "poc_wall"], distance_pct: 0, side: "at" },
        { price: "57200", roles: ["plan_stop"], label_hint: "System structure", distance_pct: -4.67, side: "below" },
      ],
      execution_plans: {
        ruling_state: "resting_watch",
        selected_direction: "neutral",
        resting_plan_id: "long_pullback",
        candidates: [
          {
            plan_id: "long_pullback",
            direction: "long",
            setup: "breakout_retest",
            entry_zone: "59500 - 60000",
            entry_price_hint: "59800",
            stop_loss: "57200",
            targets: ["63500"],
            rr: "2.15",
            grade: "B",
            status: "watch_only",
            trigger_state: "awaiting_pullback",
          },
        ],
      },
      signal_events: [
        {
          indicator: "rsi",
          category: "momentum",
          direction: "bullish",
          strength: "strong",
          value: "62.5",
          basis: "RSI is above 50.",
          timeframe: "1h",
        },
      ],
      segment_context: {
        timeframe: "1h",
        box: { window: 20, lower: "58000", upper: "62000", width_atr: "2.4", touches: 1 },
        location: "inside",
        departure: {
          direction: "long",
          bars: 1,
          atr_multiple: "1.2",
          close_beyond: true,
          retest: "held",
          retest_bars: 1,
        },
        reference_positions: [],
      },
      quality_issues: [
        {
          type: "number_audit",
          severity: "warning",
          detail: "One number checked.",
          location: "summary",
        },
      ],
      data_quality: { status: "partial", completeness: 0.8, missing_sources: ["funding_rate"] },
      provenance: {
        primary_timeframe: "1h",
        reference_timeframes: ["4h"],
        indicator_mode: "custom",
        indicators_used: ["EMA(20,50,200)"],
        technical_input_keys: ["technical_facts"],
        backgrounds: [
          { timeframe: "4h", roles: ["analysis_main"], as_of: "2026-09-13T00:00:00Z", data_source: "live" },
        ],
        degradations: [
          { kind: "content", stage_id: "sentiment", reason: "unauthorized_reference:summary", missing_sources: 0 },
          { kind: "input", stage_id: "sentiment", reason: "market_derivatives_partial", missing_sources: 1 },
        ],
        canvas_evidence: {
          entries: [
            {
              asset_id: "asset_1",
              kind: "ray",
              readout: "geometry",
              readout_status: "ok",
              projected: false,
              time_span_collapsed: false,
              anchor_count: 1,
              note: "Shelf",
              readout_summary: "Above ray.",
              citations: [{ persona: "Technical", via: ["structured"] }],
            },
          ],
          uncited_asset_ids: [],
        },
      },
    });
    loadReports.mockResolvedValue({ items: [complexReport], total: 1 });
    loadReportDetail.mockResolvedValue(complexReport);
    loadReportOutcome.mockResolvedValue({
      report_id: "rpt_en_complex",
      symbol: "BTCUSDT",
      timeframe: "1h",
      status: "entered_open",
      invalidation_before_entry: false,
      tp1_reached: false,
      bars_evaluated: 1,
      unrealized_r: "0.75",
    });

    const { baseElement, container } = renderWithUiLanguage(
      <ReportPageView onBack={vi.fn()} onOpenReport={vi.fn()} reportId="rpt_en_complex" symbol="BTCUSDT" />,
      { language: "en-US" },
    );

    const thesis = await screen.findByTestId("report-thesis");
    expect(thesis.getAttribute("lang")).toBe("en-US");
    expect(container.querySelector("article.report-page")?.getAttribute("lang")).toBeNull();
    expect(screen.getByText("Not assessed")).toBeTruthy();
    expect(screen.getByTestId("report-degraded").textContent).toContain("1 content stage was degraded");
    expect(screen.getByText(/Custom indicators \(1 item\)/)).toBeTruthy();
    expect(screen.getByText(/1 time/)).toBeTruthy();
    expect(screen.getAllByText(/1 bar ago/).length).toBeGreaterThanOrEqual(2);
    expect(screen.getAllByText(/1 closed candle/).length).toBeGreaterThanOrEqual(1);
    expect(screen.getByText(/1 item · 1 long/)).toBeTruthy();
    expect(screen.getByText(/1 quality issue · 1 warning/)).toBeTruthy();
    expect(screen.getByText(/1 source missing/)).toBeTruthy();
    expect(screen.getByText(/\(Thesis\)/)).toBeTruthy();
    expect(screen.getByText(/1 block/)).toBeTruthy();
    expect(screen.getByText(/1 entry · 1 with usable readings/)).toBeTruthy();
    expect(screen.getByText("1 anchor")).toBeTruthy();
    expect(screen.getByText(/Missing: Funding rate/)).toBeTruthy();
    expect(container.querySelector(".report-price-ladder__anchor-tags")).toBeTruthy();
    expectNoCjk(baseElement);
  });

  it("scopes lang attribute to backend prose nodes when viewing a Chinese report in English UI", async () => {
    const zhReport = reportRecord("rpt_zh_in_en", {
      output_language: "zh-CN",
      summary: {
        direction: "long",
        confidence: "75%",
        thesis: "结构多头维持。",
      },
    });
    loadReports.mockResolvedValue({ items: [zhReport], total: 1 });
    loadReportDetail.mockResolvedValue(zhReport);
    loadReportOutcome.mockResolvedValue({
      report_id: "rpt_zh_in_en",
      symbol: "BTCUSDT",
      timeframe: "1h",
      status: "not_applicable",
      invalidation_before_entry: false,
      tp1_reached: false,
      bars_evaluated: 0,
    });

    const { baseElement, container } = renderWithUiLanguage(
      <ReportPageView onBack={vi.fn()} onOpenReport={vi.fn()} reportId="rpt_zh_in_en" symbol="BTCUSDT" />,
      { language: "en-US" },
    );

    const thesis = await screen.findByTestId("report-thesis");
    expect(thesis.getAttribute("lang")).toBe("zh-CN");
    expect(container.querySelector("article.report-page")?.getAttribute("lang")).toBeNull();
    expect(screen.getByRole("heading", { name: "Analysis conclusions" }).closest('[lang="zh-CN"]')).toBeNull();
    expectNoCjk(baseElement, { ignoreSelectors: ['[lang="zh-CN"]'] });
  });
});
