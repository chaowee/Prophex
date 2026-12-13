import type { OutputLanguage } from "@/generated/gateway-contracts";
import { canExportDesktopPdf, exportDesktopPdf, isDesktopPdfExporting } from "@/ui/lib/desktop-bridge";
import { saveTextExport, type DesktopPdfPrintSettled, type ExportSaveOutcome } from "@/ui/lib/export-save";
import { currentUiLanguage } from "@/ui/lib/i18n/ui-language";
import { logger } from "@/ui/lib/logger";
import { normalizeOutputLanguage } from "@/ui/lib/output-language";

/**
 * 报告导出：**克隆预览 DOM + 序列化并净化浏览器正在使用的应用样式 + 内联核心数字/拉丁字体**。
 *
 * 1. 样式源采集同源样式表并拦截浏览器扩展注入节点，去重重复的 `@property` / `@font-face`，剥离 CSSOM 空属性声明；
 * 2. 剥离离线 `file://` 下不可达的百余条 `/assets/noto-sans-sc-*.woff2` 分片（使中文统一走系统无衬线字体栈，零 404），
 *    并将同源 `Geist` / `Geist Mono` 字体内联为 `data:font/woff2;base64,...`，保障离线打开时等宽数字列不走样；
 * 3. 克隆时剔除应用内交互按钮与瞬态加载占位节点，锁定 `:root { color-scheme: light; }`。
 */

type CssRuleLike = { cssText: string };

type CssSheetLike = {
  cssRules?: ArrayLike<CssRuleLike & { cssRules?: ArrayLike<CssRuleLike> }>;
  href?: string | null;
  ownerNode?: unknown;
};

const EXTENSION_SIGNATURE_RE = /darkreader|immersive-translate|monica|grammarly|tampermonkey|stylish/i;
const EXTENSION_URL_RE = /(?:chrome|moz|safari-web)-extension:\/\//i;
const EMPTY_DECLARATION_RE = /(?:^|(?<=[{;\s]))[a-z-]+:\s*;\s*/gi;
const WOFF2_URL_RE = /url\(["']?([^"')]+?\.woff2(?:\?[^"')]+)?)["']?\)/gi;
const FONT_FACE_BLOCK_RE = /@font-face\s*\{[^}]*\}/gi;

function resolveSameOriginWoff2Url(rawUrl: string): string | null {
  const trimmed = rawUrl.trim();
  if (!trimmed || trimmed.startsWith("data:")) return null;
  try {
    const base = typeof window !== "undefined" ? window.location.href : "http://127.0.0.1/";
    const parsed = new URL(trimmed, base);
    if (typeof window !== "undefined" && parsed.origin !== window.location.origin) return null;
    return parsed.href;
  } catch {
    return null;
  }
}

function isExtensionSheet(sheet: CssSheetLike): boolean {
  if (sheet.href && EXTENSION_URL_RE.test(sheet.href)) return true;
  const node = sheet.ownerNode;
  if (!(node instanceof Element)) return false;
  const id = node.getAttribute("id") ?? "";
  const cls = node.getAttribute("class") ?? "";
  if (
    node.hasAttribute("data-darkreader-mode") ||
    node.hasAttribute("data-darkreader-scheme") ||
    node.hasAttribute("data-extension-id") ||
    EXTENSION_SIGNATURE_RE.test(`${id} ${cls}`)
  ) {
    return true;
  }
  return node.tagName === "STYLE" && Boolean(node.parentElement) && node.parentElement!.tagName !== "HEAD";
}

function shouldSkipFontFace(ruleText: string): boolean {
  return ruleText.trimStart().startsWith("@font-face") && /Noto Sans SC Variable|noto-sans-sc-/i.test(ruleText);
}

export function sanitizeCssRuleText(ruleText: string): string {
  if (!ruleText || EXTENSION_URL_RE.test(ruleText) || shouldSkipFontFace(ruleText)) return "";
  return ruleText.replace(EMPTY_DECLARATION_RE, "");
}

