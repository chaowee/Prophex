import { translate } from "@/ui/lib/i18n/ui-language";
import { normalizeOutputLanguage } from "@/ui/lib/output-language";
import { formatTimestampOrDash } from "@/ui/lib/presentation";
import {
  buildReportExportDocument,
  collectAppCss,
  hasInlinableWoff2Urls,
  inlineExportFonts,
  printWithCollapsedDetails,
} from "@/ui/pages/workspace/report-export";
import { cleanEmphasisToMarkdown } from "@/ui/pages/workspace/report-emphasis-parse";
import { formatReportNumber } from "@/ui/pages/workspace/report-numbers";

import {
  GUARDRAIL_STATUS_LABELS,
  PROVENANCE_SOURCE_LABELS,
  RESEARCH_LENS_LABELS,
  STRATEGIC_BIAS_LABELS,
  STRATEGIC_ZONE_ROLE_LABELS,
  splitResearchSectionBlocks,
} from "./research-labels";
import type { ResearchDocument } from "./research-types";

function triggerDownload(content: string, fileName: string, mime: string): void {
  const blob = new Blob([content], { type: mime });
  const url = URL.createObjectURL(blob);
  const link = document.createElement("a");
  link.href = url;
  link.download = fileName;
  document.body.appendChild(link);
  link.click();
  link.remove();
  window.setTimeout(() => URL.revokeObjectURL(url), 1000);
}

function escapeMarkdownCell(raw: string): string {
  return raw
    .replaceAll("|", "\\|")
    .replace(/\r?\n+/g, " ")
    .trim();
}

