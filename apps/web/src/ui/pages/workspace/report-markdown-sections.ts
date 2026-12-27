import { DIGEST_UNCOVERED_SENTINEL, type OutputLanguage } from "@/generated/gateway-contracts";
import { joinList, translate, zhKey } from "@/ui/lib/i18n/ui-language";
import {
  formatDirectionLabel,
  formatPersonaLabel,
  formatReportStatusLabel,
  formatSignalDirectionLabel,
  formatSignalIndicator,
  formatSignalStrength,
  formatStageLabel,
  formatTimeframeLabel,
  formatTimestampOrDash,
  formatTrendLabel,
} from "@/ui/lib/presentation";
import {
  SENTIMENT_STATE_KINDS,
  formatSentimentStateKind,
  formatSentimentStateValue,
  formatSpotPerpFlowState,
} from "@/ui/lib/report-state-labels";
import { formatAnalysisPresetLabel } from "@/ui/domains/workspace/chart-panel/analysis-indicator-preferences";

import type { ReportDigestSections } from "@/generated/gateway-response-contracts";
import type { ReportRecordResponse } from "@/ui/domains/report/report-client";
import { cleanEmphasisToMarkdown } from "@/ui/domains/report/report-emphasis-parse";
import { clampPercentile, formatReportNumber, formatReportRange } from "@/ui/domains/report/report-numbers";
import {
  formatAlignmentVsMain,
  formatEmaTopology,
  formatPriceLadderRole,
  formatReferenceAlignment,
  formatSegmentLocation,
} from "./report-quality-labels";
import {
  formatJudgeSelectedPlanLabel,
  formatMissingSourceLabel,
  formatPriceLadderHint,
  formatReportConfidence,
  volumeProfileRows,
} from "./report-structure-labels";

const MARKDOWN_DIGEST_CHAPTERS: Array<{
  id: string;
  title: string;
  keys: Array<keyof ReportDigestSections>;
}> = [
  { id: "market_structure", title: "盘面结构与筹码地形", keys: ["market_structure"] },
  { id: "flow_and_positioning", title: "资金流与衍生品仓位", keys: ["flow_and_positioning"] },
  { id: "ic_verdict", title: "多空交锋与终审取舍", keys: ["ic_verdict"] },
  { id: "execution_and_risk", title: "执行剧本与失效风控", keys: ["execution_and_risk"] },
  { id: "history", title: "历史对比", keys: ["historical_comparison_summary"] },
];

function digestLines(value: string[] | string | null | undefined, language: OutputLanguage): string[] {
  const raw = Array.isArray(value) ? value : [value];
  return raw
    .map((item) => (typeof item === "string" ? item.trim() : ""))
    .filter(Boolean)
    .map((line) =>
      line.toLowerCase() === DIGEST_UNCOVERED_SENTINEL
        ? `_${translate("本节上游未覆盖。", language)}_`
        : cleanEmphasisToMarkdown(line),
    );
}

function formatRatePct(raw: string | null | undefined): string | null {
  if (!raw || !raw.trim()) return null;
  const num = Number(raw);
  if (!Number.isFinite(num)) return null;
  const pct = num * 100;
  return `${pct > 0 ? "+" : ""}${formatReportNumber(pct)}%`;
}

