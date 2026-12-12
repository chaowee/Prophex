import type { MacroPressureLabel, ResearchLensId, StrategicGuardrailStatus } from "@/generated/gateway-contracts";
import { formatReportNumber } from "@/ui/pages/workspace/report-numbers";

import type {
  MarketBreadthCandidate,
  ResearchDocument,
  ResearchProvenanceEntry,
  StrategicAnchorCard,
  StrategicZoneBand,
} from "./research-types";

export const RESEARCH_LENS_LABELS: Record<ResearchLensId, string> = {
  panoramic_macro: "全维战略研报",
  macro_regime: "宏观与流动性",
  structure_base_rate: "筹码与周期基率",
  market_rotation: "全市场资金选美",
  report_review: "报告复盘审计",
  custom_deep_dive: "专题深潜",
};

export const RESEARCH_LENS_SHORT_LABELS: Record<ResearchLensId, string> = {
  panoramic_macro: "全维战略",
  macro_regime: "宏观流动性",
  structure_base_rate: "筹码基率",
  market_rotation: "资金选美",
  report_review: "复盘审计",
  custom_deep_dive: "专题深潜",
};

export const STRATEGIC_BIAS_LABELS: Record<StrategicAnchorCard["strategic_bias"], string> = {
  bullish: "偏多",
  bearish: "偏空",
  neutral: "中性",
};

export const GUARDRAIL_STATUS_LABELS: Record<StrategicGuardrailStatus, string> = {
  active: "生效中",
  inactive: "未生效",
  price_invalidated: "已触价格红线",
  macro_invalidated: "已触宏观红线",
  expired: "已过期",
};

export const PROVENANCE_SOURCE_LABELS: Record<ResearchProvenanceEntry["source_kind"], string> = {
  local_operator: "本地确定性算子",
  macro_cache: "本地宏观缓存",
  deribit: "Deribit 期权",
  web: "联网验真",
  external_sota: "外部 SOTA 导入",
};

export const MACRO_PRESSURE_LABELS: Record<MacroPressureLabel, string> = {
  tailwind: "偏顺风",
  tightening: "紧缩承压",
  credit_stress: "信用预警",
  unknown: "待同步",
};

export const BREADTH_TAG_LABELS: Record<MarketBreadthCandidate["tag"], string> = {
  leader: "相对强势领涨",
  resilient_divergence: "逆势抗跌底背离",
  funding_squeeze: "负费率轧空关注",
  watchlist_peer: "自选参照",
  weak: "相对走弱",
};

export type SemanticTone = "bull" | "bear" | "warn" | "neutral";

export function strategicBiasTone(bias: StrategicAnchorCard["strategic_bias"] | undefined): SemanticTone {
  if (bias === "bullish") return "bull";
  if (bias === "bearish") return "bear";
  return "neutral";
}

export function macroPressureTone(pressure: MacroPressureLabel | undefined): SemanticTone {
  if (pressure === "tailwind") return "bull";
  if (pressure === "credit_stress") return "bear";
  if (pressure === "tightening") return "warn";
  return "neutral";
}

export interface ResearchSectionPoint {
  lead?: string;
  text: string;
}

export type ResearchSectionBlock =
  | { kind: "paragraph"; text: string }
  | { kind: "points"; items: ResearchSectionPoint[] };

const CIRCLED_NUMERAL_SPLIT = /(?=[①②③④⑤⑥⑦⑧⑨⑩])/;
const LEADING_BULLET_PATTERN = /^(?:[-•*]\s+|\d+[.)、]\s*|[①②③④⑤⑥⑦⑧⑨⑩]\s*)/;
const POINT_LEAD_PATTERN = /^([^，：:。；;]{2,14})([：:])\s*(.+)$/;
const CIRCLED_LEAD_COMMA_PATTERN = /^([\u4e00-\u9fa5A-Za-z0-9/ -]{2,8})[，,]\s*(.+)$/;

function parsePointText(raw: string, allowCommaLead: boolean): ResearchSectionPoint {
  const cleaned = raw
    .trim()
    .replace(/[；;]+$/, "")
    .trim();
  const colonMatch = POINT_LEAD_PATTERN.exec(cleaned);
  if (colonMatch && colonMatch[1] && colonMatch[3]) {
    return { lead: colonMatch[1].trim(), text: colonMatch[3].trim() };
  }
  if (allowCommaLead) {
    const commaMatch = CIRCLED_LEAD_COMMA_PATTERN.exec(cleaned);
    if (commaMatch && commaMatch[1] && commaMatch[2]) {
      return { lead: commaMatch[1].trim(), text: commaMatch[2].trim() };
    }
  }
  return { text: cleaned };
}

/**
 * 将长段研究正文确定性拆分为舒适的段落与瑞士印刷级要点行：
 * - 兼容显式换行与 Markdown/序号列表；
 * - 将单段内的 `①…；②…；③…` 连续枚举自动拆点，兼顾历史已落库旧研报的可读性。
 */
