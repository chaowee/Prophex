import { cleanup, fireEvent, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

const { loadReportDetail, loadReportOutcome, loadReports } = vi.hoisted(() => ({
  loadReportDetail: vi.fn(),
  loadReportOutcome: vi.fn(),
  loadReports: vi.fn(),
}));

vi.mock("./report-client", () => ({ loadReportDetail, loadReportOutcome, loadReports }));

import { buildReportExportHtml } from "./report-export";
import { SENTIMENT_STATE_KINDS } from "@/ui/lib/report-state-labels";
import { renderPage, reportRecord } from "./report-page-view-test-helper";

/** 四状态展示、正文强调与导出——与 页面测试同一套装置，独立成文件是因为
    那份文件贴着 500 行预算，而这一组用例还有自己的话要说。 */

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

describe("四状态与正文强调", () => {
  const derivatives = {
    funding_observation_window: "recent_3_settlements",
    open_interest_observation_windows: { "5m": "latest_two_points" },
    premium_observation_window: "1h_x_24",
    open_interest_horizons: { "5m": "1.2%" },
    premium_index_trend: "rising",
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

    // 每个状态一枚同族小格：testid 按类别一一对应，值是单个词。
    expect((await screen.findByTestId("report-sentiment-state-crowding_state")).textContent).toBe("常态");
    expect(screen.getByTestId("report-sentiment-state-positioning_state").textContent).toBe("大户偏多");
    expect(screen.getByTestId("report-sentiment-state-leverage_regime").textContent).toBe("多头建仓");
    expect(screen.getByTestId("report-sentiment-state-flow_state").textContent).toBe("买盘占优");
  });

  it("says 未判定 on every cell for reports without sentiment states", async () => {
    loadReportDetail.mockResolvedValue(reportRecord("r1", { derivatives_context: derivatives }));

    renderPage("r1");

    // 报告详情异步加载：第一格用 findBy 等数据到岸，其余格同帧可查。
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
        summary: { direction: "long", confidence: "80%", thesis: "结构保持上行。" },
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

    // 内容断言不走 Blob（jsdom 的 Blob 没有 .text()）：同一构建函数的字符串就是下载件内容。
    // 断言词来自 fixture 本身（杠杆=窗口分歧），不借别的用例的词。
    const html = buildReportExportHtml("BTCUSDT 报告") ?? "";
    expect(html).toContain("结构保持上行。");
    expect(html).toContain("窗口分歧");
    expect(html).toContain('data-testid="report-doc-no-stamp"');
    expect(html).not.toContain("page-head__actions");
  });
});

describe("结论句缺失时的占位", () => {
  it("shows the placeholder when the thesis is empty instead of an empty card", async () => {
    // 网关不再拿确定性状态词冒充结论，缺失时 thesis 是**空串**——
    // `??` 只挡 null，所以要按"空/空白"判，占位句才落得上。
    loadReportDetail.mockResolvedValue(
      reportRecord("r1", {
        summary: { direction: "long", confidence: "45%", thesis: "", primary_timeframe: "4h" },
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
    // 方向与置信度仍在（它们本来就来自模型自评/系统数据），不跟着一起消失。
    expect(screen.getByText("偏多")).toBeTruthy();
  });
});
