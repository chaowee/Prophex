/**
 * 界面双语完整性门禁：生产源码里**没有双语出口的中文字符串**不许存在。
 * 同一入口同时校验桌面文案单一真源（`desktop_copy.json`）与 Rust / 过渡页 / 网关生成词典零漂移、
 * 生产 Rust 与过渡页硬编码文案，以及网关 `localization.py` 错误表双语键与占位符对账。
 *
 * 前端规则（与 `ui/lib/i18n/ui-language.tsx` 的纪律一致）：
 * - 渲染面：JSX 文本、JSX 属性、非键表模板字面量的静态片段不许直接出现 CJK 或全角中文标点；
 * - 调用面：普通字面量若含 CJK，必须位于 `t/tWarn/tStatic/translate/zhKey` 的实参、
 *   `defineZhLabels(...)` 的实参，或一张明确命名的 zh 键表（`*_LABELS` / `*_OPTIONS` / ...）里；
 * - 登记面：所有作为界面键使用的 CJK / 全角标点字面量必须登记在 `ui/lib/i18n/en-copy/`；
 * - 词典面：合并后不得有重复键、空值、残留 CJK 或全角中文标点值（语言自称「中文」除外），
 *   键与值的 `{placeholder}` 集合必须一致；
 * - 日志不是界面：`logger.*` 的实参允许中文，不要求登记；
 * - 注释不参与（TypeScript AST 天然跳过）。
 *
 * 整文件豁免只留给法律原文；成对表、label 表通过**命名**识别，不整文件放行。
 */
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";
import { createRequire } from "node:module";

import { DESKTOP_COPY_OUTPUT_PATHS } from "../contracts/desktop-copy-contracts.mjs";
import {
  checkDesktopCopyArtifacts,
  checkLocalizationFile,
  parseLocalizationErrorTable,
  scanRustProductionSource,
  scanSplashProductionSource,
} from "./i18n-source-checks.mjs";

const here = path.dirname(fileURLToPath(import.meta.url));
const repoRoot = path.resolve(here, "../..");
const requireFromWeb = createRequire(path.join(repoRoot, "apps/web/package.json"));
const ts = requireFromWeb("typescript");

const CJK = /[\u3400-\u9fff]/;
const CJK_PUNCT = /[（），。；：！？、「」『』【】《》]/;
const CJK_OR_PUNCT = /[\u3400-\u9fff（），。；：！？、「」『』【】《》]/;
const PLACEHOLDER = /(?<!\{)\{(\w+(?::[^}]*)?)\}(?!\})/g;
const EN_COPY_DIR = path.join(repoRoot, "apps/web/src/ui/lib/i18n/en-copy");
const SRC_ROOT = path.join(repoRoot, "apps/web/src");

/** 整文件豁免：成对双语表、设置页成对文案（languageCopy 的 zh/en 分支）；不是组件渲染面。 */
const FILE_ALLOWLIST = new Set([
  // zh/en 两张键集相同的成对表：值本身就是另一种语言的出口。
  "apps/web/src/ui/lib/timeframe-labels.ts",
  "apps/web/src/ui/lib/report-state-labels.ts",
  // 设置页成对文案（languageCopy 的 zh/en 分支）；不是组件渲染面。
  "apps/web/src/ui/pages/settings/settings-page-utils.ts",
]);

/** 这些调用是界面文案的翻译出口（或把实参当 zh 键继续翻译）；实参里的中文是键。 */
const TRANSLATION_CALLS = new Set([
  "t",
  "tWarn",
  "tStatic",
  "translate",
  "zhKey",
  "defineZhLabels",
  "describeGatewayError",
  // 错误事实的载体：第二个实参是主题词的 zh 键（`gatewayErrorFact(err, "会话")`），
  // 与 `describeGatewayError` 同一口径——句子在渲染时组装。
  "gatewayErrorFact",
  // 带词典键抛出的错误：实参就是键（`new KeyedError("发送失败")`）。
  "KeyedError",
  // 显式把 zh 键包成事实：`keyFact("已保存")`，存槽位、渲染时组装。
  "keyFact",
  "percentileRow",
]);

