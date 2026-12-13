/**
 * 报告结构化 Markdown 导出：从 `ReportRecordResponse` 直接装配干净的买方战术备忘录，不带任何 HTML 标签。
 */
import { DIGEST_UNCOVERED_SENTINEL, type OutputLanguage } from "@/generated/gateway-contracts";
import { saveTextExport, type ExportSaveOutcome } from "@/ui/lib/export-save";
import { ensureEnCopyLoaded, joinList, translate, zhKey } from "@/ui/lib/i18n/ui-language";
import { normalizeOutputLanguage } from "@/ui/lib/output-language";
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
import { formatAnalysisPresetLabel } from "@/ui/patterns/chart-panel/analysis-indicator-preferences";

import type { OutcomeLoadState } from "./ReportOutcomeSection";
import type { ReportDigestSections } from "@/generated/gateway-response-contracts";
import type { ReportRecordResponse } from "./report-client";
import { cleanEmphasisToMarkdown, wrapMarkdownStrong } from "./report-emphasis-parse";
import { clampPercentile, formatReportNumber, formatReportRange, formatSignedR } from "./report-numbers";
import { formatReportOutcomeStatus } from "./report-outcome-labels";
import {
  isPlanAwaitingTrigger,
  resolveExecutionRulingState,
  resolveRestingWatchPlan,
  resolveSelectedExecutionPlan,
} from "./report-plan-box";
import { planStopLevel } from "./report-plan-levels";
import {
  formatAlignmentVsMain,
  formatEmaTopology,
  formatPlanGrade,
  formatPlanMapNote,
  formatPlanRulingState,
  formatPlanSetup,
  formatPlanTargetRole,
  formatPlanTargetSource,
  formatPlanTriggerState,
  formatPriceLadderRole,
  formatReferenceAlignment,
  formatSegmentLocation,
  formatWatchReason,
} from "./report-quality-labels";
import {
  formatJudgeSelectedPlanLabel,
  formatMissingSourceLabel,
  formatPlanStructureDowngrade,
  formatPositionWatchReason,
  formatPriceLadderHint,
  formatReportConfidence,
  formatRrTag,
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

export function buildReportExportMarkdown(
  report: ReportRecordResponse,
  options: {
    language?: OutputLanguage;
    outcomeState?: OutcomeLoadState;
  } = {},
): string {
  const language = options.language ?? normalizeOutputLanguage(report.output_language);
  const sections: string[] = [];

  const title = translate("{symbol} 报告", language, { symbol: report.symbol }, "report.title");
  const primaryTf = report.provenance?.primary_timeframe ?? report.summary?.primary_timeframe ?? null;
  const refTfs = report.provenance?.reference_timeframes ?? [];
  const metaLines = [
    ...(report.document_no ? [`- **${translate("报告编号", language)}**: ${report.document_no}`] : []),
    `- **${translate("更新时间", language)}**: ${formatTimestampOrDash(report.updated_at)}`,
    `- **${translate("状态", language)}**: ${formatReportStatusLabel(report.status, language)}`,
  ];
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
  sections.push(`# ${title}\n\n${metaLines.join("\n")}`);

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
  sections.push(`## ${translate("分析结论", language)}\n\n${conclusionLines.join("\n\n")}`);

  if (report.execution_plans) {
    const ruling = resolveExecutionRulingState(report.execution_plans);
    const selected = resolveSelectedExecutionPlan(report.execution_plans, { fallbackToFirstSlot: true });
    const resting = !selected ? resolveRestingWatchPlan(report.execution_plans) : null;
    const plan = selected?.plan ?? resting?.plan ?? null;
    const planMap = selected?.planMap ?? resting?.planMap ?? null;
    const isResting = !selected && Boolean(resting);

    if (plan) {
      const awaiting = isResting || isPlanAwaitingTrigger(plan, planMap);
      const setup = formatPlanSetup(plan.setup, language);
      const stop = planMap?.stop_loss ?? planStopLevel(plan);
      const downgrade = formatPlanStructureDowngrade(plan.rationale, language);
      const headerLead = isResting
        ? translate("裁决置空立即执行 · 右侧观察预案：", language)
        : translate("本次选定：", language);
      const gradeKey = isResting ? translate("预案状态", language) : translate("参考价评级", language);
      const gradeVal = isResting
        ? `${formatPlanRulingState("resting_watch", language)} · ${formatPlanGrade(plan.grade, language)}`
        : formatPlanGrade(plan.grade, language);
      const planLines = [
        `- ${wrapMarkdownStrong(headerLead)}${formatDirectionLabel(plan.direction, language)}${setup ? ` · ${setup}` : ""}`,
        `- **${translate("裁决状态", language)}**: ${formatPlanRulingState(ruling, language)}`,
        `- **${gradeKey}**: ${gradeVal}`,
        `- **${translate(awaiting ? "观察区" : "入场区", language)}**: ${formatReportRange(plan.entry_zone)}`,
        `- **${translate(awaiting ? "暂定失效位" : "止损", language)}**: ${formatReportNumber(stop)}`,
      ];
      if (downgrade) planLines.push(`- ${downgrade}`);
      if (planMap?.targets.length) {
        for (const target of planMap.targets) {
          const role = formatPlanTargetRole(target.role, language) ?? target.role;
          const source = formatPlanTargetSource(target.source, language);
          const tf = target.timeframe ? formatTimeframeLabel(target.timeframe, language) : null;
          const sourceMeta = [source, tf].filter(Boolean).join(" · ");
          const rr = !awaiting && target.rr ? ` · ${formatRrTag(target.rr, language)}` : "";
          planLines.push(
            `- **${role}**: ${formatReportNumber(target.price)}${sourceMeta ? ` (${sourceMeta})` : ""}${rr}`,
          );
        }
      } else if (plan.targets.length) {
        planLines.push(
          `- **${translate("目标", language)}**: ${plan.targets.map((p) => formatReportNumber(p)).join(" / ")}${!awaiting && plan.rr ? ` · ${formatRrTag(plan.rr, language)}` : ""}`,
        );
      }
      if (planMap?.notes?.length) {
        planLines.push(`- ${planMap.notes.map((n) => formatPlanMapNote(n, language)).join(" ")}`);
      }
      if (plan.status !== "actionable" && plan.watch_only_reason) {
        planLines.push(`- ${formatWatchReason(plan.watch_only_reason, language)}`);
      }
      if (report.position_result) {
        const pos = report.position_result;
        const watchReason = pos.watch_only_reason ? formatPositionWatchReason(pos.watch_only_reason, language) : null;
        planLines.push(
          `\n### ${translate("仓位换算", language)}\n`,
          `- **${translate("本次本金", language)}**: ${formatReportNumber(pos.account_capital)} USDT`,
          `- **${translate("单笔风险", language)}**: ${pos.risk_per_trade}%`,
          `- **${translate("最大亏损上限", language)}**: ${formatReportNumber(pos.max_loss_amount)} USDT`,
        );
        if (watchReason) {
          planLines.push(`- ${watchReason}`);
        } else {
          planLines.push(
            `- **${translate("建议数量", language)}**: ${pos.suggested_size}`,
            `- **${translate("建议名义仓位", language)}**: ${formatReportNumber(pos.suggested_notional)} USDT`,
          );
        }
      }
      if (options.outcomeState?.kind === "ready" && options.outcomeState.outcome.status !== "not_applicable") {
        const out = options.outcomeState.outcome;
        const realizedR = formatSignedR(out.realized_r);
        const unrealizedR = formatSignedR(out.unrealized_r);
        planLines.push(
          `\n### ${translate("方案实盘核验", language)}\n`,
          `- **${translate("实盘状态", language)}**: ${formatReportOutcomeStatus(out.status, language)}`,
          `- **${translate("已核验根数", language)}**: ${out.bars_evaluated}`,
        );
        if (realizedR) planLines.push(`- **${translate("达成赔率", language)}**: ${realizedR}`);
        if (unrealizedR) planLines.push(`- **${translate("浮动赔率", language)}**: ${unrealizedR}`);
      }
      if (report.execution_plans.candidates?.length) {
        planLines.push(
          `\n### ${translate("方案菜单（{count}）", language, { count: report.execution_plans.candidates.length })}\n`,
        );
        for (const cand of report.execution_plans.candidates) {
          const status = formatPlanTriggerState(cand.trigger_state, language) ?? formatPlanGrade(cand.grade, language);
          const stopVal = planStopLevel(cand);
          const meta = [
            cand.entry_zone ? `${translate("入场区", language)} ${formatReportRange(cand.entry_zone)}` : null,
            stopVal ? `${translate("止损", language)} ${formatReportNumber(stopVal)}` : null,
            cand.targets[0]
              ? translate("主目标 {price}", language, { price: formatReportNumber(cand.targets[0]) })
              : null,
          ]
            .filter(Boolean)
            .join(" · ");
          planLines.push(
            `- **${formatDirectionLabel(cand.direction, language)} · ${formatPlanSetup(cand.setup, language) ?? "--"}** (${status})${meta ? `: ${meta}` : ""}`,
          );
        }
      }
      sections.push(`## ${translate("执行方案", language)}\n\n${planLines.join("\n")}`);
    } else {
      sections.push(
        `## ${translate("执行方案", language)}\n\n- **${translate("裁决状态", language)}**: ${formatPlanRulingState("standby", language)}\n- ${translate("当前无满足赔率门槛的执行或挂单预案，保持空仓观望。", language)}`,
      );
    }
  }

  if (report.price_ladder?.length) {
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
    sections.push(`## ${translate("空间价位尺", language)}\n\n${ladderLines.join("\n")}`);
  }

  if (report.digest) {
    for (const group of MARKDOWN_DIGEST_CHAPTERS) {
      if (group.id === "history" && !report.reference) continue;
      const lines = group.keys.flatMap((key) => digestLines(report.digest?.[key], language));
      if (lines.length === 0) continue;
      const body = lines.map((line) => `- ${line}`).join("\n");
      sections.push(`## ${translate(group.title, language)}\n\n${body}`);
    }
  }

  const sentimentLines = buildSentimentMarkdownLines(report, language);
  if (sentimentLines.length > 0) {
    sections.push(`## ${translate("情绪与背景读数", language)}\n\n${sentimentLines.join("\n")}`);
  }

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
  if (readingLines.length > 0) {
    sections.push(`## ${translate("盘面读数", language)}\n\n${readingLines.join("\n")}`);
  }

  if (report.persona_views?.length) {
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
    sections.push(`## ${translate("各方观点", language)}\n\n${personaBlocks.join("\n\n")}`);
  }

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
  if (qualityLines.length > 0) {
    sections.push(`## ${translate("质量与边界", language)}\n\n${qualityLines.join("\n")}`);
  }

  return `${sections.join("\n\n")}\n`;
}

export async function exportReportMarkdownFile(options: {
  fileName: string;
  report: ReportRecordResponse;
  language?: OutputLanguage;
  outcomeState?: OutcomeLoadState;
}): Promise<ExportSaveOutcome> {
  const language = normalizeOutputLanguage(options.language ?? options.report.output_language);
  if (language === "en-US") await ensureEnCopyLoaded();
  const markdown = buildReportExportMarkdown(options.report, {
    language,
    outcomeState: options.outcomeState,
  });
  if (!markdown.trim()) {
    return { saved: false };
  }
  return saveTextExport({
    fileName: options.fileName,
    contents: markdown,
    format: "markdown",
  });
}