/** 跨源样式表的 `cssRules` 会抛 SecurityError——跳过；对 `@property` 与 `@font-face` 全局去重。 */
function serializeSheet(sheet: CssSheetLike, seenGlobalAtRules: Set<string>): string {
  const rules = sheet.cssRules;
  if (!rules) return "";
  const out: string[] = [];
  for (const rule of Array.from(rules)) {
    let rawText = rule.cssText;
    if (rule.cssRules && rawText.endsWith("{}")) {
      const inner = Array.from(rule.cssRules)
        .map((nested) => sanitizeCssRuleText(nested.cssText))
        .filter(Boolean)
        .join("\n");
      if (inner) rawText = `${rawText.slice(0, -1)}${inner}}`;
    }
    const cleaned = sanitizeCssRuleText(rawText).trim();
    if (!cleaned) continue;
    if (cleaned.startsWith("@property ") || cleaned.startsWith("@font-face")) {
      if (seenGlobalAtRules.has(cleaned)) continue;
      seenGlobalAtRules.add(cleaned);
    }
    out.push(cleaned);
  }
  return out.join("\n");
}

export function collectAppCss(sheets: ArrayLike<CssSheetLike> = document.styleSheets): string {
  const out: string[] = [];
  const seenGlobalAtRules = new Set<string>();
  for (const sheet of Array.from(sheets)) {
    if (isExtensionSheet(sheet)) continue;
    if (sheet.href && !sheet.href.startsWith(window.location.origin)) continue;
    try {
      const text = serializeSheet(sheet, seenGlobalAtRules);
      if (text.trim()) out.push(text);
    } catch {
      // 读不到规则的样式表（跨源或被策略拦截）跳过：导出不假装拿到了它没有的东西。
    }
  }
  return out.join("\n\n");
}

function arrayBufferToBase64(buffer: ArrayBuffer): string {
  const bytes = new Uint8Array(buffer);
  const chunkSize = 0x8000;
  const chunks: string[] = [];
  for (let offset = 0; offset < bytes.length; offset += chunkSize) {
    chunks.push(String.fromCharCode(...bytes.subarray(offset, offset + chunkSize)));
  }
  return btoa(chunks.join(""));
}

export function hasInlinableWoff2Urls(css: string): boolean {
  for (const match of css.matchAll(WOFF2_URL_RE)) {
    if (match[1] && resolveSameOriginWoff2Url(match[1])) {
      return true;
    }
  }
  return false;
}

const inlinedWoff2Cache = new Map<string, string>();

/** 将样式中保留的同源 `.woff2`（开发态、生产态与绝对同源 URL 均支持）转为内联 base64 Data URI；拉取失败时整块移除失效 `@font-face`。 */
export async function inlineExportFonts(css: string, fetcher?: typeof fetch): Promise<string> {
  const effectiveFetcher = fetcher ?? (typeof fetch === "function" ? fetch : undefined);
  const useCache = fetcher === undefined;
  const rawToResolved = new Map<string, string>();
  for (const match of css.matchAll(WOFF2_URL_RE)) {
    const raw = match[1];
    if (!raw || rawToResolved.has(raw)) continue;
    const resolvedUrl = resolveSameOriginWoff2Url(raw);
    if (resolvedUrl) {
      rawToResolved.set(raw, resolvedUrl);
    }
  }
  if (rawToResolved.size === 0 || !effectiveFetcher) {
    return css;
  }

  const dataUriByHref = new Map<string, string | null>();
  const uniqueHrefs = Array.from(new Set(rawToResolved.values()));
  await Promise.all(
    uniqueHrefs.map(async (href) => {
      if (useCache) {
        const cached = inlinedWoff2Cache.get(href);
        if (cached !== undefined) {
          dataUriByHref.set(href, cached);
          return;
        }
      }
      try {
        const response = await effectiveFetcher(href);
        if (!response.ok) {
          dataUriByHref.set(href, null);
          return;
        }
        const buffer = await response.arrayBuffer();
        const dataUri = `data:font/woff2;base64,${arrayBufferToBase64(buffer)}`;
        if (useCache) inlinedWoff2Cache.set(href, dataUri);
        dataUriByHref.set(href, dataUri);
      } catch {
        dataUriByHref.set(href, null);
      }
    }),
  );

  return css.replace(FONT_FACE_BLOCK_RE, (block) => {
    let failed = false;
    const replaced = block.replace(WOFF2_URL_RE, (full, raw: string) => {
      const href = rawToResolved.get(raw);
      if (!href) {
        return full;
      }
      const dataUri = dataUriByHref.get(href);
      if (!dataUri) {
        failed = true;
        return full;
      }
      return `url("${dataUri}")`;
    });
    return failed ? "" : replaced;
  });
}