/** 顶层变量名命中这些词，视为 zh 键表；表项仍要登记在词典里。 */
const KEY_TABLE_NAME =
  /(LABEL|WORD|COPY|GROUP|OPTION|ITEM|SECTION|META|NOTICE|ADVICE|REASON|STATE|PILL|TEMPLATE|MESSAGE|DETAIL|CONTENT|FALLBACK|HEAD|ORDER|CONSTANT|TITLE|SUBTITLE|HINT|NOTE|TEXT|SUFFIX|PREFIX|DESCRIPTION|SUMMARY|PLACEHOLDER|LIMIT|SPONSOR|INSPECTOR|PAYMENT|INSTRUCTION|RAIL|TAB|ROW|CATALOG|OUTCOME|SEGMENT|EMPTY|READINESS|PLAN|INTRO|CHAPTER)/;

function* walk(dir) {
  for (const entry of fs.readdirSync(dir, { withFileTypes: true })) {
    const resolved = path.join(dir, entry.name);
    if (entry.isDirectory()) {
      if (entry.name === "node_modules" || entry.name === "dist" || entry.name === "generated") continue;
      yield* walk(resolved);
    } else {
      yield resolved;
    }
  }
}
function parse(file) {
  return ts.createSourceFile(
    file,
    fs.readFileSync(file, "utf8"),
    ts.ScriptTarget.Latest,
    true,
    file.endsWith(".tsx") ? ts.ScriptKind.TSX : ts.ScriptKind.TS,
  );
}
function placeholders(text) {
  const out = new Set();
  for (const match of text.matchAll(PLACEHOLDER)) out.add(match[1]);
  return [...out].sort();
}
function samePlaceholders(left, right) {
  return placeholders(left).join(",") === placeholders(right).join(",");
}

// Model-only prompt assets (not user-facing): prompt builder/output contracts, system prompts,
// prompt templates, compaction prompts, sentiment rubric, provider role prompts, research prompts,
// chart-kind semantics. User-facing copy must go through localization.py + localization_text.
const GATEWAY_MODEL_ONLY_ALLOWLIST = [
  "services/prompt_builder/",
  "services/settings/chat_prompt.py",
  "services/settings/prompt_templates.py",
  "services/settings/prompt_templates_zh.py",
  "services/chat/compaction_prompts.py",
  "services/market/market_sentiment.py",
  "services/infra/provider_registry_service.py",
  "services/research/research_prompts.py",
  "services/chart/chart_kind_semantics.py",
];
const isGatewayModelOnly = (rel) =>
  GATEWAY_MODEL_ONLY_ALLOWLIST.some((prefix) => rel === prefix || rel.startsWith(prefix));

