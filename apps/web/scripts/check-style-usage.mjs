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
  for (const match of source.matchAll(/@import\s+["']([^"']+\.css)["'];/g)) {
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

function escapeRegExp(value) {
  return value.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
}

/**
 * 源码里「由模板拼出来的类名 token」→ 匹配该类名的正则。
 *
 * token 的取法：逐个字符走，类名字符累进当前 token，空白与其它字符（引号、反引号、
 * 括号、`}`…）都断开它；`${…}`（按花括号配对整段跳过）在 token 里记作一个**段占位**。
 * 只有「含占位、且以静态类名段开头」的 token 才成为一条授权。
 *
 * 为什么不能只取 `${` 前那一段当前缀、凡是它开头的类名都算有引用：那会把**非类名**
 * 的拼接也算成类名的授权。`chart-${Date.now()}-${seed}` 是对象 id，一旦被当成前缀，
 * 所有 `chart-*` 选择器都算"有引用"——孤儿选择器就此隐形（这也是这里不能再按字面量
 * 引号配对切段的原因：注释里一个落单的引号就会把后半段源码整段吞掉）。
 */
function dynamicClassPatterns(source) {
  const patterns = [];
  let token = "";
  const flush = () => {
    if (token) {
      const chunks = token.split(CLASS_SEGMENT);
      if (token.includes(CLASS_SEGMENT) && !token.startsWith(CLASS_SEGMENT) && CLASS_NAME_HEAD.test(chunks[0])) {
        patterns.push(new RegExp(`^${chunks.map(escapeRegExp).join(CLASS_SEGMENT_PATTERN)}$`));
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
  return patterns;
}

function isClassReferenced(className, source, patterns) {
  if (className.startsWith("type-")) return true;
  const exact = new RegExp(`(^|[^A-Za-z0-9_-])${className}(?=$|[^A-Za-z0-9_-])`);
  return exact.test(source) || patterns.some((pattern) => pattern.test(className));
}

export function analyzeCss(css, source) {
  const patterns = dynamicClassPatterns(source);
  const unused = [];
  postcss.parse(css).walkRules((rule) => {
    for (const selector of splitSelectors(rule.selector)) {
      const names = classNames(selector);
      if (names.length > 0 && names.some((name) => !isClassReferenced(name, source, patterns))) {
        unused.push(selector);
      }
    }
  });
  return unused;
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

export function analyzeDuplicateSelectors(styleContents) {
  const owners = new Map();
  for (const [fileName, css] of styleContents) {
    postcss.parse(css).walkRules((rule) => {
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

export function analyzeStructuralColors(css) {
  const issues = [];
  postcss.parse(css).walkDecls((declaration) => {
    if (!/^(background(?:-color)?|border(?:-color)?|color|box-shadow)$/.test(declaration.prop)) return;
    if (!/(?:#[0-9a-fA-F]{3,8}|rgba?\()/i.test(declaration.value)) return;
    issues.push(`${declaration.prop}: ${declaration.value}`);
  });
  return issues;
}

// 写死色的当前存量（以 analyzeStructuralColors 实测为准）。收敛策略是「计数 -> 预算」：
// 新增写死色立即失败；减少存量只需在通过行观察到分子变小，随后可有意下调该常量。
// 上限 = 实测存量（现测 **0**）：留着余量会让「新增写死色立即失败」
// 名不副实；再要一个写死色就得先有意上调这里。
// 改这里必须同步改 `scripts/gate-contract.node-test.mjs` 的 `EXPECTED_COLOR_BUDGETS.css`。
export const STRUCTURAL_COLOR_BUDGET = 0;

export function analyzeStructuralColorBudget(styleContents, budget = STRUCTURAL_COLOR_BUDGET) {
  const total = styleContents.reduce((sum, [, css]) => sum + analyzeStructuralColors(css).length, 0);
  return { total, budget, exceeded: total > budget };
}

// TS/TSX 生产源码里写死色（#hex / rgba()）的当前存量（以 analyzeSourceRawColors 实测为准），
// 与 CSS 结构色同一「计数 -> 预算」收敛策略：新增写死色立即失败；减少存量后**下调**常量
// （当前实测 2：`drawing-style.ts` 的 DEFAULT_DRAWING_COLOR 与 rgba 模板；
// `chart-panel-styles.ts` 已取图表令牌。
// 改这里要同步 `scripts/gate-contract.node-test.mjs` 的 `EXPECTED_COLOR_BUDGETS.ts`）。
// tokens 目录是原始色的合法定义源（等价于 CSS 自定义属性声明），不纳入统计。
export const TS_RAW_COLOR_BUDGET = 2;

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

export function pruneCss(css, source) {
  const patterns = dynamicClassPatterns(source);
  const root = postcss.parse(css);
  root.walkRules((rule) => {
    const selectors = splitSelectors(rule.selector).filter((selector) => {
      const names = classNames(selector);
      return names.length === 0 || names.every((name) => isClassReferenced(name, source, patterns));
    });
    if (selectors.length === 0) rule.remove();
    else rule.selectors = selectors;
  });
  return root.toString();
}

export function collectStyleIssues({
  entryFile = entryStyle,
  sourceDirectory = sourceRoot,
  styleDirectory = managedStyleRoot,
} = {}) {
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
  const source = sourceFiles.map(([, contents]) => contents).join("\n");
  for (const styleFile of seen) {
    const relative = path.relative(projectRoot, styleFile);
    const content = read(styleFile);
    if (!content.replace(/\/\*[\s\S]*?\*\//g, "").trim()) {
      issues.push(`Empty stylesheet: ${relative}`);
      continue;
    }
    for (const selector of analyzeCss(content, source)) {
      issues.push(`Unused selector: ${relative} -> ${selector}`);
    }
  }
  const styleContents = [...seen].map((styleFile) => [path.relative(projectRoot, styleFile), read(styleFile)]);
  const duplicates = analyzeDuplicateSelectors(styleContents);
  for (const duplicate of duplicates) {
    issues.push(`Duplicate selector: ${duplicate}`);
  }
  const budget = analyzeStructuralColorBudget(styleContents);
  if (budget.exceeded) {
    issues.push(
      `Structural color budget exceeded: ${budget.total}/${budget.budget} raw colors. ` +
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
  return issues;
}

function productionSource(sourceDirectory = sourceRoot) {
  return listFiles(sourceDirectory, isProductionSourceFile).map(read).join("\n");
}

function isEffectivelyEmpty(css) {
  return !css.replace(/\/\*[\s\S]*?\*\//g, "").trim();
}

function removeMissingImports(styleFiles) {
  for (const styleFile of styleFiles) {
    if (!fs.existsSync(styleFile)) continue;
    const content = read(styleFile).replace(/@import\s+["']([^"']+\.css)["'];\s*/g, (statement, request) =>
      fs.existsSync(resolveImport(styleFile, request)) ? statement : "",
    );
    fs.writeFileSync(styleFile, content);
  }
}

export function pruneUnusedStyles() {
  const source = productionSource();
  const { seen } = importedStyles(entryStyle);
  const styleFiles = [...seen];
  for (const styleFile of styleFiles) {
    const pruned = pruneCss(read(styleFile), source);
    fs.writeFileSync(styleFile, pruned);
  }
  const deleted = styleFiles.filter((styleFile) => styleFile !== entryStyle && isEffectivelyEmpty(read(styleFile)));
  for (const styleFile of deleted) fs.unlinkSync(styleFile);
  removeMissingImports(styleFiles);
  return deleted.map((styleFile) => path.relative(projectRoot, styleFile));
}

if (process.argv[1] && path.resolve(process.argv[1]) === fileURLToPath(import.meta.url)) {
  if (process.argv.includes("--write")) {
    const deleted = pruneUnusedStyles();
    console.log(`Pruned unused styles${deleted.length ? ` and removed ${deleted.join(", ")}` : ""}.`);
  }
  const issues = collectStyleIssues();
  if (issues.length > 0) {
    console.error("Style usage check failed:");
    for (const issue of issues) console.error(`- ${issue}`);
    process.exit(1);
  }
  console.log("Style usage check passed.");
  const { seen } = importedStyles(entryStyle);
  const { total, budget } = analyzeStructuralColorBudget(
    [...seen].map((styleFile) => [path.relative(projectRoot, styleFile), read(styleFile)]),
  );
  console.log(`Structural color budget: ${total}/${budget} raw colors.`);
  const sourceFiles = listFiles(sourceRoot, isProductionSourceFile)
    .map((filePath) => [relativePath(filePath), read(filePath)])
    .filter(([fileName]) => !fileName.includes("/ui/tokens/"));
  const sourceBudget = analyzeSourceRawColorBudget(sourceFiles);
  console.log(`Source raw color budget: ${sourceBudget.total}/${sourceBudget.budget} raw colors.`);
}
