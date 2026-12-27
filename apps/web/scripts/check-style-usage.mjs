import fs from "node:fs";
import path from "node:path";
import process from "node:process";
import { fileURLToPath } from "node:url";
import postcss from "postcss";

const projectRoot = path.resolve(".");
const entryStyle = path.join(projectRoot, "src", "app", "globals.css");
const sourceRoot = path.join(projectRoot, "src");
const managedStyleRoot = path.join(sourceRoot, "app", "styles");

function listFiles(directory, predicate) {
  return fs.readdirSync(directory, { withFileTypes: true }).flatMap((entry) => {
    const filePath = path.join(directory, entry.name);
    if (entry.isDirectory()) return listFiles(filePath, predicate);
    return predicate(filePath) ? [filePath] : [];
  });
}

function read(filePath) {
  return fs.readFileSync(filePath, "utf8");
}

const COLOCATED_TEST_HELPER_RE = /(?:^|\/)[^/]*-(?:test-helper|test-harness|test-utils|test-fixture)\.(?:ts|tsx)$/;

// 路径比较一律用 POSIX 分隔符：path.relative 在 Windows 上返回反斜杠，
// 直接与 "/ui/tokens/" 之类的模式比较会静默失配。
function relativePath(filePath) {
  return path.relative(projectRoot, filePath).replaceAll("\\", "/");
}

function isProductionSourceFile(filePath) {
  const rel = relativePath(filePath);
  if (!/\.(ts|tsx)$/.test(rel)) return false;
  if (rel === "src/test-setup.ts" || rel.startsWith("src/ui/testing/")) return false;
  if (/\.(test|spec)\.(ts|tsx)$/.test(rel)) return false;
  return !COLOCATED_TEST_HELPER_RE.test(rel);
}

function resolveImport(fromFile, request) {
  return path.resolve(path.dirname(fromFile), request);
}

function importedStyles(entryFile, seen = new Set(), issues = []) {
  if (seen.has(entryFile)) return { seen, issues };
  if (!fs.existsSync(entryFile)) {
    issues.push(`Missing stylesheet: ${path.relative(projectRoot, entryFile)}`);
    return { seen, issues };
  }

  seen.add(entryFile);
  const source = read(entryFile);
  for (const match of source.matchAll(/@import\s+["'](\.{1,2}\/[^"']+\.css)["'];/g)) {
    importedStyles(resolveImport(entryFile, match[1]), seen, issues);
  }
  return { seen, issues };
}

function splitSelectors(selector) {
  const selectors = [];
  let start = 0;
  let depth = 0;
  for (let index = 0; index < selector.length; index += 1) {
    const token = selector[index];
    if (token === "(" || token === "[") depth += 1;
    if (token === ")" || token === "]") depth -= 1;
    if (token === "," && depth === 0) {
      selectors.push(selector.slice(start, index).trim());
      start = index + 1;
    }
  }
  selectors.push(selector.slice(start).trim());
  return selectors.filter(Boolean);
}

function classNames(selector) {
  return [...selector.matchAll(/\.([A-Za-z][A-Za-z0-9_-]*)/g)].map((match) => match[1]);
}

// 模板里「一个类名段」的占位：`${}` 只承担**一段**类名（字母数字），
// 既不能跨 `-` / `_` 这些分隔符，也不能一口气代表整条 BEM 链。
const CLASS_SEGMENT = "\u0000";
const CLASS_SEGMENT_PATTERN = "[A-Za-z0-9]*";
const CLASS_CHAR = /[A-Za-z0-9_-]/;
const CLASS_NAME_HEAD = /^[A-Za-z][A-Za-z0-9_-]*$/;
const STATIC_TOKEN_RE = /[A-Za-z0-9_-]+/g;

function escapeRegExp(value) {
  return value.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
}

/**
 * 单遍索引源码里的全部静态词元与模板类名正则。
 * 静态词元集合与原 `(^|[^A-Za-z0-9_-])name(?=$|[^A-Za-z0-9_-])` 全文正则完全等价，
 * 但将复杂度从 O(选择器数 × 源码长度) 压降至 O(源码长度 + 选择器数)。
 */
