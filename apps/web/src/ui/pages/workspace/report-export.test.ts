import { afterEach, describe, expect, it, vi } from "vitest";

import "@/ui/testing/preload-en-copy";
import {
  EXPORT_DOCUMENT_ADAPTATIONS,
  REPORT_PRINT_COLLAPSE_SELECTOR,
  buildReportExportDocument,
  buildReportExportHtml,
  collapseDetailsForPrint,
  collectAppCss,
  exportReportFile,
  inlineExportFonts,
} from "@/ui/domains/report/report-export";
import { buildReportExportMarkdown, exportReportMarkdownFile } from "./report-markdown-export";
import { reportRecord } from "./report-page-view-test-helper";

const PAGE_HTML = '<article class="report-page"><p>正文</p></article>';

describe("导出样式来源：序列化浏览器正在使用的规则", () => {
  it("serializes same-origin sheets including nested group rules", () => {
    const css = collectAppCss([
      {
        cssRules: [
          { cssText: ".a { color: red }" },
          { cssText: "@media print {}", cssRules: [{ cssText: ".b { color: blue }" }] },
        ],
      },
    ]);
    expect(css).toContain(".a { color: red }");
    expect(css).toContain(".b { color: blue }");
  });

  it("skips cross-origin sheets and sheets whose rules cannot be read", () => {
    const css = collectAppCss([
      { href: "https://cross.example/x.css", cssRules: [{ cssText: ".cross {}" }] },
      {
        get cssRules(): ArrayLike<{ cssText: string }> {
          throw new Error("SecurityError");
        },
      },
      { cssRules: [{ cssText: ".d {}" }] },
    ]);
    expect(css).toContain(".d {}");
    expect(css).not.toContain(".cross {}");
  });

  it("returns an empty string when no readable sheets exist", () => {
    expect(collectAppCss([])).toBe("");
  });

  it("filters browser-extension sheets, deduplicates @property, strips empty CSSOM declarations and Noto Sans SC chunks", () => {
    const extStyle = document.createElement("style");
    extStyle.setAttribute("data-darkreader-mode", "dynamic");
    document.head.append(extStyle);

    const css = collectAppCss([
      {
        ownerNode: extStyle,
        cssRules: [{ cssText: ".darkreader { background: black; }" }],
      },
      {
        cssRules: [
          { cssText: '@property --tw-blur { syntax: "*"; inherits: false; }' },
          {
            cssText:
              '@font-face { font-family: "Noto Sans SC Variable"; src: url("/assets/noto-sans-sc-5.woff2") format("woff2-variations"); }',
          },
          {
            cssText:
              '@font-face { font-family: "Geist Variable"; src: url("/assets/geist-latin.woff2") format("woff2-variations"); }',
          },
          { cssText: ".card { background-image: ; background-color: ; color: var(--text); }" },
        ],
      },
      {
        cssRules: [{ cssText: '@property --tw-blur { syntax: "*"; inherits: false; }' }],
      },
    ]);

    extStyle.remove();
    expect(css).not.toContain("darkreader");
    expect(css).not.toContain("Noto Sans SC Variable");
    expect(css).toContain("Geist Variable");
    expect(css).not.toContain("background-image:");
    expect(css).toContain(".card { color: var(--text); }");
    expect(css.match(/@property --tw-blur/g)).toHaveLength(1);
  });

  it("inlines retained woff2 font URLs across prod assets, Vite dev paths, and same-origin absolute URLs, dropping failed multi-line blocks", async () => {
    const origin = window.location.origin;
    const rawCss = [
      '@font-face { font-family: "Geist Variable"; src: url("/assets/geist-latin.woff2") format("woff2-variations"); }',
      '@font-face {\n  font-family: "Geist Dev";\n  src: url("/node_modules/@fontsource-variable/geist/files/geist-latin-wght-normal.woff2?t=1") format("woff2-variations");\n}',
      `@font-face { font-family: "Geist Mono"; src: url("${origin}/assets/geist-mono.woff2") format("woff2-variations"); }`,
      '@font-face {\n  font-family: "Broken Font";\n  src: url("/assets/missing.woff2") format("woff2");\n}',
    ].join("\n");
    const fakeBytes = new Uint8Array([119, 79, 70, 50]);
    const mockFetch = vi.fn().mockImplementation((url: string) => {
      if (url.includes("missing.woff2")) {
        return Promise.resolve({ ok: false });
      }
      return Promise.resolve({
        ok: true,
        arrayBuffer: () => Promise.resolve(fakeBytes.buffer),
      });
    });

    const inlined = await inlineExportFonts(rawCss, mockFetch as unknown as typeof fetch);
    expect(inlined.match(/data:font\/woff2;base64,d09GMg==/g)).toHaveLength(3);
    expect(inlined).not.toContain("/assets/geist-latin.woff2");
    expect(inlined).not.toContain("/node_modules/");
    expect(inlined).not.toContain("Broken Font");
    expect(inlined).not.toContain("missing.woff2");
  });
});

