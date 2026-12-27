import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import * as reportClient from "@/ui/domains/report/report-client";
import { ReportDecisionStamp } from "./ReportDecisionStamp";

describe("ReportDecisionStamp", () => {
  beforeEach(() => {
    vi.restoreAllMocks();
  });

  it("saves, updates note, and clears personal decision stamp cleanly", async () => {
    const upsertSpy = vi.spyOn(reportClient, "upsertReportDecision").mockResolvedValue({
      report_id: "rpt_1",
      status: "adopted",
      note: "照单挂单",
      updated_at: "2026-06-01T12:00:00Z",
    });
    const deleteSpy = vi.spyOn(reportClient, "deleteReportDecision").mockResolvedValue(undefined);

    render(<ReportDecisionStamp reportId="rpt_1" />);
    fireEvent.click(screen.getByRole("button", { name: "采纳执行" }));

    await waitFor(() => {
      expect(upsertSpy).toHaveBeenCalledWith("rpt_1", { status: "adopted", note: null });
      expect(screen.getByLabelText("决定备注")).toBeTruthy();
    });

    fireEvent.change(screen.getByLabelText("决定备注"), { target: { value: "照单挂单" } });
    fireEvent.click(screen.getByRole("button", { name: "保存备注" }));
    await waitFor(() => {
      expect(upsertSpy).toHaveBeenLastCalledWith("rpt_1", { status: "adopted", note: "照单挂单" });
    });

    fireEvent.click(screen.getByRole("button", { name: "采纳执行" }));
    await waitFor(() => {
      expect(deleteSpy).toHaveBeenCalledWith("rpt_1");
    });
  });
});
