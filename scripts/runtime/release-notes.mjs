// 从设置页 `about-content.ts` 的 `RELEASE_NOTES` 读取、校验并渲染版本迭代说明。
// 单源驱动两处出口：门禁 `check-version-consistency.mjs` 与 GitHub Release 发布正文。
import fs from "node:fs";
import { createRequire } from "node:module";
import path from "node:path";
import { fileURLToPath } from "node:url";

const here = path.dirname(fileURLToPath(import.meta.url));
const defaultRepoRoot = path.resolve(here, "../..");
const ABOUT_CONTENT_REL = "apps/web/src/ui/pages/settings/about-content.ts";

function unwrapExpression(ts, node) {
  let current = node;
  while (
    ts.isAsExpression(current) ||
    ts.isSatisfiesExpression(current) ||
    ts.isParenthesizedExpression(current) ||
    ts.isTypeAssertionExpression(current)
  ) {
    current = current.expression;
  }
  return current;
}

function readStringLiteral(ts, node, context) {
  const expr = unwrapExpression(ts, node);
  if (ts.isStringLiteral(expr) || ts.isNoSubstitutionTemplateLiteral(expr)) {
    return expr.text;
  }
  throw new Error(`${context} 必须是静态字符串字面量`);
}

function readPropertyMap(ts, objectNode, context) {
  const expr = unwrapExpression(ts, objectNode);
  if (!ts.isObjectLiteralExpression(expr)) {
    throw new Error(`${context} 必须是对象字面量`);
  }
  const map = new Map();
  for (const prop of expr.properties) {
    if (!ts.isPropertyAssignment(prop)) continue;
    const key =
      ts.isIdentifier(prop.name) || ts.isStringLiteral(prop.name) || ts.isNoSubstitutionTemplateLiteral(prop.name)
        ? prop.name.text
        : null;
    if (key) map.set(key, prop.initializer);
  }
  return map;
}

export function readReleaseNotes(repoRoot = defaultRepoRoot) {
  const requireFromWeb = createRequire(path.join(repoRoot, "apps/web/package.json"));
  const ts = requireFromWeb("typescript");
  const filePath = path.join(repoRoot, ABOUT_CONTENT_REL);
  const source = ts.createSourceFile(filePath, fs.readFileSync(filePath, "utf8"), ts.ScriptTarget.Latest, true);

  let notesExpr = null;
  source.forEachChild((node) => {
    if (!ts.isVariableStatement(node)) return;
    for (const decl of node.declarationList.declarations) {
      if (ts.isIdentifier(decl.name) && decl.name.text === "RELEASE_NOTES" && decl.initializer) {
        notesExpr = unwrapExpression(ts, decl.initializer);
      }
    }
  });
  if (!notesExpr || !ts.isArrayLiteralExpression(notesExpr)) {
    throw new Error(`${ABOUT_CONTENT_REL} 缺少数组字面量 RELEASE_NOTES`);
  }

  return notesExpr.elements.map((entryNode, index) => {
    const props = readPropertyMap(ts, entryNode, `RELEASE_NOTES[${index}]`);
    const version = readStringLiteral(ts, props.get("version"), `RELEASE_NOTES[${index}].version`);
    const summary = readStringLiteral(ts, props.get("summary"), `RELEASE_NOTES[${index}].summary`);
    const dateNode = props.get("date");
    const unwrappedDate = dateNode ? unwrapExpression(ts, dateNode) : null;
    const date =
      !unwrappedDate || unwrappedDate.kind === ts.SyntaxKind.NullKeyword
        ? null
        : readStringLiteral(ts, unwrappedDate, `RELEASE_NOTES[${index}].date`);

    const groupsExpr = unwrapExpression(ts, props.get("groups"));
    if (!ts.isArrayLiteralExpression(groupsExpr)) {
      throw new Error(`RELEASE_NOTES[${index}].groups 必须是数组字面量`);
    }
    const groups = groupsExpr.elements.map((groupNode, groupIdx) => {
      const groupProps = readPropertyMap(ts, groupNode, `RELEASE_NOTES[${index}].groups[${groupIdx}]`);
      const label = readStringLiteral(ts, groupProps.get("label"), `RELEASE_NOTES[${index}].groups[${groupIdx}].label`);
      const itemsExpr = unwrapExpression(ts, groupProps.get("items"));
      if (!ts.isArrayLiteralExpression(itemsExpr)) {
        throw new Error(`RELEASE_NOTES[${index}].groups[${groupIdx}].items 必须是数组字面量`);
      }
      const items = itemsExpr.elements.map((itemNode, itemIdx) =>
        readStringLiteral(ts, itemNode, `RELEASE_NOTES[${index}].groups[${groupIdx}].items[${itemIdx}]`),
      );
      return { label, items };
    });
    return { version, date, summary, groups };
  });
}

