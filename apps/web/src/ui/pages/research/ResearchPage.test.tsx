import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import * as alertsClient from "@/ui/lib/alerts-client";

import * as researchClient from "./research-client";
import { splitResearchSectionBlocks } from "./research-labels";
import type { ResearchCockpitResponse, ResearchDocument } from "./research-types";
import { ResearchPage } from "./ResearchPage";

const MOCK_COCKPIT: ResearchCockpitResponse = {
  as_of: "2026-06-01T12:00:00Z",
  symbol: "BTCUSDT",
  macro: {
    as_of: "2026-06-01T12:00:00Z",
    regime: "crypto_independent",
    pressure: "tailwind",
    summary: "宏观流动性中性偏顺风。",
    metrics: [
      { series_id: "FED_NET_LIQ", source: "fred", label: "Fed Net Liquidity", value: "6.020", unit: "T USD" },
      { series_id: "DFII10", source: "fred", label: "10Y TIPS", value: "1.85", percentile_252d: 45, unit: "%" },
    ],
    correlations: [],
    sources: [
      { source: "fred", health: "ok", latest_data_date: "2026-05-30" },
      { source: "deribit", health: "region_restricted" },
    ],
    data_gaps: [],
  },
  cycle_position: {
    symbol: "BTCUSDT",
    close: 65000,
    ma200: 61000,
    ma200_deviation_pct: 6.56,
    drawdown_from_high_pct: -12.4,
    realized_vol_20d_pct: 48.2,
    bars_covered: 365,
  },
  volume_profile: {
    symbol: "BTCUSDT",
    timeframe: "1d",
    lookback_days: 180,
    bars_scanned: 180,
    status: "ok",
    poc_price: 64000,
    current_price: 65000,
    current_in_lvn: true,
    hvn_bands: [],
    lvn_bands: [],
    buckets: [
      {
        price_low: 63000,
        price_high: 65000,
        price_mid: 64000,
        base_volume: 1000,
        quote_volume: 64000000,
        share_pct: 100,
        zone: "poc",
      },
    ],
  },
  session_flow: {
    symbol: "BTCUSDT",
    timeframe: "1h",
    lookback_days: 30,
    bars_scanned: 720,
    taker_coverage_pct: 100,
    status: "ok",
    dominant_session: "美盘",
    dominant_side: "buy",
    sessions: [
      {
        session: "us",
        label: "美盘",
        utc_hours: "13-21",
        bars: 240,
        buy_base: 620,
        sell_base: 380,
        net_base: 240,
        net_quote: 15600000,
        buy_ratio: 0.62,
      },
    ],
  },
  historical_analogs: {
    symbol: "BTCUSDT",
    preset: "extreme_oversold_volume",
    rule_description: "RSI oversold",
    status: "insufficient_history",
    history_days_covered: 180,
    min_history_days_required: 365,
    sample_count: 0,
    min_samples_required: 5,
    failed_sample_dates: [],
  },
  option_wall: {
    currency: "BTC",
    status: "region_restricted",
    total_call_oi: 0,
    total_put_oi: 0,
    top_call_strikes: [],
    top_put_strikes: [],
    major_expiries: [],
  },
  market_breadth: {
    status: "ok",
    universe_size: 50,
    advancing_pct: 64,
    btc_volume_share_pct: 32,
    candidates: [
      {
        symbol: "SUIUSDT",
        in_watchlist: false,
        last_price: 3.2,
        change_24h_pct: 12.4,
        quote_volume_24h: 220000000,
        rs_7d_vs_btc_pct: 14.5,
        tag: "leader",
      },
    ],
  },
  tripped_anchor_notice: "此前生效的战略基线「旧多头基线」已自动停用：现价 58000 已跌破战略下沿证伪位 59000。",
  suggested_topics: [
    {
      topic_id: "topic_vp_vacuum",
      pillar: "structure",
      title: "BTCUSDT 处于 LVN 真空带——主跌中继还是筹码出清？",
      rationale: "长周期 POC 位于 64,000。",
      lens: "structure_base_rate",
      prompt: "拆解筹码真空带",
    },
  ],
};