/**
 * 独立文档适配：解除应用壳级锁滚与桌面灰背景，并固定浅色配色语义避免系统暗黑模式表单反色。
 */
export const EXPORT_DOCUMENT_ADAPTATIONS = [
  ":root { color-scheme: light; }",
  "body { overflow-y: auto; }",
  "body { background: var(--surface-page); }",
  ".report-page__doc-no-stamp { display: inline-flex; }",
  ".report-page__meta-doc-no { display: none; }",
].join("\n");

export function reportExportBaseName(report: {
  document_no?: string | null;
  report_id: string;
  symbol: string;
  updated_at: string;
}): string {
  if (report.document_no) {
    return `Prophex_${report.document_no}_${report.symbol}`;
  }
  const day = report.updated_at.slice(0, 10);
  return `Prophex_Report_${report.symbol}_${day}_${report.report_id}`;
}

export function buildReportExportDocument(
  pageHtml: string,
  title: string,
  css: string = collectAppCss(),
  language: OutputLanguage = currentUiLanguage(),
): string {
  const safeTitle = title.replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;");
  const safeCss = css.replace(/<\/style/gi, "<\\/style");
  return [
    "<!doctype html>",
    `<html lang="${normalizeOutputLanguage(language)}">`,
    "<head>",
    '<meta charset="utf-8" />',
    '<meta name="viewport" content="width=device-width, initial-scale=1" />',
    `<title>${safeTitle}</title>`,
    "<style>",
    safeCss,
    "</style>",
    "<style>",
    EXPORT_DOCUMENT_ADAPTATIONS,
    "</style>",
    "</head>",
    "<body>",
    pageHtml,
    "</body>",
    "</html>",
    "",
  ].join("\n");
}

function cloneCleanReportPageHtml(): string | null {
  const page = document.querySelector(".report-page");
  if (!(page instanceof HTMLElement)) {
    return null;
  }
  const clone = page.cloneNode(true) as HTMLElement;
  clone
    .querySelectorAll(
      ".page-head__actions, .report-plan-block__actions, [data-outcome-loading='true'], [data-testid='retry-report-outcome']",
    )
    .forEach((node) => node.remove());
  clone
    .querySelectorAll(
      "details.report-page__details, details.report-plan-block__candidates, details.report-page__quality-fold",
    )
    .forEach((details) => {
      details.removeAttribute("open");
    });
  clone.querySelectorAll(".report-rail__reference-link").forEach((node) => {
    const span = document.createElement("span");
    span.className = "report-rail__reference-text";
    span.textContent = node.textContent;
    node.replaceWith(span);
  });
  clone.querySelectorAll(".report-decision-stamp").forEach((stamp) => {
    const selectedBtn = stamp.querySelector('button[aria-pressed="true"]');
    const selectedLabel = selectedBtn?.textContent?.trim();
    if (!selectedLabel) {
      stamp.remove();
      return;
    }
    const labelText = stamp.querySelector(".report-decision-stamp__label")?.textContent?.trim() ?? "";
    const noteInput = stamp.querySelector("input");
    const noteText = noteInput instanceof HTMLInputElement ? noteInput.value.trim() : "";
    const summary = document.createElement("p");
    summary.className = "report-page__note";
    const parts = [labelText, selectedLabel, noteText].filter(Boolean);
    summary.textContent = parts.join(" · ");
    stamp.replaceWith(summary);
  });
  return clone.outerHTML;
}

