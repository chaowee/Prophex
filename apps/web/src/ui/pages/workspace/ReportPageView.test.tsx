import { cleanup, fireEvent, screen, waitFor, within } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

const { loadReportDetail, loadReportOutcome, loadReports } = vi.hoisted(() => ({
  loadReportDetail: vi.fn(),
  loadReportOutcome: vi.fn(),
  loadReports: vi.fn(),
}));

// 整页自己拉数据（详情按 id + 实盘核验 + 一页列表做前后导航）：只换这三个请求函数，其余保持真身。
vi.mock("./report-client", () => ({ loadReportDetail, loadReportOutcome, loadReports }));

import { GatewayRequestError } from "@/ui/lib/gateway-client";

import { renderPage, reportRecord } from "./report-page-view-test-helper";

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

describe("报告整页", () => {
  it("reads the report by id and renders it as a document flow of labeled sections", async () => {
    loadReportDetail.mockResolvedValue(
      reportRecord("r1", {
        summary: { direction: "long", confidence: "80%", thesis: "结构保持上行。" },
        structured_levels: { observation_zone: "57758 – 62202", invalidation_level: "55877" },
        derivatives_context: {
          funding_observation_window: "recent_3_settlements",
          open_interest_observation_windows: { "5m": "latest_two_points" },
          premium_observation_window: "1h_x_24",
          funding_rate: "0.0001",
          open_interest_horizons: { "5m": "1.2%" },
          premium_index: "0.01",
          premium_index_trend: "rising",
          sentiment_collection_status: "complete",
        },
      }),
    );

    renderPage("r1");

    expect((await screen.findByTestId("report-thesis")).textContent).toContain("结构保持上行。");
    expect(loadReportDetail).toHaveBeenCalledWith("r1", expect.objectContaining({ signal: expect.any(AbortSignal) }));
    expect(screen.getByRole("heading", { name: "分析结论", level: 3 })).toBeTruthy();
    const background = screen.getByRole("heading", { name: "资金流与衍生品仓位", level: 3 });
    expect(background.closest(".report-narrative__chapter")?.textContent).toContain("溢价指数");
    expect(screen.queryByText("市场背景")).toBeNull();
  });

  it("says the report does not exist when the gateway answers 404 instead of claiming a read failure", async () => {
    loadReportDetail.mockRejectedValue(new GatewayRequestError("未找到对应报告", { status: 404, kind: "unknown" }));

    renderPage("r1");

    expect((await screen.findByTestId("report-page-missing")).textContent).toContain("可能已经被删除");
  });

  it("offers a retry when the read failed for another reason", async () => {
    loadReportDetail.mockRejectedValueOnce(new Error("offline")).mockResolvedValueOnce(reportRecord("r1"));

    renderPage("r1");

    fireEvent.click(await screen.findByRole("button", { name: "重试" }));

    expect(await screen.findByTestId("report-thesis")).toBeTruthy();
    expect(loadReportDetail).toHaveBeenCalledTimes(2);
  });

  it("renders the signal event flow grouped by category with direction badges", async () => {
    loadReportDetail.mockResolvedValue(
      reportRecord("r1", {
        signal_events: [
          {
            indicator: "rsi",
            category: "momentum",
            direction: "bearish",
            strength: "strong",
            value: "72.5",
            basis: "RSI=72.5（超买）",
            timeframe: "1d",
          },
          {
            indicator: "macd",
            category: "momentum",
            direction: "bullish",
            strength: "moderate",
            value: null,
            basis: "MACD 柱为正",
            timeframe: "1d",
          },
          {
            indicator: "funding_rate",
            category: "sentiment",
            direction: "bullish",
            strength: "weak",
            value: "0.0001",
            basis: "资金费率=0.0001（多头付费）",
            timeframe: "1d",
          },
        ],
      }),
    );

    renderPage("r1");

    expect(await screen.findByText("信号事件流")).toBeTruthy();
    expect(screen.getByText("3 条 · 2 多 / 1 空 / 0 中性")).toBeTruthy();
    expect(screen.getByText("动量")).toBeTruthy();
    expect(screen.getByText("1 多 / 1 空 / 0 中性")).toBeTruthy();
    expect(screen.getByText("RSI=72.5（超买）")).toBeTruthy();
    // 能量条：方向写在条上、强度进 data-strength（长度由 CSS 按它给）。
    // 左栏明细与右栏“关键读数”用的是同一个形状；情绪信号只留在左栏明细。
    const details = screen.getByTestId("report-details");
    const rail = screen.getByRole("complementary", { name: "数据栏" });
    const detailsMeters = within(details).getAllByTestId("report-signal-meter");
    expect(detailsMeters.map((meter) => meter.getAttribute("data-strength"))).toEqual(["strong", "moderate", "weak"]);
    expect(within(rail).getAllByTestId("report-signal-meter")).toHaveLength(2);
    expect(within(rail).queryByText("资金费率")).toBeNull();
    expect(within(details).getByText("资金费率")).toBeTruthy();
    expect(within(details).getAllByText("空").length).toBeGreaterThan(0);
    // 信号值按显示规则走：72.5 → 72.50，而说明句里的"RSI=72.5"是模型文本、原样。
    expect(within(details).getByText("72.50")).toBeTruthy();
    expect(screen.getByText("RSI=72.5（超买）")).toBeTruthy();
    // 分组可展开：flex 的 <summary> 没有原生三角，指示符必须真实存在。
    const groups = screen.getAllByTestId("report-signal-group");
    expect(groups.every((group) => !group.hasAttribute("open"))).toBe(true);
    expect(screen.getAllByTestId("report-signal-chevron").length).toBeGreaterThan(0);
  });

  it("renders persona divergence cards with direction, confidence and arguments", async () => {
    loadReportDetail.mockResolvedValue(
      reportRecord("r1", {
        persona_views: [
          {
            persona: "Technical",
            direction: "long",
            confidence: 0.8,
            summary_short: "技术面偏多",
            key_points: [{ point: "多头排列", evidence: "EMA 堆叠" }],
            risks: ["超买回调"],
          },
          {
            persona: "Short",
            direction: "short",
            confidence: 0.6,
            summary_short: "空头观点",
            key_points: [{ point: "区间上沿承压", evidence: null }],
            risks: [],
          },
        ],
      }),
    );

    renderPage("r1");

    expect(await screen.findByText("各方观点")).toBeTruthy();
    const cards = screen.getAllByTestId("report-persona-card");
    expect(cards.length).toBe(2);
    expect(screen.getByText("技术面")).toBeTruthy();
    expect(screen.getByText("80%")).toBeTruthy();
    expect(within(cards[0]!).getByText("多")).toBeTruthy();
    expect(within(cards[1]!).getByText("空")).toBeTruthy();
    // 自评百分比旁边的读法说明，与"这一轮谁缺席"（一手五方里只出了两方）。
    expect(screen.getByText("百分比是各方自评，不可横向比较。")).toBeTruthy();
    expect(screen.getByTestId("report-persona-missing").textContent).toContain("情绪面、多头、裁决");
  });

  it("shows the evaluation block when the report carries one", async () => {
    loadReportDetail.mockResolvedValue(
      reportRecord("r1", {
        // 维度键由网关固定（consistency / data_accuracy / actionability）：上屏要说人话，
        // 未知键原样显示——不替它编一个中文名。
        quality_score: { overall: 72, dimensions: { consistency: 64, data_accuracy: 80, mystery: 50 } },
        quality_issues: [
          { type: "quality", severity: "error", detail: "结论与证据方向不一致", location: "Technical.sections[1]" },
        ],
      }),
    );

    renderPage("r1");

    const block = await screen.findByTestId("report-quality");
    // 质量分只在右栏出现一次；明细里保留维度与问题。
    expect(within(block).queryByText("质量分 72")).toBeNull();
    expect(within(block).getByText("一致性")).toBeTruthy();
    expect(within(block).getByText("数据准确性")).toBeTruthy();
    expect(within(block).getByText("mystery")).toBeTruthy();
    expect(within(block).getByText("严重")).toBeTruthy();
    expect(within(block).getByText("结论与证据方向不一致")).toBeTruthy();
    // 位置里的角色前缀说人话，其余原样（"哪一处"是这个问题的答案）。
    // 槽位名与正文节名怎么念，在 `report-quality-labels.test.ts` 里逐个钉。
    expect(within(block).getByText("技术面 · sections[1]")).toBeTruthy();
  });

  it("does not invent an evaluation block for a report without one", async () => {
    loadReportDetail.mockResolvedValue(reportRecord("r2"));

    renderPage("r2");

    await screen.findByTestId("report-thesis");
    expect(screen.queryByTestId("report-quality")).toBeNull();
  });

  it("jumps to the referenced report and says whether it changed afterwards", async () => {
    loadReportDetail.mockImplementation((reportId: string) => {
      if (reportId === "r1") {
        return Promise.resolve(
          reportRecord("r1", {
            updated_at: "2026-09-13T00:00:00Z",
            reference: { report_id: "r0", comparison_summary: "相比上一次：方向一致。" },
          }),
        );
      }
      return Promise.resolve(reportRecord("r0", { updated_at: "2026-09-14T00:00:00Z" }));
    });

    const { onOpenReport } = renderPage("r1");

    const link = await screen.findByRole("button", { name: "查看被引用报告" });
    expect(screen.getAllByText("相比上一次：方向一致。")).toHaveLength(1);
    // 被引用那份的 updated_at 比这份更新 ⇒ 说实话（两个真时间戳，不引入版本概念）。
    expect(await screen.findByText("（此后已更新）")).toBeTruthy();

    fireEvent.click(link);
    expect(onOpenReport).toHaveBeenCalledWith("r0");
  });

  it("says the referenced report is gone when it cannot be read", async () => {
    loadReportDetail.mockImplementation((reportId: string) => {
      if (reportId === "r1") {
        return Promise.resolve(reportRecord("r1", { reference: { report_id: "r0", comparison_summary: null } }));
      }
      return Promise.reject(new GatewayRequestError("未找到对应报告", { status: 404, kind: "unknown" }));
    });

    renderPage("r1");

    expect(await screen.findByText("（已被删除）")).toBeTruthy();
  });

  it("walks the list one step at a time", async () => {
    loadReportDetail.mockImplementation((reportId: string) =>
      Promise.resolve(
        reportRecord(reportId, {
          ...(reportId === "r2" ? { older_report_id: "r1", newer_report_id: "r3" } : {}),
        }),
      ),
    );

    const { onOpenReport } = renderPage("r2");

    fireEvent.click(await screen.findByRole("button", { name: "更早一份" }));
    expect(onOpenReport).toHaveBeenCalledWith("r1");
    fireEvent.click(screen.getByRole("button", { name: "更新一份" }));
    expect(onOpenReport).toHaveBeenCalledWith("r3");
  });

  it("offers no arrows when the report carries no neighbors", async () => {
    loadReportDetail.mockImplementation((reportId: string) => Promise.resolve(reportRecord(reportId)));

    renderPage("r100");

    await screen.findByTestId("report-thesis");
    await waitFor(() => expect(screen.queryByRole("button", { name: "更早一份" })).toBeNull());
    expect(screen.queryByRole("button", { name: "更新一份" })).toBeNull();
  });

  it("goes back to the workbench from the page header", async () => {
    loadReportDetail.mockResolvedValue(reportRecord("r1"));

    const { onBack } = renderPage("r1");

    fireEvent.click(await screen.findByRole("button", { name: "返回工作台" }));
    expect(onBack).toHaveBeenCalledTimes(1);
  });

  it("names the report status exactly once ", async () => {
    loadReportDetail.mockResolvedValue(reportRecord("r1", { status: "partial" }));

    renderPage("r1");

    await screen.findByTestId("report-thesis");
    // 同一个字段此前渲染两次：页头 meta 一处、"分析结论"行右端一处。
    expect(screen.getAllByText(/部分结果/)).toHaveLength(1);
  });

  it("says which stage interrupted a partial report ", async () => {
    loadReportDetail.mockResolvedValue(
      reportRecord("r1", { status: "partial", partial_reason: "stage_failed", failed_stage: "evaluator" }),
    );

    renderPage("r1");

    expect((await screen.findByTestId("report-partial-reason")).textContent).toContain("「质量评估」阶段中断");
  });

  it("says a not-passed evaluation and a cancellation in their own words ", async () => {
    loadReportDetail.mockResolvedValue(
      reportRecord("r1", { status: "partial", partial_reason: "evaluator_not_passed" }),
    );
    renderPage("r1");
    expect((await screen.findByTestId("report-partial-reason")).textContent).toContain("没有判定通过");

    cleanup();
    loadReportDetail.mockResolvedValue(reportRecord("r2", { status: "partial", partial_reason: "cancelled" }));
    renderPage("r2");
    expect((await screen.findByTestId("report-partial-reason")).textContent).toContain("被取消");
  });

  it("keeps quiet about the reason when the payload does not carry one", async () => {
    // 旧载荷与流程中途保存的检查点都没有原因：只说状态词，不许替它编一个。
    loadReportDetail.mockResolvedValue(reportRecord("r1", { status: "partial" }));

    renderPage("r1");

    await screen.findByTestId("report-thesis");
    expect(screen.queryByTestId("report-partial-reason")).toBeNull();
  });

  it("renders the 3-layer tactical trade sheet: hero decision & ticket, 4-chapter memo + spatial price ladder, and collapsed audit drawer", async () => {
    loadReportDetail.mockResolvedValue(
      reportRecord("r1", {
        digest: {
          market_structure: ["价格在区间上沿附近运行。", "四个窗口都在区间内部。"],
          ic_verdict: ["最终裁决偏多，取回踩承接方案。"],
          execution_and_risk: ["多头方案入场区在现价下方。", "uncovered"],
        },
        price_ladder: [
          { price: "85679", roles: ["plan_tp1"], label_hint: "1d", distance_pct: 10.24, side: "above" },
          { price: "77720", roles: ["live_price"], distance_pct: 0, side: "at" },
          {
            price: "76900",
            range_text: "76100 - 77700",
            roles: ["plan_entry"],
            distance_pct: -1.05,
            side: "below",
          },
          { price: "75367", roles: ["plan_stop"], label_hint: "20B", distance_pct: -3.03, side: "below" },
        ],
        structured_levels: { observation_zone: "76015 – 77720", invalidation_level: "75367" },
        execution_plans: {
          ruling_state: "actionable_selected",
          selected_direction: "long",
          long_plan: {
            direction: "long",
            entry_zone: "76100 – 77700",
            entry_price_hint: "77720",
            stop_loss: "75367",
            invalidation_level: "75367",
            targets: ["85679"],
            rr: "3.38",
            grade: "C",
            status: "actionable",
          },
          short_plan: null,
        },
        quality_score: { overall: 74, dimensions: { consistency: 72 } },
        quality_issues: [{ type: "missing_draft", severity: "warning", detail: "草稿槽位为空。", location: "draft" }],
        signal_events: Array.from({ length: 10 }, (_, index) => ({
          indicator: `signal_${index}`,
          category: "momentum" as const,
          direction: "bullish" as const,
          strength: index < 3 ? ("strong" as const) : ("moderate" as const),
          value: `${index}.0`,
          basis: `signal_${index} 的说明`,
          timeframe: "1d",
        })),
      }),
    );

    renderPage("r1");

    expect(await screen.findByTestId("report-narrative")).toBeTruthy();
    expect(screen.getByText("盘面结构与筹码地形")).toBeTruthy();
    expect(screen.getByText("价格在区间上沿附近运行。")).toBeTruthy();
    expect(screen.getByText("四个窗口都在区间内部。")).toBeTruthy();
    expect(screen.getByText("多空交锋与终审取舍")).toBeTruthy();

    // 顶层执行票据
    const ticket = screen.getByRole("region", { name: "执行方案" });
    expect(within(ticket).getByText(/本次选定：/).textContent).toContain("偏多");
    expect(within(ticket).queryByText("偏空方案")).toBeNull();
    expect(within(ticket).queryByText("本次未生成仓位换算。")).toBeNull();
    expect(within(ticket).getByText("结构价位")).toBeTruthy();
    expect(within(ticket).getByText("76,015.00 – 77,720.00")).toBeTruthy();
    expect(within(ticket).getByText("入场区")).toBeTruthy();
    expect(within(ticket).getByText("可执行·弱")).toBeTruthy();
    expect(within(ticket).getByText("3.38")).toBeTruthy();

    // 右栏：空间价位尺（降序排列 + 当前价分界）+ 盘面读数 + 质量与边界
    const rail = screen.getByRole("complementary", { name: "数据栏" });
    const ladder = within(rail).getByTestId("report-price-ladder");
    expect(within(ladder).getByTestId("report-price-ladder-anchor").textContent).toContain("77,720.00");
    expect(within(ladder).getByText("1天")).toBeTruthy();
    expect(within(ladder).getByText("20 根窗口")).toBeTruthy();
    expect(screen.queryByText(/加粗=强调/)).toBeNull();
    expect(within(rail).getByText("盘面读数")).toBeTruthy();
    expect(within(rail).getByText("质量与边界")).toBeTruthy();
    expect(within(rail).getByText("质量分")).toBeTruthy();
    expect(within(rail).getByText("74")).toBeTruthy();
    expect(within(rail).getByText("评估器自评")).toBeTruthy();
    expect(within(rail).getAllByTestId("report-signal-meter")).toHaveLength(8);

    expect(screen.getByText("本节上游未覆盖。")).toBeTruthy();
    expect(screen.queryByText("uncovered")).toBeNull();

    const details = screen.getByTestId("report-details") as HTMLDetailsElement;
    expect(details.open).toBe(false);
    expect(within(details).getByText("一致性")).toBeTruthy();
    expect(within(details).getAllByTestId("report-signal-meter")).toHaveLength(10);
  });

  it("collapses persona arguments and attaches inline source tags without duplicating key points", async () => {
    loadReportDetail.mockResolvedValue(
      reportRecord("r1", {
        persona_views: [
          {
            persona: "Short",
            direction: "short",
            confidence: 0.34,
            summary_short: "空头论证的核心是位置。",
            key_points: [{ point: "高点序列下移。", evidence: "market_facts.price_action.swing_highs" }],
            risks: ["做空属于逆趋势博弈。"],
          },
        ],
      }),
    );

    renderPage("r1");

    const card = (await screen.findByTestId("report-persona-card")) as HTMLDetailsElement;
    expect(card.open).toBe(false);
    card.open = true;
    expect(within(card).getAllByText("高点序列下移。")).toHaveLength(1);
    expect(within(card).getByText("market_facts.price_action.swing_highs")).toBeTruthy();
    expect(within(card).getByText("做空属于逆趋势博弈。")).toBeTruthy();
  });
});