export function validateReleaseNotes(entries, expectedVersion) {
  const errors = [];
  if (!Array.isArray(entries) || entries.length === 0) {
    return ["about-content.ts 中的 RELEASE_NOTES 不能为空"];
  }
  const seen = new Set();
  for (const entry of entries) {
    if (seen.has(entry.version)) {
      errors.push(`about-content.ts 中存在重复版本号：${entry.version}`);
    }
    seen.add(entry.version);
    if (!entry.summary.trim()) {
      errors.push(`about-content.ts 版本 ${entry.version} 的 summary 不能为空`);
    }
    const nonEmptyItems = entry.groups.flatMap((group) => group.items).filter((item) => item.trim().length > 0);
    if (nonEmptyItems.length === 0) {
      errors.push(`about-content.ts 版本 ${entry.version} 至少需要 1 条非空更新条目`);
    }
    for (const group of entry.groups) {
      if (!group.label.trim()) {
        errors.push(`about-content.ts 版本 ${entry.version} 存在空白分组标题`);
      }
      if (group.items.some((item) => !item.trim())) {
        errors.push(`about-content.ts 版本 ${entry.version} 分组「${group.label}」存在空白条目`);
      }
    }
  }
  if (expectedVersion && entries[0].version !== expectedVersion) {
    errors.push(`关于页 RELEASE_NOTES[0]: ${entries[0].version}（基准 ${expectedVersion}）`);
  }
  return errors;
}

export function renderReleaseMarkdown(entries, rawVersion) {
  const version = String(rawVersion ?? "")
    .trim()
    .replace(/^v/i, "");
  const entry = entries.find((item) => item.version === version);
  if (!entry) {
    throw new Error(`about-content.ts 的 RELEASE_NOTES 中找不到版本 ${version}`);
  }
  const validationErrors = validateReleaseNotes([entry], version);
  if (validationErrors.length > 0) {
    throw new Error(validationErrors.join("；"));
  }

  const lines = [`## Prophex v${version} — Windows x64 便携版`, "", entry.summary.trim()];
  for (const group of entry.groups) {
    const items = group.items.map((item) => item.trim()).filter(Boolean);
    if (items.length === 0) continue;
    lines.push("", `### ${group.label.trim()}`, "");
    for (const item of items) {
      lines.push(`- ${item}`);
    }
  }
  const zipName = `Prophex-${version}-windows-x64-portable.zip`;
  lines.push(
    "",
    "### 下载与使用",
    "",
    `- **解压即用**：下载下方 \`${zipName}\` 解压至任意可写目录（勿放 \`C:\\Program Files\`），双击 \`Prophex.exe\` 即可启动，无需安装 Node.js 或 Python。`,
    "- **数据与升级**：所有数据保存在同级 `data/` 目录；升级前先右键托盘「退出 Prophex」，将旧 `data/` 完整备份并复制到新版目录同级即可。",
    "- **SmartScreen 提示**：本开源版本未购置商业代码签名证书；首次运行如遇 Windows SmartScreen 提示，核对 `SHA256SUMS.txt` 一致后点「更多信息 → 仍要运行」。",
    "- **支持开源**：如果 Prophex 帮到了你的看盘与复盘，欢迎前往 [GitHub 仓库](https://github.com/chaowee/Prophex) 点一颗 ⭐ Star，或在 [Discussions](https://github.com/chaowee/Prophex/discussions) 分享使用反馈。",
  );
  return `${lines.join("\n")}\n`;
}

function runCli(argv) {
  let versionArg = null;
  let outFile = null;
  for (let i = 0; i < argv.length; i += 1) {
    const arg = argv[i];
    if (arg === "--out" && argv[i + 1]) {
      outFile = path.resolve(argv[++i]);
    } else if (!arg.startsWith("-")) {
      versionArg = arg;
    } else {
      throw new Error(`未知参数：${arg}`);
    }
  }
  const pkg = JSON.parse(fs.readFileSync(path.join(defaultRepoRoot, "package.json"), "utf8"));
  const targetVersion = versionArg ?? pkg.version;
  const markdown = renderReleaseMarkdown(readReleaseNotes(defaultRepoRoot), targetVersion);
  if (outFile) {
    fs.mkdirSync(path.dirname(outFile), { recursive: true });
    fs.writeFileSync(outFile, markdown, "utf8");
  } else {
    process.stdout.write(markdown);
  }
}

const isEntrypoint = process.argv[1] && path.resolve(process.argv[1]) === fileURLToPath(import.meta.url);
if (isEntrypoint) {
  try {
    runCli(process.argv.slice(2));
  } catch (error) {
    console.error(`[release-notes] ${error instanceof Error ? error.message : String(error)}`);
    process.exit(1);
  }
}