/** 克隆当前预览的报告页；没有可导出的页面（报告未就绪）时返回 null。 */
export function buildReportExportHtml(title: string, language: OutputLanguage = currentUiLanguage()): string | null {
  const pageHtml = cloneCleanReportPageHtml();
  if (pageHtml === null) {
    return null;
  }
  return buildReportExportDocument(pageHtml, title, collectAppCss(), language);
}

/** 共享 HTML 文档导出入口：战术报告与战略研报共用样式收集、字体内联与保存路径。 */
export function saveExportHtmlDocument(options: {
  fileName: string;
  title: string;
  pageHtml: string;
  language?: OutputLanguage;
}): ExportSaveOutcome | Promise<ExportSaveOutcome> {
  const css = collectAppCss();
  if (hasInlinableWoff2Urls(css)) {
    return inlineExportFonts(css).then((inlinedCss) =>
      saveTextExport({
        fileName: options.fileName,
        contents: buildReportExportDocument(options.pageHtml, options.title, inlinedCss, options.language),
        format: "html",
      }),
    );
  }
  return saveTextExport({
    fileName: options.fileName,
    contents: buildReportExportDocument(options.pageHtml, options.title, css, options.language),
    format: "html",
  });
}

export function exportReportFile(options: {
  fileName: string;
  title: string;
  language?: OutputLanguage;
}): ExportSaveOutcome | Promise<ExportSaveOutcome> {
  const pageHtml = cloneCleanReportPageHtml();
  if (pageHtml === null) {
    return { saved: false };
  }
  return saveExportHtmlDocument({
    fileName: options.fileName,
    title: options.title,
    pageHtml,
    language: options.language,
  });
}

export const REPORT_PRINT_COLLAPSE_SELECTOR =
  "details.report-page__details, details.report-plan-block__candidates, details.report-page__quality-fold";

/** 打印前临时折叠已展开的审计/候选抽屉，返回恢复函数以便打印结束后还原用户原展开态。 */
export function collapseDetailsForPrint(selector: string): () => void {
  const closed: HTMLDetailsElement[] = [];
  document.querySelectorAll<HTMLDetailsElement>(selector).forEach((node) => {
    if (node.open) {
      node.open = false;
      closed.push(node);
    }
  });
  let restored = false;
  return () => {
    if (restored) return;
    restored = true;
    closed.forEach((node) => {
      node.open = true;
    });
  };
}

type ActivePrintSession = {
  owner: symbol;
  restoreDetails: () => void;
  previousTitle: string | null;
};

let activePrintSession: ActivePrintSession | null = null;

function isPrintTargetActive(element: Element | null | undefined): boolean {
  if (!element) return true;
  const layer = element.closest(".workspace-page-layer");
  return !layer || layer.classList.contains("is-active");
}

function beginPrintSession(owner: symbol, selector: string, printTitle?: string | null): void {
  if (activePrintSession) return;
  const restoreDetails = collapseDetailsForPrint(selector);
  const trimmedTitle = printTitle?.trim() || null;
  let previousTitle: string | null = null;
  if (trimmedTitle && typeof document !== "undefined") {
    previousTitle = document.title;
    document.title = trimmedTitle;
  }
  activePrintSession = { owner, restoreDetails, previousTitle };
}