describe("报告导出", () => {
  afterEach(() => {
    vi.useRealTimers();
    vi.restoreAllMocks();
    vi.unstubAllGlobals();
    document.body.innerHTML = "";
  });

  it("wraps the page html in a self-contained document with the inlined stylesheet", () => {
    const html = buildReportExportDocument(PAGE_HTML, "BTCUSDT 报告", ".report-page{color:red}");
    expect(html).toContain("<!doctype html>");
    expect(html).toContain('<meta charset="utf-8" />');
    expect(html).toContain("<title>BTCUSDT 报告</title>");
    expect(html).toContain(PAGE_HTML);
    // 样式走 <style> 内联——离线打开不改样。（vitest 会把 `?raw` 的 CSS 桩成空串，
    // 所以真实样式链的内容断言放构造参数上：注入什么、文件里就是什么。）
    expect(html).toContain("<style>\n.report-page{color:red}\n</style>");
  });

  it("appends the standalone-document adaptations after the serialized styles", () => {
    // /：序列化的应用壳样式里 `body{overflow-y:hidden}` 会让导出件整页滚不动、
    // 桌面灰背景会从卡片四周透出；适配段必须排在序列化样式**之后**（同特异度靠后写覆盖）。
    const html = buildReportExportDocument(
      PAGE_HTML,
      "BTCUSDT 报告",
      "body { overflow-y: hidden; }\nbody { background: var(--bg-app); }",
    );
    expect(html).toContain(EXPORT_DOCUMENT_ADAPTATIONS);
    expect(html).toContain("body { overflow-y: auto; }");
    expect(html).toContain("body { background: var(--surface-page); }");
    const serializedAt = html.indexOf("body { overflow-y: hidden; }");
    const adaptationAt = html.indexOf("body { overflow-y: auto; }");
    expect(serializedAt).toBeGreaterThan(-1);
    expect(adaptationAt).toBeGreaterThan(serializedAt);
    const serializedBgAt = html.indexOf("body { background: var(--bg-app); }");
    const adaptationBgAt = html.indexOf("body { background: var(--surface-page); }");
    expect(serializedBgAt).toBeGreaterThan(-1);
    expect(adaptationBgAt).toBeGreaterThan(serializedBgAt);
  });

  it("escapes the title instead of injecting it", () => {
    const html = buildReportExportDocument(PAGE_HTML, "<script>alert(1)</script>", "");
    expect(html).toContain("<title>&lt;script&gt;alert(1)&lt;/script&gt;</title>");
    expect(html).not.toContain("<script>");
  });

  it("escapes closing style sequences inside serialized css rules", () => {
    const html = buildReportExportDocument(
      PAGE_HTML,
      "BTCUSDT 报告",
      '.x::before { content: "</style><script>alert(1)</script>"; }',
    );
    expect(html).toContain("<\\/style>");
    expect(html).not.toContain("</style><script>");
  });

  it("exports the live preview without the action buttons", async () => {
    document.body.innerHTML = `
      <article class="report-page">
        <div class="page-head">
          <div class="page-head__intro"><h2>BTCUSDT 报告</h2></div>
          <div class="page-head__actions"><button>导出</button><button>返回工作台</button></div>
        </div>
        <p data-testid="report-thesis">结论正文</p>
      </article>`;
    const createObjectURL = vi.fn(() => "blob:mock");
    const revokeObjectURL = vi.fn();
    vi.stubGlobal("URL", Object.assign(URL, { createObjectURL, revokeObjectURL }));
    const clicks: string[] = [];
    const originalCreate = document.createElement.bind(document);
    vi.spyOn(document, "createElement").mockImplementation((tag: string) => {
      const node = originalCreate(tag) as HTMLAnchorElement;
      if (tag === "a") {
        Object.defineProperty(node, "click", { value: () => clicks.push(node.download) });
      }
      return node;
    });

    vi.useFakeTimers();
    const res = await exportReportFile({ fileName: "BTCUSDT_x.html", title: "BTCUSDT 报告" });
    expect(res).toEqual({ saved: true, path: null, via: "browser" });
    expect(clicks).toEqual(["BTCUSDT_x.html"]);
    expect(createObjectURL).toHaveBeenCalledTimes(1);
    expect(revokeObjectURL).not.toHaveBeenCalled();
    vi.advanceTimersByTime(60_000);
    expect(revokeObjectURL).toHaveBeenCalledWith("blob:mock");
    const html = buildReportExportHtml("BTCUSDT 报告") ?? "";
    expect(html).toContain("结论正文");
    expect(html).not.toContain("page-head__actions");
  });

  it("reports failure instead of downloading when no report page is on screen", async () => {
    document.body.innerHTML = "";
    expect(await exportReportFile({ fileName: "x.html", title: "x" })).toEqual({ saved: false });
  });

  it("replaces in-app reference link buttons with plain text spans and strips transient outcome loading nodes", () => {
    document.body.innerHTML = `
      <article class="report-page">
        <p class="report-rail__reference">
          <button class="report-rail__reference-link" type="button">延续引用：前一份报告</button>
        </p>
        <p data-outcome-loading="true">正在核验后续 K 线路径…</p>
      </article>`;
    const html = buildReportExportHtml("BTCUSDT 报告") ?? "";
    expect(html).toContain('<span class="report-rail__reference-text">延续引用：前一份报告</span>');
    expect(html).not.toContain("report-rail__reference-link");
    expect(html).not.toContain("正在核验后续 K 线路径");
    expect(html).toContain(":root { color-scheme: light; }");
  });

  it("purifies ReportDecisionStamp into a read-only line when selected and strips it when unselected", () => {
    document.body.innerHTML = `
      <article class="report-page">
        <section class="report-decision-stamp">
          <span class="report-decision-stamp__label">个人决定（可选）</span>
          <button type="button" aria-pressed="true">采纳执行</button>
          <button type="button" aria-pressed="false">放弃观望</button>
          <div class="report-decision-stamp__note-row">
            <input value="等回踩确认后再入场" />
            <button type="button">保存备注</button>
          </div>
        </section>
      </article>`;
    const selectedHtml = buildReportExportHtml("BTCUSDT 报告") ?? "";
    expect(selectedHtml).toContain("个人决定（可选） · 采纳执行 · 等回踩确认后再入场");
    expect(selectedHtml).not.toContain("<button");
    expect(selectedHtml).not.toContain("<input");

    document.body.innerHTML = `
      <article class="report-page">
        <section class="report-decision-stamp">
          <span class="report-decision-stamp__label">个人决定（可选）</span>
          <button type="button" aria-pressed="false">采纳执行</button>
        </section>
      </article>`;
    const emptyHtml = buildReportExportHtml("BTCUSDT 报告") ?? "";
    expect(emptyHtml).not.toContain("report-decision-stamp");
    expect(emptyHtml).not.toContain("<button");
  });

  it("collapses bottom details, candidates, and quality fold drawers by default in HTML export and print helper", () => {
    document.body.innerHTML = `
      <article class="report-page">
        <details class="report-plan-block__candidates" open><summary>方案菜单</summary></details>
        <details class="report-page__quality-fold" open><summary>告警摘要</summary></details>
        <details class="report-page__details" open><summary>数据明细</summary></details>
      </article>`;
    const html = buildReportExportHtml("BTCUSDT 报告") ?? "";
    expect(html).not.toMatch(/<details[^>]*\bopen\b/);

    const detailsNode = document.querySelector<HTMLDetailsElement>("details.report-page__details");
    expect(detailsNode?.open).toBe(true);
    const restore = collapseDetailsForPrint(REPORT_PRINT_COLLAPSE_SELECTOR);
    expect(detailsNode?.open).toBe(false);
    restore();
    expect(detailsNode?.open).toBe(true);
  });

  it("builds and downloads a clean zero-HTML Markdown report with plan, outcome, readings and converted emphasis", async () => {
    const report = reportRecord("r_md", {
      document_no: "PX-TA-20261023-001",
      updated_at: "2026-10-23T08:00:00Z",
      live_price: "98650",
      live_price_at: "2026-10-23T07:59:50Z",
      summary: {
        direction: "long",
        confidence: "78%",
        thesis: "价格回踩 ++98000 支撑带++ 获买盘承接，警惕 --96800 破位风险--。",
        primary_timeframe: "4h",
        reference_timeframes: [],
      },
      execution_plans: {
        selected_direction: "long",
        long_plan: {
          direction: "long",
          setup: "trend_continuation",
          entry_zone: "98000 - 98500",
          entry_price_hint: "98500",
          stop_loss: "96800",
          invalidation_level: "96800",
          targets: ["102500"],
          rr: "2.35",
          grade: "B",
          status: "actionable",
          structure_penalty: {
            action: "downgrade",
            from_grade: "A",
            to_grade: "B",
            reasons: [{ kind: "target_crosses_poc", poc_price: "100400.0000" }],
          },
          rationale: "Trend setup.",
          plan_id: null,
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
        selected_plan: null,
        plan_map: null,
        resting_plan_id: null,
        resting_plan: null,
        resting_plan_map: null,
      },
      digest: {
        market_structure: ["++箱体下沿守住++，多头结构未破。"],
        execution_and_risk: ["uncovered"],
      },
      provenance: {
        primary_timeframe: "4h",
        reference_timeframes: ["1d"],
        indicator_mode: "preset",
        indicator_preset: "trend_breakout",
        indicators_used: ["EMA(20,50,200)", "SUPERTREND(10,3)"],
        technical_input_keys: ["technical_facts"],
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
      price_ladder: [
        { price: "102500", roles: ["plan_tp1"], label_hint: "4h", distance_pct: 3.9, side: "above" },
        { price: "98650", roles: ["live_price"], distance_pct: 0, side: "at" },
        { price: "97500", roles: ["box_lower"], label_hint: "20B", distance_pct: -1.17, side: "below" },
        { price: "96800", roles: ["plan_stop"], distance_pct: -1.88, side: "below" },
      ],
      segment_context: {
        timeframe: "4h",
        box: { window: 20, lower: "97500", upper: "103000", width_atr: "3.2", touches: 4 },
        location: "inside",
        reference_positions: [],
        poc_wall_price: "100400",
        departure: null,
        vah_price: null,
        val_price: null,
        high_volume_zones: [],
        low_volume_zones: [],
        notes: [],
      },
      quality_score: { overall: 88, dimensions: { consistency: 88 } },
    });

    const md = buildReportExportMarkdown(report, {
      language: "zh-CN",
      outcomeState: {
        kind: "ready",
        outcome: {
          report_id: "r_md",
          symbol: "BTCUSDT",
          status: "tp1_hit",
          invalidation_before_entry: false,
          tp1_reached: true,
          bars_evaluated: 6,
          realized_r: "2.35",
        },
      },
    });

    expect(md).toContain("# BTCUSDT 报告");
    expect(md).toContain("- **报告编号**: PX-TA-20261023-001");
    expect(md).toContain("- **指标方案**: 流派预设 · 趋势突破");
    expect(md).toContain("4小时");
    expect(md).toContain("20 根窗口");
    expect(md).toContain("价格回踩 **98000 支撑带** 获买盘承接，警惕 **96800 破位风险**。");
    expect(md).not.toContain("++");
    expect(md).not.toContain("--");
    expect(md).toContain("## 执行方案");
    expect(md).toContain("## 空间价位尺");
    expect(md).toContain("## 盘面结构与筹码地形");
    expect(md).toContain("结构扣分（可执行·强 → 可执行·中）：第一目标需穿越突出筹码峰 100,400.00");
    expect(md).toContain("### 方案实盘核验");
    expect(md).toContain("已达 TP1");
    expect(md).toContain("_本节上游未覆盖。_");
    expect(md).toContain("**突出筹码峰**: 100,400.00");
    expect(md).not.toMatch(/<(article|div|section|span|p)\b/i);

    const createObjectURL = vi.fn(() => "blob:md");
    const revokeObjectURL = vi.fn();
    vi.stubGlobal("URL", Object.assign(URL, { createObjectURL, revokeObjectURL }));
    const clicks: string[] = [];
    const originalCreate = document.createElement.bind(document);
    vi.spyOn(document, "createElement").mockImplementation((tag: string) => {
      const node = originalCreate(tag) as HTMLAnchorElement;
      if (tag === "a") {
        Object.defineProperty(node, "click", { value: () => clicks.push(node.download) });
      }
      return node;
    });

    vi.useFakeTimers();
    expect(await exportReportMarkdownFile({ fileName: "BTCUSDT_2026-10-23_r_md.md", report })).toEqual({
      saved: true,
      path: null,
      via: "browser",
    });
    expect(clicks).toEqual(["BTCUSDT_2026-10-23_r_md.md"]);
    expect(revokeObjectURL).not.toHaveBeenCalled();
    vi.advanceTimersByTime(60_000);
    expect(revokeObjectURL).toHaveBeenCalledWith("blob:md");
  });

  it("defaults English Markdown export to report.output_language with valid CommonMark, R/R, units, and zero CJK punctuation", () => {
    const enReport = reportRecord("r_md_en", {
      document_no: "PX-TA-20261023-002",
      output_language: "en-US",
      updated_at: "2026-10-23T08:00:00Z",
      live_price: "98650",
      live_price_at: "2026-10-23T07:59:50Z",
      summary: {
        direction: "long",
        confidence: "未评估",
        thesis: "Price -- steady on spot demand -- holds ++98000 support++ while watching --96800--.",
        primary_timeframe: "4h",
        reference_timeframes: [],
      },
      execution_plans: {
        ruling_state: "actionable_selected",
        selected_direction: "long",
        long_plan: {
          direction: "long",
          setup: "trend_continuation",
          entry_zone: "98000 - 98500",
          entry_price_hint: "98500",
          stop_loss: "96800",
          invalidation_level: "96800",
          targets: ["102500"],
          rr: "2.35",
          grade: "A",
          status: "actionable",
          plan_id: null,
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
      position_result: {
        bias: "neutral",
        account_capital: "10000",
        risk_per_trade: "1",
        max_loss_amount: "100",
        suggested_size: "0",
        suggested_notional: "0",
        watch_only_reason: "no directional bias",
        summary: "No directional bias.",
      },
      derivatives_context: {
        funding_observation_window: "recent_3_settlements",
        open_interest_observation_windows: {},
        open_interest_horizons: {},
        premium_observation_window: "1h_x_24",
        premium_index_trend: "flat",
        sentiment_collection_status: "complete",
        global_long_short_ratio: "1.42",
        global_long_short_ratio_window_percentile: "105",
        symbol: "",
        collected_at: "",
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
        global_long_short_ratio_previous: null,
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
      timeframe_alignment: {
        higher: {
          alignment: "aligned_bullish",
          score: 2,
          detail: [{ timeframe: "1d", side: "higher", ema_topology: "bullish", alignment_vs_main: "aligned" }],
        },
        lower: { alignment: "insufficient", score: 0, detail: [] },
      },
      provenance: {
        primary_timeframe: "4h",
        reference_timeframes: ["1d"],
        indicator_mode: "custom",
        indicators_used: ["EMA(20,50,200)"],
        technical_input_keys: ["technical_facts"],
        backgrounds: [],
        degradations: [],
        objective_timeframe: null,
        indicator_preset: null,
        chart_content: { total: 0 },
        canvas_evidence: { entries: [], uncited_asset_ids: [] },
        recognized_structures: null,
        strategic_anchor_id: null,
        strategic_anchor_title: null,
        strategic_anchor_invalidated_reason: null,
      },
      data_quality: {
        status: "partial",
        completeness: 0.75,
        missing_sources: ["funding_rate", "oi_stats_4h"],
      },
    });

    const md = buildReportExportMarkdown(enReport, {
      outcomeState: {
        kind: "ready",
        outcome: {
          report_id: "r_md_en",
          symbol: "BTCUSDT",
          status: "tp1_hit",
          invalidation_before_entry: false,
          tp1_reached: true,
          bars_evaluated: 1,
          realized_r: "2.35",
        },
      },
    });

    expect(md).toContain("# BTCUSDT report");
    expect(md).toContain("- **Report No.**: PX-TA-20261023-002");
    expect(md).toContain("- **Indicator mode**: Custom indicators (1 item)");
    expect(md).toContain("- **Confidence**: Not assessed");
    expect(md).toContain("Price -- steady on spot demand -- holds **98000 support** while watching **96800**.");
    expect(md).toContain("- **Selected:** Long · Trend continuation");
    expect(md).not.toContain("**Selected: **");
    expect(md).toContain("R/R 2.35");
    expect(md).not.toContain("RR 2.35");
    expect(md).toContain("- **Account capital**: 10,000.00 USDT");
    expect(md).toContain("- **Risk per trade**: 1%");
    expect(md).toContain("- **Max loss cap**: 100.00 USDT");
    expect(md).toContain("No directional bias in this ruling; no suggested position size.");
    expect(md).not.toContain("**Suggested size**");
    expect(md).toContain("- **Realized R**: +2.35R");
    expect(md).toContain("Percentile 100");
    expect(md).toContain("1d Long (Aligned)");
    expect(md).toContain("Funding rate, Open interest (4h)");
    expect(md).not.toMatch(/[\u3400-\u9fff（），。；：！？、「」『』【】《》]/);
  });
});
