import { cleanup, fireEvent, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

const { loadReportDetail, loadReportOutcome, loadReports } = vi.hoisted(() => ({
  loadReportDetail: vi.fn(),
  loadReportOutcome: vi.fn(),
  loadReports: vi.fn(),
}));

// 整页自己拉数据（详情按 id + 实盘核验 + 一页列表做前后导航）：只换这三个请求函数，其余保持真身。
vi.mock("@/ui/domains/report/report-client", () => ({ loadReportDetail, loadReportOutcome, loadReports }));

import { GatewayRequestError } from "@/ui/lib/gateway-client";
import { SENTIMENT_STATE_KINDS } from "@/ui/lib/report-state-labels";
import { expectNoCjk, renderWithUiLanguage } from "@/ui/testing/i18n-test-helper";

import { ReportPageView } from "./ReportPageView";
import { buildReportExportHtml } from "@/ui/domains/report/report-export";
import { buildReportExportMarkdown } from "./report-markdown-export";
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

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

describe("报告整页", () => {
  it("reads the report by id and renders it as a document flow of labeled sections", async () => {
    loadReportDetail.mockResolvedValue(
      reportRecord("r1", {
        summary: {
          direction: "long",
          confidence: "80%",
          thesis: "结构保持上行。",
          primary_timeframe: null,
          reference_timeframes: [],
        },
        structured_levels: {
          observation_zone: "57758 – 62202",
          invalidation_level: "55877",
          target_level: null,
          entry_hint: null,
          observation_zone_basis: null,
          observation_zone_role: null,
          invalidation_level_basis: null,
          invalidation_level_role: null,
          target_level_basis: null,
          target_level_role: null,
          entry_hint_basis: null,
          entry_hint_role: null,
        },
        derivatives_context: {
          funding_observation_window: "recent_3_settlements",
          open_interest_observation_windows: { "5m": "latest_two_points" },
          premium_observation_window: "1h_x_24",
          funding_rate: "0.0001",
          open_interest_horizons: { "5m": "1.2%" },
          premium_index: "0.01",
          premium_index_trend: "rising",
          sentiment_collection_status: "complete",
          symbol: "",
          collected_at: "",
          funding_rate_previous: null,
          funding_rate_24h_mean: null,
          funding_rate_24h_change_bps: null,
          funding_rate_change_bps: null,
          open_interest: null,
          open_interest_previous: null,
          open_interest_change_pct: null,
          coin_open_interest: null,
          coin_open_interest_previous: null,
          coin_open_interest_change_pct: null,
          coin_open_interest_horizons: {},
          spot_perp_context: null,
          price_change_horizons: {},
          global_long_short_ratio: null,
          global_long_short_ratio_previous: null,
          global_long_short_ratio_window_percentile: null,
          top_trader_long_short_account_ratio: null,
          top_trader_long_short_position_ratio: null,
          top_trader_long_short_position_ratio_window_percentile: null,
          taker_buy_sell_ratio_1h: null,
          taker_buy_sell_ratio_1h_window_percentile: null,
          taker_buy_sell_ratio: null,
          mark_price: null,
          index_price: null,
          premium_index_24h_mean: null,
          premium_index_24h_change_bps: null,
          global_long_short_ratio_change_pct: null,
          taker_buy_sell_ratio_change_pct: null,
          funding_window_mean: null,
          open_interest_window_mean: null,
          global_long_short_ratio_window_mean: null,
          taker_buy_sell_ratio_window_mean: null,
          sentiment_direction: "neutral",
          sentiment_direction_capped: false,
          crowding_high_pct: null,
          crowding_low_pct: null,
          realized_vol_percentile: null,
          crowding_volatility_regime: null,
          crowding_state: null,
          crowding_basis: null,
          crowding_sample_size: null,
          sentiment_data_completeness: null,
          sentiment_missing_sources: [],
          sentiment_wait_ms: null,
          sentiment_evidence: [],
          sentiment_debug: {},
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
        structured_levels: {
          observation_zone: "76015 – 77720",
          invalidation_level: "75367",
          target_level: null,
          entry_hint: null,
          observation_zone_basis: null,
          observation_zone_role: null,
          invalidation_level_basis: null,
          invalidation_level_role: null,
          target_level_basis: null,
          target_level_role: null,
          entry_hint_basis: null,
          entry_hint_role: null,
        },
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
            plan_id: null,
            setup: null,
            target_refs: [],
            selected_target: null,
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
          short_plan: null,
          candidates: [],
          selected_plan: null,
          plan_map: null,
          resting_plan_id: null,
          resting_plan: null,
          resting_plan_map: null,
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

describe("四状态与正文强调", () => {
  const derivatives = {
    symbol: "BTCUSDT",
    collected_at: "2026-06-01T12:00:00Z",
    funding_rate: null,
    funding_rate_previous: null,
    funding_rate_24h_mean: null,
    funding_rate_24h_change_bps: null,
    funding_rate_change_bps: null,
    open_interest: null,
    open_interest_previous: null,
    open_interest_change_pct: null,
    coin_open_interest: null,
    coin_open_interest_previous: null,
    coin_open_interest_change_pct: null,
    coin_open_interest_horizons: {},
    spot_perp_context: null,
    price_change_horizons: {},
    global_long_short_ratio: null,
    global_long_short_ratio_previous: null,
    global_long_short_ratio_window_percentile: null,
    top_trader_long_short_account_ratio: null,
    top_trader_long_short_position_ratio: null,
    top_trader_long_short_position_ratio_window_percentile: null,
    taker_buy_sell_ratio_1h: null,
    taker_buy_sell_ratio_1h_window_percentile: null,
    taker_buy_sell_ratio: null,
    mark_price: null,
    index_price: null,
    premium_index: null,
    premium_index_24h_mean: null,
    premium_index_24h_change_bps: null,
    global_long_short_ratio_change_pct: null,
    taker_buy_sell_ratio_change_pct: null,
    funding_window_mean: null,
    open_interest_window_mean: null,
    global_long_short_ratio_window_mean: null,
    taker_buy_sell_ratio_window_mean: null,
    sentiment_direction: "neutral" as const,
    sentiment_direction_capped: false,
    crowding_high_pct: null,
    crowding_low_pct: null,
    realized_vol_percentile: null,
    crowding_volatility_regime: null,
    crowding_state: null,
    crowding_basis: null,
    crowding_sample_size: null,
    sentiment_data_completeness: null,
    sentiment_missing_sources: [],
    sentiment_wait_ms: null,
    sentiment_evidence: [],
    sentiment_debug: {},
    funding_observation_window: "recent_3_settlements",
    open_interest_observation_windows: { "5m": "latest_two_points" },
    premium_observation_window: "1h_x_24",
    open_interest_horizons: { "5m": "1.2%" },
    premium_index_trend: "rising" as const,
    sentiment_collection_status: "complete" as const,
  };

  it("renders the four sentiment states as four sibling cells", async () => {
    loadReportDetail.mockResolvedValue(
      reportRecord("r1", {
        sentiment_states: {
          classified_by: "Sentiment",
          crowding_state: "balanced",
          positioning_state: "top_trader_long",
          leverage_regime: "long_buildup",
          flow_state: "aggressive_buying",
        },
        derivatives_context: derivatives,
      }),
    );

    renderPage("r1");

    expect((await screen.findByTestId("report-sentiment-state-crowding_state")).textContent).toBe("常态");
    expect(screen.getByTestId("report-sentiment-state-positioning_state").textContent).toBe("大户偏多");
    expect(screen.getByTestId("report-sentiment-state-leverage_regime").textContent).toBe("多头建仓");
    expect(screen.getByTestId("report-sentiment-state-flow_state").textContent).toBe("买盘占优");
  });

  it("says 未判定 on every cell for reports without sentiment states", async () => {
    loadReportDetail.mockResolvedValue(reportRecord("r1", { derivatives_context: derivatives }));

    renderPage("r1");

    await screen.findByTestId("report-sentiment-state-crowding_state");
    for (const kind of SENTIMENT_STATE_KINDS) {
      expect(screen.getByTestId(`report-sentiment-state-${kind}`).textContent).toBe("未判定");
    }
  });

  it("says 未覆盖 on every cell when the sentiment stage was degraded", async () => {
    loadReportDetail.mockResolvedValue(
      reportRecord("r1", {
        degraded_stages: ["sentiment"],
        derivatives_context: derivatives,
      }),
    );

    renderPage("r1");

    await screen.findByTestId("report-sentiment-state-crowding_state");
    for (const kind of SENTIMENT_STATE_KINDS) {
      expect(screen.getByTestId(`report-sentiment-state-${kind}`).textContent).toBe("未覆盖");
    }
  });

  it("renders the closed emphasis vocabulary in the thesis as styled strongs", async () => {
    loadReportDetail.mockResolvedValue(
      reportRecord("r1", {
        summary: {
          direction: "long",
          confidence: "80%",
          thesis: "**不破** 则延续，++资金面++确认，--若破--作废。",
          primary_timeframe: null,
          reference_timeframes: [],
        },
      }),
    );

    renderPage("r1");

    const thesis = await screen.findByTestId("report-thesis");
    expect(thesis.querySelector("strong.report-emphasis__strong")?.textContent).toBe("不破");
    expect(thesis.querySelector("strong.report-emphasis__bull")?.textContent).toBe("资金面");
    expect(thesis.querySelector("strong.report-emphasis__bear")?.textContent).toBe("若破");
    expect(thesis.textContent).not.toContain("**");
    expect(thesis.textContent).not.toContain("++");
  });

  it("offers an export that downloads the live preview without the action buttons", async () => {
    loadReportDetail.mockResolvedValue(
      reportRecord("r1", {
        document_no: "PX-TA-20260913-001",
        summary: {
          direction: "long",
          confidence: "80%",
          thesis: "结构保持上行。",
          primary_timeframe: null,
          reference_timeframes: [],
        },
        derivatives_context: derivatives,
        sentiment_states: {
          classified_by: "Sentiment",
          crowding_state: "balanced",
          positioning_state: "balanced",
          leverage_regime: "mixed",
          flow_state: "balanced",
        },
      }),
    );
    const createObjectURL = vi.fn(() => "blob:mock");
    const revokeObjectURL = vi.fn();
    vi.stubGlobal("URL", Object.assign(URL, { createObjectURL, revokeObjectURL }));
    const downloads: string[] = [];
    const originalCreate = document.createElement.bind(document);
    vi.spyOn(document, "createElement").mockImplementation((tag: string) => {
      const node = originalCreate(tag) as HTMLAnchorElement;
      if (tag === "a") {
        Object.defineProperty(node, "click", { value: () => downloads.push(node.download) });
      }
      return node;
    });

    document.title = "Prophex";
    const printSpy = vi.spyOn(window, "print").mockImplementation(() => {
      expect(document.title).toBe("Prophex_PX-TA-20260913-001_BTCUSDT");
    });

    renderPage("r1");
    expect(await screen.findByText(/编号 PX-TA-20260913-001/)).not.toBeNull();
    expect(screen.getByTestId("report-doc-no-stamp").textContent).toBe("PX-TA-20260913-001");
    fireEvent.click(screen.getByRole("button", { name: "导出" }));
    fireEvent.click(screen.getByRole("menuitem", { name: /HTML 独立文档/ }));

    expect(downloads).toEqual(["Prophex_PX-TA-20260913-001_BTCUSDT.html"]);
    expect(createObjectURL).toHaveBeenCalledTimes(1);

    fireEvent.click(screen.getByRole("button", { name: "导出" }));
    fireEvent.click(screen.getByRole("menuitem", { name: /打印 \/ 存为 PDF/ }));
    await waitFor(() => expect(printSpy).toHaveBeenCalledTimes(1));
    window.dispatchEvent(new Event("afterprint"));
    expect(document.title).toBe("Prophex");

    const html = buildReportExportHtml("BTCUSDT 报告") ?? "";
    expect(html).toContain("结构保持上行。");
    expect(html).toContain("窗口分歧");
    expect(html).toContain('data-testid="report-doc-no-stamp"');
    expect(html).not.toContain("page-head__actions");
  });
});

describe("结论句缺失时的占位", () => {
  it("shows the placeholder when the thesis is empty instead of an empty card", async () => {
    loadReportDetail.mockResolvedValue(
      reportRecord("r1", {
        summary: {
          direction: "long",
          confidence: "45%",
          thesis: "",
          primary_timeframe: "4h",
          reference_timeframes: [],
        },
        quality_issues: [
          {
            type: "report_thesis_missing",
            severity: "info",
            detail: "终稿没有给出核心结论句（report_summary_thesis）。",
            location: "summary",
          },
        ],
      }),
    );

    renderPage();

    expect(await screen.findByText("报告尚未生成核心结论。")).toBeTruthy();
    expect(screen.getByText("偏多")).toBeTruthy();
  });
});

describe("ReportPageView input provenance", () => {
  const provenance = {
    primary_timeframe: "1d",
    reference_timeframes: ["1w", "4h", "1h"],
    technical_input_keys: ["trend_context"],
    objective_timeframe: null,
    indicator_mode: null,
    indicator_preset: null,
    indicators_used: [],
    canvas_evidence: { entries: [], uncited_asset_ids: [] },
    recognized_structures: null,
    strategic_anchor_id: null,
    strategic_anchor_title: null,
    strategic_anchor_invalidated_reason: null,
    chart_content: {
      total: 2,
    },
    backgrounds: [],
    degradations: [
      {
        stage_id: "data_gathering",
        kind: "input" as const,
        reason: "market_derivatives_partial",
        missing_sources: 14,
        wait_ms: 60016,
        timeframe: null,
      },
    ],
  };

  it("puts the provenance block into the collapsed data-details layer", async () => {
    loadReportDetail.mockResolvedValue(reportRecord("r1", { provenance }));
    renderPage("r1");

    const details = (await screen.findByTestId("report-details")) as HTMLDetailsElement;
    expect(details.open).toBe(false);
    expect(details.textContent).toContain("本次输入");
    expect(details.textContent).toContain("衍生品数据不完整");
    expect(screen.queryByRole("region", { name: "画布输入" })).toBeNull();
  });

  it("lists per-asset readout status and explicit persona citations in the details ledger", async () => {
    loadReportDetail.mockResolvedValue(
      reportRecord("r1", {
        provenance: {
          ...provenance,
          canvas_evidence: {
            entries: [
              {
                asset_id: "a1",
                kind: "trend_line",
                readout: "geometry",
                readout_status: "unavailable",
                unavailable_reason: "anchor_outside_window",
                projected: false,
                time_span_collapsed: false,
                citations: [],
                anchor_count: 0,
                note: null,
                reference_price: null,
                range_text: null,
                readout_summary: null,
              },
              {
                asset_id: "a2",
                kind: "fibonacci_retracement",
                readout: "fibonacci",
                readout_status: "ok",
                projected: false,
                time_span_collapsed: false,
                citations: [{ persona: "Long", via: ["structured", "evidence"] }],
                unavailable_reason: null,
                anchor_count: 0,
                note: null,
                reference_price: null,
                range_text: null,
                readout_summary: null,
              },
            ],
            uncited_asset_ids: ["a1"],
          },
          objective_timeframe: null,
          indicator_mode: null,
          indicator_preset: null,
          indicators_used: [],
          recognized_structures: null,
          strategic_anchor_id: null,
          strategic_anchor_title: null,
          strategic_anchor_invalidated_reason: null,
        },
      }),
    );
    renderPage("r1");

    await screen.findByTestId("report-thesis");
    const details = screen.getByTestId("report-details");
    expect(details.textContent).toContain("画布输入");
    expect(details.textContent).toContain("共 2 条 · 1 条有可用读数 · 1 条被角色引用");
    expect(details.textContent).toContain("趋势线");
    expect(details.textContent).toContain("不可读（锚点超出计算窗口）");
    expect(details.textContent).toContain("未被角色引用");
    expect(details.textContent).toContain("斐波那契回撤");
    expect(details.textContent).toContain("可读");
    expect(details.textContent).toContain("多头（声明使用/明确引用）");
    expect(screen.queryByRole("region", { name: "画布输入" })).toBeNull();
  });

  it("says the chart is empty in the details ledger without calling it a data gap", async () => {
    loadReportDetail.mockResolvedValue(
      reportRecord("r1", {
        provenance: {
          ...provenance,
          chart_content: {
            total: 0,
          },
          canvas_evidence: {
            entries: [],
            uncited_asset_ids: [],
          },
          objective_timeframe: null,
          indicator_mode: null,
          indicator_preset: null,
          indicators_used: [],
          recognized_structures: null,
          strategic_anchor_id: null,
          strategic_anchor_title: null,
          strategic_anchor_invalidated_reason: null,
        },
      }),
    );
    renderPage("r1");

    await screen.findByTestId("report-thesis");
    const details = screen.getByTestId("report-details");
    expect(details.textContent).toContain("图上没有资产；这不是数据缺失。");
  });

  it("does not render the section when an old report has no provenance", async () => {
    loadReportDetail.mockResolvedValue(reportRecord("r1"));
    renderPage("r1");

    await screen.findByTestId("report-thesis");
    expect(screen.queryByText("本次输入")).toBeNull();
    expect(screen.queryByRole("region", { name: "画布输入" })).toBeNull();
  });
});

describe("ReportPageView neighbor navigation, deduplication, and prominent warnings", () => {
  beforeEach(() => {
    loadReports.mockResolvedValue({ items: [], total: 0 });
  });

  it("renders historical comparison summary once and suppresses missing-comparison placeholder on jump link", async () => {
    loadReportDetail.mockImplementation((reportId: string) => {
      if (reportId === "r_cur") {
        return Promise.resolve(
          reportRecord("r_cur", {
            digest: {
              market_structure: ["箱体维持震荡。"],
              historical_comparison_summary: "较上一份报告：多头结构延续，失效位上移。",
            },
            reference: {
              report_id: "r_prev",
              comparison_summary: "较上一份报告：多头结构延续，失效位上移。",
            },
          }),
        );
      }
      return Promise.resolve(reportRecord("r_prev"));
    });

    const { onOpenReport } = renderPage("r_cur");

    const jumpBtn = await screen.findByRole("button", { name: "查看被引用报告" });
    expect(screen.getAllByText("较上一份报告：多头结构延续，失效位上移。")).toHaveLength(1);
    expect(screen.queryByText(/延续引用：/)).toBeNull();
    fireEvent.click(jumpBtn);
    expect(onOpenReport).toHaveBeenCalledWith("r_prev");
  });

  it("omits empty sentiment background card when derivatives_context is null and uses neutral absent-persona copy", async () => {
    loadReportDetail.mockResolvedValue(
      reportRecord("r_no_derivs", {
        derivatives_context: null,
        digest: {
          market_structure: ["主周期结构清晰。"],
        },
        persona_views: [
          {
            persona: "Technical",
            direction: "long",
            confidence: 0.75,
            summary_short: "技术面偏多",
            key_points: [{ point: "均线多头", evidence: "market_facts" }],
            risks: [],
          },
        ],
      }),
    );

    renderPage("r_no_derivs");

    await screen.findByTestId("report-thesis");
    expect(screen.queryByRole("heading", { name: "资金流与衍生品仓位" })).toBeNull();
    const missingLine = screen.getByTestId("report-persona-missing");
    expect(missingLine.textContent).toContain("本轮未包含：");
    expect(missingLine.textContent).not.toContain("未提交独立观点");
  });

  it("navigates via older_report_id and newer_report_id even when siblings page omits deep history", async () => {
    loadReports.mockResolvedValue({ items: [reportRecord("r_200")], total: 150 });
    loadReportDetail.mockResolvedValue(
      reportRecord("r_105", {
        older_report_id: "r_104",
        newer_report_id: "r_106",
      }),
    );

    const { onOpenReport } = renderPage("r_105");

    fireEvent.click(await screen.findByRole("button", { name: "更早一份" }));
    expect(onOpenReport).toHaveBeenCalledWith("r_104");
    fireEvent.click(screen.getByRole("button", { name: "更新一份" }));
    expect(onOpenReport).toHaveBeenCalledWith("r_106");
  });

  it("surfaces error and warning quality issues in the right rail while keeping report-details collapsed", async () => {
    loadReportDetail.mockResolvedValue(
      reportRecord("r_warn", {
        quality_score: { overall: 68, dimensions: { consistency: 70 } },
        quality_issues: [
          {
            type: "derived.trigger_breaks_grade",
            severity: "warning",
            detail: "现价成交下盈亏比不足，评级已回落。",
            location: "execution_plans.long_plan.entry_price_hint",
          },
          {
            type: "report_thesis_missing",
            severity: "info",
            detail: "提示级信息不占右栏告警位。",
            location: "summary",
          },
        ],
      }),
    );

    renderPage("r_warn");

    const rail = await screen.findByRole("complementary", { name: "数据栏" });
    const warningsList = within(rail).getByTestId("report-quality-warnings");
    expect(within(warningsList).getByText("现价成交下盈亏比不足，评级已回落。")).toBeTruthy();
    expect(within(warningsList).getByText("执行方案 · 偏多方案 · 参考入场价")).toBeTruthy();
    expect(within(warningsList).queryByText("提示级信息不占右栏告警位。")).toBeNull();

    const details = screen.getByTestId("report-details") as HTMLDetailsElement;
    expect(details.open).toBe(false);
  });

  it("uses UI chrome language for exported html lang while preserving prose lang attribute", async () => {
    loadReportDetail.mockResolvedValue(
      reportRecord("r_lang", {
        output_language: "zh-CN",
        summary: {
          direction: "long",
          confidence: "80%",
          thesis: "中文正文结论。",
          primary_timeframe: null,
          reference_timeframes: [],
        },
      }),
    );

    renderWithUiLanguage(
      <ReportPageView onBack={vi.fn()} onOpenReport={vi.fn()} reportId="r_lang" symbol="BTCUSDT" />,
      { language: "en-US" },
    );

    await screen.findByTestId("report-thesis");
    const exported = buildReportExportHtml("BTCUSDT report", "en-US") ?? "";
    expect(exported).toContain('<html lang="en-US">');
    expect(exported).toContain('lang="zh-CN"');
  });

  it("renders resting_watch honestly when Judge vetoes immediate execution", async () => {
    loadReportDetail.mockResolvedValue(
      reportRecord("r_rest", {
        summary: {
          direction: "neutral",
          confidence: "50%",
          thesis: "现价赔率不足，终审裁定中性，只挂右侧条件单。",
          primary_timeframe: null,
          reference_timeframes: [],
        },
        execution_plans: {
          ruling_state: "resting_watch",
          selected_direction: "neutral",
          selected_plan: null,
          resting_plan_id: "short_range",
          candidates: [
            {
              plan_id: "short_range",
              direction: "short",
              setup: "range_reversion",
              entry_zone: "73012.49 - 76168.80",
              entry_price_hint: "73012.49",
              stop_loss: "77074.82",
              invalidation_level: "77074.82",
              targets: ["61956.30"],
              rr: "2.74",
              grade: "C",
              status: "actionable",
              target_refs: [],
              selected_target: null,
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
          plan_map: null,
          resting_plan: null,
          resting_plan_map: null,
        },
      }),
    );

    renderPage("r_rest");

    const restingBanner = await screen.findByTestId("report-plan-resting-banner");
    expect(restingBanner.textContent).toContain("裁决置空立即执行 · 右侧观察预案：");
    expect(restingBanner.textContent).not.toContain("本次选定：");
  });

  it("says which stages were degraded, and stays quiet otherwise", async () => {
    loadReportDetail.mockResolvedValue(
      reportRecord("r1", { status: "completed", degraded_stages: ["technical", "long_round_1"] }),
    );

    renderPage("r1");

    const line = await screen.findByTestId("report-degraded");
    expect(line.textContent).toContain("本次有 2 个内容阶段降级");
    expect(line.textContent).toContain("技术面分析");
    expect(line.textContent).toContain("多头论证");

    cleanup();
    loadReportDetail.mockResolvedValue(reportRecord("r2", { status: "completed" }));
    renderPage("r2");
    await screen.findByTestId("report-thesis");
    expect(screen.queryByTestId("report-degraded")).toBeNull();
  });

  it("never labels non-live_price ladder rows as 当前价 when live_price is absent", async () => {
    loadReportDetail.mockResolvedValue(
      reportRecord("r_nolive", {
        live_price: null,
        price_ladder: [
          { price: "76168.80", roles: ["box_upper"], distance_pct: null, side: "at" },
          { price: "61956.30", roles: ["plan_tp1"], distance_pct: null, side: "at" },
        ],
      }),
    );

    renderPage("r_nolive");
    await screen.findByTestId("report-price-ladder");
    expect(screen.queryByTestId("report-price-ladder-anchor")).toBeNull();
    expect(screen.getByText("76,168.80")).toBeTruthy();
    expect(screen.getByText("61,956.30")).toBeTruthy();
  });
});

describe("ReportPageView editorial overhaul & honest resting_watch guardrails", () => {
  beforeEach(() => {
    loadReports.mockResolvedValue({ items: [], total: 0 });
  });

  it("renders masthead snapshot bar, hero structural coordinate strip, split HVN/VA rows, and suppresses unreferenced history", async () => {
    const record = reportRecord("r_overhaul", {
      status: "completed",
      live_price: "59571.90",
      live_price_at: "2026-11-29T00:58:27Z",
      summary: {
        direction: "neutral",
        confidence: "45%",
        thesis: "空头结构成立但现价夹在筹码密集带中间，终审置空立即执行。",
        primary_timeframe: "1d",
        reference_timeframes: [],
      },
      digest: {
        market_structure: ["日线处于箱体下方离开态。"],
        historical_comparison_summary: "这段伪历史对比在无引用报告时不得上屏。",
      },
      reference: null,
      structured_levels: {
        observation_zone: "73012.49 - 76168.80",
        invalidation_level: "76168.80",
        target_level: null,
        entry_hint: null,
        observation_zone_basis: null,
        observation_zone_role: null,
        invalidation_level_basis: null,
        invalidation_level_role: null,
        target_level_basis: null,
        target_level_role: null,
        entry_hint_basis: null,
        entry_hint_role: null,
      },
      execution_plans: {
        ruling_state: "resting_watch",
        selected_direction: "neutral",
        selected_plan: null,
        resting_plan_id: "short_near",
        resting_plan: {
          plan_id: "short_near",
          direction: "short",
          setup: "canvas_level",
          entry_zone: "61074.86 - 62081.60",
          entry_price_hint: "61500.00",
          stop_loss: "63200.00",
          invalidation_level: "63200.00",
          targets: ["58000.00"],
          selected_target: "58000.00",
          rr: "2.06",
          grade: "C",
          status: "actionable",
          current_price: "59571.90",
          current_rr: "31.79",
          current_grade: "C",
          structure_penalty: {
            action: "caution",
            from_grade: "C",
            to_grade: "C",
            reasons: [{ kind: "target_crosses_poc", poc_price: "59817.00" }],
          },
          rationale: "Canvas setup.",
          target_refs: [],
          trigger_price: null,
          trigger_state: null,
          current_pricing_state: "outside_entry_zone",
          watch_only_reason: null,
        },
        resting_plan_map: {
          plan_id: "short_near",
          direction: "short",
          management_timeframe: "1d",
          objective_timeframe: "1w",
          entry_price: "61500.00",
          stop_loss: "63200.00",
          targets: [
            {
              role: "tp1",
              price: "58000.00",
              source: "range_structure",
              timeframe: "1d",
              rr: "2.06",
              note: null,
            },
          ],
          alignment: "aligned",
          notes: [],
        },
        candidates: [
          {
            plan_id: "short_near",
            direction: "short",
            setup: "canvas_level",
            entry_zone: "61074.86 - 62081.60",
            entry_price_hint: "61500.00",
            stop_loss: "63200.00",
            invalidation_level: "63200.00",
            targets: ["58000.00"],
            grade: "C",
            status: "actionable",
            current_price: "59571.90",
            target_refs: [],
            selected_target: null,
            rr: null,
            trigger_price: null,
            trigger_state: null,
            current_rr: null,
            current_grade: null,
            current_pricing_state: "outside_entry_zone",
            structure_penalty: null,
            rationale: null,
            watch_only_reason: null,
          },
        ],
        long_plan: null,
        short_plan: null,
        plan_map: null,
      },
      segment_context: {
        timeframe: "1d",
        box: { window: 20, lower: "73333.00", upper: "76168.80", width_atr: "0.94", touches: 5 },
        location: "below",
        departure: {
          direction: "short",
          bars: 15,
          atr_multiple: "6.03",
          close_beyond: true,
          retest: "none",
          retest_bars: 0,
          extreme: null,
        },
        reference_positions: [],
        poc_wall_price: "64105.90",
        val_price: "58524.20",
        vah_price: "69687.50",
        high_volume_zones: [
          {
            range: "62407.10 - 69687.50",
            share_pct: 19.6,
            density_ratio: null,
          },
          {
            range: "95031.28 - 97462.23",
            share_pct: 10.6,
            density_ratio: null,
          },
        ],
        low_volume_zones: [],
        notes: [],
      },
      timeframe_alignment: {
        higher: {
          alignment: "aligned_bearish",
          score: 1,
          detail: [{ timeframe: "1w", side: "higher", ema_topology: "bearish", alignment_vs_main: "aligned" }],
        },
        lower: {
          alignment: "aligned_bearish",
          score: 2,
          detail: [{ timeframe: "4h", side: "lower", ema_topology: "bearish", alignment_vs_main: "aligned" }],
        },
      },
      provenance: {
        primary_timeframe: "1d",
        reference_timeframes: ["1w", "4h", "1h"],
        indicator_mode: "preset",
        indicator_preset: "balanced",
        indicators_used: [],
        technical_input_keys: [],
        backgrounds: [],
        degradations: [],
        objective_timeframe: null,
        chart_content: { total: 0 },
        canvas_evidence: { entries: [], uncited_asset_ids: [] },
        recognized_structures: null,
        strategic_anchor_id: null,
        strategic_anchor_title: null,
        strategic_anchor_invalidated_reason: null,
      },
    });

    loadReportDetail.mockResolvedValue(record);
    renderPage("r_overhaul");

    expect(await screen.findByRole("heading", { level: 1, name: "BTCUSDT 报告" })).toBeTruthy();
    expect(screen.getByText(/定格现价 59,571\.90/)).toBeTruthy();
    expect(screen.queryByText(/已完成/)).toBeNull();

    const coords = screen.getByTestId("report-hero-coordinates");
    expect(coords.textContent).toContain("高周期 一致偏空 · 低周期 一致偏空");
    expect(coords.textContent).toContain("箱外下方 · 偏离 6.03 ATR");
    expect(coords.textContent).toContain("POC 64,105.90 · 价值区 58,524.20 – 69,687.50");

    expect(screen.queryByRole("heading", { name: "历史对比" })).toBeNull();
    expect(screen.queryByText(/这段伪历史对比/)).toBeNull();

    const ticket = screen.getByRole("region", { name: "执行方案" });
    expect(ticket.textContent).not.toContain("31.79");
    expect(within(ticket).getByText("赔率")).toBeTruthy();
    expect(within(ticket).getAllByText(/2\.06/).length).toBeGreaterThanOrEqual(2);
    expect(within(ticket).getByText(/结构风险提示（维持 可执行·弱）/)).toBeTruthy();
    expect(within(ticket).getAllByText(/待回踩观察/).length).toBeGreaterThanOrEqual(1);

    expect(screen.getByText("价值区间")).toBeTruthy();
    expect(screen.getByText("高量筹码簇 1")).toBeTruthy();
    expect(screen.getByText("高量筹码簇 2")).toBeTruthy();

    const sheet = screen.getByTestId("report-sheet");
    expect(within(sheet).getByTestId("report-thesis")).toBeTruthy();
    expect(within(sheet).getByTestId("report-narrative")).toBeTruthy();
    expect(within(sheet).getByTestId("report-details")).toBeTruthy();
    expect(sheet.querySelectorAll(".report-page__rail-section").length).toBeGreaterThan(0);
    expect(sheet.querySelectorAll(".report-page__rail-card")).toHaveLength(0);

    const details = screen.getByTestId("report-details");
    expect(within(details).queryByText("纯裸 K（无技术指标）")).toBeNull();
    expect(
      details.querySelector(".report-page__details-body")?.classList.contains("report-page__details-body--single"),
    ).toBe(true);
    expect(details.querySelector(".report-page__details-rail")).toBeTruthy();
    expect(details.querySelector(".report-rail__signal-badge")).toBeNull();
    expect(details.querySelector(".report-quality__issues")).toBeNull();

    const md = buildReportExportMarkdown(record, { language: "zh-CN" });
    expect(md).not.toContain("## 历史对比");
    expect(md).toContain("### 方案菜单（1）");
    expect(md).toContain("**价值区间**: 58,524.20 – 69,687.50");
  });

  it("hides RR for awaiting conditional resting plans and surfaces intrabar stop-breach alerts honestly", async () => {
    const conditionalRecord = reportRecord("r_cond_resting", {
      status: "completed",
      live_price: "48501.20",
      execution_plans: {
        ruling_state: "resting_watch",
        selected_direction: "neutral",
        selected_plan: null,
        resting_plan_id: "short_breakout_retest",
        resting_plan: {
          plan_id: "short_breakout_retest",
          direction: "short",
          setup: "breakout_retest",
          entry_zone: "55126.70",
          entry_price_hint: "55126.70",
          stop_loss: "65695.23",
          invalidation_level: "65695.23",
          targets: ["44363.46"],
          rr: null,
          grade: "watch",
          status: "watch_only",
          trigger_price: "54004.27",
          trigger_state: "awaiting_retest",
          watch_only_reason: "await_retest_hold",
          target_refs: [],
          selected_target: null,
          current_price: null,
          current_rr: null,
          current_grade: null,
          current_pricing_state: null,
          structure_penalty: null,
          rationale: null,
        },
        resting_plan_map: {
          plan_id: "short_breakout_retest",
          direction: "short",
          management_timeframe: "1d",
          entry_price: "55126.70",
          stop_loss: "65695.23",
          targets: [
            {
              role: "tp1",
              price: "44363.46",
              source: "wide_structure",
              timeframe: "1d",
              rr: null,
              note: null,
            },
          ],
          alignment: "unknown",
          notes: ["conditional_not_triggered"],
          objective_timeframe: null,
        },
        candidates: [
          {
            plan_id: "short_trend",
            direction: "short",
            setup: "trend_continuation",
            entry_zone: "47876.28 - 48750.00",
            entry_price_hint: "47876.28",
            stop_loss: "49210.87",
            invalidation_level: "49210.87",
            targets: ["46182.90"],
            rr: "1.27",
            grade: "C",
            status: "actionable",
            current_price: "48501.20",
            current_rr: null,
            current_grade: "watch",
            current_pricing_state: "intrabar_stop_breached",
            target_refs: [],
            selected_target: null,
            trigger_price: null,
            trigger_state: null,
            structure_penalty: null,
            rationale: null,
            watch_only_reason: null,
          },
        ],
        long_plan: null,
        short_plan: null,
        plan_map: null,
      },
    });
    loadReportDetail.mockResolvedValueOnce(conditionalRecord);
    renderPage("r_cond_resting");

    const ticket = await screen.findByRole("region", { name: "执行方案" });
    expect(within(ticket).queryByText("赔率")).toBeNull();
    expect(within(ticket).getByText(/已突破待回抽/)).toBeTruthy();
    expect(within(ticket).getByText(/盘中影线已触损（待收盘确认）/)).toBeTruthy();
  });

  it("collapses body to single-column when data rail has no content", async () => {
    const narrativeOnly = reportRecord("r_single_body", {
      status: "completed",
      summary: {
        direction: "neutral",
        confidence: "50%",
        thesis: "仅含正文备忘录、无右栏读数的极简报告。",
        primary_timeframe: "1d",
        reference_timeframes: [],
      },
      digest: {
        market_structure: ["日线横盘。"],
      },
      price_ladder: undefined,
      segment_context: undefined,
      timeframe_alignment: undefined,
      signal_events: [],
      quality_score: null,
      quality_issues: [],
    });

    loadReportDetail.mockResolvedValueOnce(narrativeOnly);
    renderPage("r_single_body");
    expect(await screen.findByTestId("report-narrative")).toBeTruthy();

    const sheet = screen.getByTestId("report-sheet");
    const body = sheet.querySelector(".report-page__body");
    expect(body?.classList.contains("report-page__body--single")).toBe(true);
    expect(sheet.querySelector(".report-page__data")).toBeNull();
  });

  it("omits body row when both narrative and data rail are empty", async () => {
    const heroOnly = reportRecord("r_hero_only", {
      status: "completed",
      summary: {
        direction: "neutral",
        confidence: "50%",
        thesis: "仅含顶部结论与底部溯源抽屉。",
        primary_timeframe: "1d",
        reference_timeframes: [],
      },
      digest: undefined,
      derivatives_context: undefined,
      reference: null,
      price_ladder: undefined,
      segment_context: undefined,
      timeframe_alignment: undefined,
      signal_events: [],
      quality_score: null,
      quality_issues: [],
    });

    loadReportDetail.mockResolvedValueOnce(heroOnly);
    renderPage("r_hero_only");
    expect(await screen.findByTestId("report-thesis")).toBeTruthy();
    expect(screen.getByTestId("report-sheet").querySelector(".report-page__body")).toBeNull();
  });

  it("aligns expanded details drawer into co-axial dual columns when both arguments/signals and provenance/audit exist", async () => {
    const fullDetails = reportRecord("r_dual_details", {
      status: "completed",
      summary: {
        direction: "short",
        confidence: "65%",
        thesis: "双栏明细同轴贯通。",
        primary_timeframe: "1d",
        reference_timeframes: [],
      },
      persona_views: [
        {
          persona: "Technical",
          direction: "bearish",
          confidence: 0.7,
          summary_short: "均线空头排列。",
          key_points: [{ point: "跌破箱体下沿", evidence: "market_facts.segment" }],
          risks: ["超跌反抽"],
        },
      ],
      signal_events: [
        {
          indicator: "rsi",
          category: "momentum",
          direction: "bearish",
          strength: "strong",
          value: "28.4",
          basis: "RSI 进入弱势区",
          timeframe: "1d",
        },
      ],
      provenance: {
        primary_timeframe: "1d",
        reference_timeframes: ["4h"],
        indicator_mode: "preset",
        indicator_preset: "balanced",
        indicators_used: ["RSI(14)"],
        technical_input_keys: ["indicator_readings"],
        backgrounds: [],
        degradations: [],
        objective_timeframe: null,
        chart_content: { total: 0 },
        canvas_evidence: { entries: [], uncited_asset_ids: [] },
        recognized_structures: null,
        strategic_anchor_id: null,
        strategic_anchor_title: null,
        strategic_anchor_invalidated_reason: null,
      },
      quality_score: { overall: 86, dimensions: { consistency: 88 } },
      quality_issues: [{ type: "note", severity: "info", detail: "核对无冲突。", location: null }],
    });

    loadReportDetail.mockResolvedValueOnce(fullDetails);
    renderPage("r_dual_details");
    expect(await screen.findByTestId("report-thesis")).toBeTruthy();

    const details = screen.getByTestId("report-details");
    const detailsBody = details.querySelector(".report-page__details-body");
    expect(detailsBody?.classList.contains("report-page__details-body--single")).toBe(false);
    expect(details.querySelector(".report-page__details-main")).toBeTruthy();
    expect(details.querySelector(".report-page__details-rail")).toBeTruthy();
    expect(within(details).getByRole("heading", { name: "质量审计" })).toBeTruthy();
    expect(within(details).getByText("提示")).toBeTruthy();
  });
});

describe("ReportPageView in English", () => {
  const ENGLISH_REPORT = reportRecord("rpt_en", {
    output_language: "en-US",
    summary: {
      direction: "long",
      confidence: "80%",
      thesis: "Structure remains constructive while higher lows hold.",
      primary_timeframe: null,
      reference_timeframes: [],
    },
    digest: {
      market_structure: ["Higher lows keep the structure constructive."],
      flow_and_positioning: ["Funding is neutral."],
      ic_verdict: ["Longs argue continuation.", "Bias stays long."],
      execution_and_risk: ["Wait for a pullback.", "A close below support invalidates the setup."],
      historical_comparison_summary: "The prior report was also long.",
    },
    price_ladder: [
      { price: "63500", roles: ["plan_tp1"], distance_pct: 5.83, side: "above" },
      { price: "60000", roles: ["live_price"], distance_pct: 0, side: "at" },
      { price: "57200", roles: ["plan_stop"], distance_pct: -4.67, side: "below" },
    ],
    structured_levels: {
      observation_zone: "57758 – 62202",
      invalidation_level: "55877",
      target_level: null,
      entry_hint: null,
      observation_zone_basis: null,
      observation_zone_role: null,
      invalidation_level_basis: null,
      invalidation_level_role: null,
      target_level_basis: null,
      target_level_role: null,
      entry_hint_basis: null,
      entry_hint_role: null,
    },
    execution_plans: {
      selected_direction: "long",
      selected_plan: "long_trend",
      long_plan: {
        plan_id: "long_trend",
        direction: "long",
        setup: "trend_continuation",
        entry_zone: "58500 - 59200",
        entry_price_hint: "59200",
        stop_loss: "57200",
        invalidation_level: "57200",
        targets: ["63500"],
        rr: "2.15",
        grade: "B",
        status: "actionable",
        structure_penalty: {
          action: "downgrade",
          from_grade: "A",
          to_grade: "B",
          reasons: [{ kind: "target_crosses_poc", poc_price: "61200.0000" }],
        },
        rationale: "Trend setup.",
        target_refs: [],
        selected_target: null,
        trigger_price: null,
        trigger_state: null,
        current_price: null,
        current_rr: null,
        current_grade: null,
        current_pricing_state: null,
        watch_only_reason: null,
      },
      short_plan: null,
      ruling_state: "actionable_selected",
      candidates: [],
      plan_map: null,
      resting_plan_id: null,
      resting_plan: null,
      resting_plan_map: null,
    },
    signal_events: [
      {
        indicator: "rsi",
        category: "momentum",
        direction: "bullish",
        strength: "strong",
        value: "62.5",
        basis: "RSI is above the midline.",
        timeframe: "1h",
      },
    ],
    persona_views: [
      {
        persona: "Technical",
        direction: "bullish",
        confidence: 0.7,
        summary_short: "The trend is intact.",
        key_points: [{ point: "Higher lows hold.", evidence: "1h structure" }],
        risks: ["A close below support invalidates."],
      },
      {
        persona: "Judge",
        direction: "long",
        confidence: 0.75,
        summary_short: "Long thesis carries stronger structural backing.",
        winner: "long",
        selected_plan: "long_trend",
        reasoning: "Spot flow confirms pullback absorption while short arguments lack breakdown confirmation.",
        key_points: [{ point: "Pullback absorbed.", evidence: "market_facts.volume_profile" }],
        risks: ["Break below 57200 invalidates."],
      },
    ],
    quality_score: {
      overall: 82,
      dimensions: { consistency: 80, data_accuracy: 85, actionability: 81 },
    },
    quality_issues: [
      {
        type: "number_audit",
        severity: "warning",
        detail: "A numeric reference needed reconciliation.",
        location: "final_report_digest.execution_and_risk[0]",
      },
    ],
    data_quality: { status: "complete", completeness: 1, missing_sources: [] },
    derivatives_context: {
      funding_observation_window: "recent_3_settlements",
      open_interest_observation_windows: { "5m": "latest_two_points" },
      premium_observation_window: "1h_x_24",
      funding_rate: "0.0001",
      open_interest_horizons: { "5m": "1.2%" },
      premium_index: "0.01",
      premium_index_trend: "rising",
      sentiment_collection_status: "complete",
      symbol: "",
      collected_at: "",
      funding_rate_previous: null,
      funding_rate_24h_mean: null,
      funding_rate_24h_change_bps: null,
      funding_rate_change_bps: null,
      open_interest: null,
      open_interest_previous: null,
      open_interest_change_pct: null,
      coin_open_interest: null,
      coin_open_interest_previous: null,
      coin_open_interest_change_pct: null,
      coin_open_interest_horizons: {},
      spot_perp_context: null,
      price_change_horizons: {},
      global_long_short_ratio: null,
      global_long_short_ratio_previous: null,
      global_long_short_ratio_window_percentile: null,
      top_trader_long_short_account_ratio: null,
      top_trader_long_short_position_ratio: null,
      top_trader_long_short_position_ratio_window_percentile: null,
      taker_buy_sell_ratio_1h: null,
      taker_buy_sell_ratio_1h_window_percentile: null,
      taker_buy_sell_ratio: null,
      mark_price: null,
      index_price: null,
      premium_index_24h_mean: null,
      premium_index_24h_change_bps: null,
      global_long_short_ratio_change_pct: null,
      taker_buy_sell_ratio_change_pct: null,
      funding_window_mean: null,
      open_interest_window_mean: null,
      global_long_short_ratio_window_mean: null,
      taker_buy_sell_ratio_window_mean: null,
      sentiment_direction: "neutral",
      sentiment_direction_capped: false,
      crowding_high_pct: null,
      crowding_low_pct: null,
      realized_vol_percentile: null,
      crowding_volatility_regime: null,
      crowding_state: null,
      crowding_basis: null,
      crowding_sample_size: null,
      sentiment_data_completeness: null,
      sentiment_missing_sources: [],
      sentiment_wait_ms: null,
      sentiment_evidence: [],
      sentiment_debug: {},
    },
    sentiment_states: {
      classified_by: "Sentiment",
      leverage_regime: "mixed",
      crowding_state: "balanced",
      positioning_state: "balanced",
      flow_state: "balanced",
    },
    segment_context: {
      timeframe: "1h",
      box: { window: 20, lower: "58000", upper: "62000", width_atr: "2.4", touches: 3 },
      location: "inside",
      departure: {
        direction: "long",
        bars: 4,
        atr_multiple: "1.2",
        close_beyond: true,
        retest: "held",
        retest_bars: 2,
        extreme: null,
      },
      reference_positions: [{ timeframe: "4h", location: "inside" }],
      poc_wall_price: "61200",
      high_volume_zones: [
        {
          range: "59000-60000",
          share_pct: 44.2,
          density_ratio: null,
        },
      ],
      low_volume_zones: [
        {
          range: "60200-60800",
          density_ratio: 0.21,
          share_pct: null,
        },
      ],
      vah_price: null,
      val_price: null,
      notes: [],
    },
    timeframe_alignment: {
      higher: {
        alignment: "aligned_bullish",
        score: 2,
        detail: [{ timeframe: "4h", side: "higher", ema_topology: "bullish", alignment_vs_main: "aligned" }],
      },
      lower: {
        alignment: "mixed",
        score: 1,
        detail: [{ timeframe: "15m", side: "lower", ema_topology: "mixed", alignment_vs_main: "neutral" }],
      },
    },
    provenance: {
      primary_timeframe: "1h",
      reference_timeframes: ["4h", "15m"],
      objective_timeframe: "4h",
      technical_input_keys: ["technical_facts", "derivatives_context"],
      backgrounds: [{ timeframe: "4h", roles: ["analysis_main"], as_of: "2026-09-13T00:00:00Z", data_source: "live" }],
      degradations: [],
      canvas_evidence: {
        entries: [
          {
            asset_id: "asset_1",
            kind: "ray",
            readout: "geometry",
            readout_status: "ok",
            projected: false,
            time_span_collapsed: false,
            anchor_count: 2,
            note: "A trend line.",
            readout_summary: "Price is above the ray.",
            citations: [{ persona: "Technical", via: ["structured"] }],
            unavailable_reason: null,
            reference_price: null,
            range_text: null,
          },
        ],
        uncited_asset_ids: [],
      },
      recognized_structures: [
        {
          item_id: "rec_en_1",
          category: "classic",
          family: "ascending_triangle",
          direction: "bullish",
          title: "Ascending triangle breakout",
          freshness_label: "Confirmed 2 bars ago",
          reference_price: "60500",
          confluence_note: "Confluent with 20-bar support",
        },
      ],
      indicator_mode: null,
      indicator_preset: null,
      indicators_used: [],
      chart_content: { total: 0 },
      strategic_anchor_id: null,
      strategic_anchor_title: null,
      strategic_anchor_invalidated_reason: null,
    },
  });

  beforeEach(() => {
    loadReports.mockResolvedValue({ items: [ENGLISH_REPORT], total: 1 });
    loadReportDetail.mockResolvedValue(ENGLISH_REPORT);
    loadReportOutcome.mockResolvedValue({
      report_id: "rpt_en",
      symbol: "BTCUSDT",
      timeframe: "1h",
      status: "tp1_hit",
      invalidation_before_entry: false,
      tp1_reached: true,
      bars_evaluated: 5,
      realized_r: "2.00",
      mfe_r: "2.20",
      mae_r: "-0.30",
      note_code: "stopped_after_tp1",
    });
  });

  it("renders its chrome without Chinese, even when the report has every detail section", async () => {
    const { baseElement } = renderWithUiLanguage(
      <ReportPageView onBack={vi.fn()} onOpenReport={vi.fn()} reportId="rpt_en" symbol="BTCUSDT" />,
      { language: "en-US" },
    );

    expect((await screen.findByTestId("report-thesis")).textContent).toContain("Structure remains constructive");
    expect(screen.getByRole("heading", { name: "Analysis conclusions" })).toBeTruthy();
    expect(screen.getByRole("heading", { name: "Order flow & derivatives positioning" })).toBeTruthy();
    expect(screen.getByRole("heading", { name: "Spatial price ladder" })).toBeTruthy();
    expect(screen.getByRole("heading", { name: "Quality audit" })).toBeTruthy();
    expect(screen.getByRole("heading", { name: "This run's inputs" })).toBeTruthy();
    expectNoCjk(baseElement);
  });

  it("handles singular counts, resting watch, coincident anchor roles, degradations, and strict lang scoping", async () => {
    const complexReport = reportRecord("rpt_en_complex", {
      output_language: "en-US",
      status: "partial",
      degraded_stages: ["sentiment"],
      summary: {
        direction: "long",
        confidence: "未评估",
        thesis: "Price -- consolidating -- respects 60,000 support.",
        primary_timeframe: null,
        reference_timeframes: [],
      },
      price_ladder: [
        { price: "60000", roles: ["live_price", "plan_entry", "poc_wall"], distance_pct: 0, side: "at" },
        { price: "57200", roles: ["plan_stop"], label_hint: "System structure", distance_pct: -4.67, side: "below" },
      ],
      execution_plans: {
        ruling_state: "resting_watch",
        selected_direction: "neutral",
        selected_plan: null,
        long_plan: null,
        short_plan: null,
        plan_map: null,
        resting_plan_id: "long_pullback",
        resting_plan: null,
        resting_plan_map: null,
        candidates: [
          {
            plan_id: "long_pullback",
            direction: "long",
            setup: "breakout_retest",
            entry_zone: "59500 - 60000",
            entry_price_hint: "59800",
            stop_loss: "57200",
            invalidation_level: null,
            targets: ["63500"],
            target_refs: [],
            selected_target: null,
            rr: "2.15",
            grade: "B",
            status: "watch_only",
            trigger_price: null,
            trigger_state: "waiting",
            current_price: null,
            current_rr: null,
            current_grade: null,
            current_pricing_state: null,
            structure_penalty: null,
            rationale: null,
            watch_only_reason: null,
          },
        ],
      },
      signal_events: [
        {
          indicator: "rsi",
          category: "momentum",
          direction: "bullish",
          strength: "strong",
          value: "62.5",
          basis: "RSI is above 50.",
          timeframe: "1h",
        },
      ],
      segment_context: {
        timeframe: "1h",
        box: { window: 20, lower: "58000", upper: "62000", width_atr: "2.4", touches: 1 },
        location: "inside",
        departure: {
          direction: "long",
          bars: 1,
          atr_multiple: "1.2",
          close_beyond: true,
          retest: "held",
          retest_bars: 1,
          extreme: null,
        },
        reference_positions: [],
        poc_wall_price: null,
        vah_price: null,
        val_price: null,
        high_volume_zones: [],
        low_volume_zones: [],
        notes: [],
      },
      quality_issues: [
        {
          type: "number_audit",
          severity: "warning",
          detail: "One number checked.",
          location: "summary",
        },
      ],
      data_quality: { status: "partial", completeness: 0.8, missing_sources: ["funding_rate"] },
      provenance: {
        primary_timeframe: "1h",
        reference_timeframes: ["4h"],
        indicator_mode: "custom",
        indicators_used: ["EMA(20,50,200)"],
        technical_input_keys: ["technical_facts"],
        backgrounds: [
          { timeframe: "4h", roles: ["analysis_main"], as_of: "2026-09-13T00:00:00Z", data_source: "live" },
        ],
        degradations: [
          { kind: "content", stage_id: "sentiment", reason: "unauthorized_reference:summary", missing_sources: 0 },
          { kind: "input", stage_id: "sentiment", reason: "market_derivatives_partial", missing_sources: 1 },
        ],
        canvas_evidence: {
          entries: [
            {
              asset_id: "asset_1",
              kind: "ray",
              readout: "geometry",
              readout_status: "ok",
              projected: false,
              time_span_collapsed: false,
              anchor_count: 1,
              note: "Shelf",
              readout_summary: "Above ray.",
              citations: [{ persona: "Technical", via: ["structured"] }],
              unavailable_reason: null,
              reference_price: null,
              range_text: null,
            },
          ],
          uncited_asset_ids: [],
        },
        objective_timeframe: null,
        indicator_preset: null,
        chart_content: { total: 0 },
        recognized_structures: null,
        strategic_anchor_id: null,
        strategic_anchor_title: null,
        strategic_anchor_invalidated_reason: null,
      },
    });
    loadReports.mockResolvedValue({ items: [complexReport], total: 1 });
    loadReportDetail.mockResolvedValue(complexReport);
    loadReportOutcome.mockResolvedValue({
      report_id: "rpt_en_complex",
      symbol: "BTCUSDT",
      timeframe: "1h",
      status: "entered_open",
      invalidation_before_entry: false,
      tp1_reached: false,
      bars_evaluated: 1,
      unrealized_r: "0.75",
    });

    const { baseElement, container } = renderWithUiLanguage(
      <ReportPageView onBack={vi.fn()} onOpenReport={vi.fn()} reportId="rpt_en_complex" symbol="BTCUSDT" />,
      { language: "en-US" },
    );

    const thesis = await screen.findByTestId("report-thesis");
    expect(thesis.getAttribute("lang")).toBe("en-US");
    expect(container.querySelector("article.report-page")?.getAttribute("lang")).toBeNull();
    expect(screen.getByText("Not assessed")).toBeTruthy();
    expect(screen.getByTestId("report-degraded").textContent).toContain("1 content stage was degraded");
    expect(screen.getByText(/Custom indicators \(1 item\)/)).toBeTruthy();
    expect(screen.getByText(/1 time/)).toBeTruthy();
    expect(screen.getAllByText(/1 bar ago/).length).toBeGreaterThanOrEqual(2);
    expect(screen.getAllByText(/1 closed candle/).length).toBeGreaterThanOrEqual(1);
    expect(screen.getByText(/1 item · 1 long/)).toBeTruthy();
    expect(screen.getByText(/1 quality issue · 1 warning/)).toBeTruthy();
    expect(screen.getByText(/1 source missing/)).toBeTruthy();
    expect(screen.getByText(/\(Thesis\)/)).toBeTruthy();
    expect(screen.getByText(/1 block/)).toBeTruthy();
    expect(screen.getByText(/1 entry · 1 with usable readings/)).toBeTruthy();
    expect(screen.getByText("1 anchor")).toBeTruthy();
    expect(screen.getByText(/Missing: Funding rate/)).toBeTruthy();
    expect(container.querySelector(".report-price-ladder__anchor-tags")).toBeTruthy();
    expectNoCjk(baseElement);
  });

  it("scopes lang attribute to backend prose nodes when viewing a Chinese report in English UI", async () => {
    const zhReport = reportRecord("rpt_zh_in_en", {
      output_language: "zh-CN",
      summary: {
        direction: "long",
        confidence: "75%",
        thesis: "结构多头维持。",
        primary_timeframe: null,
        reference_timeframes: [],
      },
    });
    loadReports.mockResolvedValue({ items: [zhReport], total: 1 });
    loadReportDetail.mockResolvedValue(zhReport);
    loadReportOutcome.mockResolvedValue({
      report_id: "rpt_zh_in_en",
      symbol: "BTCUSDT",
      timeframe: "1h",
      status: "not_applicable",
      invalidation_before_entry: false,
      tp1_reached: false,
      bars_evaluated: 0,
    });

    const { baseElement, container } = renderWithUiLanguage(
      <ReportPageView onBack={vi.fn()} onOpenReport={vi.fn()} reportId="rpt_zh_in_en" symbol="BTCUSDT" />,
      { language: "en-US" },
    );

    const thesis = await screen.findByTestId("report-thesis");
    expect(thesis.getAttribute("lang")).toBe("zh-CN");
    expect(container.querySelector("article.report-page")?.getAttribute("lang")).toBeNull();
    expect(screen.getByRole("heading", { name: "Analysis conclusions" }).closest('[lang="zh-CN"]')).toBeNull();
    expectNoCjk(baseElement, { ignoreSelectors: ['[lang="zh-CN"]'] });
  });
});
