/**
 * 报告正文的内联强调解析：封闭词表只有四种标记，
 * 全部是**左右同形的 delimiter**——`**…**` 中性加重、`++…++` 多头、
 * `--…--` 空头、`!!…!!` 警示。
 *
 * 解析规则：只认**闭合对**；未闭合的序列按字面渲染（模型写了一半的标记不该被渲染器
 * "补全"，更不许吞掉括号）；不支持嵌套（外层标记的内文原样输出）。内文允许含
 * delimiter 字符（非贪婪 + 不跨行）——金融正文里 `-`（价格区间）、`+`（涨跌号）
 * 是家常便饭，收紧成"内文禁本组字符"会把合法标记判成字面。
 * 预算执法在网关装配边界，这里只管解析。
 * 纯函数独占一份文件：react-refresh 要求组件文件只导出组件。
 */

type EmphasisKind = "plain" | "strong" | "bull" | "bear" | "warn";

type EmphasisSegment = { text: string; kind: EmphasisKind };

// 先加粗、后语义色，四段式解析——与网关执法同一结构、同一词表。
// 不要把它们合成一条交替表达式：`\1` 反向引用在交替分支里会指到**分支一的组**，
// 未参与时的匹配行为不可靠（实测内文会吞进闭合符）。
const EMPHASIS_BOLD_PATTERN = /\*\*([^*\n]+)\*\*/g;
const EMPHASIS_TINT_SCAN_PATTERN = /(\+\+|--|!!)(?!\s)(?!\1)([^\n]*?\S|\S)\1/g;
const TINT_KIND_BY_DELIMITER: Record<string, "bull" | "bear" | "warn"> = {
  "++": "bull",
  "--": "bear",
  "!!": "warn",
};

function pushTintSegments(text: string, out: EmphasisSegment[]): void {
  // 三种语义色在单趟非重叠扫描中从左到右解析，与网关预算执法完全同构。
  let cursor = 0;
  for (const match of text.matchAll(EMPHASIS_TINT_SCAN_PATTERN)) {
    const start = match.index ?? 0;
    const delimiter = match[1];
    const inner = match[2];
    const kind = delimiter ? TINT_KIND_BY_DELIMITER[delimiter] : undefined;
    if (inner === undefined || kind === undefined) {
      continue;
    }
    if (start > cursor) {
      out.push({ text: text.slice(cursor, start), kind: "plain" });
    }
    out.push({ text: inner, kind });
    cursor = start + match[0].length;
  }
  if (cursor < text.length) {
    out.push({ text: text.slice(cursor), kind: "plain" });
  }
}

export function parseEmphasis(text: string): EmphasisSegment[] {
  const out: EmphasisSegment[] = [];
  let cursor = 0;
  for (const match of text.matchAll(EMPHASIS_BOLD_PATTERN)) {
    const start = match.index ?? 0;
    const inner = match[1];
    if (inner === undefined) {
      continue;
    }
    if (start > cursor) {
      pushTintSegments(text.slice(cursor, start), out);
    }
    out.push({ text: inner, kind: "strong" });
    cursor = start + match[0].length;
  }
  if (cursor < text.length) {
    pushTintSegments(text.slice(cursor), out);
  }
  return out.length > 0 ? out : [{ text, kind: "plain" }];
}

/** 剥离闭合内联强调定界符（`**`/`++`/`--`/`!!`），供单行摘要、工具提示等纯文本场景使用。 */
export function stripEmphasis(text: string): string {
  return parseEmphasis(text)
    .map((segment) => segment.text)
    .join("");
}

export function wrapMarkdownStrong(text: string): string {
  const match = /^(\s*)([\s\S]*?)(\s*)$/.exec(text);
  if (!match || !match[2]) return text;
  return `${match[1]}**${match[2]}**${match[3]}`;
}

/** 将四种闭合内联强调统一转换为标准 CommonMark 加粗语法，供 Markdown 导出共用。 */
export function cleanEmphasisToMarkdown(text: string): string {
  return parseEmphasis(text)
    .map((segment) => (segment.kind === "plain" ? segment.text : wrapMarkdownStrong(segment.text)))
    .join("");
}
