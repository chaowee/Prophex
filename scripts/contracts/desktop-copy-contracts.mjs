// 桌面端可见文案的单一真源渲染：`desktop_copy.json` 生成 Rust 词典、过渡页词典与网关 Python 词典。
// 生成物由 `scripts/gates/check-i18n-completeness.mjs` 复核零漂移，禁止手改。
import fs from "node:fs";
import path from "node:path";

export const DESKTOP_COPY_LANGUAGES = ["zh-CN", "en-US"];
export const DESKTOP_COPY_RELATIVE_PATH = "apps/gateway/src/prophex_gateway/contracts/desktop_copy.json";
export const DESKTOP_COPY_OUTPUT_PATHS = {
  rust: "apps/desktop/src-tauri/src/desktop_copy_generated.rs",
  splash: "apps/desktop/splash/copy.generated.js",
  python: "apps/gateway/src/prophex_gateway/contracts/desktop_copy_generated.py",
};

const PLACEHOLDER = /\{(\w+)\}/g;

function placeholders(text) {
  const names = new Set();
  for (const match of text.matchAll(PLACEHOLDER)) names.add(match[1]);
  return [...names].sort();
}

function samePlaceholders(left, right) {
  return placeholders(left).join(",") === placeholders(right).join(",");
}

export function validateDesktopCopySource(source) {
  const errors = [];
  if (!source || typeof source !== "object" || Array.isArray(source)) {
    return ["desktop_copy.json 顶层必须是按语言分组的对象"];
  }
  const languages = Object.keys(source).sort();
  const expected = [...DESKTOP_COPY_LANGUAGES].sort();
  if (languages.join(",") !== expected.join(",")) {
    errors.push(`desktop_copy.json 语言集合必须是 ${expected.join(", ")}，实际是 ${languages.join(", ")}`);
    return errors;
  }
  const [zh, en] = DESKTOP_COPY_LANGUAGES.map((language) => {
    const table = source[language];
    if (!table || typeof table !== "object" || Array.isArray(table)) {
      errors.push(`desktop_copy.json 的 ${language} 段必须是键表对象`);
      return {};
    }
    return table;
  });
  const zhKeys = Object.keys(zh);
  const enKeys = new Set(Object.keys(en));
  if (zhKeys.length === 0) {
    errors.push("desktop_copy.json 不得为空");
  }
  if (DESKTOP_COPY_LANGUAGES.length === 2) {
    for (const key of zhKeys) {
      if (!enKeys.has(key)) errors.push(`desktop_copy.json 的 ${key} 缺少 en-US 文案`);
      for (const [language, table] of [
        ["zh-CN", zh],
        ["en-US", en],
      ]) {
        if (!Object.prototype.hasOwnProperty.call(table, key)) continue;
        const value = table[key];
        if (typeof value !== "string" || value.trim() === "") {
          errors.push(`desktop_copy.json 的 ${language}.${key} 必须是非空字符串`);
          continue;
        }
        if (language === "en-US" && Object.prototype.hasOwnProperty.call(zh, key)) {
          const zhValue = zh[key];
          if (typeof zhValue === "string" && !samePlaceholders(zhValue, value)) {
            errors.push(`desktop_copy.json 的 ${key} 双语占位符不一致`);
          }
        }
      }
    }
    for (const key of enKeys) {
      if (!Object.prototype.hasOwnProperty.call(zh, key)) {
        errors.push(`desktop_copy.json 的 ${key} 缺少 zh-CN 文案`);
      }
    }
  }
  return errors;
}

export function loadDesktopCopySource(repoRoot) {
  const sourcePath = path.join(repoRoot, DESKTOP_COPY_RELATIVE_PATH);
  const source = JSON.parse(fs.readFileSync(sourcePath, "utf8"));
  const errors = validateDesktopCopySource(source);
  if (errors.length > 0) {
    throw new Error(`desktop_copy.json 校验失败：\n${errors.map((item) => `  - ${item}`).join("\n")}`);
  }
  return source;
}

function rustString(value) {
  return `"${value
    .replaceAll("\\", "\\\\")
    .replaceAll('"', '\\"')
    .replaceAll("\n", "\\n")
    .replaceAll("\r", "\\r")
    .replaceAll("\t", "\\t")}"`;
}

export function renderRustDesktopCopyModule(source) {
  const zh = source["zh-CN"];
  const en = source["en-US"];
  const lines = [
    "// 由 `pnpm run contracts:generate` 从 `desktop_copy.json` 自动生成，请勿手改。",
    "pub const ENTRIES: &[(&str, &str, &str)] = &[",
  ];
  for (const key of Object.keys(zh)) {
    lines.push(`    (${rustString(key)}, ${rustString(zh[key])}, ${rustString(en[key])}),`);
  }
  lines.push("];", "");
  return lines.join("\n");
}

export function renderSplashDesktopCopyModule(source) {
  const lines = [
    "// 由 `pnpm run contracts:generate` 从 `desktop_copy.json` 自动生成，请勿手改。",
    "window.__PROPHEX_DESKTOP_COPY__ = {",
  ];
  for (const language of DESKTOP_COPY_LANGUAGES) {
    lines.push(`  ${JSON.stringify(language)}: {`);
    for (const [key, value] of Object.entries(source[language])) {
      lines.push(`    ${JSON.stringify(key)}: ${JSON.stringify(value)},`);
    }
    lines.push("  },");
  }
  lines.push("};", "");
  return lines.join("\n");
}

export function renderPythonDesktopCopyModule(source) {
  const lines = [
    "# 由 `pnpm run contracts:generate` 从 `desktop_copy.json` 自动生成，请勿手改。",
    "from __future__ import annotations",
    "",
    "from typing import Final",
    "",
    "DESKTOP_COPY: Final[dict[str, dict[str, str]]] = {",
  ];
  for (const language of DESKTOP_COPY_LANGUAGES) {
    lines.push(`    ${JSON.stringify(language)}: {`);
    for (const [key, value] of Object.entries(source[language])) {
      lines.push(`        ${JSON.stringify(key)}: ${JSON.stringify(value)},`);
    }
    lines.push("    },");
  }
  lines.push(
    "}",
    "",
    'DEFAULT_LANGUAGE: Final[str] = "zh-CN"',
    "",
    "",
    "def desktop_copy_text(key: str, language: str) -> str:",
    "    table = DESKTOP_COPY.get(language) or DESKTOP_COPY[DEFAULT_LANGUAGE]",
    "    return table.get(key, key)",
    "",
  );
  return lines.join("\n");
}

export function buildDesktopCopyOutputs(repoRoot) {
  const source = loadDesktopCopySource(repoRoot);
  return [
    {
      relativePath: DESKTOP_COPY_OUTPUT_PATHS.rust,
      expected: renderRustDesktopCopyModule(source),
    },
    {
      relativePath: DESKTOP_COPY_OUTPUT_PATHS.splash,
      expected: renderSplashDesktopCopyModule(source),
    },
    {
      relativePath: DESKTOP_COPY_OUTPUT_PATHS.python,
      expected: renderPythonDesktopCopyModule(source),
    },
  ];
}