function buildSentimentMarkdownLines(report: ReportRecordResponse, language: OutputLanguage): string[] {
  const deriv = report.derivatives_context;
  if (!deriv) return [];
  const lines: string[] = [];
  const funding = formatRatePct(deriv.funding_rate);
  if (funding) {
    const delta = deriv.funding_rate_change_bps
      ? ` (${translate("较上期 {delta}", language, { delta: deriv.funding_rate_change_bps })})`
      : "";
    lines.push(`- **${translate("资金费率", language)}**: ${funding}${delta}`);
  }
  const premium = formatRatePct(deriv.premium_index);
  if (premium) {
    const trend = formatTrendLabel(deriv.premium_index_trend, language);
    const delta = deriv.premium_index_24h_change_bps ? `24h ${deriv.premium_index_24h_change_bps}` : "";
    const meta = [trend, delta].filter(Boolean).join(" · ");
    lines.push(`- **${translate("溢价指数", language)}**: ${premium}${meta ? ` (${meta})` : ""}`);
  }
  if (deriv.global_long_short_ratio) {
    const pctVal = clampPercentile(deriv.global_long_short_ratio_window_percentile);
    const pct = pctVal !== null ? ` (${translate("{percentile} 分位", language, { percentile: pctVal })})` : "";
    lines.push(
      `- **${translate("全局多空比", language)}**: ${formatReportNumber(deriv.global_long_short_ratio)}${pct}`,
    );
  }
  if (deriv.top_trader_long_short_position_ratio) {
    const pctVal = clampPercentile(deriv.top_trader_long_short_position_ratio_window_percentile);
    const pct = pctVal !== null ? ` (${translate("{percentile} 分位", language, { percentile: pctVal })})` : "";
    lines.push(
      `- **${translate("大户持仓比", language)}**: ${formatReportNumber(deriv.top_trader_long_short_position_ratio)}${pct}`,
    );
  }
  if (deriv.taker_buy_sell_ratio_1h) {
    const pctVal = clampPercentile(deriv.taker_buy_sell_ratio_1h_window_percentile);
    const pct = pctVal !== null ? ` (${translate("{percentile} 分位", language, { percentile: pctVal })})` : "";
    lines.push(
      `- **${translate("主动买卖比(1h)", language)}**: ${formatReportNumber(deriv.taker_buy_sell_ratio_1h)}${pct}`,
    );
  }
  if (report.sentiment_states) {
    for (const kind of SENTIMENT_STATE_KINDS) {
      lines.push(
        `- **${formatSentimentStateKind(kind, language)}**: ${formatSentimentStateValue(kind, report.sentiment_states[kind], language)}`,
      );
    }
  }
  const spotPerp = deriv.spot_perp_context?.spot_available ? deriv.spot_perp_context : null;
  if (spotPerp) {
    const ratio = spotPerp.spot_to_perp_volume_ratio
      ? ` · ${translate("现/期量比 {ratio}", language, { ratio: formatReportNumber(spotPerp.spot_to_perp_volume_ratio) })}`
      : "";
    lines.push(
      `- **${translate("期现订单流", language)}**: ${formatSpotPerpFlowState(spotPerp.flow_divergence_state, language)}${ratio}`,
    );
  }
  return lines;
}

function buildMultiTimeframeLines(report: ReportRecordResponse, language: OutputLanguage): string[] {
  const mtf = report.timeframe_alignment;
  if (!mtf) return [];
  const lines: string[] = [];
  for (const [sideLabel, group] of [
    [translate("高周期背景", language), mtf.higher],
    [translate("低周期时机", language), mtf.lower],
  ] as const) {
    if (!group || group.alignment === "insufficient" || !group.detail.length) continue;
    const detailText = group.detail
      .map((row) =>
        translate("{tf} {topology}（{vsMain}）", language, {
          tf: formatTimeframeLabel(row.timeframe, language),
          topology: formatEmaTopology(row.ema_topology, language),
          vsMain: formatAlignmentVsMain(row.alignment_vs_main, language),
        }),
      )
      .join(" / ");
    lines.push(`- **${sideLabel}** (${formatReferenceAlignment(group.alignment, language)}): ${detailText}`);
  }
  return lines;
}

