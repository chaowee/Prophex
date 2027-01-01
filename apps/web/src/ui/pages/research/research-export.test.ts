import { createElement } from "react";
import { render } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import "@/ui/testing/preload-en-copy";
import { collapseDetailsForPrint } from "@/ui/domains/report/report-export";

import { ResearchMemoView } from "./ResearchMemoView";
import {
  buildResearchExportHtml,
  buildResearchMarkdown,
  printResearchMemo,
  researchExportFileName,
} from "./research-export";
import type { ResearchDocument } from "@/generated/gateway-response-contracts";

const SAMPLE_DOC: ResearchDocument = {
  research_id: "res_exp_1",
  document_no: "PX-SR-20261209-001",
  lens: "panoramic_macro",
  symbol: null,
  output_language: "zh-CN",
  title: "全球美元抽水下的筹码真空",
  question: "全维战略评估",
  status: "finalized",
  web_enabled: false,
  executive_summary: "核心结论：以防守为主，关注 61000 证伪。",
  sections: [
    {
      section_id: "s1",
      heading: "维度一：宏观水龙头",
      body: "①价格端，TIPS 2.89%；②数量端，净流动性 5.77T。",
      cited_card_ids: [],
    },
  ],
  comparison_table: [{ subject: "BTCUSDT", stage: "熊市低位", key_levels: "50000 / 74282", stance: "防守" }],
  counter_evidence: ["日线收盘收复 74282.23"],
  coordinates: [{ kind: "macro", value: "美联储净流动性 5.77T" }],
  evidence_cards: [
    {
      card_id: "ev_1",
      kind: "macro_regime",
      title: "宏观体制与跨资产相关性",
      summary: "紧缩承压",
      severity: "warning",
      source_label: "FRED",
      facts: ["Fed Net Liquidity: 5.774T USD"],
      chart_type: "none",
      chart_data: {},
      alert_badge: null,
      as_of: null,
    },
  ],
  drill_rounds: [],
  next_branches: [],
  provenance: [
    {
      source_kind: "external_sota",
      label: "External SOTA",
      retrieved_at: "2026-12-09T16:25:00Z",
      stale_warning: false,
      url: null,
      published_at: null,
      narrative_verification: null,
      verification_note: null,
    },
  ],
  audit_warnings: [],
  anchor: {
    anchor_id: "anc_exp_1",
    research_id: "res_exp_1",
    symbol: null,
    title: "BTC 战略基线",
    regime_label: "估值压缩",
    strategic_bias: "bearish",
    thesis: "先防守后寻赔率",
    key_zones: [
      {
        role: "accumulate",
        label: "深蹲承接区",
        price_low: "50000",
        price_high: "53200",
      },
    ],
    upcoming_risk_events: ["2026-12-18 FOMC 利率决议"],
    invalidation_price: "74282.23",
    invalidation_direction: "above",
    invalidation_macro_rule: "TIPS <= 2.0%",
    invalidation_summary: "收复 74282.23 证伪",
    is_active: false,
    guardrail_status: "inactive",
    updated_at: "2026-12-09T16:25:00Z",
    expires_at: null,
    guardrail_reason: null,
  },
  created_at: "2026-12-09T16:25:00Z",
  updated_at: "2026-12-09T16:25:00Z",
  reference_report_id: null,
};

