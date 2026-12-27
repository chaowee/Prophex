/**
 * 报告结构化 Markdown 导出：从 `ReportRecordResponse` 直接装配干净的买方战术备忘录，不带任何 HTML 标签。
 */
import type { OutputLanguage } from "@/generated/gateway-contracts";
import { saveTextExport, type ExportSaveOutcome } from "@/ui/lib/export-save";
import { ensureEnCopyLoaded, translate } from "@/ui/lib/i18n/ui-language";
import { normalizeOutputLanguage } from "@/ui/lib/output-language";

import type { OutcomeLoadState } from "./ReportOutcomeSection";
import type { ReportRecordResponse } from "@/ui/domains/report/report-client";
import {
  buildConclusionSection,
  buildDigestSections,
  buildPersonaSection,
  buildPriceLadderSection,
  buildQualitySection,
  buildReadingSection,
  buildReportMetaLines,
  buildSentimentSection,
} from "./report-markdown-sections";
import { buildExecutionPlanSection } from "./report-markdown-plan-sections";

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
  const metaLines = buildReportMetaLines(report, language);
  sections.push(`# ${title}\n\n${metaLines.join("\n")}`);
  sections.push(buildConclusionSection(report, language));

  const planSection = buildExecutionPlanSection(report, { outcomeState: options.outcomeState }, language);
  if (planSection) sections.push(planSection);
  const ladderSection = buildPriceLadderSection(report, language);
  if (ladderSection) sections.push(ladderSection);
  sections.push(...buildDigestSections(report, language));
  const sentimentSection = buildSentimentSection(report, language);
  if (sentimentSection) sections.push(sentimentSection);
  const readingSection = buildReadingSection(report, language);
  if (readingSection) sections.push(readingSection);
  const personaSection = buildPersonaSection(report, language);
  if (personaSection) sections.push(personaSection);
  const qualitySection = buildQualitySection(report, language);
  if (qualitySection) sections.push(qualitySection);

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