export function buildReportMetaLines(report: ReportRecordResponse, language: OutputLanguage): string[] {
  const metaLines: string[] = [];
  const primaryTf = report.provenance?.primary_timeframe ?? report.summary?.primary_timeframe ?? null;
  const refTfs = report.provenance?.reference_timeframes ?? [];
  if (report.document_no) {
    metaLines.push(`- **${translate("报告编号", language)}**: ${report.document_no}`);
  }
  metaLines.push(
    `- **${translate("更新时间", language)}**: ${formatTimestampOrDash(report.updated_at)}`,
    `- **${translate("状态", language)}**: ${formatReportStatusLabel(report.status, language)}`,
  );
  if (primaryTf) {
    metaLines.push(`- **${translate("分析周期", language)}**: ${formatTimeframeLabel(primaryTf, language)}`);
  }
  if (refTfs.length > 0) {
    metaLines.push(
      `- **${translate("参考周期", language)}**: ${refTfs.map((tf) => formatTimeframeLabel(tf, language)).join(" / ")}`,
    );
  }
  if (report.provenance?.indicator_mode) {
    if (report.provenance.indicator_mode === "preset") {
      const presetText = report.provenance.indicator_preset
        ? `${translate("流派预设", language)} · ${translate(formatAnalysisPresetLabel(report.provenance.indicator_preset), language)}`
        : translate("流派预设", language);
      metaLines.push(`- **${translate("指标方案", language)}**: ${presetText}`);
    } else {
      const usedCount = report.provenance.indicators_used?.length ?? 0;
      const customLabel =
        usedCount === 0
          ? translate("纯裸 K（无技术指标）", language)
          : translate(
              "自定义方案（{count} 项）",
              language,
              { count: usedCount },
              usedCount === 1 ? "report.custom_scheme.one" : undefined,
            );
      metaLines.push(`- **${translate("指标方案", language)}**: ${customLabel}`);
    }
  }
  if (report.live_price) {
    const at = report.live_price_at ? ` (${formatTimestampOrDash(report.live_price_at)})` : "";
    metaLines.push(`- **${translate("分析时现价", language)}**: ${formatReportNumber(report.live_price)}${at}`);
  }
  if (report.degraded_stages?.length) {
    const stageLabels = report.degraded_stages.map((s) => formatStageLabel(s, language));
    metaLines.push(`- **${translate("降级", language)}**: ${joinList(language, stageLabels)}`);
  }
  if (report.partial_reason) {
    metaLines.push(`- **${translate("部分完成原因", language)}**: ${report.partial_reason}`);
  }
  if (report.strategic_tension) {
    metaLines.push(`- **${translate("战略基线张力提示", language)}**: ${report.strategic_tension}`);
  }
  if (report.user_decision) {
    const labelMap = {
      adopted: zhKey("采纳执行"),
      adjusted: zhKey("调整后执行"),
      skipped: zhKey("放弃观望"),
    } as const;
    const statusText = translate(labelMap[report.user_decision.status], language);
    const notePart = report.user_decision.note ? ` · ${report.user_decision.note}` : "";
    metaLines.push(`- **${translate("个人执行决定", language)}**: ${statusText}${notePart}`);
  }
  return metaLines;
}

export function buildConclusionSection(report: ReportRecordResponse, language: OutputLanguage): string {
  const thesis = report.summary?.thesis?.trim()
    ? cleanEmphasisToMarkdown(report.summary.thesis.trim())
    : translate("报告尚未生成核心结论。", language);
  const conclusionLines = [thesis];
  if (report.summary) {
    conclusionLines.push(
      `- **${translate("方向", language)}**: ${formatDirectionLabel(report.summary.direction, language)}`,
      `- **${translate("置信度", language)}**: ${formatReportConfidence(report.summary.confidence, language)}`,
    );
  }
  return `## ${translate("分析结论", language)}\n\n${conclusionLines.join("\n\n")}`;
}

export function buildPriceLadderSection(report: ReportRecordResponse, language: OutputLanguage): string | null {
  if (!report.price_ladder?.length) return null;
  const ladderLines = report.price_ladder.map((item) => {
    const priceText = item.range_text ? formatReportRange(item.range_text) : formatReportNumber(item.price);
    const roles = item.roles.map((r) => formatPriceLadderRole(r, language)).join(" / ");
    const dist =
      item.distance_pct != null && !item.roles.includes("live_price")
        ? ` (${item.distance_pct > 0 ? "+" : ""}${item.distance_pct.toFixed(2)}%)`
        : "";
    const formattedHint = formatPriceLadderHint(item.label_hint, language);
    const hint = formattedHint ? ` · ${formattedHint}` : "";
    return `- **${priceText}**${dist}: ${roles}${hint}`;
  });
  return `## ${translate("空间价位尺", language)}\n\n${ladderLines.join("\n")}`;
}

export function buildDigestSections(report: ReportRecordResponse, language: OutputLanguage): string[] {
  if (!report.digest) return [];
  const sections: string[] = [];
  for (const group of MARKDOWN_DIGEST_CHAPTERS) {
    if (group.id === "history" && !report.reference) continue;
    const lines = group.keys.flatMap((key) => digestLines(report.digest?.[key], language));
    if (lines.length === 0) continue;
    const body = lines.map((line) => `- ${line}`).join("\n");
    sections.push(`## ${translate(group.title, language)}\n\n${body}`);
  }
  return sections;
}

