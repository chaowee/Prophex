import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import { ReportRailContent } from "./RailContent";
import { makeDeleteReport } from "./rail-content-test-helper";

/**
 * 报告列表**那一行本身**的两条行为：点行只选中、进整页由行尾的动作负责；
 * 行卡的样子只挂在行自己身上，不许打到行尾的动作按钮上。
 *
 * 单独一张文件是行数预算的结果（`RailContent.test.tsx` 加到这两条就越过 500 行）——
 * 拆的是纯行数，夹具与断言逐字未改。
 */
describe("报告列表那一行", () => {
  it("keeps the row's card styling off the trailing actions ", () => {
    // 行卡的样子挂在行自己的类上（`report-rail__row`）：此前是 `.report-rail__list button`
    // 这条后代选择器，把行尾的「打开」「删除」也画成了 56px 高、12px 圆角的卡片——
    // 一行读起来是三个盒子并排，而不是"一行 + 两个动作"。
    const report = makeDeleteReport("rpt_row");
    render(
      <ReportRailContent
        reports={[report]}
        selectedReportId={report.report_id}
        onSelectReport={() => undefined}
        onOpenReport={vi.fn()}
        onDeleteReport={vi.fn()}
      />,
    );

    const row = screen.getByRole("button", { name: /偏多/ });
    expect(row.className).toContain("report-rail__row");
    expect(row.className).toContain("is-selected");
    for (const name of ["打开", "删除"]) {
      const action = screen.getByRole("button", { name: new RegExp(name) });
      expect(action.className).not.toContain("report-rail__row");
    }
  });

  it("keeps the two intents apart: the row selects, the 打开 button opens the page ", () => {
    // 此前这两件事捆在一次点击上：点行 = 选中 + 跳整页，于是"想切右栏建议"的人必然被弹走，
    // 回到工作台才看得到它换了。现在点行只选中，进整页由行尾那个动作负责。
    const onSelectReport = vi.fn();
    const onOpenReport = vi.fn();
    const report = makeDeleteReport("rpt_only");
    render(
      <ReportRailContent
        reports={[report]}
        selectedReportId=""
        onSelectReport={onSelectReport}
        onOpenReport={onOpenReport}
      />,
    );

    fireEvent.click(screen.getByRole("button", { name: /偏多/ }));
    expect(onSelectReport).toHaveBeenCalledWith("rpt_only");
    expect(onOpenReport).not.toHaveBeenCalled();

    // 「打开」两件都做：进页面前先选中，回来时右栏已经是这一份（不会"读的是 B、右栏写着 A"）。
    fireEvent.click(screen.getByRole("button", { name: "打开" }));
    expect(onOpenReport).toHaveBeenCalledWith("rpt_only");
    expect(onSelectReport).toHaveBeenCalledTimes(2);
  });

  it("displays primary timeframe and selected plan summary when carried on the list item", () => {
    const report = makeDeleteReport("rpt_meta", {
      summary: {
        direction: "long",
        confidence: "82%",
        thesis: "4h 结构维持上行",
        primary_timeframe: "4h",
        reference_timeframes: [],
      },
      selected_plan_setup: "trend_continuation",
      selected_plan_grade: "B",
    });
    render(<ReportRailContent reports={[report]} selectedReportId={report.report_id} onSelectReport={vi.fn()} />);

    const row = screen.getByRole("button", { name: /偏多 · 82%/ });
    expect(row.textContent).toContain("4小时");
    expect(screen.getByTestId("report-row-plan").textContent).toBe("趋势承接 · 可执行·中");
  });
});