export function splitResearchSectionBlocks(body: string): ResearchSectionBlock[] {
  const rawLines = body
    .split(/\n+/)
    .map((line) => line.trim())
    .filter(Boolean);

  const blocks: ResearchSectionBlock[] = [];
  let pendingPoints: ResearchSectionPoint[] = [];

  const flushPoints = () => {
    if (pendingPoints.length > 0) {
      blocks.push({ kind: "points", items: pendingPoints });
      pendingPoints = [];
    }
  };

  for (const line of rawLines) {
    if (LEADING_BULLET_PATTERN.test(line) && !line.includes("②")) {
      const stripped = line.replace(LEADING_BULLET_PATTERN, "").trim();
      if (stripped) pendingPoints.push(parsePointText(stripped, false));
      continue;
    }

    if (line.includes("①") && line.includes("②")) {
      flushPoints();
      const parts = line
        .split(CIRCLED_NUMERAL_SPLIT)
        .map((part) => part.trim())
        .filter(Boolean);
      const first = parts[0];
      let startIdx = 0;
      if (first && !first.startsWith("①")) {
        blocks.push({ kind: "paragraph", text: first });
        startIdx = 1;
      }
      const items: ResearchSectionPoint[] = [];
      let trailingParagraph: string | null = null;
      for (let idx = startIdx; idx < parts.length; idx += 1) {
        const piece = (parts[idx] ?? "").replace(LEADING_BULLET_PATTERN, "").trim();
        if (!piece) continue;
        if (idx === parts.length - 1) {
          const periodPos = piece.indexOf("。");
          if (periodPos > 0 && piece.length - periodPos - 1 >= 24) {
            items.push(parsePointText(piece.slice(0, periodPos + 1), true));
            trailingParagraph = piece.slice(periodPos + 1).trim();
            continue;
          }
        }
        items.push(parsePointText(piece, true));
      }
      if (items.length > 0) {
        blocks.push({ kind: "points", items });
      }
      if (trailingParagraph) {
        blocks.push({ kind: "paragraph", text: trailingParagraph });
      }
      continue;
    }

    flushPoints();
    blocks.push({ kind: "paragraph", text: line });
  }

  flushPoints();
  return blocks;
}

export const STRATEGIC_ZONE_ROLE_LABELS: Record<StrategicZoneBand["role"], string> = {
  resistance: "阻力 / 套牢区",
  no_chase_mid: "真空禁追带",
  support: "核心支撑带",
  accumulate: "战略承接区",
};

export function strategicZoneTone(role: StrategicZoneBand["role"]): SemanticTone {
  if (role === "support" || role === "accumulate") return "bull";
  if (role === "resistance") return "bear";
  return "warn";
}

export interface StrategicCoordinateItem {
  label: string;
  value: string;
}

const MACRO_HEADLINE_FACT_RE = /美联储净流动性|Fed Net Liquidity|实际利率|TIPS/;
const POC_FACT_PREFIX_RE = /^(?:核心筹码峰|POC:)/;
const INSUFFICIENT_SUMMARY_RE = /^insufficient|不足/;

/** 从物证卡与战略基线提炼顶层 2×2 战略坐标条，与战术报告 HeroCoordinateStrip 同形。 */
export function extractStrategicCoordinates(
  doc: ResearchDocument,
  t: (key: string, params?: Record<string, string | number>) => string,
): StrategicCoordinateItem[] {
  const items: StrategicCoordinateItem[] = [];
  const macroCard = doc.evidence_cards.find((c) => c.kind === "macro_regime");
  if (macroCard && macroCard.facts.length > 0) {
    const netLiq = macroCard.facts.find((f) => MACRO_HEADLINE_FACT_RE.test(f));
    items.push({ label: t("宏观水龙头"), value: netLiq ?? macroCard.facts[0] ?? macroCard.summary });
  }

  const vpCard = doc.evidence_cards.find((c) => c.kind === "volume_profile");
  if (vpCard && vpCard.facts.length > 0) {
    const pocFact = vpCard.facts.find((f) => POC_FACT_PREFIX_RE.test(f)) ?? vpCard.facts[0];
    if (pocFact) items.push({ label: t("筹码重心"), value: pocFact });
  }

  const analogCard = doc.evidence_cards.find((c) => c.kind === "historical_analogs");
  if (analogCard && analogCard.summary && !INSUFFICIENT_SUMMARY_RE.test(analogCard.summary)) {
    items.push({ label: t("历史周期基率"), value: analogCard.summary });
  }

  if (doc.anchor?.invalidation_price) {
    const target = doc.anchor.symbol ?? "BTCUSDT";
    const formattedPrice = formatReportNumber(doc.anchor.invalidation_price) || doc.anchor.invalidation_price;
    items.push({
      label: t("战略证伪位"),
      value: `${target} ${formattedPrice}`,
    });
  }

  return items.slice(0, 4);
}

export const FOCUSED_LENS_OPTIONS: ReadonlyArray<{ id: ResearchLensId; title: string; subtitle: string }> = [
  {
    id: "macro_regime",
    title: "宏观与流动性专精",
    subtitle: "美联储净流动性、实际利率、信用利差与跨资产相关性迁移。",
  },
  {
    id: "structure_base_rate",
    title: "大盘筹码与周期基率",
    subtitle: "长周期 POC/LVN 地形、亚欧美主动流、期权墙与历史胜率。",
  },
  {
    id: "market_rotation",
    title: "全市场资金选美",
    subtitle: "液态合约广度、相对强弱领涨与逆势抗跌候选。",
  },
];