function endPrintSession(owner?: symbol): void {
  const session = activePrintSession;
  if (!session) return;
  if (owner && session.owner !== owner) return;
  activePrintSession = null;
  session.restoreDetails();
  if (session.previousTitle !== null && typeof document !== "undefined") {
    document.title = session.previousTitle;
  }
}

/** 挂载原生打印生命周期（覆盖 Ctrl+P 与系统打印入口）：打印前折叠抽屉并临时切换带编号标题，打印后幂等还原。 */
export function registerPrintLifecycle(
  selector: string,
  printTitle?: string | null,
  getTargetElement?: () => Element | null,
  onDesktopPdfSettled?: (settled: DesktopPdfPrintSettled) => void,
): () => void {
  const owner = Symbol("print-lifecycle");
  const onBeforePrint = () => {
    if (!isPrintTargetActive(getTargetElement?.())) return;
    beginPrintSession(owner, selector, printTitle);
  };
  const onAfterPrint = () => {
    endPrintSession();
  };
  const onKeyDown = (event: KeyboardEvent) => {
    if (!canExportDesktopPdf()) return;
    if (!(event.ctrlKey || event.metaKey) || event.altKey || event.shiftKey || event.key.toLowerCase() !== "p") {
      return;
    }
    if (!isPrintTargetActive(getTargetElement?.())) return;
    event.preventDefault();
    if (event.repeat || isDesktopPdfExporting()) return;
    void Promise.resolve(printWithCollapsedDetails(selector, printTitle))
      .then((outcome) => {
        onDesktopPdfSettled?.({ outcome });
      })
      .catch((error: unknown) => {
        logger.warn("desktop Ctrl+P PDF export failed", { error: String(error) });
        onDesktopPdfSettled?.({ error });
      });
  };
  window.addEventListener("beforeprint", onBeforePrint);
  window.addEventListener("afterprint", onAfterPrint);
  window.addEventListener("keydown", onKeyDown);
  return () => {
    window.removeEventListener("beforeprint", onBeforePrint);
    window.removeEventListener("afterprint", onAfterPrint);
    window.removeEventListener("keydown", onKeyDown);
    endPrintSession(owner);
  };
}

function nextAnimationFrame(): Promise<void> {
  return new Promise((resolve) => {
    window.requestAnimationFrame(() => resolve());
  });
}

/**
 * 触发纸面打印或桌面原生 PDF 导出：
 * - 在 Tauri 桌面壳中调用 WebView2 `PrintToPdf`（锁定纵向 A4 与 16mm/15mm 留白，绕开系统打印弹窗缓存）；
 * - 在普通浏览器中切换带编号 `document.title` 并走 `window.print()`，待 `afterprint` 后幂等还原。
 */
export function printWithCollapsedDetails(
  selector: string,
  printTitle?: string | null,
): void | Promise<ExportSaveOutcome | void> {
  const owner = Symbol("print-action");
  beginPrintSession(owner, selector, printTitle);
  if (canExportDesktopPdf()) {
    const trimmedTitle = printTitle?.trim() || "Prophex";
    const fileName = trimmedTitle.toLowerCase().endsWith(".pdf") ? trimmedTitle : `${trimmedTitle}.pdf`;
    return (async (): Promise<ExportSaveOutcome> => {
      try {
        await nextAnimationFrame();
        await nextAnimationFrame();
        const result = await exportDesktopPdf(fileName);
        if (result?.saved) return { saved: true, path: result.path, via: "desktop" };
        if (result?.cancelled) return { saved: false, cancelled: true, path: null, via: "desktop" };
        return { saved: false, path: null, via: "desktop", errorKind: "write_failed" };
      } finally {
        endPrintSession(owner);
      }
    })();
  }
  const handleAfterPrint = () => {
    window.removeEventListener("afterprint", handleAfterPrint);
    endPrintSession();
  };
  window.addEventListener("afterprint", handleAfterPrint, { once: true });
  window.requestAnimationFrame(() => window.print());
}
