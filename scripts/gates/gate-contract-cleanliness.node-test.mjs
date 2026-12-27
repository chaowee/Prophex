// 门禁段 4 的一部分：产品源码与文档不携带内部决策编号、已废弃文档路径、空异常吞噬或静默 catch。
import assert from "node:assert/strict";
import fs from "node:fs";
import path from "node:path";
import test from "node:test";

import { repoRoot } from "./gate-contract-support.mjs";

const DECISION_ID =
  /\b(?:D|AQ|DQ|FE|NEW|P\d|A|V)-\d+(?:-[A-Za-z0-9]+)*[A-Za-z]?\b|\bV-\*|\b[A-Z]\d+ #\S*|\b[A-Z]{2}-[A-Z]{1,2}-\d{2,}\b|\b[A-Z]{2}-\d{2,}\b|\bopt-\d+\b/;
// Prophex 对外公开的只读报告归档编号（固定 PX-TA/SR + 8 位 UTC 日期 + 3 位以上单调序号），不属于内部决策编号。
const REPORT_SERIAL_NO = /(?<![A-Za-z0-9])PX-(?:TA|SR)-\d{8}-\d{3,}(?![A-Za-z0-9])/g;
const DEAD_DOC_PATH = /docs\/decisions\.md|decisions\.md|docs\/wiki|wiki\/\d+|docs\/guides/;

function hasDecisionId(line) {
  return DECISION_ID.test(line.replace(REPORT_SERIAL_NO, ""));
}

const SOURCE_ROOTS = [
  "apps/gateway/src",
  "apps/gateway/tests",
  "apps/web/src",
  "apps/web/scripts",
  "apps/desktop/src-tauri/src",
  "apps/desktop/splash",
  "scripts",
];

const DOC_FILES = [
  "README.md",
  "README.en.md",
  "AGENTS.md",
  "apps/gateway/README.md",
  "apps/web/README.md",
  "apps/gateway/tests/samples/README.md",
  "THIRD_PARTY_NOTICES.md",
  "notices/README.md",
  "CONTRIBUTING.md",
  "CODE_OF_CONDUCT.md",
  "SECURITY.md",
];

const TEXT_EXTENSIONS = new Set([".py", ".ts", ".tsx", ".css", ".mjs", ".md", ".json", ".txt", ".rs", ".html"]);

function walk(directory, files = []) {
  for (const entry of fs.readdirSync(directory, { withFileTypes: true })) {
    if (["node_modules", "__pycache__", "dist", ".runtime", ".ruff_cache"].includes(entry.name)) continue;
    const resolved = path.join(directory, entry.name);
    if (entry.isDirectory()) {
      walk(resolved, files);
    } else if (TEXT_EXTENSIONS.has(path.extname(entry.name))) {
      files.push(resolved);
    }
  }
  return files;
}

const SELF = path.resolve(repoRoot, "scripts/gates/gate-contract-cleanliness.node-test.mjs");
let cachedSourceEntries = null;

function sourceEntries() {
  if (cachedSourceEntries) return cachedSourceEntries;
  const entries = [];
  for (const root of SOURCE_ROOTS) {
    for (const file of walk(path.join(repoRoot, root))) {
      const relative = path.relative(repoRoot, file).split(path.sep).join("/");
      entries.push({ file, relative, isSelf: path.resolve(file) === SELF, content: fs.readFileSync(file, "utf8") });
    }
  }
  cachedSourceEntries = entries;
  return cachedSourceEntries;
}

function offendingContent(relative, content) {
  const lines = content.split(/\r?\n/);
  return lines
    .map((line, index) => ({ line, number: index + 1 }))
    .filter(({ line }) => hasDecisionId(line) || DEAD_DOC_PATH.test(line))
    .map(({ line, number }) => `${relative}:${number}: ${line.trim()}`);
}

test("shipped sources and docs carry no internal decision IDs", () => {
  const offenders = [];
  for (const entry of sourceEntries()) offenders.push(...offendingContent(entry.relative, entry.content));
  for (const relative of DOC_FILES) {
    offenders.push(...offendingContent(relative, fs.readFileSync(path.join(repoRoot, relative), "utf8")));
  }
  assert.deepEqual(offenders, [], "内部决策编号或已废弃的文档路径不允许出现在产品里：把理由写成散文，不写编号。");
});

const ID_SAMPLES_FLAGGED = [
  ["F" + "F-C" + "B-01", "连字三段"],
  ["D" + "G-0" + "1", "两字母加两位数字"],
  ["P" + "1 #3" + "8", "字母数字加空格加#号"],
  ["P" + "1 #." + ".", "#号后是占位点也要红"],
  ["opt" + "-2", "opt-N"],
  ["D-" + "19x", "旧前缀家族带字母尾巴"],
  ["V-" + "9", "V-数字编号"],
];
const ID_SAMPLES_CLEAR = [
  "UTF-8",
  "ISO-8601",
  "SHA-256",
  "EN-US",
  "MM-DD HH:mm",
  "CC-BY-4.0",
  "# noqa: F401",
  "M3.6 12h11",
  'const H1 = "2026-07-19T00:00:00Z";',
  "PX-TA-20261211-001",
  "PX-SR-20261211-001",
  "Prophex_PX-TA-20261211-001_BTCUSDT.html",
];