function indexSourceReferences(source) {
  const staticTokens = new Set();
  for (const match of source.matchAll(STATIC_TOKEN_RE)) {
    staticTokens.add(match[0]);
  }
  const seenPatterns = new Set();
  const dynamicPatterns = [];
  let token = "";
  const flush = () => {
    if (token) {
      const chunks = token.split(CLASS_SEGMENT);
      if (token.includes(CLASS_SEGMENT) && !token.startsWith(CLASS_SEGMENT) && CLASS_NAME_HEAD.test(chunks[0])) {
        const patternSource = `^${chunks.map(escapeRegExp).join(CLASS_SEGMENT_PATTERN)}$`;
        if (!seenPatterns.has(patternSource)) {
          seenPatterns.add(patternSource);
          dynamicPatterns.push(new RegExp(patternSource));
        }
      }
    }
    token = "";
  };
  for (let index = 0; index < source.length; index += 1) {
    const char = source[index];
    if (CLASS_CHAR.test(char)) {
      token += char;
      continue;
    }
    if (char === "$" && source[index + 1] === "{") {
      token += CLASS_SEGMENT;
      let depth = 0;
      let scan = index + 1;
      while (scan < source.length) {
        if (source[scan] === "{") depth += 1;
        else if (source[scan] === "}") {
          depth -= 1;
          if (depth === 0) break;
        }
        scan += 1;
      }
      index = scan;
      continue;
    }
    flush();
  }
  flush();
  const dynamicCache = new Map();
  return { staticTokens, dynamicPatterns, dynamicCache };
}

function isClassReferenced(className, index) {
  if (className.startsWith("type-")) return true;
  if (index.staticTokens.has(className)) return true;
  const cached = index.dynamicCache.get(className);
  if (cached !== undefined) return cached;
  const matched = index.dynamicPatterns.some((pattern) => pattern.test(className));
  index.dynamicCache.set(className, matched);
  return matched;
}

function analyzeCssRoot(root, refIndex) {
  const unused = [];
  root.walkRules((rule) => {
    for (const selector of splitSelectors(rule.selector)) {
      const names = classNames(selector);
      if (names.length > 0 && names.some((name) => !isClassReferenced(name, refIndex))) {
        unused.push(selector);
      }
    }
  });
  return unused;
}

export function analyzeCss(css, source) {
  return analyzeCssRoot(postcss.parse(css), indexSourceReferences(source));
}

function conditionalAtRulePrefix(rule) {
  const chain = [];
  let parent = rule.parent;
  while (parent && parent.type !== "root") {
    if (parent.type === "atrule" && /^(?:media|supports|container)$/i.test(parent.name)) {
      chain.unshift(`@${parent.name} ${parent.params}`.trim());
    }
    parent = parent.parent;
  }
  return chain.join(" -> ");
}

function collectDuplicateSelectors(parsedStyles) {
  const owners = new Map();
  for (const [fileName, root] of parsedStyles) {
    root.walkRules((rule) => {
      const prefix = conditionalAtRulePrefix(rule);
      for (const selector of splitSelectors(rule.selector)) {
        if (classNames(selector).length === 0) continue;
        const key = prefix ? `${prefix} :: ${selector}` : selector;
        const files = owners.get(key) ?? [];
        files.push(fileName);
        owners.set(key, files);
      }
    });
  }

  return [...owners.entries()]
    .filter(([, files]) => files.length > 1)
    .map(([selector, files]) => `${selector} -> ${files.join(", ")}`);
}

export function analyzeDuplicateSelectors(styleContents) {
  return collectDuplicateSelectors(styleContents.map(([fileName, css]) => [fileName, postcss.parse(css)]));
}