export function buildSentimentSection(report: ReportRecordResponse, language: OutputLanguage): string | null {
  const sentimentLines = buildSentimentMarkdownLines(report, language);
  if (sentimentLines.length === 0) return null;
  return `## ${translate("情绪与背景读数", language)}\n\n${sentimentLines.join("\n")}`;
}

export function buildReadingSection(report: ReportRecordResponse, language: OutputLanguage): string | null {
  const readingLines: string[] = [];
  if (report.segment_context?.box) {
    const box = report.segment_context.box;
    const range = box.lower && box.upper ? formatReportRange(`${box.lower} - ${box.upper}`) : "--";
    readingLines.push(
      `- **${translate("箱体", language)}**: ${range} · ${formatSegmentLocation(report.segment_context.location, language)}`,
    );
  }
  for (const row of volumeProfileRows(report.segment_context, language)) {
    readingLines.push(`- **${row.label}**: ${row.value}`);
  }
  for (const line of buildMultiTimeframeLines(report, language)) {
    readingLines.push(line);
  }
  const techSignals = (report.signal_events ?? []).filter((ev) => ev.category !== "sentiment");
  for (const sig of techSignals.slice(0, 10)) {
    const val = sig.value ? ` · ${formatReportNumber(sig.value)}` : "";
    readingLines.push(
      `- **${formatSignalIndicator(sig.indicator, language)}**: ${formatSignalDirectionLabel(sig.direction, language)} · ${formatSignalStrength(sig.strength, language)}${val} (${sig.basis})`,
    );
  }
  if (readingLines.length === 0) return null;
  return `## ${translate("盘面读数", language)}\n\n${readingLines.join("\n")}`;
}

export function buildPersonaSection(report: ReportRecordResponse, language: OutputLanguage): string | null {
  if (!report.persona_views?.length) return null;
  const personaBlocks = report.persona_views.map((view) => {
    const conf = typeof view.confidence === "number" ? ` · ${Math.round(view.confidence * 100)}%` : "";
    const planLabel = formatJudgeSelectedPlanLabel(view.selected_plan, report.execution_plans, language);
    const head = `### ${formatPersonaLabel(view.persona, language)} (${formatSignalDirectionLabel(view.direction, language)}${conf})`;
    const lines = [head];
    if (view.winner || planLabel) {
      const meta = [
        view.winner
          ? translate("裁决胜出：{winner}", language, { winner: formatDirectionLabel(view.winner, language) })
          : null,
        planLabel ? translate("选定方案：{plan}", language, { plan: planLabel }) : null,
      ]
        .filter(Boolean)
        .join(" · ");
      lines.push(`- ${meta}`);
    }
    if (view.summary_short) lines.push(`- ${view.summary_short}`);
    for (const kp of view.key_points) {
      lines.push(`- ${kp.point}${kp.evidence ? ` _(${kp.evidence})_` : ""}`);
    }
    return lines.join("\n");
  });
  return `## ${translate("各方观点", language)}\n\n${personaBlocks.join("\n\n")}`;
}

export function buildQualitySection(report: ReportRecordResponse, language: OutputLanguage): string | null {
  const qualityLines: string[] = [];
  if (report.quality_score) {
    qualityLines.push(`- **${translate("质量分", language)}**: ${report.quality_score.overall}`);
  }
  if (report.data_quality?.missing_sources.length) {
    const missing = report.data_quality.missing_sources.map((src) => formatMissingSourceLabel(src, language));
    qualityLines.push(`- **${translate("数据缺口", language)}**: ${joinList(language, missing)}`);
  }
  for (const issue of (report.quality_issues ?? []).filter(
    (item) => item.severity === "error" || item.severity === "warning",
  )) {
    qualityLines.push(`- [${issue.severity.toUpperCase()}] ${issue.detail}`);
  }
  if (qualityLines.length === 0) return null;
  return `## ${translate("质量与边界", language)}\n\n${qualityLines.join("\n")}`;
}
