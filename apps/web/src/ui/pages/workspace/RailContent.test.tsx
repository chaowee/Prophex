import { act, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import { ReportRailContent } from "./RailContent";
import type { ReportRecordResponse } from "@/ui/domains/report/report-client";
import { makeDeleteReport } from "./rail-content-test-helper";
import { formatTimestampOrDash } from "@/ui/lib/presentation";

/** 渲染带删除能力的侧栏卡片，替那几条 delete-confirm 用例收掉重复的组装样板。 */
function renderDeleteRail(
  report: ReportRecordResponse,
  {
    onDeleteReport,
  }: {
    onDeleteReport?: (reportId: string) => Promise<string | null>;
  },
) {
  render(
    <ReportRailContent
      reports={[report]}
      selectedReportId={report.report_id}
      onSelectReport={() => undefined}
      onDeleteReport={onDeleteReport}
    />,
  );
}

afterEach(() => {
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});

describe("报告详情的读失败", () => {
  it("说出详情这次没读到，并把重读的入口摆在那里", () => {
    const onRetryDetail = vi.fn();
    const report = makeDeleteReport("rpt_stale");
    render(
      <ReportRailContent
        reports={[report]}
        selectedReportId={report.report_id}
        onSelectReport={() => undefined}
        detailError={{ kind: "key", zh: "报告详情这次没读到" }}
        onRetryDetail={onRetryDetail}
      />,
    );
    expect(screen.getByText("报告详情这次没读到")).toBeTruthy();
    // 列表还在（读失败的是详情，不是列表），重读点了真的会回调。
    expect(screen.getByRole("button", { name: "重试" })).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "重试" }));
    expect(onRetryDetail).toHaveBeenCalledTimes(1);
  });

  it("没有重读的回调时不给一个点了没反应的「重试」", () => {
    // 「重试」以"有没有可重做的那一次"为条件：永远可点却点了没反应，界面就在撒谎（AGENTS §2）。
    const report = makeDeleteReport("rpt_no_retry");
    render(
      <ReportRailContent
        reports={[report]}
        selectedReportId={report.report_id}
        onSelectReport={() => undefined}
        detailError={{ kind: "key", zh: "报告详情这次没读到" }}
      />,
    );
    expect(screen.getByText("报告详情这次没读到")).toBeTruthy();
    expect(screen.queryByRole("button", { name: "重试" })).toBeNull();
  });
});

