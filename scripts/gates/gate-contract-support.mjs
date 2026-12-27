// `gate:contract`（门禁段 4）各测试文件共用的助手。**唯一一份**：断言本身分文件放，
// 但"怎么锚一段声明、怎么扫全树"这套动作不许写两遍——两遍就是两份账。
// 这里刻意不写"几份文件共用"：那个数字每加一个测试文件就腐一次，而它不承载任何判断。
import assert from "node:assert/strict";
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";

export const repoRoot = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "../..");

export const read = (relative) => fs.readFileSync(path.join(repoRoot, relative), "utf8");

/** 从一份源码文本里锚出某个命名列表，取出其中的引号名。锚不到就当场红——消息说清是谁的词表。 */
export function quotedNames(text, pattern, label) {
  const block = pattern.exec(text);
  assert.ok(block, `未能定位 ${label}`);
  return [...block[1].matchAll(/"([^"]+)"/g)].map(([, name]) => name);
}

let cachedWebTree = null;

function webTreeFiles() {
  if (cachedWebTree) return cachedWebTree;
  const entries = [];
  (function walk(dir) {
    for (const entry of fs.readdirSync(dir, { withFileTypes: true })) {
      const full = path.join(dir, entry.name);
      if (entry.isDirectory()) {
        walk(full);
        continue;
      }
      if (!/\.tsx?$/.test(entry.name)) continue;
      entries.push({
        relative: path.relative(repoRoot, full).split(path.sep).join("/"),
        content: fs.readFileSync(full, "utf8"),
      });
    }
  })(path.join(repoRoot, "apps/web/src"));
  entries.sort((left, right) => (left.relative < right.relative ? -1 : left.relative > right.relative ? 1 : 0));
  cachedWebTree = entries;
  return cachedWebTree;
}

/** 扫 `apps/web/src` 全部 .ts/.tsx：返回内容匹配 pattern 的文件（仓根相对路径，升序）与扫到的总数。 */
export function webTreeMatching(pattern) {
  const files = webTreeFiles();
  const matched = [];
  for (const file of files) {
    if (pattern.test(file.content)) matched.push(file.relative);
  }
  return { matched, scanned: files.length };
}

/** 锚一段样式规则：从选择器起到本段第一个 `}`。只认紧凑写法（逗号分组的选择器锚不到就当场红）。 */
export function styleBlock(css, selector) {
  const start = css.indexOf(`${selector} {`);
  assert.ok(start >= 0, `未在样式里找到 ${selector} —— 选择器被改名或并组了，本判据已空转。`);
  const open = css.indexOf("{", start);
  return css.slice(open + 1, css.indexOf("}", open));
}

/** 取一个 TS 接口的顶层字段名（去注释、按花括号深度只认第 0 层）。 */
export function interfaceFieldNames(source, name) {
  const marker = `export interface ${name} {`;
  const start = source.indexOf(marker);
  assert.ok(start >= 0, `找不到前端接口 ${name}`);
  let depth = 0;
  let end = -1;
  for (let index = source.indexOf("{", start); index < source.length; index += 1) {
    const char = source[index];
    if (char === "{") depth += 1;
    else if (char === "}") {
      depth -= 1;
      if (depth === 0) {
        end = index;
        break;
      }
    }
  }
  assert.ok(end > start, `前端接口 ${name} 的闭合括号缺失`);
  const body = source
    .slice(source.indexOf("{", start) + 1, end)
    .replace(/\/\*[\s\S]*?\*\//g, "")
    .replace(/\/\/.*$/gm, "");
  const fields = [];
  let nested = 0;
  for (const line of body.split("\n")) {
    if (nested === 0) {
      const match = /^([A-Za-z_][A-Za-z0-9_]*)\??:/.exec(line.trim());
      if (match) fields.push(match[1]);
    }
    nested += (line.match(/\{/g) ?? []).length - (line.match(/\}/g) ?? []).length;
  }
  return fields.sort();
}

/** OpenAPI schema 的属性名（排序后的字段名）。 */
export function schemaFieldNames(schema) {
  return Object.keys(schema.properties ?? {}).sort();
}
