import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import type { ReportRecordResponse } from "@/ui/domains/report/report-client";
import { HistoryReferenceModal } from "./HistoryReferenceModal";

function report(overrides: Partial<ReportRecordResponse> = {}): ReportRecordResponse {
  return {
    report_id: "rpt_1",
    task_id: "task_1",
    symbol: "BTCUSDT",
    status: "completed",
    output_language: "zh-CN",
    created_at: "2026-09-13T00:00:00Z",
    updated_at: "2026-09-13T00:00:00Z",
    document_no: null,
    content_scope: null,
    summary: null,
    digest: null,
    structured_levels: null,
    price_ladder: [],
    signal_events: [],
    persona_views: [],
    sentiment_states: null,
    execution_plans: null,
    segment_context: null,
    timeframe_alignment: null,
    position_result: null,
    quality_score: null,
    quality_issues: [],
    data_quality: null,
    derivatives_context: null,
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
    ...overrides,
  };
}

function renderModal(props: Partial<Parameters<typeof HistoryReferenceModal>[0]> = {}) {
  return render(
    <HistoryReferenceModal
      open
      onOpenChange={vi.fn()}
      reports={[]}
      selectedReportId=""
      onSelect={vi.fn()}
      {...props}
    />,
  );
}

describe("HistoryReferenceModal", () => {
  it("says the list failed to load instead of claiming there is nothing to reference", () => {
    const onRetryReports = vi.fn();
    renderModal({ reportsError: { kind: "key", zh: "报告列表当前不可达。" }, onRetryReports });

    // 实机同族缺陷：报告栏曾把"请求失败"渲染成「暂无分析报告」，弹窗漏改了同一处。
    expect(screen.queryByText("当前交易对暂无可引用的历史报告。")).toBeNull();
    expect(screen.getByText("报告列表加载失败")).toBeTruthy();
    expect(screen.getByText("报告列表当前不可达。")).toBeTruthy();

    fireEvent.click(screen.getByRole("button", { name: "重试" }));
    expect(onRetryReports).toHaveBeenCalledTimes(1);
  });

  it("keeps the plain empty copy when the fetch succeeded and there is genuinely nothing", () => {
    renderModal({ reports: [], reportsError: null });

    expect(screen.getByText("当前交易对暂无可引用的历史报告。")).toBeTruthy();
    expect(screen.queryByText("报告列表加载失败")).toBeNull();
  });

  it("says the list is still being read instead of claiming there is nothing referenceable", () => {
    renderModal({ reports: [], reportsError: null, isLoadingReports: true });

    // 「暂无可引用」说的是"读回来是空的"；首帧还没答话时没人确认过它。
    expect(screen.getByRole("status").textContent).toContain("正在读取报告列表");
    expect(screen.queryByText("当前交易对暂无可引用的历史报告。")).toBeNull();
  });

  it("does not invent a direction for a report whose summary is missing", () => {
    renderModal({ reports: [report()] });

    // 没有 summary 就如实说报告状态；弹窗不再有正文，也不该出现「观察」或「未提供摘要」。
    expect(screen.queryByText("观察")).toBeNull();
    expect(screen.getByText("已完成")).toBeTruthy();
    expect(screen.queryByText("未提供摘要。")).toBeNull();
  });

  it("shows direction · confidence without putting the thesis in the list", () => {
    renderModal({
      reports: [
        report({
          summary: {
            direction: "long",
            confidence: "78%",
            thesis: "结构保持上行。",
            primary_timeframe: null,
            reference_timeframes: [],
          },
        }),
      ],
    });

    expect(screen.getByText("偏多 · 78%")).toBeTruthy();
    expect(screen.queryByText("结构保持上行。")).toBeNull();
  });

  it("marks the selected row the same way as the report list", () => {
    renderModal({
      reports: [
        report({
          report_id: "rpt_1",
          summary: {
            direction: "long",
            confidence: "78%",
            thesis: "结构保持上行。",
            primary_timeframe: null,
            reference_timeframes: [],
          },
        }),
      ],
      selectedReportId: "rpt_1",
    });

    const row = screen.getByRole("button", { name: /偏多 · 78%/ });
    expect(row.getAttribute("aria-current")).toBe("true");
    expect(row.className).toContain("history-reference__row");
    expect(row.className).toContain("is-selected");
    // 弹窗用 narrow + 自己的两列行，不再把 360px 右栏行拉满 704px。
    expect(screen.getByRole("dialog").className).toContain("w-[min(620px");
    expect(row.className).not.toContain("report-rail__row");
  });

  it("displays primary_timeframe and partial status in reference rows", () => {
    renderModal({
      reports: [
        report({
          report_id: "rpt_tf",
          status: "partial",
          summary: {
            direction: "short",
            confidence: "65%",
            thesis: "偏空。",
            primary_timeframe: "4h",
            reference_timeframes: [],
          },
        }),
      ],
    });

    const row = screen.getByRole("button", { name: /偏空 · 65% · 部分结果/ });
    expect(row.textContent).toContain("4小时");
  });

  it("displays 3-state ruling and setup summary alongside direction and confidence", () => {
    renderModal({
      reports: [
        report({
          report_id: "rpt_resting",
          ruling_state: "resting_watch",
          summary: {
            direction: "neutral",
            confidence: "50%",
            thesis: "观察。",
            primary_timeframe: "1d",
            reference_timeframes: [],
          },
          execution_plans: {
            selected_direction: "neutral",
            ruling_state: "resting_watch",
            resting_plan_id: "short_range",
            candidates: [
              {
                plan_id: "short_range",
                direction: "short",
                setup: "range_reversion",
                entry_zone: "73012.49 - 76168.80",
                entry_price_hint: "73012.49",
                status: "watch_only",
                grade: "C",
                targets: ["61956.30"],
                stop_loss: null,
                invalidation_level: null,
                target_refs: [],
                selected_target: null,
                rr: null,
                trigger_price: null,
                trigger_state: null,
                current_price: null,
                current_rr: null,
                current_grade: null,
                current_pricing_state: null,
                structure_penalty: null,
                rationale: null,
                watch_only_reason: null,
              },
            ],
            long_plan: null,
            short_plan: null,
            selected_plan: null,
            plan_map: null,
            resting_plan: null,
            resting_plan_map: null,
          },
        }),
      ],
    });

    const row = screen.getByRole("button", { name: /观察 · 50%/ });
    expect(row.textContent).toContain("右侧挂单观察 · 区间回踩");
  });
});
