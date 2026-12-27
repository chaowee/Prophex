import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import type { ReportRecordResponse } from "@/ui/domains/report/report-client";
import { WorkspaceOfflineCenter } from "./WorkspaceOfflineCenter";

const REPORT = {
  report_id: "rpt_1",
  task_id: "task_1",
  symbol: "BTCUSDT",
  status: "completed",
  created_at: "2026-07-23T09:00:00Z",
  updated_at: "2026-07-23T09:00:00Z",
  summary: { direction: "short", confidence: "42%", thesis: "" },
} as unknown as ReportRecordResponse;

function renderCenter({
  reports = [] as ReportRecordResponse[],
  onFocusSymbolSearch,
}: {
  reports?: ReportRecordResponse[];
  onFocusSymbolSearch?: () => void;
} = {}) {
  const onOpenReport = vi.fn();
  render(
    <WorkspaceOfflineCenter
      statusCard={<div data-testid="status-card">行情连接状态</div>}
      symbol="BTCUSDT"
      timeframe="1d"
      reports={reports}
      onOpenReport={onOpenReport}
      onFocusSymbolSearch={onFocusSymbolSearch}
    />,
  );
  return { onOpenReport };
}

describe("WorkspaceOfflineCenter", () => {
  it("puts the status in a top bar and the context/action in the body", () => {
    const onFocusSymbolSearch = vi.fn();
    const { onOpenReport } = renderCenter({ reports: [REPORT], onFocusSymbolSearch });

    const center = screen.getByRole("region", { name: "主观交易画布（图表）" });
    expect(center.querySelector(".workspace-canvas__status-bar")?.textContent).toContain("行情连接状态");
    expect(screen.getByText("BTCUSDT · 1天")).toBeTruthy();
    expect(screen.getByText("行情恢复后会在这里显示 K 线")).toBeTruthy();
    expect(screen.getByText(/最近报告：偏空 · 42%/)).toBeTruthy();

    fireEvent.click(screen.getByRole("button", { name: "打开最近报告" }));
    expect(onOpenReport).toHaveBeenCalledWith("rpt_1");
    fireEvent.click(screen.getByRole("button", { name: "切换交易对" }));
    expect(onFocusSymbolSearch).toHaveBeenCalledTimes(1);
  });

  it("omits the report action when there is no report, and keeps the symbol action", () => {
    const onFocusSymbolSearch = vi.fn();
    renderCenter({ onFocusSymbolSearch });

    expect(screen.getByText("等待期间也可以切换到其他交易对。")).toBeTruthy();
    expect(screen.queryByRole("button", { name: "打开最近报告" })).toBeNull();
    expect(screen.getByRole("button", { name: "切换交易对" })).toBeTruthy();
  });

  it("does not render a dead switch action without a focus handle", () => {
    renderCenter();

    expect(screen.queryByRole("button", { name: "切换交易对" })).toBeNull();
    expect(screen.queryByRole("button", { name: "打开最近报告" })).toBeNull();
  });
});
