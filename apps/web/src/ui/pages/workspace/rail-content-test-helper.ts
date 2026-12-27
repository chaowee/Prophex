import type { ReportRecordResponse } from "@/ui/domains/report/report-client";

/**
 * `RailContent` 两张测试文件共用的报告夹具。
 */
export function makeDeleteReport(id: string, overrides: Partial<ReportRecordResponse> = {}): ReportRecordResponse {
  return {
    report_id: id,
    task_id: `task_${id}`,
    symbol: "BTCUSDT",
    status: "completed" as const,
    output_language: "zh-CN" as const,
    created_at: "2026-07-15T00:00:00Z",
    updated_at: "2026-07-15T00:01:00Z",
    document_no: null,
    content_scope: null,
    summary: { direction: "long", confidence: "80%", thesis: "x", primary_timeframe: null, reference_timeframes: [] },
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
