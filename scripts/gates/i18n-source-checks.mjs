// 桌面壳（Rust / 过渡页）与网关错误表的文案纪律扫描器：
// 文案只能来自 `desktop_copy.json` 生成物或网关托盘摘要下发的 copy，生产源码不得自带成句文案。
import fs from "node:fs";
import path from "node:path";

import {
  buildDesktopCopyOutputs,
  DESKTOP_COPY_RELATIVE_PATH,
  validateDesktopCopySource,
} from "../contracts/desktop-copy-contracts.mjs";

const PLACEHOLDER = /\{(\w+)\}/g;
export const CJK_OR_FULLWIDTH_PUNCT = /[\u3400-\u9fff（），。；：！？、「」『』【】《》…]/;

function lineNumberAt(source, index) {
  return source.slice(0, index).split("\n").length;
}

function placeholders(text) {
  const names = new Set();
  for (const match of text.matchAll(PLACEHOLDER)) names.add(match[1]);
  return [...names].sort();
}

export function checkDesktopCopyArtifacts(repoRoot) {
  const sourcePath = path.join(repoRoot, DESKTOP_COPY_RELATIVE_PATH);
  let source;
  try {
    source = JSON.parse(fs.readFileSync(sourcePath, "utf8"));
  } catch (error) {
    return [`${DESKTOP_COPY_RELATIVE_PATH} 无法解析：${error.message}`];
  }
  const errors = validateDesktopCopySource(source);
  if (errors.length > 0) return errors;
  for (const { relativePath, expected } of buildDesktopCopyOutputs(repoRoot)) {
    const target = path.join(repoRoot, relativePath);
    if (!fs.existsSync(target)) {
      errors.push(`缺少桌面文案生成物：${relativePath}（请运行 pnpm run contracts:generate）`);
      continue;
    }
    const actual = fs.readFileSync(target, "utf8").replace(/\r\n/g, "\n");
    if (actual !== expected) {
      errors.push(`${relativePath} 与 desktop_copy.json 的生成结果不一致：请运行 pnpm run contracts:generate`);
    }
  }
  return errors;
}

function isIdentChar(char) {
  return /[A-Za-z0-9_]/.test(char);
}

function rawStringStart(source, index) {
  let cursor = index;
  if (source[cursor] === "b") cursor += 1;
  if (source[cursor] !== "r") return null;
  if (index > 0 && isIdentChar(source[index - 1])) return null;
  cursor += 1;
  let hashes = 0;
  while (source[cursor] === "#") {
    hashes += 1;
    cursor += 1;
  }
  if (source[cursor] !== '"') return null;
  return { quoteIndex: cursor, hashes };
}

function skipQuoted(source, index, quote) {
  let cursor = index + 1;
  while (cursor < source.length) {
    if (source[cursor] === "\\") {
      cursor += 2;
      continue;
    }
    if (source[cursor] === quote) return cursor + 1;
    cursor += 1;
  }
  return source.length;
}

function skipRustCharOrLifetime(source, index) {
  const next = source[index + 1];
  if (next === undefined) return index + 1;
  if (next === "\\") {
    let cursor = index + 2;
    while (cursor < source.length && source[cursor] !== "'") cursor += 1;
    return Math.min(source.length, cursor + 1);
  }
  if (source[index + 2] === "'" && next !== "\n") return index + 3;
  return index + 1;
}

function blankRange(chars, start, end) {
  for (let index = start; index < end; index += 1) {
    if (chars[index] !== "\n" && chars[index] !== "\r") chars[index] = " ";
  }
}

function maskRustComments(source) {
  const chars = source.split("");
  let index = 0;
  while (index < source.length) {
    const raw = rawStringStart(source, index);
    if (raw) {
      const closing = `"${"#".repeat(raw.hashes)}`;
      const end = source.indexOf(closing, raw.quoteIndex + 1);
      index = end === -1 ? source.length : end + closing.length;
      continue;
    }
    if (source[index] === '"') {
      index = skipQuoted(source, index, '"');
      continue;
    }
    if (source[index] === "'") {
      index = skipRustCharOrLifetime(source, index);
      continue;
    }
    if (source[index] === "/" && source[index + 1] === "/") {
      let end = index;
      while (end < source.length && source[end] !== "\n") end += 1;
      blankRange(chars, index, end);
      index = end;
      continue;
    }
    if (source[index] === "/" && source[index + 1] === "*") {
      let depth = 1;
      let cursor = index + 2;
      while (cursor < source.length && depth > 0) {
        if (source[cursor] === "/" && source[cursor + 1] === "*") {
          depth += 1;
          cursor += 2;
        } else if (source[cursor] === "*" && source[cursor + 1] === "/") {
          depth -= 1;
          cursor += 2;
        } else {
          cursor += 1;
        }
      }
      blankRange(chars, index, cursor);
      index = cursor;
      continue;
    }
    index += 1;
  }
  return chars.join("");
}

