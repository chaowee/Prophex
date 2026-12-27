import { render } from "@testing-library/react";
import { vi } from "vitest";

import { ReportPageView } from "./ReportPageView";
import type { ReportRecordResponse } from "@/ui/domains/report/report-client";

/** 报告整页测试与导出测试共用的夹具：一条报告记录，以及带两个回调的整页渲染入口。 */
export function reportRecord(reportId: string, overrides: Partial<ReportRecordResponse> = {}): ReportRecordResponse {
  return {
    report_id: reportId,
    task_id: `task_${reportId}`,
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

export function renderPage(reportId = "r1") {
  const onBack = vi.fn();
  const onOpenReport = vi.fn();
  render(<ReportPageView onBack={onBack} onOpenReport={onOpenReport} reportId={reportId} symbol="BTCUSDT" />);
  return { onBack, onOpenReport };
}