function gatewayRelative(filePath) {
  const normalized = filePath.replaceAll("\\", "/");
  const marker = "prophex_gateway/";
  const index = normalized.lastIndexOf(marker);
  return index >= 0 ? normalized.slice(index + marker.length) : normalized;
}
function maskPythonCommentsAndDocstrings(source) {
  const chars = source.split("");
  const blank = (start, end) => {
    for (let i = start; i < end; i += 1) if (chars[i] !== "\n" && chars[i] !== "\r") chars[i] = " ";
  };
  for (let i = 0; i < source.length; ) {
    const char = source[i];
    if (char === "#") {
      let end = i;
      while (end < source.length && source[end] !== "\n") end += 1;
      blank(i, end);
      i = end;
    } else if (char === '"' || char === "'") {
      const triple = source.startsWith(char.repeat(3), i);
      const quote = triple ? char.repeat(3) : char;
      let end = i + quote.length;
      while (end < source.length && !source.startsWith(quote, end)) {
        end += source[end] === "\\" && quote.length === 1 ? 2 : 1;
      }
      if (end < source.length) end += quote.length;
      if (triple) blank(i, end);
      i = end;
    } else {
      i += 1;
    }
  }
  return chars.join("");
}
function parseTablePair(zhSource, enSource, label) {
  try {
    const zh = parseLocalizationErrorTable(zhSource, "TEXT_ZH");
    const en = parseLocalizationErrorTable(enSource, "TEXT_EN");
    return { zh, en, errors: [] };
  } catch (error) {
    return { zh: null, en: null, errors: [`${label}: ${error.message}`] };
  }
}
function validateTablePair(parsed, label, prefix = "") {
  if (parsed.errors.length > 0) return parsed.errors;
  const keep = (entries) => (prefix ? new Map([...entries].filter(([key]) => key.startsWith(prefix))) : entries);
  const zh = keep(parsed.zh.entries);
  const en = keep(parsed.en.entries);
  const errors = [...parsed.zh.duplicates, ...parsed.en.duplicates].map((key) => `${label} 文案表存在重复键：${key}`);
  for (const key of zh.keys()) if (!en.has(key)) errors.push(`${label} 的 en-US 缺少键：${key}`);
  for (const key of en.keys()) if (!zh.has(key)) errors.push(`${label} 的 zh-CN 缺少键：${key}`);
  for (const [key, zhValue] of zh) {
    const enValue = en.get(key);
    if (enValue === undefined) continue;
    if (!zhValue.trim()) errors.push(`${label} 的 zh-CN 文案为空：${key}`);
    if (!enValue.trim()) errors.push(`${label} 的 en-US 文案为空：${key}`);
    if (!samePlaceholders(zhValue, enValue)) errors.push(`${label} 键 ${key} 的双语占位符不一致`);
  }
  return errors;
}
/** 校验一组 `TEXT_ZH` / `TEXT_EN` 字面量表的键集、非空值与 `{placeholder}` 一致性。 */
export function checkLocalizationTextParity(zhSource, enSource, label = "gateway localizations", prefix = "") {
  return validateTablePair(parseTablePair(zhSource, enSource, label), label, prefix);
}
export function checkToolOutcomeTemplateParity(zhSource, enSource) {
  return checkLocalizationTextParity(zhSource, enSource, "tool outcome", "chat.tool.outcome.");
}
/** 校验 localization_text 各模块的双语表与跨模块键唯一性；localization.py 错误表另行校验。 */
export function checkGatewayLocalizationTables(root = repoRoot) {
  const textDir = path.join(root, "apps/gateway/src/prophex_gateway/localization_text");
  const errors = [];
  const seen = new Map();
  for (const file of walk(textDir)) {
    if (!file.endsWith(".py") || path.basename(file) === "__init__.py") continue;
    const rel = path.relative(root, file).replaceAll(path.sep, "/");
    const source = fs.readFileSync(file, "utf8");
    const parsed = parseTablePair(source, source, rel);
    errors.push(...validateTablePair(parsed, rel));
    for (const key of parsed.zh?.entries.keys() ?? []) {
      if (seen.has(key)) errors.push(`${rel} 与 ${seen.get(key)} 重复定义键：${key}`);
      else seen.set(key, rel);
    }
  }
  return errors;
}
/** 扫描网关生产 Python：禁止新增直接语言比较、内联双语分支或成对 `_ZH`/`_EN` 模块表。 */
export function scanGatewayProductionSource(source, filePath = "") {
  const rel = gatewayRelative(filePath);
  if (
    rel === "localization.py" ||
    rel.startsWith("localization_text/") ||
    (rel.startsWith("contracts/") && rel.includes("generated")) ||
    isGatewayModelOnly(rel)
  ) {
    return [];
  }
  const masked = maskPythonCommentsAndDocstrings(source);
  const violations = [];
  const inlinePattern =
    /(?:==|!=)\s*["'](?:en-US|zh-CN)["']|["'](?:en-US|zh-CN)["']\s*(?:==|!=)|\b(?:language|lang|output_language|normalized_language|resolved_language|target_language|normalized)\b\s*(?:==|!=)\s*["'](?:en|zh|english|chinese)["']|["'](?:en|zh|english|chinese)["']\s*(?:==|!=)\s*\b(?:language|lang|output_language|normalized_language|resolved_language|target_language|normalized)\b|\b(?:if|elif)\s+\(*\s*(?:en|english|is_english|is_en|zh|chinese|is_zh|is_zh_cn)\s*\)*\s*:|\bif\s+(?:en|english|is_en|zh|chinese)\s+else\b/g;
  const add = (index, kind, text) => {
    const line = masked.slice(0, index).split("\n").length;
    violations.push(`${filePath || "gateway"}:${line} [${kind}] ${text.trim().slice(0, 100)}`);
  };
  for (const match of masked.matchAll(inlinePattern)) add(match.index, "inline-language-branch", match[0]);
  const tables = new Map();
  for (const match of masked.matchAll(/^[ \t]*([_A-Z][A-Z0-9_]*?)_(ZH|EN)(?:_[A-Z0-9_]+)?\s*(?::[^=\n]+)?=/gm)) {
    const langs = tables.get(match[1]) ?? new Set();
    langs.add(match[2]);
    tables.set(match[1], langs);
    if (langs.size === 2) add(match.index, "paired-language-table", match[0]);
  }
  return violations;
}
/** 网关全量本地化门禁：localization.py 错误表、localization_text 双语表、生产代码内联分支。 */
export function checkGatewayLocalizationGate(root = repoRoot) {
  const errors = [...checkLocalizationFile(root), ...checkGatewayLocalizationTables(root)];
  const sourceRoot = path.join(root, "apps/gateway/src/prophex_gateway");
  for (const file of walk(sourceRoot)) {
    if (!file.endsWith(".py")) continue;
    const rel = path.relative(sourceRoot, file).replaceAll(path.sep, "/");
    for (const item of scanGatewayProductionSource(fs.readFileSync(file, "utf8"), rel)) errors.push(item);
  }
  return errors;
}
function collectDictionary() {
  const entries = new Map();
  const duplicates = [];
  const badValues = [];
  const badPlaceholders = [];
  for (const file of walk(EN_COPY_DIR)) {
    if (!file.endsWith(".ts")) continue;
    const rel = path.relative(repoRoot, file).replaceAll(path.sep, "/");
    const source = parse(file);
    source.forEachChild((node) => {
      if (!ts.isVariableStatement(node)) return;
      for (const declaration of node.declarationList.declarations) {
        if (!ts.isIdentifier(declaration.name) || !declaration.initializer) continue;
        if (!ts.isObjectLiteralExpression(declaration.initializer)) continue;
        for (const property of declaration.initializer.properties) {
          if (!ts.isPropertyAssignment(property)) continue;
          const key = property.name;
          let keyText = null;
          if (ts.isStringLiteral(key) || ts.isNoSubstitutionTemplateLiteral(key)) keyText = key.text;
          else if (ts.isIdentifier(key)) keyText = key.text;
          if (!keyText) continue;
          const value = property.initializer;
          if (!ts.isStringLiteral(value) && !ts.isNoSubstitutionTemplateLiteral(value)) continue;
          if (!CJK_OR_PUNCT.test(keyText) && !/^[a-z][a-z0-9_.]+$/.test(keyText)) continue;
          if (entries.has(keyText)) {
            duplicates.push(`${keyText} (${entries.get(keyText).file} / ${rel})`);
            continue;
          }
          entries.set(keyText, { value: value.text, file: rel });
          if (!value.text.trim()) badValues.push(`${rel}: ${keyText}`);
          if (CJK_OR_PUNCT.test(value.text) && value.text.trim() !== "中文") {
            badValues.push(`${rel}: ${keyText} → ${value.text}`);
          }
          if (CJK_OR_PUNCT.test(keyText) && !samePlaceholders(keyText, value.text)) {
            badPlaceholders.push(`${rel}: ${keyText} → ${value.text}`);
          }
        }
      }
    });
  }
  return { entries, duplicates, badValues, badPlaceholders };
}
function enclosingTableName(node) {
  let current = node.parent;
  while (current) {
    if (ts.isVariableDeclaration(current) && ts.isIdentifier(current.name)) {
      const topLevel = ts.isVariableStatement(current.parent.parent);
      if (topLevel && KEY_TABLE_NAME.test(current.name.text)) {
        return current.name.text;
      }
      return null;
    }
    if (ts.isFunctionLike(current)) return null;
    current = current.parent;
  }
  return null;
}
const KEY_FUNCTION_NAME =
  /^[a-z][A-Za-z0-9]*(Copy|Label|Text|Key|Message|Notice|Advice|Hint|Reason|Title|Subtitle|Description|Summary|Fallback|Placeholder)$/;

function insideKeyFunction(node) {
  let current = node.parent;
  while (current) {
    if (ts.isFunctionLike(current) && current.name && ts.isIdentifier(current.name)) {
      return KEY_FUNCTION_NAME.test(current.name.text);
    }
    current = current.parent;
  }
  return false;
}
/** 与代码值比较的中文是数据（旧载荷兼容），不是上屏文案。 */
function isComparisonLiteral(node) {
  const parent = node.parent;
  return (
    (ts.isBinaryExpression(parent) &&
      [ts.SyntaxKind.EqualsEqualsEqualsToken, ts.SyntaxKind.ExclamationEqualsEqualsToken].includes(
        parent.operatorToken.kind,
      )) ||
    ts.isCaseClause(parent)
  );
}
/** `t("zh", params, "explicit.key")` 的 zh 只是 fallback，不要求登记在词典里。 */
function hasExplicitTranslationKey(node) {
  const call = node.parent;
  if (!ts.isCallExpression(call) || call.arguments[0] !== node) return false;
  const callee = call.expression.getText();
  return (callee === "t" || callee === "translate") && call.arguments.length >= 3;
}
/**
 * 错误事实的字面量：`{ kind: "key", zh: "…" }` / `{ kind: "key", zh: "…", params }`。
 *
 * `zh` 值是词典键（渲染时才查表），所以必须登记；它同时是"双语出口"——把它算作
 * 无出口文案会让"存事实、渲染组装"这一层被门禁反向判红。
 */
function isKeyFactLiteral(node) {
  // `zh: cond ? "…" : "…"` 也是键：分支只是二选一，两个分支都得登记。
  let current = node.parent;
  while (ts.isConditionalExpression(current) || ts.isParenthesizedExpression(current)) {
    current = current.parent;
  }
  const property = current;
  if (!ts.isPropertyAssignment(property)) return false;
  const name = property.name.getText();
  if (name !== "zh") return false;
  const literal = property.parent;
  if (!ts.isObjectLiteralExpression(literal)) return false;
  return literal.properties.some(
    (item) =>
      ts.isPropertyAssignment(item) &&
      item.name.getText() === "kind" &&
      ts.isStringLiteral(item.initializer) &&
      item.initializer.text === "key",
  );
}
function insideTranslationCall(node) {
  let current = node.parent;
  while (current) {
    // `new KeyedError("…")` 的实参同样是键：构造调用与普通调用同等对待。
    if (ts.isCallExpression(current) || ts.isNewExpression(current)) {
      const callee = current.expression.getText();
      if (TRANSLATION_CALLS.has(callee)) return true;
      if (/^logger\./.test(callee)) return true;
    }
    if (ts.isFunctionLike(current)) return false;
    current = current.parent;
  }
  return false;
}
function main() {
  const { entries: dictionary, duplicates, badValues, badPlaceholders } = collectDictionary();
  const violations = [];
  function add(file, node, kind, text) {
    const pos = node.getSourceFile().getLineAndCharacterOfPosition(node.getStart());
    violations.push(`${file}:${pos.line + 1} [${kind}] ${text.trim().slice(0, 100)}`);
  }
  for (const file of walk(SRC_ROOT)) {
    if (!file.endsWith(".ts") && !file.endsWith(".tsx")) continue;
    const rel = path.relative(repoRoot, file).replaceAll(path.sep, "/");
    if (file.startsWith(EN_COPY_DIR)) continue;
    if (
      rel.endsWith(".test.ts") ||
      rel.endsWith(".test.tsx") ||
      rel.includes("test-helper") ||
      rel.includes("harness")
    ) {
      continue;
    }
    if (FILE_ALLOWLIST.has(rel)) continue;
    const source = parse(file);
    const visit = (node) => {
      if (ts.isJsxText(node) && CJK_OR_PUNCT.test(node.getText()) && node.getText().trim()) {
        add(rel, node, "jsx-text", node.getText());
      } else if (
        ts.isJsxAttribute(node) &&
        node.initializer &&
        ts.isStringLiteral(node.initializer) &&
        CJK_OR_PUNCT.test(node.initializer.text)
      ) {
        add(rel, node, "jsx-attr", `${node.name.getText()}=${node.initializer.text}`);
      } else if (ts.isTemplateExpression(node)) {
        const checkPunct = !enclosingTableName(node);
        if (CJK.test(node.head.text) || (checkPunct && CJK_PUNCT.test(node.head.text))) {
          add(rel, node, "template", node.head.text);
        }
        for (const span of node.templateSpans) {
          if (CJK.test(span.literal.text) || (checkPunct && CJK_PUNCT.test(span.literal.text))) {
            add(rel, span.literal, "template", span.literal.text);
          }
        }
      } else if (
        (ts.isStringLiteral(node) || ts.isNoSubstitutionTemplateLiteral(node)) &&
        (CJK.test(node.text) || (CJK_PUNCT.test(node.text) && insideTranslationCall(node)))
      ) {
        if (ts.isLiteralTypeNode(node.parent)) return;
        const rawText = node.text;
        const text = rawText.trim();
        if (!text) return;
        const explicitKey = hasExplicitTranslationKey(node);
        if (!dictionary.has(rawText) && !explicitKey) {
          add(rel, node, "unregistered", text);
        } else if (
          text !== "中文" &&
          !insideTranslationCall(node) &&
          !enclosingTableName(node) &&
          !insideKeyFunction(node) &&
          !isComparisonLiteral(node) &&
          !isKeyFactLiteral(node)
        ) {
          add(rel, node, "no-exit", text);
        }
      }
      ts.forEachChild(node, visit);
    };
    visit(source);
  }
  if (duplicates.length > 0) {
    console.error(`i18n dictionary FAILED: ${duplicates.length} duplicate key(s):`);
    for (const item of duplicates) console.error(`  - ${item}`);
  }
  if (badValues.length > 0) {
    console.error(`i18n dictionary FAILED: ${badValues.length} empty/CJK value(s):`);
    for (const item of badValues) console.error(`  - ${item}`);
  }
  if (badPlaceholders.length > 0) {
    console.error(`i18n dictionary FAILED: ${badPlaceholders.length} key/value placeholder mismatch(es):`);
    for (const item of badPlaceholders) console.error(`  - ${item}`);
  }
  if (violations.length > 0) {
    console.error(`i18n completeness check FAILED: ${violations.length} violation(s):`);
    for (const violation of violations) console.error(`  - ${violation}`);
  }
  const desktopViolations = [...checkDesktopCopyArtifacts(repoRoot), ...checkLocalizationFile(repoRoot)];
  for (const file of walk(path.join(repoRoot, "apps", "desktop", "src-tauri", "src"))) {
    if (!file.endsWith(".rs")) continue;
    const rel = path.relative(repoRoot, file).replaceAll(path.sep, "/");
    if (rel === DESKTOP_COPY_OUTPUT_PATHS.rust) continue;
    for (const item of scanRustProductionSource(fs.readFileSync(file, "utf8"))) {
      desktopViolations.push(`${rel}: ${item}`);
    }
  }
  for (const file of walk(path.join(repoRoot, "apps", "desktop", "splash"))) {
    if (!file.endsWith(".html") && !file.endsWith(".js")) continue;
    const rel = path.relative(repoRoot, file).replaceAll(path.sep, "/");
    if (rel === DESKTOP_COPY_OUTPUT_PATHS.splash) continue;
    for (const item of scanSplashProductionSource(fs.readFileSync(file, "utf8"))) {
      desktopViolations.push(`${rel}: ${item}`);
    }
  }
  if (desktopViolations.length > 0) {
    console.error(`desktop i18n check FAILED: ${desktopViolations.length} violation(s):`);
    for (const item of desktopViolations) console.error(`  - ${item}`);
  }
  const gatewayViolations = checkGatewayLocalizationGate(repoRoot);
  if (gatewayViolations.length > 0) {
    console.error(`gateway i18n check FAILED: ${gatewayViolations.length} violation(s):`);
    for (const item of gatewayViolations) console.error(`  - ${item}`);
  }
  if (
    duplicates.length > 0 ||
    badValues.length > 0 ||
    badPlaceholders.length > 0 ||
    violations.length > 0 ||
    desktopViolations.length > 0 ||
    gatewayViolations.length > 0
  ) {
    process.exit(1);
  }
  console.log(
    `i18n completeness check passed (${dictionary.size} dictionary keys, desktop copy + gateway tables verified).`,
  );
}

if (process.argv[1] && path.resolve(process.argv[1]) === fileURLToPath(import.meta.url)) main();
