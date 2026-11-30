import type { OutputLanguage } from "@/generated/gateway-contracts";
import { currentUiLanguage } from "@/ui/lib/i18n/ui-language";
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
const RELATIVE_WOFF2_URL_RE = /url\(["']?(\/assets\/[^"')]+?\.woff2)["']?\)/g;

function isExtensionSheet(sheet: CssSheetLike): boolean {
  if (sheet.href && EXTENSION_URL_RE.test(sheet.href)) {
    return true;
  }
  const node = sheet.ownerNode;
  if (!(node instanceof Element)) {
    return false;
  }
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
  if (node.tagName === "STYLE" && node.parentElement && node.parentElement.tagName !== "HEAD") {
    return true;
  }
  return false;
}

function shouldSkipFontFace(ruleText: string): boolean {
  if (!ruleText.trimStart().startsWith("@font-face")) {
    return false;
  }
  return /Noto Sans SC Variable|noto-sans-sc-/i.test(ruleText);
}

export function sanitizeCssRuleText(ruleText: string): string {
  if (!ruleText || EXTENSION_URL_RE.test(ruleText) || shouldSkipFontFace(ruleText)) {
    return "";
  }
  return ruleText.replace(EMPTY_DECLARATION_RE, "");
}

/** 跨源样式表的 `cssRules` 会抛 SecurityError——跳过；对 `@property` 与 `@font-face` 全局去重。 */
function serializeSheet(sheet: CssSheetLike, seenGlobalAtRules: Set<string>): string {
  const rules = sheet.cssRules;
  if (!rules) {
    return "";
  }
  const out: string[] = [];
  for (const rule of Array.from(rules)) {
    let rawText = rule.cssText;
    if (rule.cssRules && rawText.endsWith("{}")) {
      const inner = Array.from(rule.cssRules)
        .map((nested) => sanitizeCssRuleText(nested.cssText))
        .filter(Boolean)
        .join("\n");
      if (inner) {
        rawText = `${rawText.slice(0, -1)}${inner}}`;
      }
    }
    const cleaned = sanitizeCssRuleText(rawText).trim();
    if (!cleaned) {
      continue;
    }
    if (cleaned.startsWith("@property ") || cleaned.startsWith("@font-face")) {
      if (seenGlobalAtRules.has(cleaned)) {
        continue;
      }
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
    if (isExtensionSheet(sheet)) {
      continue;
    }
    if (sheet.href && !sheet.href.startsWith(window.location.origin)) {
      continue;
    }
    try {
      const text = serializeSheet(sheet, seenGlobalAtRules);
      if (text.trim()) {
        out.push(text);
      }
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

export function hasRelativeWoff2Urls(css: string): boolean {
  RELATIVE_WOFF2_URL_RE.lastIndex = 0;
  return RELATIVE_WOFF2_URL_RE.test(css);
}

/** 将样式中保留的同源 `/assets/*.woff2`（Geist / Geist Mono）转为内联 base64 Data URI；拉取失败时移除失效 `@font-face`。 */
export async function inlineExportFonts(
  css: string,
  fetcher: typeof fetch | undefined = typeof fetch === "function" ? fetch : undefined,
): Promise<string> {
  const paths = new Set<string>();
  for (const match of css.matchAll(RELATIVE_WOFF2_URL_RE)) {
    if (match[1]) paths.add(match[1]);
  }
  if (paths.size === 0 || !fetcher) {
    return css;
  }

  const resolved = new Map<string, string | null>();
  await Promise.all(
    Array.from(paths).map(async (path) => {
      try {
        const url = path.startsWith("http") ? path : `${window.location.origin}${path}`;
        const response = await fetcher(url);
        if (!response.ok) {
          resolved.set(path, null);
          return;
        }
        const buffer = await response.arrayBuffer();
        resolved.set(path, `data:font/woff2;base64,${arrayBufferToBase64(buffer)}`);
      } catch {
        resolved.set(path, null);
      }
    }),
  );

  return css
    .split("\n")
    .map((line) => {
      if (!line.includes("/assets/")) return line;
      let failed = false;
      const replaced = line.replace(RELATIVE_WOFF2_URL_RE, (full, path: string) => {
        const dataUri = resolved.get(path);
        if (!dataUri) {
          failed = true;
          return full;
        }
        return `url("${dataUri}")`;
      });
      if (failed && line.trimStart().startsWith("@font-face")) {
        return "";
      }
      return replaced;
    })
    .filter(Boolean)
    .join("\n");
}

/**
 * 独立文档适配：解除应用壳级锁滚与桌面灰背景，并固定浅色配色语义避免系统暗黑模式表单反色。
 */
export const EXPORT_DOCUMENT_ADAPTATIONS = [
  ":root { color-scheme: light; }",
  "body { overflow-y: auto; }",
  "body { background: var(--surface-page); }",
].join("\n");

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
    .querySelectorAll(".page-head__actions, .report-plan-block__actions, [data-outcome-loading='true']")
    .forEach((node) => node.remove());
  clone.querySelectorAll(".report-rail__reference-link").forEach((node) => {
    const span = document.createElement("span");
    span.className = "report-rail__reference-text";
    span.textContent = node.textContent;
    node.replaceWith(span);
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

function triggerHtmlDownload(html: string, fileName: string): void {
  const blob = new Blob([html], { type: "text/html;charset=utf-8" });
  const url = URL.createObjectURL(blob);
  const anchor = document.createElement("a");
  anchor.href = url;
  anchor.download = fileName;
  document.body.append(anchor);
  anchor.click();
  anchor.remove();
  URL.revokeObjectURL(url);
}

export function exportReportFile(options: { fileName: string; title: string; language?: OutputLanguage }): boolean {
  const pageHtml = cloneCleanReportPageHtml();
  if (pageHtml === null) {
    return false;
  }
  const css = collectAppCss();
  if (!hasRelativeWoff2Urls(css)) {
    triggerHtmlDownload(buildReportExportDocument(pageHtml, options.title, css, options.language), options.fileName);
    return true;
  }
  void inlineExportFonts(css).then((inlinedCss) => {
    triggerHtmlDownload(
      buildReportExportDocument(pageHtml, options.title, inlinedCss, options.language),
      options.fileName,
    );
  });
  return true;
}