describe("renderRailContent", () => {
  it("explains the empty report state without a decorative placeholder", () => {
    render(<ReportRailContent reports={[]} selectedReportId="" onSelectReport={() => undefined} />);
    expect(screen.getByText("暂无分析报告")).toBeTruthy();
    const emptyState = screen.getByTestId("report-rail-empty");
    expect(emptyState.getAttribute("aria-live")).toBe("polite");
    expect(emptyState.querySelector("svg")).toBeNull();
  });

  it("reports a failed report fetch instead of claiming there are no reports", () => {
    const onRetryReports = vi.fn();
    render(
      <ReportRailContent
        reports={[]}
        selectedReportId=""
        onSelectReport={() => undefined}
        reportsError={{ kind: "key", zh: "报告列表请求失败：network_error" }}
        onRetryReports={onRetryReports}
      />,
    );

    // 拉取失败 ≠ 从未分析过：不能复用「暂无分析报告」这套文案。
    expect(screen.queryByText("暂无分析报告")).toBeNull();
    expect(screen.getByText("报告列表加载失败")).toBeTruthy();
    expect(screen.getByTestId("reports-error-detail").textContent).toBe("报告列表请求失败：network_error");

    fireEvent.click(screen.getByTestId("retry-reports"));
    expect(onRetryReports).toHaveBeenCalledTimes(1);
  });

  it("says the list is still being read instead of claiming there are no reports", () => {
    render(<ReportRailContent reports={[]} selectedReportId="" onSelectReport={() => undefined} isLoadingReports />);
    // 「暂无分析报告」说的是"读回来是空的"；首帧读取还在飞时没人确认过这件事。
    expect(screen.getByTestId("report-rail-loading").textContent).toContain("正在读取报告列表");
    expect(screen.queryByText("暂无分析报告")).toBeNull();
    expect(screen.queryByText("报告列表加载失败")).toBeNull();
  });

  it("keeps the failure sentence above the loading one", () => {
    render(
      <ReportRailContent
        reports={[]}
        selectedReportId=""
        onSelectReport={() => undefined}
        reportsError={{ kind: "key", zh: "报告列表请求失败：network_error" }}
        isLoadingReports
      />,
    );
    // 读失败时那一格永远不会被标成"读回来了"，所以加载支若排在前面会把失败永久盖掉。
    expect(screen.getByText("报告列表加载失败")).toBeTruthy();
    expect(screen.queryByTestId("report-rail-loading")).toBeNull();
  });

  it("lists each report as a row, and the body lives in the report page ", () => {
    const report: ReportRecordResponse = {
      report_id: "rpt_live_123",
      task_id: "task_live_123",
      symbol: "BTCUSDT",
      status: "completed",
      output_language: "zh-CN",
      created_at: "2026-07-15T00:00:00Z",
      updated_at: "2026-07-15T00:01:00Z",
      document_no: null,
      content_scope: null,
      summary: {
        direction: "long",
        confidence: "80%",
        thesis: "Technical confirmation is pending.",
        primary_timeframe: null,
        reference_timeframes: [],
      },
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
    };
    render(
      <ReportRailContent reports={[report]} selectedReportId={report.report_id} onSelectReport={() => undefined} />,
    );

    expect(screen.getByRole("heading", { name: "BTCUSDT 报告" })).toBeTruthy();
    expect(screen.getByText("偏多 · 80%")).toBeTruthy();
    // 正文（结论/市场背景/信号流/角色分歧）搬进整页了：栏内不该再出现它们——
    // 这一条就是那条边界的守卫（正页那一侧由 `ReportPageView.test.tsx` 钉）。
    expect(screen.queryByTestId("report-thesis")).toBeNull();
    expect(screen.queryByText("市场背景")).toBeNull();
    expect(screen.queryByText("信号事件流")).toBeNull();
    expect(screen.queryByText("角色分歧")).toBeNull();
  });

  it("does not invent a direction for a report that never stated one", () => {
    const base = makeDeleteReport("rpt_1", { summary: null });
    // 有方向：照说（偏多）。
    const withDirection = makeDeleteReport("rpt_1", {
      summary: {
        direction: "long",
        confidence: "78%",
        thesis: "结构保持上行。",
        primary_timeframe: null,
        reference_timeframes: [],
      },
    });
    // 有 summary 但方向是 neutral：系统真的判了「观察」，照说。
    const neutral = makeDeleteReport("rpt_2", {
      summary: {
        direction: "neutral",
        confidence: "51%",
        thesis: "等待确认。",
        primary_timeframe: null,
        reference_timeframes: [],
      },
    });
    const { rerender } = render(
      <ReportRailContent reports={[withDirection, neutral]} selectedReportId="" onSelectReport={vi.fn()} />,
    );
    expect(screen.getByText("偏多 · 78%")).toBeTruthy();
    expect(screen.getByText("观察 · 51%")).toBeTruthy();

    // 没有 summary：不得编出「观察」，只如实说状态。
    rerender(<ReportRailContent reports={[base]} selectedReportId="" onSelectReport={vi.fn()} />);
    expect(screen.queryByText(/观察/)).toBeNull();
    expect(screen.getByText("已完成")).toBeTruthy();
  });

  it("marks a report that arrived during this session until the user clicks it", () => {
    const first = makeDeleteReport("rpt_1", { summary: null });
    const arrived = makeDeleteReport("rpt_2", { summary: null, updated_at: "2026-09-13T00:10:00Z" });
    const onSelectReport = vi.fn();
    const { rerender } = render(
      <ReportRailContent reports={[first]} selectedReportId="" onSelectReport={onSelectReport} />,
    );
    // 首次渲染时没有"新"可言：还没有对照物。
    expect(screen.queryByText("新")).toBeNull();

    rerender(<ReportRailContent reports={[arrived, first]} selectedReportId="" onSelectReport={onSelectReport} />);
    const marker = screen.getByText("新");
    // 标记必须挂在**新到的那一份**卡上（列表最新在前）。时刻走共用读法，
    // 期望值同源计算——锁"这一段在"，不锁某个时区的字面量。
    expect(marker.closest("button")?.textContent).toContain(formatTimestampOrDash(arrived.updated_at));
    // 没有 summary 的报告**不得**显示方向（「观察」是系统从未给出的结论），只说状态。
    expect(marker.closest("button")?.textContent).toContain("已完成");
    expect(screen.queryByText("观察 · 已完成")).toBeNull();

    fireEvent.click(marker);
    expect(onSelectReport).toHaveBeenCalledWith("rpt_2");
    expect(screen.queryByText("新")).toBeNull();
  });

  it("deletes a report after confirmation and passes only the report id", async () => {
    const onDeleteReport = vi.fn().mockResolvedValue(null);
    renderDeleteRail(makeDeleteReport("rpt_delete"), { onDeleteReport });

    fireEvent.click(screen.getByRole("button", { name: /删除/ }));
    expect(screen.getByText("此操作不可撤销。")).toBeTruthy();
    await act(async () => {
      fireEvent.click(screen.getByRole("button", { name: "确认删除" }));
    });
    // 报告建议不落图：删除没有"图层怎么处置"那一问。
    expect(onDeleteReport).toHaveBeenCalledWith("rpt_delete");
    expect(onDeleteReport.mock.calls[0]).toHaveLength(1);
  });

  it("shows the report subject details and focuses cancel", () => {
    const onDeleteReport = vi.fn().mockResolvedValue(null);
    renderDeleteRail(makeDeleteReport("rpt_details"), { onDeleteReport });

    fireEvent.click(screen.getByRole("button", { name: /删除/ }));

    const dialog = screen.getByRole("dialog", { name: "删除报告" });
    expect(within(dialog).getByText("BTCUSDT")).toBeTruthy();
    expect(within(dialog).getByText("已完成")).toBeTruthy();
    expect(document.activeElement).toBe(within(dialog).getByRole("button", { name: "取消" }));
  });

  it("keeps the dialog open when the delete throws", async () => {
    const onDeleteReport = vi.fn().mockRejectedValue(new Error("boom"));
    renderDeleteRail(makeDeleteReport("rpt_throw"), { onDeleteReport });

    fireEvent.click(screen.getByRole("button", { name: /删除/ }));
    fireEvent.click(screen.getByRole("button", { name: "确认删除" }));

    await waitFor(() => expect(onDeleteReport).toHaveBeenCalledWith("rpt_throw"));
    await waitFor(() => expect(screen.getByRole("button", { name: "确认删除" })).toBeTruthy());
    expect(screen.getByRole("dialog", { name: "删除报告" })).toBeTruthy();
  });

  it("falls back to a generic delete label when the report timestamp is invalid", async () => {
    const onDeleteReport = vi.fn().mockResolvedValue(null);
    renderDeleteRail(makeDeleteReport("rpt_bad_date", { updated_at: "not-a-date" }), { onDeleteReport });

    fireEvent.click(screen.getByRole("button", { name: "删除报告" }));
    await act(async () => {
      fireEvent.click(screen.getByRole("button", { name: "确认删除" }));
    });
    expect(onDeleteReport).toHaveBeenCalledWith("rpt_bad_date");
  });

  it("keeps the report when the delete confirmation is dismissed", () => {
    const onDeleteReport = vi.fn().mockResolvedValue(null);
    renderDeleteRail(makeDeleteReport("rpt_keep"), { onDeleteReport });

    fireEvent.click(screen.getByRole("button", { name: /删除/ }));
    fireEvent.click(screen.getByRole("button", { name: "取消" }));
    expect(onDeleteReport).not.toHaveBeenCalled();
  });

  it("holds the dialog open with 正在删除 while the delete is in flight ", async () => {
    // 此前：点「确认删除」框立刻关，屏幕上一点变化都没有——用户会怀疑没点上而再点一次。
    let settle: ((value: string | null) => void) | undefined;
    const onDeleteReport = vi.fn(
      () =>
        new Promise<string | null>((resolve) => {
          settle = resolve;
        }),
    );
    renderDeleteRail(makeDeleteReport("rpt_slow"), { onDeleteReport });

    fireEvent.click(screen.getByRole("button", { name: /删除/ }));
    fireEvent.click(screen.getByRole("button", { name: "确认删除" }));

    const busy = screen.getByRole("button", { name: "正在删除…" }) as HTMLButtonElement;
    expect(busy.disabled).toBe(true);
    expect(busy.getAttribute("aria-busy")).toBe("true");
    // 取消这时也按住：框不该在这一次请求落地前被关掉。
    expect((screen.getByRole("button", { name: "取消" }) as HTMLButtonElement).disabled).toBe(true);
    // 在飞时再点一次不发第二次请求。
    fireEvent.click(busy);
    expect(onDeleteReport).toHaveBeenCalledTimes(1);

    await act(async () => settle?.(null));
    await waitFor(() => expect(screen.queryByText("此操作不可撤销。")).toBeNull());
  });

  it("keeps the dialog open when the delete fails; the toast owns the reason", async () => {
    // 失败 → 框留着，用户能重试；原因由控制器的常驻 toast 说，框里不再重复。
    const onDeleteReport = vi.fn().mockResolvedValue("报告正被后续报告接力引用，无法删除。");
    renderDeleteRail(makeDeleteReport("rpt_delete"), { onDeleteReport });

    fireEvent.click(screen.getByRole("button", { name: /删除/ }));
    fireEvent.click(screen.getByRole("button", { name: "确认删除" }));

    await waitFor(() => expect(onDeleteReport).toHaveBeenCalledWith("rpt_delete"));
    // 请求 promise 落地不等于 React 已重渲染：等失败态回到可重试的「确认删除」再断言。
    await waitFor(() => {
      expect(screen.getByRole("dialog")).toBeTruthy();
      expect(screen.getByRole("button", { name: "确认删除" })).toBeTruthy();
    });
  });
});

