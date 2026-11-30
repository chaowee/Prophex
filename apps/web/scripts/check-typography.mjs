import fs from "node:fs";
import path from "node:path";
import postcss from "postcss";

const projectRoot = path.resolve(".");
const styleDirs = [path.join(projectRoot, "src", "app", "styles")];
const extraCssFiles = [path.join(projectRoot, "src", "styles", "tokens.css")];

const LADDER_TOKENS = new Set(["11", "12", "13", "14", "15", "16", "18"]);
const smallRawSizePattern = /^(?:1[0-5](?:\.5)?|[0-9](?:\.5)?)px$/;
const smallTokenPattern = /^var\(--font-(?:11|12|13|14|15)\)$/;
const fontTokenPattern = /var\(--font-([0-9]+)\)/;

function read(filePath) {
  return fs.readFileSync(filePath, "utf8");
}

function listCssFiles(dir) {
  return fs.readdirSync(dir, { withFileTypes: true }).flatMap((entry) => {
    const resolved = path.join(dir, entry.name);
    if (entry.isDirectory()) return listCssFiles(resolved);
    return entry.isFile() && entry.name.endsWith(".css") ? [resolved] : [];
  });
}

function isGlobalRootSelector(selector) {
  return selector
    .split(",")
    .map((part) => part.trim())
    .filter(Boolean)
    .every((part) => /^(?:html|:root|body)$/.test(part));
}

const violations = [];

const scanFiles = [...styleDirs.flatMap(listCssFiles), ...extraCssFiles];
for (const filePath of scanFiles) {
  const relative = path.relative(projectRoot, filePath).replace(/\\/g, "/");
  const source = read(filePath);
  const root = postcss.parse(source, { from: filePath });

  root.walkDecls("font-size", (decl) => {
    const lineNo = decl.source?.start?.line ?? 1;
    const value = decl.value.trim();
    const tokenMatch = fontTokenPattern.exec(value);
    if (tokenMatch && !LADDER_TOKENS.has(tokenMatch[1])) {
      violations.push(`${relative}:${lineNo}: 字阶里没有 --font-${tokenMatch[1]}（真源：styles/typography.css）`);
      return;
    }

    if (relative === "src/app/styles/typography.css") return;
    const selector = decl.parent?.type === "rule" ? decl.parent.selector : "";
    if (selector && isGlobalRootSelector(selector)) return;

    if (smallTokenPattern.test(value) || smallRawSizePattern.test(value)) {
      violations.push(`${relative}:${lineNo}: font-size: ${value};`);
    }
  });
}

if (violations.length > 0) {
  console.error("Typography check failed. Raw small font sizes or undeclared font tokens remain:");
  for (const violation of violations) {
    console.error(`- ${violation}`);
  }
  process.exit(1);
}

console.log("Typography check passed.");