const MOCK_DOC: ResearchDocument = {
  research_id: "res_1",
  lens: "panoramic_macro",
  symbol: null,
  output_language: "zh-CN",
  title: "全市场战略大盘研报",
  question: "全维战略评估",
  status: "finalized",
  web_enabled: false,
  executive_summary: "64000 为核心密集区，跌破 61000 证伪。",
  sections: [
    {
      section_id: "s1",
      heading: "宏观水龙头与筹码地形",
      body: "两条线索同步收紧：①价格端，10Y TIPS 位于 2.89%；②数量端，Fed Net Liquidity 仅 5.77T。后续重点盯防 61000 关键支撑是否失守以确认是否进入二次探底。",
      cited_card_ids: ["ev_macro"],
    },
  ],
  comparison_table: [{ subject: "BTCUSDT", stage: "测试支撑", key_levels: "61000 / 64000", stance: "++回踩低吸++" }],
  counter_evidence: ["若跌破 61000 则结构转弱"],
  evidence_cards: [
    {
      card_id: "ev_macro",
      kind: "macro_regime",
      title: "宏观体制与跨资产相关性",
      summary: "紧缩承压",
      severity: "warning",
      source_label: "FRED + Yahoo Finance 本地缓存",
      facts: ["美联储净流动性：5.774 万亿美元（252 日分位 P32.7）"],
      chart_type: "none",
      chart_data: {},
    },
    {
      card_id: "ev_breadth",
      kind: "market_breadth",
      title: "全市场资金广度与选美",
      summary: "当前出口地区受限",
      severity: "warning",
      alert_badge: "region_restricted",
      source_label: "Binance 液态合约内存扫描",
      facts: ["全市场广度暂不可用：当前出口地区受限"],
      chart_type: "none",
      chart_data: {},
    },
    {
      card_id: "ev_web_sources",
      kind: "web_evidence",
      title: "外部联网验真线索",
      summary: "联网召回 1 条外部新闻与事件线索",
      severity: "info",
      source_label: "联网搜索",
      facts: ["2026-06-01 · FOMC 维持利率不变"],
      chart_type: "none",
      chart_data: {},
    },
  ],
  drill_rounds: [],
  next_branches: [
    {
      branch_id: "br_1",
      label: "查期权墙",
      rationale: "核对 60000 Put 墙",
      suggested_prompt: "核对 60000 Put 墙",
      suggested_operators: ["option_wall"],
    },
  ],
  provenance: [
    {
      source_kind: "external_sota",
      label: "External SOTA",
      retrieved_at: "2026-06-01T12:00:00Z",
      stale_warning: false,
    },
    {
      source_kind: "web",
      label: "Reuters · Fed holds rates steady",
      url: "https://www.reuters.com/markets/us/fed-holds-rates",
      published_at: "2026-06-01",
      retrieved_at: "2026-06-01T12:00:00Z",
      stale_warning: false,
    },
  ],
  audit_warnings: [],
  anchor: {
    anchor_id: "anc_1",
    research_id: "res_1",
    symbol: null,
    title: "全市场多头基线",
    regime_label: "估值压缩（非信用事件）",
    strategic_bias: "bullish",
    thesis: "回踩承接",
    key_zones: [
      {
        role: "support",
        label: "筹码主战场",
        price_low: "61000",
        price_high: "64000",
      },
      {
        role: "no_chase_mid",
        label: "LVN 真空带",
        price_low: "66000",
        price_high: "69500",
      },
    ],
    upcoming_risk_events: ["2026-06-12 美国 CPI 通胀数据", "2026-06-17 FOMC 利率决议"],
    invalidation_price: "61000",
    invalidation_direction: "below",
    invalidation_summary: "破 61000 失效",
    is_active: false,
    guardrail_status: "inactive",
    updated_at: "2026-06-01T12:00:00Z",
  },
  created_at: "2026-06-01T12:00:00Z",
  updated_at: "2026-06-01T12:00:00Z",
};

describe("ResearchPage", () => {
  beforeEach(() => {
    vi.restoreAllMocks();
    vi.spyOn(researchClient, "loadResearchCockpit").mockResolvedValue(MOCK_COCKPIT);
    vi.spyOn(researchClient, "listResearchDocuments").mockResolvedValue([
      {
        research_id: "res_1",
        lens: "panoramic_macro",
        symbol: null,
        title: "全市场战略大盘研报",
        status: "finalized",
        anchor_active: false,
        updated_at: "2026-06-01T12:00:00Z",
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
  });

  it("distinguishes unscanned breadth from upstream scan failure honestly", async () => {
    vi.mocked(researchClient.loadResearchCockpit)
      .mockResolvedValueOnce({
        ...MOCK_COCKPIT,
        market_breadth: { status: "not_scanned", universe_size: 0, candidates: [] },
      })
      .mockResolvedValueOnce({
        ...MOCK_COCKPIT,
        market_breadth: {
          status: "upstream_unavailable",
          universe_size: 0,
          candidates: [],
          error_detail: "proxy_error",
        },
      });
    render(<ResearchPage watchlistSymbols={["BTCUSDT"]} />);
    const breadthBtn = await screen.findByRole("button", { name: /全市场广度与轮动/ });
    expect(breadthBtn.textContent).toContain("尚未扫描");

    fireEvent.click(breadthBtn);
    fireEvent.click(screen.getByRole("button", { name: "扫描全市场广度" }));
    await waitFor(() => {
      const alerts = screen.getAllByRole("alert");
      expect(alerts.some((el) => el.textContent?.includes("全市场扫描失败：proxy_error"))).toBe(true);
    });
    expect(breadthBtn.textContent).toContain("扫描失败");
    expect(breadthBtn.textContent).not.toContain("尚未扫描");
  });
});
