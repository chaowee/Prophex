import { screen, within } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

const { loadReportDetail, loadReportOutcome, loadReports } = vi.hoisted(() => ({
  loadReportDetail: vi.fn(),
  loadReportOutcome: vi.fn(),
  loadReports: vi.fn(),
}));

vi.mock("./report-client", () => ({ loadReportDetail, loadReportOutcome, loadReports }));

import { buildReportExportMarkdown } from "./report-markdown-export";
import { renderPage, reportRecord } from "./report-page-view-test-helper";

beforeEach(() => {
  vi.resetAllMocks();
  loadReports.mockResolvedValue({ items: [], total: 0 });
  loadReportOutcome.mockResolvedValue({
    report_id: "r_overhaul",
    symbol: "BTCUSDT",
    status: "not_applicable",
    invalidation_before_entry: false,
    tp1_reached: false,
    bars_evaluated: 0,
    note_code: "no_selected_plan",
  });
});

describe("ReportPageView editorial overhaul & honest resting_watch guardrails", () => {
  it("renders masthead snapshot bar, hero structural coordinate strip, split HVN/VA rows, and suppresses unreferenced history", async () => {
    const record = reportRecord("r_overhaul", {
      status: "completed",
      live_price: "59571.90",
      live_price_at: "2026-11-29T00:58:27Z",
      summary: {
        direction: "neutral",
        confidence: "45%",
        thesis: "空头结构成立但现价夹在筹码密集带中间，终审置空立即执行。",
        primary_timeframe: "1d",
      },
      digest: {
        market_structure: ["日线处于箱体下方离开态。"],
        historical_comparison_summary: "这段伪历史对比在无引用报告时不得上屏。",
      },
      reference: null,
      structured_levels: {
        observation_zone: "73012.49 - 76168.80",
        invalidation_level: "76168.80",
      },
      execution_plans: {
        ruling_state: "resting_watch",
        selected_direction: "neutral",
        selected_plan: null,
        resting_plan_id: "short_near",
        resting_plan: {
          plan_id: "short_near",
          direction: "short",
          setup: "canvas_level",
          entry_zone: "61074.86 - 62081.60",
          entry_price_hint: "61500.00",
          stop_loss: "63200.00",
          invalidation_level: "63200.00",
          targets: ["58000.00"],
          selected_target: "58000.00",
          rr: "2.06",
          grade: "C",
          status: "actionable",
          current_price: "59571.90",
          current_rr: "31.79",
          current_grade: "C",
          rationale: "Canvas setup. Structure caution C: plan.structure.target_crosses_poc:59817.00.",
        },
        resting_plan_map: {
          plan_id: "short_near",
          direction: "short",
          management_timeframe: "1d",
          objective_timeframe: "1w",
          entry_price: "61500.00",
          stop_loss: "63200.00",
          targets: [{ role: "tp1", price: "58000.00", source: "range_structure", timeframe: "1d", rr: "2.06" }],
          alignment: "aligned",
        },
        candidates: [
          {
            plan_id: "short_near",
            direction: "short",
            setup: "canvas_level",
            entry_zone: "61074.86 - 62081.60",
            entry_price_hint: "61500.00",
            stop_loss: "63200.00",
            invalidation_level: "63200.00",
            targets: ["58000.00"],
            grade: "C",
            status: "actionable",
            current_price: "59571.90",
          },
        ],
      },
      segment_context: {
        timeframe: "1d",
        box: { window: 20, lower: "73333.00", upper: "76168.80", width_atr: "0.94", touches: 5 },
        location: "below",
        departure: {
          direction: "short",
          bars: 15,
          atr_multiple: "6.03",
          close_beyond: true,
          retest: "none",
          retest_bars: 0,
        },
        reference_positions: [],
        poc_wall_price: "64105.90",
        val_price: "58524.20",
        vah_price: "69687.50",
        high_volume_zones: [
          { range: "62407.10 - 69687.50", share_pct: 19.6 },
          { range: "95031.28 - 97462.23", share_pct: 10.6 },
        ],
      },
      timeframe_alignment: {
        higher: {
          alignment: "aligned_bearish",
          score: 1,
          detail: [{ timeframe: "1w", side: "higher", ema_topology: "bearish", alignment_vs_main: "aligned" }],
        },
        lower: {
          alignment: "aligned_bearish",
          score: 2,
          detail: [{ timeframe: "4h", side: "lower", ema_topology: "bearish", alignment_vs_main: "aligned" }],
        },
      },
      provenance: {
        primary_timeframe: "1d",
        reference_timeframes: ["1w", "4h", "1h"],
        indicator_mode: "preset",
        indicator_preset: "balanced",
        indicators_used: [],
        technical_input_keys: [],
        backgrounds: [],
        degradations: [],
      },
    });

    loadReportDetail.mockResolvedValue(record);
    renderPage("r_overhaul");

    expect(await screen.findByRole("heading", { level: 1, name: "BTCUSDT 报告" })).toBeTruthy();
    expect(screen.getByText(/定格现价 59,571\.90/)).toBeTruthy();
    expect(screen.queryByText(/已完成/)).toBeNull();

    const coords = screen.getByTestId("report-hero-coordinates");
    expect(coords.textContent).toContain("高周期 一致偏空 · 低周期 一致偏空");
    expect(coords.textContent).toContain("箱外下方 · 偏离 6.03 ATR");
    expect(coords.textContent).toContain("POC 64,105.90 · 价值区 58,524.20 – 69,687.50");

    // 无前序引用报告时，伪历史对比在页面与 Markdown 导出中均严格隐藏
    expect(screen.queryByRole("heading", { name: "历史对比" })).toBeNull();
    expect(screen.queryByText(/这段伪历史对比/)).toBeNull();

    // 非条件右侧观察预案不展示幽灵现价 RR 31.79，但正常展示目标阶梯与方案菜单的计划赔率 2.06
    const ticket = screen.getByRole("region", { name: "执行方案" });
    expect(ticket.textContent).not.toContain("31.79");
    expect(within(ticket).getByText("赔率")).toBeTruthy();
    expect(within(ticket).getAllByText(/2\.06/).length).toBeGreaterThanOrEqual(2);
    expect(within(ticket).getByText(/结构风险提示（维持 可执行·弱）/)).toBeTruthy();
    expect(within(ticket).getByText(/待回踩观察/)).toBeTruthy();

    // 筹码分布展示价值区间并按簇分行展示
    expect(screen.getByText("价值区间")).toBeTruthy();
    expect(screen.getByText("高量筹码簇 1")).toBeTruthy();
    expect(screen.getByText("高量筹码簇 2")).toBeTruthy();

    // 整张报告收纳于单一闭合账本外框（report-sheet），右栏各分段使用连续发丝线分段而非独立圆角卡
    const sheet = screen.getByTestId("report-sheet");
    expect(within(sheet).getByTestId("report-thesis")).toBeTruthy();
    expect(within(sheet).getByTestId("report-narrative")).toBeTruthy();
    expect(within(sheet).getByTestId("report-details")).toBeTruthy();
    expect(sheet.querySelectorAll(".report-page__rail-section").length).toBeGreaterThan(0);
    expect(sheet.querySelectorAll(".report-page__rail-card")).toHaveLength(0);

    // 旧报告 preset 模式下未记录指标列表时诚实显示「未记录」而非「纯裸 K」
    const details = screen.getByTestId("report-details");
    expect(within(details).queryByText("纯裸 K（无技术指标）")).toBeNull();
    expect(
      details.querySelector(".report-page__details-body")?.classList.contains("report-page__details-body--single"),
    ).toBe(true);
    expect(details.querySelector(".report-page__details-rail")).toBeTruthy();
    expect(details.querySelector(".report-rail__signal-badge")).toBeNull();
    expect(details.querySelector(".report-quality__issues")).toBeNull();

    const md = buildReportExportMarkdown(record, { language: "zh-CN" });
    expect(md).not.toContain("## 历史对比");
    expect(md).toContain("### 方案菜单（1）");
    expect(md).toContain("**价值区间**: 58,524.20 – 69,687.50");
  });

  it("hides RR for awaiting conditional resting plans and surfaces intrabar stop-breach alerts honestly", async () => {
    const conditionalRecord = reportRecord("r_cond_resting", {
      status: "completed",
      live_price: "48501.20",
      execution_plans: {
        ruling_state: "resting_watch",
        selected_direction: "neutral",
        selected_plan: null,
        resting_plan_id: "short_breakout_retest",
        resting_plan: {
          plan_id: "short_breakout_retest",
          direction: "short",
          setup: "breakout_retest",
          entry_zone: "55126.70",
          entry_price_hint: "55126.70",
          stop_loss: "65695.23",
          invalidation_level: "65695.23",
          targets: ["44363.46"],
          rr: null,
          grade: "watch",
          status: "watch_only",
          trigger_price: "54004.27",
          trigger_state: "awaiting_retest",
          watch_only_reason: "await_retest_hold",
        },
        resting_plan_map: {
          plan_id: "short_breakout_retest",
          direction: "short",
          management_timeframe: "1d",
          entry_price: "55126.70",
          stop_loss: "65695.23",
          targets: [{ role: "tp1", price: "44363.46", source: "wide_structure", timeframe: "1d", rr: null }],
          alignment: "unknown",
          notes: ["conditional_not_triggered"],
        },
        candidates: [
          {
            plan_id: "short_trend",
            direction: "short",
            setup: "trend_continuation",
            entry_zone: "47876.28 - 48750.00",
            entry_price_hint: "47876.28",
            stop_loss: "49210.87",
            invalidation_level: "49210.87",
            targets: ["46182.90"],
            rr: "1.27",
            grade: "C",
            status: "actionable",
            current_price: "48501.20",
            current_rr: null,
            current_grade: "watch",
            current_pricing_state: "intrabar_stop_breached",
          },
        ],
      },
    });
    loadReportDetail.mockResolvedValueOnce(conditionalRecord);
    renderPage("r_cond_resting");

    const ticket = await screen.findByRole("region", { name: "执行方案" });
    expect(within(ticket).queryByText("赔率")).toBeNull();
    expect(within(ticket).getByText(/已突破待回抽/)).toBeTruthy();
    expect(within(ticket).getByText(/盘中影线已触损（待收盘确认）/)).toBeTruthy();
  });

  it("collapses body to single-column when data rail has no content", async () => {
    const narrativeOnly = reportRecord("r_single_body", {
      status: "completed",
      summary: {
        direction: "neutral",
        confidence: "50%",
        thesis: "仅含正文备忘录、无右栏读数的极简报告。",
        primary_timeframe: "1d",
      },
      digest: {
        market_structure: ["日线横盘。"],
      },
      price_ladder: undefined,
      segment_context: undefined,
      timeframe_alignment: undefined,
      signal_events: [],
      quality_score: null,
      quality_issues: [],
    });

    loadReportDetail.mockResolvedValueOnce(narrativeOnly);
    renderPage("r_single_body");
    expect(await screen.findByTestId("report-narrative")).toBeTruthy();

    const sheet = screen.getByTestId("report-sheet");
    const body = sheet.querySelector(".report-page__body");
    expect(body?.classList.contains("report-page__body--single")).toBe(true);
    expect(sheet.querySelector(".report-page__data")).toBeNull();
  });

  it("omits body row when both narrative and data rail are empty", async () => {
    const heroOnly = reportRecord("r_hero_only", {
      status: "completed",
      summary: {
        direction: "neutral",
        confidence: "50%",
        thesis: "仅含顶部结论与底部溯源抽屉。",
        primary_timeframe: "1d",
      },
      digest: undefined,
      derivatives_context: undefined,
      reference: null,
      price_ladder: undefined,
      segment_context: undefined,
      timeframe_alignment: undefined,
      signal_events: [],
      quality_score: null,
      quality_issues: [],
    });

    loadReportDetail.mockResolvedValueOnce(heroOnly);
    renderPage("r_hero_only");
    expect(await screen.findByTestId("report-thesis")).toBeTruthy();
    expect(screen.getByTestId("report-sheet").querySelector(".report-page__body")).toBeNull();
  });

  it("aligns expanded details drawer into co-axial dual columns when both arguments/signals and provenance/audit exist", async () => {
    const fullDetails = reportRecord("r_dual_details", {
      status: "completed",
      summary: {
        direction: "short",
        confidence: "65%",
        thesis: "双栏明细同轴贯通。",
        primary_timeframe: "1d",
      },
      persona_views: [
        {
          persona: "Technical",
          direction: "bearish",
          confidence: 0.7,
          summary_short: "均线空头排列。",
          key_points: [{ point: "跌破箱体下沿", evidence: "market_facts.segment" }],
          risks: ["超跌反抽"],
        },
      ],
      signal_events: [
        {
          indicator: "rsi",
          category: "momentum",
          direction: "bearish",
          strength: "strong",
          value: "28.4",
          basis: "RSI 进入弱势区",
          timeframe: "1d",
        },
      ],
      provenance: {
        primary_timeframe: "1d",
        reference_timeframes: ["4h"],
        indicator_mode: "preset",
        indicator_preset: "balanced",
        indicators_used: ["RSI(14)"],
        technical_input_keys: ["indicator_readings"],
        backgrounds: [],
        degradations: [],
      },
      quality_score: { overall: 86, dimensions: { consistency: 88 } },
      quality_issues: [{ type: "note", severity: "info", detail: "核对无冲突。", location: null }],
    });

    loadReportDetail.mockResolvedValueOnce(fullDetails);
    renderPage("r_dual_details");
    expect(await screen.findByTestId("report-thesis")).toBeTruthy();

    const details = screen.getByTestId("report-details");
    const detailsBody = details.querySelector(".report-page__details-body");
    expect(detailsBody?.classList.contains("report-page__details-body--single")).toBe(false);
    expect(details.querySelector(".report-page__details-main")).toBeTruthy();
    expect(details.querySelector(".report-page__details-rail")).toBeTruthy();
    expect(within(details).getByRole("heading", { name: "质量审计" })).toBeTruthy();
    expect(within(details).getByText("提示")).toBeTruthy();
  });
});
