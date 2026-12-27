import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import * as alertsClient from "@/ui/lib/alerts-client";

import * as researchClient from "@/ui/domains/research/research-client";
import { splitResearchSectionBlocks } from "./research-labels";
import { MOCK_COCKPIT, MOCK_DOC } from "./research-page-test-helper";
import { ResearchPage } from "./ResearchPage";

describe("ResearchPage", () => {
  beforeEach(() => {
    vi.restoreAllMocks();
    vi.spyOn(researchClient, "loadResearchCockpit").mockResolvedValue(MOCK_COCKPIT);
    vi.spyOn(researchClient, "getActiveResearchSyncJob").mockResolvedValue(null);
    vi.spyOn(researchClient, "startResearchSyncJob").mockResolvedValue({
      job_id: "rsj_test_1",
      kind: "macro",
      symbol: "BTCUSDT",
      force: false,
      status: "completed",
      stage: "done",
      progress: { done: 3, total: 3 },
      sources: [
        {
          source: "fred",
          status: "ok",
          detail: null,
          error_code: null,
        },
        {
          source: "yahoo",
          status: "ok",
          detail: null,
          error_code: null,
        },
        {
          source: "deribit",
          status: "ok",
          detail: null,
          error_code: null,
        },
      ],
      result: {
        macro_sources: MOCK_COCKPIT.macro.sources,
        breadth: null,
        daily_history: null,
      },
      started_at: "2026-06-01T12:00:00Z",
      updated_at: "2026-06-01T12:00:01Z",
      detail: null,
      error_code: null,
      error_detail: null,
    });
    vi.spyOn(researchClient, "listResearchDocuments").mockResolvedValue([
      {
        research_id: "res_1",
        lens: "panoramic_macro",
        symbol: null,
        title: "全市场战略大盘研报",
        status: "finalized",
        anchor_active: false,
        updated_at: "2026-06-01T12:00:00Z",
        document_no: null,
        guardrail_status: null,
      },
    ]);
    vi.spyOn(researchClient, "loadResearchDocument").mockResolvedValue(MOCK_DOC);
    vi.spyOn(researchClient, "importExternalResearch").mockResolvedValue(MOCK_DOC);
    vi.spyOn(researchClient, "deleteResearchDocument").mockResolvedValue(undefined);
    vi.spyOn(researchClient, "startResearchRun").mockResolvedValue({
      run_id: "run_test_1",
      status: "running",
      stage: "collecting_evidence",
      detail: "正在采集确定性宏观与盘面物证",
      started_at: "2026-06-01T12:00:00Z",
      updated_at: "2026-06-01T12:00:00Z",
      research_id: null,
      error: null,
    });
    vi.spyOn(researchClient, "updateStrategicAnchor").mockImplementation(async (_id, patch) => ({
      ...MOCK_DOC.anchor!,
      is_active: patch.is_active ?? true,
      invalidation_price: patch.invalidation_price ?? MOCK_DOC.anchor!.invalidation_price,
      guardrail_status: patch.is_active ? "active" : "inactive",
    }));
    vi.spyOn(alertsClient, "createPriceAlert").mockResolvedValue({} as never);
  });

  it("splits dense circled-numeral paragraphs into scannable points and trailing text", () => {
    const blocks = splitResearchSectionBlocks(MOCK_DOC.sections[0]!.body);
    expect(blocks).toEqual([
      { kind: "paragraph", text: "两条线索同步收紧：" },
      {
        kind: "points",
        items: [
          { lead: "价格端", text: "10Y TIPS 位于 2.89%" },
          { lead: "数量端", text: "Fed Net Liquidity 仅 5.77T。" },
        ],
      },
      { kind: "paragraph", text: "后续重点盯防 61000 关键支撑是否失守以确认是否进入二次探底。" },
    ]);
  });

  it("renders default twin charts, micro-meters, split signal actions, discreet web toggle, active invalidation save, chat handoff, and delete confirmation", async () => {
    const onAdd = vi.fn();
    const onAskInChat = vi.fn();
    const { container } = render(
      <ResearchPage
        watchlistSymbols={["BTCUSDT", "ETHUSDT"]}
        onAddAndInspectSymbol={onAdd}
        onAskInChat={onAskInChat}
      />,
    );

    await waitFor(() => {
      expect(screen.getByTestId("panoramic-hero-card")).toBeTruthy();
      expect(screen.getByText("净流动性 6.020 T USD")).toBeTruthy();
      expect(screen.getByText("当前盘面异常信号")).toBeTruthy();
      // 首屏默认展开大盘筹码与资金流宽幅双图台 + 4 列齐平微比例条 + 护栏自动停用提示
      expect(screen.getByTestId("research-detail-structure")).toBeTruthy();
      expect(container.querySelectorAll(".research-pulse-meter")).toHaveLength(4);
      expect(screen.getByText(/此前生效的战略基线「旧多头基线」已自动停用/)).toBeTruthy();
    });

    // 无假开关「下钻：人机共驾」、无主卡联网开关、无复盘透镜
    expect(screen.queryByText(/人机共驾/)).toBeNull();
    expect(screen.queryByText(/联网验真：/)).toBeNull();
    expect(screen.queryByText("个人报告复盘审计")).toBeNull();

    // 联网交叉验真隐显收进顶栏「数据源 ▾」且默认开启；存在 region_restricted 源时展示地区避坑提示
    fireEvent.click(screen.getByRole("button", { name: /数据源/ }));
    expect(screen.getByText("联网交叉验真")).toBeTruthy();
    expect(screen.getByRole("button", { name: "已开启" })).toBeTruthy();
    expect(screen.getByText(/存在地区受限源：衍生品接口常限制/)).toBeTruthy();
    fireEvent.keyDown(document, { key: "Escape" });

    // 单框四列脉搏切至周期基率与全市场广度
    fireEvent.click(screen.getByRole("button", { name: /周期基率与期权墙/ }));
    expect(screen.getByTestId("research-detail-analogs")).toBeTruthy();
    expect(screen.getByText("补齐 1D 全历史")).toBeTruthy();

    fireEvent.click(screen.getByRole("button", { name: /全市场广度与轮动/ }));
    expect(screen.getByTestId("research-detail-breadth")).toBeTruthy();
    fireEvent.click(screen.getByText("加入自选并看图"));
    expect(onAdd).toHaveBeenCalledWith("SUIUSDT");

    // 方案 A：点击异常信号行本身只切回对应脉搏宽幅图，绝不误触 AI 启动
    const signalInspectBtn = screen.getByRole("button", { name: /BTCUSDT 处于 LVN 真空带.*查看图表/ });
    fireEvent.click(signalInspectBtn);
    expect(screen.getByTestId("research-detail-structure")).toBeTruthy();
    expect(researchClient.startResearchRun).not.toHaveBeenCalled();

    // 点击异常信号右侧独立的「以此出研报」按钮才以默认 web_enabled=true 发起研报
    const signalRow = signalInspectBtn.parentElement!;
    fireEvent.click(signalRow.querySelector("button.research-signal-row__run")!);
    await waitFor(() => {
      expect(researchClient.startResearchRun).toHaveBeenCalledWith(
        expect.objectContaining({ lens: "structure_base_rate", web_enabled: true }),
      );
    });

    // 外部 AI 协作桥：导入 JSON 并切入 1260px 同轴双栏研报
    fireEvent.click(screen.getByRole("button", { name: "外部 AI" }));
    fireEvent.click(screen.getByRole("menuitem", { name: /导入外部研报与基线/ }));
    const textarea = await screen.findByLabelText("外部研报 JSON 输入");
    fireEvent.change(textarea, {
      target: {
        value: JSON.stringify({
          title: "全市场战略大盘研报",
          executive_summary: "64000 为核心密集区。",
          sections: [],
        }),
      },
    });
    fireEvent.click(screen.getByRole("button", { name: "校验并导入" }));

    await waitFor(() => {
      expect(researchClient.importExternalResearch).toHaveBeenCalledTimes(1);
      expect(screen.getByTestId("research-memo")).toBeTruthy();
      expect(screen.getByTestId("strategic-anchor-card")).toBeTruthy();
      expect(screen.getByTestId("research-evidence-rail")).toBeTruthy();
    });

    // 研报页杜绝漏出原始英文枚举（panoramic_macro / bullish / inactive）
    const memoText = screen.getByTestId("research-memo").textContent ?? "";
    expect(memoText).not.toContain("panoramic_macro");
    expect(memoText).not.toContain("bullish");
    expect(memoText).not.toContain("inactive");
    expect(memoText).toContain("全维战略研报");
    expect(memoText).toContain("偏多");
    expect(memoText).toContain("未生效");
    expect(memoText).toContain("外部 SOTA 导入");

    // 研报页头「在会话中提问」直通工作台会话，且无冗余深潜抽屉入口
    expect(screen.queryByText("单点深潜")).toBeNull();
    expect(screen.queryByText("深潜此点")).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "在会话中提问" }));
    expect(onAskInChat).toHaveBeenCalledWith("res_1", null);

    // 全市场模式仍可直接绑定 BTCUSDT 证伪提醒
    fireEvent.click(screen.getByRole("button", { name: "绑定 BTCUSDT 提醒" }));
    await waitFor(() => {
      expect(alertsClient.createPriceAlert).toHaveBeenCalledWith(
        expect.objectContaining({ symbol: "BTCUSDT", price_low: "61000" }),
      );
    });

    // 激活战略基线后，修改证伪价可直接点「保存证伪价」而不误触停用
    fireEvent.click(screen.getByText("设为生效战略基线"));
    await waitFor(() => {
      expect(researchClient.updateStrategicAnchor).toHaveBeenCalledWith("anc_1", {
        is_active: true,
        invalidation_price: "61000",
      });
    });
    const invInput = screen.getByLabelText("战略证伪价");
    fireEvent.change(invInput, { target: { value: "59500" } });
    fireEvent.click(screen.getByRole("button", { name: "保存证伪价" }));
    await waitFor(() => {
      expect(researchClient.updateStrategicAnchor).toHaveBeenLastCalledWith("anc_1", {
        is_active: true,
        invalidation_price: "59500",
      });
    });

    // 研报页页头标题在元信息之上，对照表支持语义着色与等宽数字，导出菜单收束为 3 项
    const memoNode = screen.getByTestId("research-memo");
    const memoHead = memoNode.querySelector(".research-memo__intro");
    expect(memoHead?.firstElementChild?.tagName).toBe("H1");
    expect(memoNode.querySelector("strong.report-emphasis__bull")?.textContent).toBe("回踩低吸");
    expect(memoNode.querySelector("td.research-table__levels")?.textContent).toBe("61000 / 64000");

    // 战略基线卡渲染四级关键价位带与近期宏观事件；右栏纯物证图且不可用广度收为底部 1 行提示；底栏溯源可直达外链
    expect(memoText).toContain("战略区划价格带");
    expect(memoText).toContain("核心支撑带");
    expect(memoText).toContain("筹码主战场");
    expect(memoText).toContain("61,000.00 – 64,000.00");
    expect(memoText).toContain("2026-06-17 FOMC 利率决议");
    const railNode = screen.getByTestId("research-evidence-rail");
    expect(railNode.textContent).not.toContain("外部联网验真线索");
    expect(railNode.querySelector(".research-evidence-rail__gap")?.textContent).toContain("当前出口地区受限");
    const provLink = memoNode.querySelector("a.research-provenance__link");
    expect(provLink?.getAttribute("href")).toBe("https://www.reuters.com/markets/us/fed-holds-rates");

    fireEvent.click(screen.getByRole("button", { name: "导出" }));
    expect(screen.getAllByRole("menuitem")).toHaveLength(3);
    fireEvent.keyDown(document, { key: "Escape" });

    // 删除研报触发二次确认框，未确认前绝不直接调用删除接口
    fireEvent.click(screen.getByRole("button", { name: "删除" }));
    expect(screen.getByRole("dialog", { name: "删除战略研报" })).toBeTruthy();
    expect(researchClient.deleteResearchDocument).not.toHaveBeenCalled();
    fireEvent.click(screen.getByRole("button", { name: "确认删除" }));
    await waitFor(() => {
      expect(researchClient.deleteResearchDocument).toHaveBeenCalledWith("res_1");
    });
    // 整页交互用例反复按可访问名查询；jsdom 对每个节点计算样式，并发跑全量时会超过默认 5s。
  }, 30_000);

  it("distinguishes unscanned breadth from upstream scan failure honestly", async () => {
    vi.mocked(researchClient.loadResearchCockpit)
      .mockResolvedValueOnce({
        ...MOCK_COCKPIT,
        market_breadth: {
          status: "not_scanned",
          universe_size: 0,
          candidates: [],
          captured_at: null,
          advancing_pct: null,
          median_change_24h_pct: null,
          median_funding_rate: null,
          btc_volume_share_pct: null,
          above_ma20_pct: null,
          regime_note: null,
          error_detail: null,
        },
      })
      .mockResolvedValueOnce({
        ...MOCK_COCKPIT,
        market_breadth: {
          status: "upstream_unavailable",
          universe_size: 0,
          candidates: [],
          error_detail: "proxy_error",
          captured_at: null,
          advancing_pct: null,
          median_change_24h_pct: null,
          median_funding_rate: null,
          btc_volume_share_pct: null,
          above_ma20_pct: null,
          regime_note: null,
        },
      });
    vi.mocked(researchClient.startResearchSyncJob).mockResolvedValueOnce({
      job_id: "rsj_breadth_fail",
      kind: "breadth",
      symbol: "BTCUSDT",
      force: true,
      status: "failed",
      stage: "done",
      detail: "proxy_error",
      progress: { done: 0, total: 1 },
      sources: [],
      result: {
        breadth: {
          status: "upstream_unavailable",
          universe_size: 0,
          candidates: [],
          error_detail: "proxy_error",
          captured_at: null,
          advancing_pct: null,
          median_change_24h_pct: null,
          median_funding_rate: null,
          btc_volume_share_pct: null,
          above_ma20_pct: null,
          regime_note: null,
        },
        macro_sources: null,
        daily_history: null,
      },
      error_code: "upstream_unavailable",
      error_detail: "proxy_error",
      started_at: "2026-06-01T12:00:00Z",
      updated_at: "2026-06-01T12:00:01Z",
    });
    render(<ResearchPage watchlistSymbols={["BTCUSDT"]} />);
    const breadthBtn = await screen.findByRole("button", { name: /全市场广度与轮动/ });
    expect(breadthBtn.textContent).toContain("尚未扫描");

    fireEvent.click(breadthBtn);
    fireEvent.click(screen.getByRole("button", { name: "扫描全市场广度" }));
    await waitFor(() => {
      expect(researchClient.startResearchSyncJob).toHaveBeenCalledWith({
        kind: "breadth",
        symbol: "BTCUSDT",
        force: true,
      });
      const alerts = screen.getAllByRole("alert");
      expect(alerts.some((el) => el.textContent?.includes("全市场扫描失败：proxy_error"))).toBe(true);
    });
    expect(breadthBtn.textContent).toContain("扫描失败");
    expect(breadthBtn.textContent).not.toContain("尚未扫描");
  });
});