describe("research-export", () => {
  it("clones rendered ResearchMemoView DOM into standalone HTML preserving layout and stripping interactive controls", () => {
    const { unmount } = render(
      createElement(ResearchMemoView, {
        doc: SAMPLE_DOC,
        updatingAnchor: false,
        onBackToCockpit: vi.fn(),
        onDelete: vi.fn(),
        onToggleAnchor: vi.fn(),
      }),
    );

    const html = buildResearchExportHtml(SAMPLE_DOC, ".research-memo__sheet { display: grid; }");
    expect(html).toContain(".research-memo__sheet { display: grid; }");
    expect(html).toContain("research-studio__canvas");
    expect(html).toContain("74,282.23");
    expect(html).toContain("BTCUSDT（应用内设防）");
    expect(html).not.toContain("research-ticket-ledger__print-only");
    expect(html).toContain("编号 PX-SR-20261209-001");
    expect(html).toContain('data-testid="research-doc-no-stamp"');
    expect(html).toContain("宏观体制与跨资产相关性");
    expect(html).toContain('<details class="research-memo__details">');
    expect(html).not.toContain('<details class="research-memo__details" open');
    expect(html).toContain("含完整溯源，可在应用或 HTML 中查看");
    expect(html).not.toContain("<input");
    expect(html).not.toContain("page-head__actions");
    expect(researchExportFileName(SAMPLE_DOC, "html")).toBe("Prophex_PX-SR-20261209-001_GLOBAL.html");

    // 纸面打印前会临时收起用户已展开的反证与溯源抽屉并切换带编号标题，打印结束后幂等还原。
    const details = document.querySelector<HTMLDetailsElement>("details.research-memo__details");
    expect(details?.open).toBe(false);
    if (details) details.open = true;
    const restore = collapseDetailsForPrint("details.research-memo__details");
    expect(details?.open).toBe(false);
    restore();
    expect(details?.open).toBe(true);

    document.title = "Prophex";
    vi.spyOn(window, "requestAnimationFrame").mockImplementation((cb) => {
      cb(0);
      return 1;
    });
    const printSpy = vi.spyOn(window, "print").mockImplementation(() => {
      expect(document.title).toBe("Prophex_PX-SR-20261209-001_GLOBAL");
    });
    printResearchMemo(SAMPLE_DOC);
    expect(printSpy).toHaveBeenCalledTimes(1);
    window.dispatchEvent(new Event("afterprint"));
    expect(document.title).toBe("Prophex");
    vi.restoreAllMocks();
    unmount();

    // 当文档不含物证卡时，导出不渲染空右栏。
    const noCardDoc: ResearchDocument = { ...SAMPLE_DOC, evidence_cards: [] };
    render(
      createElement(ResearchMemoView, {
        doc: noCardDoc,
        updatingAnchor: false,
        onBackToCockpit: vi.fn(),
        onDelete: vi.fn(),
        onToggleAnchor: vi.fn(),
      }),
    );
    const singleHtml = buildResearchExportHtml(noCardDoc, "");
    expect(singleHtml).not.toContain("research-memo__rail");
    expect(singleHtml).toContain("research-memo__body--single");
  });

  it("localizes Markdown headings, enum labels, and cleans inline semantic emphasis markers", () => {
    const emphasizedDoc: ResearchDocument = {
      ...SAMPLE_DOC,
      executive_summary: "**防守为主**，++承接区确认++前严禁追高，--跌破 50000-- 转空，!!关注 74282 证伪!!。",
      sections: [
        {
          section_id: "s1",
          heading: "维度一：宏观水龙头",
          body: "①价格端，--实际利率偏高--；②数量端，++净流动性企稳++。",
          cited_card_ids: [],
        },
      ],
      comparison_table: [{ subject: "BTCUSDT", stage: "熊市低位", key_levels: "50000 / 74282", stance: "!!先防守!!" }],
      counter_evidence: ["++日线收盘收复 74282.23++ 则转强"],
    };
    const zhMd = buildResearchMarkdown(emphasizedDoc);
    expect(zhMd).toContain("- 报告编号: PX-SR-20261209-001");
    expect(zhMd).toContain("## 核心战略结论");
    expect(zhMd).toContain("## 战略基线票据");
    expect(zhMd).toContain("全维战略研报");
    expect(zhMd).toContain("偏空");
    expect(zhMd).toContain("战略承接区");
    expect(zhMd).toContain("50000 – 53200");
    expect(zhMd).toContain("2026-12-18 FOMC 利率决议");
    expect(zhMd).toContain("[外部 SOTA 导入]");
    expect(zhMd).toContain("**承接区确认**");
    expect(zhMd).toContain("**跌破 50000**");
    expect(zhMd).toContain("**关注 74282 证伪**");
    expect(zhMd).toContain("**先防守**");
    expect(zhMd).not.toContain("++");
    expect(zhMd).not.toContain("!!");
    expect(zhMd).not.toContain("panoramic_macro");
    expect(zhMd).not.toContain("bearish");

    const enMd = buildResearchMarkdown({ ...SAMPLE_DOC, output_language: "en-US" });
    expect(enMd).toContain("- Report No.: PX-SR-20261209-001");
    expect(enMd).toContain("## Executive Summary");
    expect(enMd).toContain("## Strategic Anchor Ticket");
    expect(enMd).toContain("Panoramic Strategic Briefing");
  });
});