function findMatchingBrace(source, openIndex) {
  let depth = 0;
  for (let index = openIndex; index < source.length; index += 1) {
    const raw = rawStringStart(source, index);
    if (raw) {
      const closing = `"${"#".repeat(raw.hashes)}`;
      const end = source.indexOf(closing, raw.quoteIndex + 1);
      index = end === -1 ? source.length : end + closing.length - 1;
      continue;
    }
    if (source[index] === '"') {
      index = skipQuoted(source, index, '"') - 1;
      continue;
    }
    if (source[index] === "'") {
      index = skipRustCharOrLifetime(source, index) - 1;
      continue;
    }
    if (source[index] === "{") depth += 1;
    if (source[index] === "}") {
      depth -= 1;
      if (depth === 0) return index;
    }
  }
  return -1;
}

function maskRustTestModules(source) {
  const chars = source.split("");
  const testAttr = /#\s*\[\s*cfg\s*\(\s*test\s*\)\s*\]/g;
  let match;
  while ((match = testAttr.exec(source)) !== null) {
    const rest = source.slice(testAttr.lastIndex);
    const modMatch = /\bmod\s+[A-Za-z_][A-Za-z0-9_]*\s*\{/.exec(rest);
    if (!modMatch) continue;
    const open = testAttr.lastIndex + modMatch.index + modMatch[0].length - 1;
    const close = findMatchingBrace(source, open);
    if (close < 0) continue;
    blankRange(chars, match.index, close + 1);
    testAttr.lastIndex = close + 1;
  }
  return chars.join("");
}

function collectRustStringLiterals(masked) {
  const literals = [];
  let index = 0;
  while (index < masked.length) {
    const raw = rawStringStart(masked, index);
    if (raw) {
      const closing = `"${"#".repeat(raw.hashes)}`;
      const end = masked.indexOf(closing, raw.quoteIndex + 1);
      if (end === -1) break;
      literals.push({ index, content: masked.slice(raw.quoteIndex + 1, end) });
      index = end + closing.length;
      continue;
    }
    if (masked[index] === '"') {
      let cursor = index + 1;
      let content = "";
      while (cursor < masked.length) {
        if (masked[cursor] === "\\") {
          content += masked[cursor] + (masked[cursor + 1] ?? "");
          cursor += 2;
          continue;
        }
        if (masked[cursor] === '"') break;
        content += masked[cursor];
        cursor += 1;
      }
      literals.push({ index, content });
      index = Math.min(masked.length, cursor + 1);
      continue;
    }
    if (masked[index] === "'") {
      index = skipRustCharOrLifetime(masked, index);
      continue;
    }
    index += 1;
  }
  return literals;
}

function maskRustStringLiterals(source) {
  const chars = source.split("");
  let index = 0;
  while (index < source.length) {
    const raw = rawStringStart(source, index);
    if (raw) {
      const closing = `"${"#".repeat(raw.hashes)}`;
      const end = source.indexOf(closing, raw.quoteIndex + 1);
      const stop = end === -1 ? source.length : end + closing.length;
      blankRange(chars, raw.quoteIndex, stop);
      index = stop;
      continue;
    }
    if (source[index] === '"') {
      const end = skipQuoted(source, index, '"');
      blankRange(chars, index, end);
      index = end;
      continue;
    }
    if (source[index] === "'") {
      index = skipRustCharOrLifetime(source, index);
      continue;
    }
    index += 1;
  }
  return chars.join("");
}

export function scanRustProductionSource(source) {
  const masked = maskRustTestModules(maskRustComments(source));
  const violations = [];
  for (const literal of collectRustStringLiterals(masked)) {
    if (CJK_OR_FULLWIDTH_PUNCT.test(literal.content)) {
      violations.push(
        `line ${lineNumberAt(source, literal.index)} [hardcoded-cjk] ${literal.content.trim().slice(0, 100)}`,
      );
    }
  }
  const codeOnly = maskRustStringLiterals(masked);
  const branchPattern = /\bif\s+[^\n{]*\b(?:is_english|is_en|english|en)\b[^\n{]*\{/g;
  for (const match of codeOnly.matchAll(branchPattern)) {
    violations.push(
      `line ${lineNumberAt(source, match.index)} [inline-language-branch] ${match[0].trim().slice(0, 100)}`,
    );
  }
  return violations;
}

function maskJavaScriptComments(source) {
  const chars = source.split("");
  let index = 0;
  while (index < source.length) {
    const char = source[index];
    if (char === '"' || char === "'" || char === "`") {
      let cursor = index + 1;
      while (cursor < source.length) {
        if (source[cursor] === "\\") {
          cursor += 2;
          continue;
        }
        if (source[cursor] === char) break;
        cursor += 1;
      }
      index = Math.min(source.length, cursor + 1);
      continue;
    }
    if (char === "/" && source[index + 1] === "/") {
      let end = index;
      while (end < source.length && source[end] !== "\n") end += 1;
      blankRange(chars, index, end);
      index = end;
      continue;
    }
    if (char === "/" && source[index + 1] === "*") {
      const end = source.indexOf("*/", index + 2);
      const limit = end === -1 ? source.length : end + 2;
      blankRange(chars, index, limit);
      index = limit;
      continue;
    }
    index += 1;
  }
  return chars.join("");
}

function maskMarkupComments(source) {
  return source.replace(/<!--[\s\S]*?-->/g, (comment) => comment.replace(/[^\r\n]/g, " "));
}

export function scanSplashProductionSource(source) {
  const masked = maskJavaScriptComments(maskMarkupComments(source));
  const violations = [];
  for (const match of masked.matchAll(new RegExp(CJK_OR_FULLWIDTH_PUNCT.source, "g"))) {
    violations.push(
      `line ${lineNumberAt(source, match.index)} [hardcoded-cjk] ${masked.slice(match.index, match.index + 40).trim()}`,
    );
  }
  for (const match of masked.matchAll(/\bisEn\b|\bconst\s+copy\s*=\s*[^;]*\?/g)) {
    violations.push(`line ${lineNumberAt(source, match.index)} [inline-language-branch] ${match[0].trim()}`);
  }
  const withoutRuntime = masked
    .replace(/<script\b[^>]*>[\s\S]*?<\/script>/gi, (block) => block.replace(/[^\r\n]/g, " "))
    .replace(/<style\b[^>]*>[\s\S]*?<\/style>/gi, (block) => block.replace(/[^\r\n]/g, " "));
  for (const match of withoutRuntime.matchAll(/>([^<]+)</g)) {
    if (match[1].trim() !== "") {
      violations.push(`line ${lineNumberAt(source, match.index)} [hardcoded-text] ${match[1].trim().slice(0, 100)}`);
    }
  }
  for (const match of withoutRuntime.matchAll(/\b(?:aria-label|title|placeholder|alt)\s*=\s*"([^"]*)"/g)) {
    if (match[1].trim() !== "") {
      violations.push(
        `line ${lineNumberAt(source, match.index)} [hardcoded-attribute] ${match[0].trim().slice(0, 100)}`,
      );
    }
  }
  return violations;
}

function skipPythonSpaceAndComments(source, index) {
  let cursor = index;
  while (cursor < source.length) {
    const char = source[cursor];
    if (/\s/.test(char)) {
      cursor += 1;
      continue;
    }
    if (char === "#") {
      while (cursor < source.length && source[cursor] !== "\n") cursor += 1;
      continue;
    }
    break;
  }
  return cursor;
}

function parsePythonStringAt(source, start) {
  const quote = source[start];
  if (quote !== '"' && quote !== "'") return null;
  let cursor = start + 1;
  let value = "";
  while (cursor < source.length) {
    const char = source[cursor];
    if (char === "\\") {
      const next = source[cursor + 1];
      const simple = { n: "\n", r: "\r", t: "\t", "\\": "\\", "'": "'", '"': '"', 0: "\0" };
      if (next === "u") {
        value += String.fromCharCode(Number.parseInt(source.slice(cursor + 2, cursor + 6), 16));
        cursor += 6;
        continue;
      }
      if (next === "x") {
        value += String.fromCharCode(Number.parseInt(source.slice(cursor + 2, cursor + 4), 16));
        cursor += 4;
        continue;
      }
      if (next === "\n") {
        cursor += 2;
        continue;
      }
      if (Object.prototype.hasOwnProperty.call(simple, next)) {
        value += simple[next];
        cursor += 2;
        continue;
      }
      value += next ?? "";
      cursor += 2;
      continue;
    }
    if (char === quote) return { value, end: cursor + 1 };
    value += char;
    cursor += 1;
  }
  throw new Error(`unterminated Python string at offset ${start}`);
}

export function parseLocalizationErrorTable(source, variableName) {
  const header = new RegExp(`^${variableName}\\s*:\\s*dict\\[str,\\s*str\\]\\s*=\\s*\\{`, "m").exec(source);
  if (!header) throw new Error(`未找到 ${variableName} 错误表`);
  let index = header.index + header[0].length;
  const entries = new Map();
  const duplicates = [];
  while (index < source.length) {
    index = skipPythonSpaceAndComments(source, index);
    if (source[index] === "}") break;
    if (source[index] === ",") {
      index += 1;
      continue;
    }
    const keyLiteral = parsePythonStringAt(source, index);
    if (!keyLiteral) throw new Error(`错误表 ${variableName} 在偏移 ${index} 处缺少字符串键`);
    index = skipPythonSpaceAndComments(source, keyLiteral.end);
    if (source[index] !== ":") throw new Error(`错误表 ${variableName} 的键 ${keyLiteral.value} 缺少冒号`);
    index += 1;
    let value = "";
    let parenDepth = 0;
    while (index < source.length) {
      index = skipPythonSpaceAndComments(source, index);
      const char = source[index];
      if (char === "(") {
        parenDepth += 1;
        index += 1;
        continue;
      }
      if (char === ")") {
        if (parenDepth === 0) throw new Error(`错误表 ${variableName} 的括号不匹配`);
        parenDepth -= 1;
        index += 1;
        continue;
      }
      if (char === "," && parenDepth === 0) {
        index += 1;
        break;
      }
      if (char === "}" && parenDepth === 0) break;
      const literal = parsePythonStringAt(source, index);
      if (!literal) {
        throw new Error(`错误表 ${variableName} 的键 ${keyLiteral.value} 文案格式无法解析`);
      }
      value += literal.value;
      index = literal.end;
    }
    if (entries.has(keyLiteral.value)) duplicates.push(keyLiteral.value);
    else entries.set(keyLiteral.value, value);
  }
  return { entries, duplicates };
}

export function checkLocalizationParity(source) {
  const errors = [];
  let zh;
  let en;
  try {
    zh = parseLocalizationErrorTable(source, "_ERROR_MESSAGES_ZH");
    en = parseLocalizationErrorTable(source, "_ERROR_MESSAGES_EN");
  } catch (error) {
    return [error.message];
  }
  for (const duplicate of [...zh.duplicates, ...en.duplicates]) {
    errors.push(`localization.py 错误表存在重复键：${duplicate}`);
  }
  for (const key of zh.entries.keys()) {
    if (!en.entries.has(key)) errors.push(`localization.py 的 en-US 缺少错误键：${key}`);
  }
  for (const key of en.entries.keys()) {
    if (!zh.entries.has(key)) errors.push(`localization.py 的 zh-CN 缺少错误键：${key}`);
  }
  for (const [key, zhValue] of zh.entries) {
    const enValue = en.entries.get(key);
    if (enValue === undefined) continue;
    if (zhValue.trim() === "") errors.push(`localization.py 的 zh-CN 错误文案为空：${key}`);
    if (enValue.trim() === "") errors.push(`localization.py 的 en-US 错误文案为空：${key}`);
    if (placeholders(zhValue).join(",") !== placeholders(enValue).join(",")) {
      errors.push(`localization.py 错误键 ${key} 的双语占位符不一致`);
    }
  }
  return errors;
}

export function checkLocalizationFile(repoRoot) {
  const sourcePath = path.join(repoRoot, "apps/gateway/src/prophex_gateway/localization.py");
  return checkLocalizationParity(fs.readFileSync(sourcePath, "utf8"));
}