test("the decision-id pattern keeps flagging id families and passing legit tokens", () => {
  const misses = ID_SAMPLES_FLAGGED.filter(([sample]) => !hasDecisionId(sample)).map(
    ([sample, why]) => `漏: ${sample}（${why}）`,
  );
  const falsePositives = ID_SAMPLES_CLEAR.filter((sample) => hasDecisionId(sample)).map((sample) => `误: ${sample}`);
  assert.deepEqual(
    [...misses, ...falsePositives],
    [],
    "编号判据的正反例都不许漂：漏了编号会回来，误了会把合法术语当编号。",
  );
});

test("the product document set exists", () => {
  for (const relative of DOC_FILES) {
    assert.ok(fs.existsSync(path.join(repoRoot, relative)), `缺少产品文档：${relative}`);
  }
});

const PENDING_MARKERS = new RegExp(`\\b(?:${["TO" + "DO", "FIX" + "ME", "H" + "ACK", "X" + "XX"].join("|")})\\b`);
const DEBUG_RESIDUE = /\bdebugger\b|\bbreakpoint\(/;
const EMPTY_EXCEPT_MULTILINE = /except[^\n:]*:\s*(?:#[^\n]*)?(?:\r?\n[ \t]*)?pass\b/g;
const EMPTY_JS_CATCH = /\bcatch\s*(?:\([^)]*\))?\s*\{\s*\}/g;
const BROAD_SUPPRESS = /suppress\(\s*(?:Exception|BaseException)\s*\)/;
const SILENT_CATCH = /\.catch\(\s*\(\s*\)\s*=>\s*(?:undefined|null|\{\s*\})\s*\)/;
const TS_AS_ANY = /\bas\s+any\b/;
const TS_NOCHECK = /@ts-nocheck\b/;

test("no pending-work markers, debugger residue, empty except, or silent catch in shipped code", () => {
  const offenders = [];
  for (const entry of sourceEntries()) {
    if (entry.isSelf) continue;
    const { relative, content } = entry;
    const lines = content.split(/\r?\n/);
    const isTestOrMock = /\.test\.|node-test\.|\/testing\//.test(relative);
    const isTsSource = /\.(?:ts|tsx)$/.test(relative);
    lines.forEach((line, index) => {
      if (
        PENDING_MARKERS.test(line) ||
        DEBUG_RESIDUE.test(line) ||
        BROAD_SUPPRESS.test(line) ||
        (!isTestOrMock && /\.(?:ts|tsx|mjs)$/.test(relative) && SILENT_CATCH.test(line)) ||
        (!isTestOrMock && isTsSource && (TS_AS_ANY.test(line) || TS_NOCHECK.test(line)))
      ) {
        offenders.push(`${relative}:${index + 1}: ${line.trim()}`);
      }
    });
    if (relative.endsWith(".py")) {
      for (const match of content.matchAll(EMPTY_EXCEPT_MULTILINE)) {
        const lineNumber = content.slice(0, match.index).split(/\r?\n/).length;
        offenders.push(`${relative}:${lineNumber}: ${match[0].replace(/\s+/g, " ")}`);
      }
    }
    if (!isTestOrMock && /\.(?:ts|tsx|mjs)$/.test(relative)) {
      for (const match of content.matchAll(EMPTY_JS_CATCH)) {
        const lineNumber = content.slice(0, match.index).split(/\r?\n/).length;
        offenders.push(`${relative}:${lineNumber}: ${match[0].replace(/\s+/g, " ")}`);
      }
    }
  }
  assert.deepEqual(
    offenders,
    [],
    "待办标记、debugger/breakpoint、空 except/catch、泛化 suppress(Exception)、静默 .catch、as any 与 @ts-nocheck 不允许进入产品。",
  );
});

// 绕过门禁的逃生口：只许减少，不许增加。
const ESCAPE_BUDGETS = [
  { name: "type-ignore", pattern: /# type: ignore|@ts-ignore|@ts-expect-error/g, budget: 0 },
  { name: "eslint-disable", pattern: /eslint-disable/g, budget: 2 },
  { name: "noqa", pattern: /# noqa/g, budget: 0 },
  { name: "pragma-no-cover", pattern: /# pragma: no cover/g, budget: 0 },
];

test("escape hatches only shrink", () => {
  const entries = sourceEntries().filter((entry) => !entry.isSelf);
  for (const { name, pattern, budget } of ESCAPE_BUDGETS) {
    let count = 0;
    for (const entry of entries) {
      count += entry.content.match(pattern)?.length ?? 0;
    }
    assert.ok(
      count <= budget,
      `${name} 从 ${budget} 增加到 ${count}：绕门禁指令只能减少；新增必须附理由并同步下调这里的预算。`,
    );
  }
});