describe("列表可达性与承接关系", () => {
  it("says how many are loaded out of the real total, and offers the older page", () => {
    const onLoadMoreReports = vi.fn();
    const reports = [makeDeleteReport("rpt_3"), makeDeleteReport("rpt_2")];
    render(
      <ReportRailContent
        hasMoreReports
        onLoadMoreReports={onLoadMoreReports}
        reports={reports}
        reportsTotal={7}
        selectedReportId=""
        onSelectReport={() => undefined}
      />,
    );

    // 已载入数与真总数分开说：拿已载入数冒充总数，"还有更早的"就被吞掉了。
    expect(screen.getByText("已载入 2 份（共 7 份）")).toBeTruthy();
    fireEvent.click(screen.getByTestId("load-more-reports"));
    expect(onLoadMoreReports).toHaveBeenCalledTimes(1);
  });

  it("holds the older-page button while it is reading, and says so when it fails", () => {
    const reports = [makeDeleteReport("rpt_3")];
    const { rerender } = render(
      <ReportRailContent
        hasMoreReports
        isLoadingMoreReports
        onLoadMoreReports={vi.fn()}
        reports={reports}
        reportsTotal={7}
        selectedReportId=""
        onSelectReport={() => undefined}
      />,
    );

    const busy = screen.getByTestId("load-more-reports") as HTMLButtonElement;
    expect(busy.disabled).toBe(true);
    expect(busy.textContent).toContain("读取中…");

    rerender(
      <ReportRailContent
        hasMoreReports
        loadMoreReportsError={{ kind: "key", zh: "更早的报告这次没读到" }}
        onLoadMoreReports={vi.fn()}
        reports={reports}
        reportsTotal={7}
        selectedReportId=""
        onSelectReport={() => undefined}
      />,
    );
    expect(screen.getByText("更早的报告这次没读到")).toBeTruthy();
  });

  it("says what each report continues from, without inventing a time it cannot see", () => {
    const base = makeDeleteReport("rpt_new", { reference_report_id: "rpt_old" });
    const parent = makeDeleteReport("rpt_old", { updated_at: "2026-07-14T00:00:00Z" });
    const { rerender } = render(
      <ReportRailContent reports={[base, parent]} selectedReportId="" onSelectReport={() => undefined} />,
    );

    // 被引用那份就在这一页里：给它的时间。
    expect(screen.getByText(`引自 ${formatTimestampOrDash(parent.updated_at)}`)).toBeTruthy();

    // 不在这一页里（历史很深，或已被删）：只说"更早的一份"——查不到不等于它不存在。
    rerender(<ReportRailContent reports={[base]} selectedReportId="" onSelectReport={() => undefined} />);
    expect(screen.getByText("引自 更早的一份")).toBeTruthy();
  });
});
