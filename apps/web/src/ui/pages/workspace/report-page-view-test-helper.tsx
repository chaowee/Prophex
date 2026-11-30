import { render } from "@testing-library/react";
import { vi } from "vitest";

import { ReportPageView } from "./ReportPageView";
import type { ReportRecordResponse } from "./report-client";

/**
 * 报告整页的两册测试（`ReportPageView.test.tsx` / `.states.test.tsx`）
 * 共用的夹具：一条报告记录，以及带两个回调的整页渲染入口。
 */
export function reportRecord(reportId: string, overrides: Partial<ReportRecordResponse> = {}): ReportRecordResponse {
  return {
    report_id: reportId,
    task_id: `task_${reportId}`,
    symbol: "BTCUSDT",
    status: "completed",
    output_language: "zh-CN",
    created_at: "2026-09-13T00:00:00Z",
    updated_at: "2026-09-13T00:00:00Z",
    ...overrides,
  };
}

export function renderPage(reportId = "r1") {
  const onBack = vi.fn();
  const onOpenReport = vi.fn();
  render(<ReportPageView onBack={onBack} onOpenReport={onOpenReport} reportId={reportId} symbol="BTCUSDT" />);
  return { onBack, onOpenReport };
}
