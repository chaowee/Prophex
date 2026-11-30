import { cleanup, fireEvent, screen, within } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

const { loadReportDetail, loadReportOutcome, loadReports } = vi.hoisted(() => ({
  loadReportDetail: vi.fn(),
  loadReportOutcome: vi.fn(),
  loadReports: vi.fn(),
}));

vi.mock("./report-client", () => ({ loadReportDetail, loadReportOutcome, loadReports }));

import { renderWithUiLanguage } from "@/ui/testing/i18n-test-helper";

import { ReportPageView } from "./ReportPageView";
import { buildReportExportHtml } from "./report-export";
import { renderPage, reportRecord } from "./report-page-view-test-helper";

beforeEach(() => {
  vi.resetAllMocks();
  loadReports.mockResolvedValue({ items: [], total: 0 });
  loadReportOutcome.mockResolvedValue({
    report_id: "r_cur",
    symbol: "BTCUSDT",
    status: "not_applicable",
    invalidation_before_entry: false,
    tp1_reached: false,
    bars_evaluated: 0,
    note_code: "no_selected_plan",
  });
});

describe("ReportPageView neighbor navigation, deduplication, and prominent warnings", () => {
  it("renders historical comparison summary once and suppresses missing-comparison placeholder on jump link", async () => {
    loadReportDetail.mockImplementation((reportId: string) => {
      if (reportId === "r_cur") {
        return Promise.resolve(
          reportRecord("r_cur", {
            digest: {
              market_structure: ["箱体维持震荡。"],
              historical_comparison_summary: "较上一份报告：多头结构延续，失效位上移。",
            },
            reference: {
              report_id: "r_prev",
              comparison_summary: "较上一份报告：多头结构延续，失效位上移。",
            },
          }),
        );
      }
      return Promise.resolve(reportRecord("r_prev"));
    });

    const { onOpenReport } = renderPage("r_cur");

    const jumpBtn = await screen.findByRole("button", { name: "查看被引用报告" });
    expect(screen.getAllByText("较上一份报告：多头结构延续，失效位上移。")).toHaveLength(1);
    expect(screen.queryByText(/延续引用：/)).toBeNull();
    fireEvent.click(jumpBtn);
    expect(onOpenReport).toHaveBeenCalledWith("r_prev");
  });

  it("omits empty sentiment background card when derivatives_context is null and uses neutral absent-persona copy", async () => {
    loadReportDetail.mockResolvedValue(
      reportRecord("r_no_derivs", {
        derivatives_context: null,
        digest: {
          market_structure: ["主周期结构清晰。"],
        },
        persona_views: [
          {
            persona: "Technical",
            direction: "long",
            confidence: 0.75,
            summary_short: "技术面偏多",
            key_points: [{ point: "均线多头", evidence: "market_facts" }],
            risks: [],
          },
        ],
      }),
    );

    renderPage("r_no_derivs");

    await screen.findByTestId("report-thesis");
    expect(screen.queryByRole("heading", { name: "资金流与衍生品仓位" })).toBeNull();
    const missingLine = screen.getByTestId("report-persona-missing");
    expect(missingLine.textContent).toContain("本轮未包含：");
    expect(missingLine.textContent).not.toContain("未提交独立观点");
  });

  it("navigates via older_report_id and newer_report_id even when siblings page omits deep history", async () => {
    loadReports.mockResolvedValue({ items: [reportRecord("r_200")], total: 150 });
    loadReportDetail.mockResolvedValue(
      reportRecord("r_105", {
        older_report_id: "r_104",
        newer_report_id: "r_106",
      }),
    );

    const { onOpenReport } = renderPage("r_105");

    fireEvent.click(await screen.findByRole("button", { name: "更早一份" }));
    expect(onOpenReport).toHaveBeenCalledWith("r_104");
    fireEvent.click(screen.getByRole("button", { name: "更新一份" }));
    expect(onOpenReport).toHaveBeenCalledWith("r_106");
  });

  it("surfaces error and warning quality issues in the right rail while keeping report-details collapsed", async () => {
    loadReportDetail.mockResolvedValue(
      reportRecord("r_warn", {
        quality_score: { overall: 68, dimensions: { consistency: 70 } },
        quality_issues: [
          {
            type: "derived.trigger_breaks_grade",
            severity: "warning",
            detail: "现价成交下盈亏比不足，评级已回落。",
            location: "execution_plans.long_plan.entry_price_hint",
          },
          {
            type: "report_thesis_missing",
            severity: "info",
            detail: "提示级信息不占右栏告警位。",
            location: "summary",
          },
        ],
      }),
    );

    renderPage("r_warn");

    const rail = await screen.findByRole("complementary", { name: "数据栏" });
    const warningsList = within(rail).getByTestId("report-quality-warnings");
    expect(within(warningsList).getByText("现价成交下盈亏比不足，评级已回落。")).toBeTruthy();
    expect(within(warningsList).getByText("执行方案 · 偏多方案 · 参考入场价")).toBeTruthy();
    expect(within(warningsList).queryByText("提示级信息不占右栏告警位。")).toBeNull();

    const details = screen.getByTestId("report-details") as HTMLDetailsElement;
    expect(details.open).toBe(false);
  });

  it("uses UI chrome language for exported html lang while preserving prose lang attribute", async () => {
    loadReportDetail.mockResolvedValue(
      reportRecord("r_lang", {
        output_language: "zh-CN",
        summary: { direction: "long", confidence: "80%", thesis: "中文正文结论。" },
      }),
    );

    renderWithUiLanguage(
      <ReportPageView onBack={vi.fn()} onOpenReport={vi.fn()} reportId="r_lang" symbol="BTCUSDT" />,
      { language: "en-US" },
    );

    await screen.findByTestId("report-thesis");
    const exported = buildReportExportHtml("BTCUSDT report", "en-US") ?? "";
    expect(exported).toContain('<html lang="en-US">');
    expect(exported).toContain('lang="zh-CN"');
  });

  it("renders resting_watch honestly when Judge vetoes immediate execution", async () => {
    loadReportDetail.mockResolvedValue(
      reportRecord("r_rest", {
        summary: { direction: "neutral", confidence: "50%", thesis: "现价赔率不足，终审裁定中性，只挂右侧条件单。" },
        execution_plans: {
          ruling_state: "resting_watch",
          selected_direction: "neutral",
          selected_plan: null,
          resting_plan_id: "short_range",
          candidates: [
            {
              plan_id: "short_range",
              direction: "short",
              setup: "range_reversion",
              entry_zone: "73012.49 - 76168.80",
              entry_price_hint: "73012.49",
              stop_loss: "77074.82",
              invalidation_level: "77074.82",
              targets: ["61956.30"],
              rr: "2.74",
              grade: "C",
              status: "actionable",
            },
          ],
        },
      }),
    );

    renderPage("r_rest");

    const restingBanner = await screen.findByTestId("report-plan-resting-banner");
    expect(restingBanner.textContent).toContain("裁决置空立即执行 · 右侧观察预案：");
    expect(restingBanner.textContent).not.toContain("本次选定：");
  });

  it("says which stages were degraded, and stays quiet otherwise", async () => {
    loadReportDetail.mockResolvedValue(
      reportRecord("r1", { status: "completed", degraded_stages: ["technical", "long_round_1"] }),
    );

    renderPage("r1");

    const line = await screen.findByTestId("report-degraded");
    expect(line.textContent).toContain("本次有 2 个内容阶段降级");
    expect(line.textContent).toContain("技术面分析");
    expect(line.textContent).toContain("多头论证");

    cleanup();
    loadReportDetail.mockResolvedValue(reportRecord("r2", { status: "completed" }));
    renderPage("r2");
    await screen.findByTestId("report-thesis");
    expect(screen.queryByTestId("report-degraded")).toBeNull();
  });

  it("never labels non-live_price ladder rows as 当前价 when live_price is absent", async () => {
    loadReportDetail.mockResolvedValue(
      reportRecord("r_nolive", {
        live_price: null,
        price_ladder: [
          { price: "76168.80", roles: ["box_upper"], distance_pct: null, side: "at" },
          { price: "61956.30", roles: ["plan_tp1"], distance_pct: null, side: "at" },
        ],
      }),
    );

    renderPage("r_nolive");
    await screen.findByTestId("report-price-ladder");
    expect(screen.queryByTestId("report-price-ladder-anchor")).toBeNull();
    expect(screen.getByText("76,168.80")).toBeTruthy();
    expect(screen.getByText("61,956.30")).toBeTruthy();
  });
});
