import type { ReportRecordResponse } from "./report-client";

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
    summary: { direction: "long", confidence: "80%", thesis: "x" },
    ...overrides,
  };
}
