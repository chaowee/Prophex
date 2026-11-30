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

    // 右侧观察预案下不展示幽灵现价 RR 31.79，目标表不画空赔率列
    const ticket = screen.getByRole("region", { name: "执行方案" });
    expect(ticket.textContent).not.toContain("31.79");
    expect(within(ticket).queryByText("赔率")).toBeNull();
    expect(within(ticket).getByText(/结构风险提示（维持 可执行·弱）/)).toBeTruthy();
    expect(within(ticket).getByText(/待回踩观察/)).toBeTruthy();

    // 筹码分布展示价值区间并按簇分行展示
    expect(screen.getByText("价值区间")).toBeTruthy();
    expect(screen.getByText("高量筹码簇 1")).toBeTruthy();
    expect(screen.getByText("高量筹码簇 2")).toBeTruthy();

    // 旧报告 preset 模式下未记录指标列表时诚实显示「未记录」而非「纯裸 K」
    const details = screen.getByTestId("report-details");
    expect(within(details).queryByText("纯裸 K（无技术指标）")).toBeNull();

    const md = buildReportExportMarkdown(record, { language: "zh-CN" });
    expect(md).not.toContain("## 历史对比");
    expect(md).toContain("### 方案菜单（1）");
    expect(md).toContain("**价值区间**: 58,524.20 – 69,687.50");
  });
});