/** 按研报自身语言装配结构化 Markdown，完全本地化标题、时间与枚举标签。 */
export function buildResearchMarkdown(doc: ResearchDocument): string {
  const lang = normalizeOutputLanguage(doc.output_language);
  const scope = doc.symbol ?? translate("全市场 · BTC 基准", lang);
  const lensLabel = translate(RESEARCH_LENS_LABELS[doc.lens], lang);
  const updated = formatTimestampOrDash(doc.updated_at);

  const lines: string[] = [
    `# ${doc.title}`,
    "",
    ...(doc.document_no ? [`- ${translate("报告编号", lang)}: ${doc.document_no}`] : []),
    `- ${translate("研究视角", lang)}: ${scope}`,
    `- ${translate("研究类型", lang)}: ${lensLabel}`,
    `- ${translate("更新时间", lang)}: ${updated}`,
    "",
  ];

  if (doc.executive_summary) {
    lines.push(`## ${translate("核心战略结论", lang)}`, "", cleanEmphasisToMarkdown(doc.executive_summary), "");
  }

  if (doc.anchor) {
    const biasLabel = translate(STRATEGIC_BIAS_LABELS[doc.anchor.strategic_bias], lang);
    const statusLabel = translate(
      GUARDRAIL_STATUS_LABELS[doc.anchor.is_active ? "active" : doc.anchor.guardrail_status],
      lang,
    );
    const meta = [biasLabel, statusLabel, doc.anchor.regime_label].filter(Boolean).join(" · ");
    lines.push(
      `## ${translate("战略基线票据", lang)}`,
      "",
      `- ${translate("**{title}**（{meta}）", lang, { title: doc.anchor.title, meta })}`,
      `- ${cleanEmphasisToMarkdown(doc.anchor.thesis)}`,
    );
    if (doc.anchor.invalidation_price) {
      const target = doc.anchor.symbol ?? doc.symbol ?? "BTCUSDT";
      lines.push(`- ${translate("战略证伪价", lang)}: ${target} ${doc.anchor.invalidation_price}`);
    }
    if (doc.anchor.invalidation_macro_rule) {
      lines.push(`- ${translate("宏观自动失效红线", lang)}: ${doc.anchor.invalidation_macro_rule}`);
    }
    if (doc.anchor.guardrail_reason) {
      lines.push(`- ${translate("护栏说明", lang)}: ${doc.anchor.guardrail_reason}`);
    }
    if (doc.anchor.key_zones.length > 0) {
      lines.push(`- ${translate("战略区划价格带", lang)}:`);
      for (const z of doc.anchor.key_zones) {
        const roleLabel = translate(STRATEGIC_ZONE_ROLE_LABELS[z.role], lang);
        lines.push(`  - [${roleLabel}] ${z.price_low} – ${z.price_high}: ${z.label}`);
      }
    }
    if (doc.anchor.upcoming_risk_events.length > 0) {
      lines.push(`- ${translate("前方风险事件", lang)}: ${doc.anchor.upcoming_risk_events.join(" / ")}`);
    }
    lines.push("");
  }

  for (const section of doc.sections) {
    lines.push(`## ${section.heading}`, "");
    for (const block of splitResearchSectionBlocks(section.body)) {
      if (block.kind === "paragraph") {
        lines.push(cleanEmphasisToMarkdown(block.text), "");
      } else {
        for (const item of block.items) {
          const lead = item.lead ? translate("**{lead}**：", lang, { lead: cleanEmphasisToMarkdown(item.lead) }) : "";
          lines.push(`- ${lead}${cleanEmphasisToMarkdown(item.text)}`);
        }
        lines.push("");
      }
    }
  }

  if (doc.comparison_table.length > 0) {
    lines.push(
      `## ${translate("横向对照矩阵", lang)}`,
      "",
      `| ${translate("标的 / 对象", lang)} | ${translate("所处阶段", lang)} | ${translate("关键价位", lang)} | ${translate("策略立场", lang)} |`,
      "| --- | --- | --- | --- |",
    );
    for (const row of doc.comparison_table) {
      lines.push(
        `| ${escapeMarkdownCell(row.subject)} | ${escapeMarkdownCell(row.stage)} | ${escapeMarkdownCell(row.key_levels)} | ${escapeMarkdownCell(cleanEmphasisToMarkdown(row.stance))} |`,
      );
    }
    lines.push("");
  }

  if (doc.counter_evidence.length > 0) {
    lines.push(`## ${translate("反证与证伪条件", lang)}`, "");
    for (const item of doc.counter_evidence) lines.push(`- ${cleanEmphasisToMarkdown(item)}`);
    lines.push("");
  }

  if (doc.audit_warnings.length > 0) {
    lines.push(`## ${translate("核验提示", lang)}`, "");
    for (const warn of doc.audit_warnings) lines.push(`- ${warn}`);
    lines.push("");
  }

  if (doc.provenance.length > 0) {
    lines.push(`## ${translate("证据溯源台账", lang)}`, "");
    for (const entry of doc.provenance) {
      const kindLabel = translate(PROVENANCE_SOURCE_LABELS[entry.source_kind], lang);
      const datePart = entry.published_at ? ` (${entry.published_at})` : "";
      const urlPart = entry.url ? ` — ${entry.url}` : "";
      lines.push(`- [${kindLabel}] ${entry.label}${datePart}${urlPart}`);
    }
    lines.push("");
  }

  return lines.join("\n");
}

export function researchExportBaseName(doc: ResearchDocument): string {
  const sym = doc.symbol ?? "GLOBAL";
  if (doc.document_no) {
    return `Prophex_${doc.document_no}_${sym}`;
  }
  const day = doc.updated_at.slice(0, 10);
  return `Prophex_Research_${sym}_${day}_${doc.research_id}`;
}

export function researchExportFileName(doc: ResearchDocument, ext: "md" | "html"): string {
  return `${researchExportBaseName(doc)}.${ext}`;
}

export function exportResearchMarkdown(doc: ResearchDocument): boolean {
  triggerDownload(buildResearchMarkdown(doc), researchExportFileName(doc, "md"), "text/markdown;charset=utf-8");
  return true;
}

function escapeHtml(raw: string): string {
  return raw.replaceAll("&", "&amp;").replaceAll("<", "&lt;").replaceAll(">", "&gt;").replaceAll('"', "&quot;");
}

