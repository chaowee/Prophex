import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

const { loadReportDetail, loadReportOutcome, loadReports } = vi.hoisted(() => ({
  loadReportDetail: vi.fn(),
  loadReportOutcome: vi.fn(),
  loadReports: vi.fn(),
}));

vi.mock("./report-client", () => ({ loadReportDetail, loadReportOutcome, loadReports }));

import { ReportPageView } from "./ReportPageView";
import type { ReportRecordResponse } from "./report-client";

function reportRecord(reportId: string, overrides: Partial<ReportRecordResponse> = {}): ReportRecordResponse {
  return {
    report_id: reportId,
    task_id: `task_${reportId}`,
    symbol: "BTCUSDT",
    status: "completed",
    output_language: "zh-CN",
    created_at: "2026-10-22T00:00:00Z",
    updated_at: "2026-10-22T00:00:00Z",
    ...overrides,
  };
}

const provenance = {
  primary_timeframe: "1d",
  reference_timeframes: ["1w", "4h", "1h"],
  technical_input_keys: ["trend_context"],
  chart_content: {
    total: 2,
  },
  backgrounds: [],
  degradations: [
    {
      stage_id: "data_gathering",
      kind: "input" as const,
      reason: "market_derivatives_partial",
      missing_sources: 14,
      wait_ms: 60016,
      timeframe: null,
    },
  ],
};

function renderPage() {
  return render(<ReportPageView onBack={vi.fn()} onOpenReport={vi.fn()} reportId="r1" symbol="BTCUSDT" />);
}

beforeEach(() => {
  vi.resetAllMocks();
  loadReports.mockResolvedValue({ items: [reportRecord("r1")], total: 1 });
  loadReportOutcome.mockResolvedValue({
    report_id: "r1",
    symbol: "BTCUSDT",
    status: "not_applicable",
    invalidation_before_entry: false,
    tp1_reached: false,
    bars_evaluated: 0,
    note_code: "no_selected_plan",
  });
});

afterEach(() => {
  cleanup();
});

describe("ReportPageView input provenance", () => {
  it("puts the provenance block into the collapsed data-details layer", async () => {
    loadReportDetail.mockResolvedValue(reportRecord("r1", { provenance }));
    renderPage();

    const details = (await screen.findByTestId("report-details")) as HTMLDetailsElement;
    expect(details.open).toBe(false);
    expect(details.textContent).toContain("本次输入");
    expect(details.textContent).toContain("衍生品数据不完整");
    //：画布账只住数据明细，不再作为正文卡出现。
    expect(screen.queryByRole("region", { name: "画布输入" })).toBeNull();
  });

  it("lists per-asset readout status and explicit persona citations in the details ledger", async () => {
    loadReportDetail.mockResolvedValue(
      reportRecord("r1", {
        provenance: {
          ...provenance,
          canvas_evidence: {
            entries: [
              {
                asset_id: "a1",
                kind: "trend_line",
                readout: "geometry",
                readout_status: "unavailable",
                unavailable_reason: "anchor_outside_window",
                projected: false,
                time_span_collapsed: false,
                citations: [],
              },
              {
                asset_id: "a2",
                kind: "fibonacci_retracement",
                readout: "fibonacci",
                readout_status: "ok",
                projected: false,
                time_span_collapsed: false,
                citations: [{ persona: "Long", via: ["structured", "evidence"] }],
              },
            ],
            uncited_asset_ids: ["a1"],
          },
        },
      }),
    );
    renderPage();

    await screen.findByTestId("report-thesis");
    const details = screen.getByTestId("report-details");
    expect(details.textContent).toContain("画布输入");
    expect(details.textContent).toContain("共 2 条 · 1 条有可用读数 · 1 条被角色引用");
    expect(details.textContent).toContain("趋势线");
    expect(details.textContent).toContain("不可读（锚点超出计算窗口）");
    expect(details.textContent).toContain("未被角色引用");
    expect(details.textContent).toContain("斐波那契回撤");
    expect(details.textContent).toContain("可读");
    expect(details.textContent).toContain("多头（声明使用/明确引用）");
    expect(screen.queryByRole("region", { name: "画布输入" })).toBeNull();
  });

  it("says the chart is empty in the details ledger without calling it a data gap", async () => {
    loadReportDetail.mockResolvedValue(
      reportRecord("r1", {
        provenance: {
          ...provenance,
          chart_content: {
            total: 0,
          },
          canvas_evidence: {
            entries: [],
            uncited_asset_ids: [],
          },
        },
      }),
    );
    renderPage();

    await screen.findByTestId("report-thesis");
    const details = screen.getByTestId("report-details");
    expect(details.textContent).toContain("图上没有资产；这不是数据缺失。");
  });

  it("does not render the section when an old report has no provenance", async () => {
    loadReportDetail.mockResolvedValue(reportRecord("r1"));
    renderPage();

    await screen.findByTestId("report-thesis");
    expect(screen.queryByText("本次输入")).toBeNull();
    expect(screen.queryByRole("region", { name: "画布输入" })).toBeNull();
  });
});
