/**
 * 界面双语完整性门禁：生产源码里**没有双语出口的中文字符串**不许存在。
 *
 * 规则（与 `ui/lib/i18n/ui-language.tsx` 的纪律一致）：
 * - 渲染面：JSX 文本、JSX 属性、非键表模板字面量的静态片段不许直接出现 CJK 或全角中文标点；
 * - 调用面：普通字面量若含 CJK，必须位于 `t/tWarn/tStatic/translate/zhKey` 的实参、
 *   `defineZhLabels(...)` 的实参，或一张明确命名的 zh 键表（`*_LABELS` / `*_OPTIONS` / ...）里；
 * - 登记面：所有作为界面键使用的 CJK / 全角标点字面量必须登记在 `ui/lib/i18n/en-copy/`；
 * - 词典面：合并后不得有重复键、空值、残留 CJK 或全角中文标点值（语言自称「中文」除外），
 *   键与值的 `{placeholder}` 集合必须一致；
 * - 日志不是界面：`logger.*` 的实参允许中文，不要求登记；
 * - 注释不参与（TypeScript AST 天然跳过）。
 *
 * 整文件豁免只留给法律原文；成对表、label 表通过**命名**识别，不再整文件放行。
 */
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";
import { createRequire } from "node:module";

const here = path.dirname(fileURLToPath(import.meta.url));
const repoRoot = path.resolve(here, "../..");
const requireFromWeb = createRequire(path.join(repoRoot, "apps/web/package.json"));
const ts = requireFromWeb("typescript");

const CJK = /[\u3400-\u9fff]/;
const CJK_PUNCT = /[（），。；：！？、「」『』【】《》]/;
const CJK_OR_PUNCT = /[\u3400-\u9fff（），。；：！？、「」『』【】《》]/;
const PLACEHOLDER = /\{(\w+)\}/g;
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
      if (entry.name === "node_modules" || entry.name === "dist") continue;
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
  if (rel.endsWith(".test.ts") || rel.endsWith(".test.tsx") || rel.includes("test-helper") || rel.includes("harness")) {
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
if (duplicates.length > 0 || badValues.length > 0 || badPlaceholders.length > 0 || violations.length > 0) {
  process.exit(1);
}
console.log(`i18n completeness check passed (${dictionary.size} dictionary keys).`);