/** 克隆当前预览的 `.research-memo` DOM 并净化交互控件，使导出 HTML 100% 尊重项目内样式。 */
export function cloneCleanResearchMemoHtml(doc: ResearchDocument): string | null {
  const memo = document.querySelector(".research-memo");
  if (!(memo instanceof HTMLElement)) {
    return null;
  }
  const clone = memo.cloneNode(true) as HTMLElement;
  const lang = normalizeOutputLanguage(doc.output_language);

  clone
    .querySelectorAll(".page-head__actions, .research-anchor-ticket__actions, .research-ticket-ledger__print-only")
    .forEach((node) => node.remove());

  const rail = clone.querySelector(".research-memo__rail");
  if (rail && !rail.querySelector(".research-evidence-rail")) {
    rail.remove();
    clone.querySelector(".research-memo__body")?.classList.add("research-memo__body--single");
  }

  clone.querySelectorAll("input").forEach((input) => {
    const valueSpan = document.createElement("span");
    valueSpan.className = "research-ticket-ledger__value";
    const trimmed = input.value.trim();
    valueSpan.textContent = trimmed ? formatReportNumber(trimmed) : "--";
    input.replaceWith(valueSpan);
  });

  const targetSym = doc.anchor?.symbol ?? doc.symbol ?? "BTCUSDT";
  clone.querySelectorAll(".research-ticket-ledger__alert-btn").forEach((btn) => {
    const valueSpan = document.createElement("span");
    valueSpan.className = "research-ticket-ledger__value";
    valueSpan.textContent = translate("{symbol}（应用内设防）", lang, { symbol: targetSym });
    btn.replaceWith(valueSpan);
  });

  clone.querySelectorAll("details.research-memo__details").forEach((details) => {
    details.removeAttribute("open");
  });

  return `<div class="research-studio__canvas">${clone.outerHTML}</div>`;
}

function buildFallbackResearchHtml(doc: ResearchDocument): string {
  const lang = normalizeOutputLanguage(doc.output_language);
  const scope = doc.symbol ?? translate("全市场", lang);
  const lensLabel = translate(RESEARCH_LENS_LABELS[doc.lens], lang);
  const sectionsHtml = doc.sections
    .map(
      (sec) =>
        `<section><h2>${escapeHtml(sec.heading)}</h2><p>${escapeHtml(cleanEmphasisToMarkdown(sec.body).replaceAll("**", ""))}</p></section>`,
    )
    .join("");
  const counterHtml =
    doc.counter_evidence.length > 0
      ? `<section><h2>${escapeHtml(translate("反证与证伪条件", lang))}</h2><ul>${doc.counter_evidence.map((c) => `<li>${escapeHtml(cleanEmphasisToMarkdown(c).replaceAll("**", ""))}</li>`).join("")}</ul></section>`
      : "";
  return `<div class="research-studio__canvas"><article class="research-memo"><h1>${escapeHtml(doc.title)}</h1><p>${escapeHtml(scope)} · ${escapeHtml(lensLabel)} · ${escapeHtml(formatTimestampOrDash(doc.updated_at))}</p><p>${escapeHtml(cleanEmphasisToMarkdown(doc.executive_summary).replaceAll("**", ""))}</p>${sectionsHtml}${counterHtml}</article></div>`;
}

export function buildResearchExportHtml(doc: ResearchDocument, css: string = collectAppCss()): string {
  const pageHtml = cloneCleanResearchMemoHtml(doc) ?? buildFallbackResearchHtml(doc);
  return buildReportExportDocument(pageHtml, doc.title, css, normalizeOutputLanguage(doc.output_language));
}

export function exportResearchHtml(doc: ResearchDocument): boolean | Promise<boolean> {
  const fileName = researchExportFileName(doc, "html");
  const pageHtml = cloneCleanResearchMemoHtml(doc) ?? buildFallbackResearchHtml(doc);
  const css = collectAppCss();
  const lang = normalizeOutputLanguage(doc.output_language);

  if (!hasInlinableWoff2Urls(css)) {
    triggerDownload(buildReportExportDocument(pageHtml, doc.title, css, lang), fileName, "text/html;charset=utf-8");
    return true;
  }
  return inlineExportFonts(css).then((inlinedCss) => {
    triggerDownload(
      buildReportExportDocument(pageHtml, doc.title, inlinedCss, lang),
      fileName,
      "text/html;charset=utf-8",
    );
    return true;
  });
}

/** 触发研究备忘录纸面打印或桌面原生 PDF 导出：打印前收起底部反证与溯源抽屉并带编号命名，完成后还原。 */
export function printResearchMemo(doc?: ResearchDocument): void | Promise<boolean | void> {
  return printWithCollapsedDetails("details.research-memo__details", doc ? researchExportBaseName(doc) : undefined);
}