function collectStructuralColors(root) {
  const issues = [];
  root.walkDecls((declaration) => {
    if (!/^(background(?:-color)?|border(?:-color)?|color|box-shadow)$/.test(declaration.prop)) return;
    if (!/(?:#[0-9a-fA-F]{3,8}|rgba?\()/i.test(declaration.value)) return;
    issues.push(`${declaration.prop}: ${declaration.value}`);
  });
  return issues;
}

export function analyzeStructuralColors(css) {
  return collectStructuralColors(postcss.parse(css));
}

// 写死色的当前存量（以 analyzeStructuralColors 实测为准）。收敛策略是「计数 -> 预算」：
// 新增写死色立即失败；减少存量只需在通过行观察到分子变小，随后可有意下调该常量。
// 上限 = 实测存量（现测 **0**）：留着余量会让「新增写死色立即失败」
// 名不副实；再要一个写死色就得先有意上调这里。
// 改这里必须同步改 `scripts/gates/gate-contract.node-test.mjs` 的 `EXPECTED_COLOR_BUDGETS.css`。
export const STRUCTURAL_COLOR_BUDGET = 0;

export function analyzeStructuralColorBudget(styleContents, budget = STRUCTURAL_COLOR_BUDGET) {
  const total = styleContents.reduce((sum, [, css]) => sum + analyzeStructuralColors(css).length, 0);
  return { total, budget, exceeded: total > budget };
}

// TS/TSX 生产源码里写死色（#hex / rgba()）的当前存量（以 analyzeSourceRawColors 实测为准），
// 与 CSS 结构色同一「计数 -> 预算」收敛策略：新增写死色立即失败；减少存量后**下调**常量
// （当前实测 1：`drawing-style.ts` 的 withOpacity rgba 模板；默认绘制色与其余画布色均取 `color.chart` 令牌。
// 改这里要同步 `scripts/gates/gate-contract.node-test.mjs` 的 `EXPECTED_COLOR_BUDGETS.ts`）。
// tokens 目录是原始色的合法定义源（等价于 CSS 自定义属性声明），不纳入统计。
export const TS_RAW_COLOR_BUDGET = 1;

export function analyzeSourceRawColors(files) {
  const issues = [];
  for (const [fileName, source] of files) {
    source.split(/\r?\n/).forEach((line, index) => {
      const count = (line.match(/(?:#[0-9a-fA-F]{3,8}|rgba?\()/g) ?? []).length;
      for (let occurrence = 0; occurrence < count; occurrence += 1) {
        issues.push(`${fileName}:${index + 1}: ${line.trim()}`);
      }
    });
  }
  return issues;
}

export function analyzeSourceRawColorBudget(files, budget = TS_RAW_COLOR_BUDGET) {
  const issues = analyzeSourceRawColors(files);
  return { total: issues.length, budget, exceeded: issues.length > budget };
}

function auditStyles({ entryFile = entryStyle, sourceDirectory = sourceRoot, styleDirectory = managedStyleRoot } = {}) {
  const issues = [];
  const { seen, issues: importIssues } = importedStyles(entryFile);
  issues.push(...importIssues);

  const managedStyles = listFiles(styleDirectory, (filePath) => filePath.endsWith(".css"));
  for (const styleFile of managedStyles) {
    if (!seen.has(styleFile)) {
      issues.push(`Orphan stylesheet: ${path.relative(projectRoot, styleFile)}`);
    }
  }

  const sourceFiles = listFiles(sourceDirectory, isProductionSourceFile).map((filePath) => [
    relativePath(filePath),
    read(filePath),
  ]);
  const refIndex = indexSourceReferences(sourceFiles.map(([, contents]) => contents).join("\n"));

  const parsedStyles = [];
  let structuralColorTotal = 0;
  for (const styleFile of seen) {
    const relative = path.relative(projectRoot, styleFile);
    const content = read(styleFile);
    if (!content.replace(/\/\*[\s\S]*?\*\//g, "").trim()) {
      issues.push(`Empty stylesheet: ${relative}`);
      continue;
    }
    const root = postcss.parse(content);
    parsedStyles.push([relative, root]);
    for (const selector of analyzeCssRoot(root, refIndex)) {
      issues.push(`Unused selector: ${relative} -> ${selector}`);
    }
    structuralColorTotal += collectStructuralColors(root).length;
  }

  for (const duplicate of collectDuplicateSelectors(parsedStyles)) {
    issues.push(`Duplicate selector: ${duplicate}`);
  }

  const cssBudget = {
    total: structuralColorTotal,
    budget: STRUCTURAL_COLOR_BUDGET,
    exceeded: structuralColorTotal > STRUCTURAL_COLOR_BUDGET,
  };
  if (cssBudget.exceeded) {
    issues.push(
      `Structural color budget exceeded: ${cssBudget.total}/${cssBudget.budget} raw colors. ` +
        `Use tokens (var(--…)) or raise STRUCTURAL_COLOR_BUDGET deliberately.`,
    );
  }

  const sourceBudget = analyzeSourceRawColorBudget(
    sourceFiles.filter(([fileName]) => !fileName.includes("/ui/tokens/")),
  );
  if (sourceBudget.exceeded) {
    issues.push(
      `Source raw color budget exceeded: ${sourceBudget.total}/${sourceBudget.budget} raw colors. ` +
        `Use rawDesignTokens or CSS variables, or raise TS_RAW_COLOR_BUDGET deliberately.`,
    );
  }

  return { issues, cssBudget, sourceBudget };
}

export function collectStyleIssues(options = {}) {
  return auditStyles(options).issues;
}

if (process.argv[1] && path.resolve(process.argv[1]) === fileURLToPath(import.meta.url)) {
  const { issues, cssBudget, sourceBudget } = auditStyles();
  if (issues.length > 0) {
    console.error("Style usage check failed:");
    for (const issue of issues) console.error(`- ${issue}`);
    process.exit(1);
  }
  console.log("Style usage check passed.");
  console.log(`Structural color budget: ${cssBudget.total}/${cssBudget.budget} raw colors.`);
  console.log(`Source raw color budget: ${sourceBudget.total}/${sourceBudget.budget} raw colors.`);
}
