/**
 * 界面双语完整性的门禁用例：把 `check-i18n-completeness.mjs` 的检查
 * 挂进 `gate:contract`——生产源码里"没有双语出口的中文字面量"必须为 0。
 * 扫描规则与白名单住在扫描器本体；这里同时钉住桌面文案源、生成物零漂移、
 * Rust/过渡页硬编码扫描与网关错误表双语对账，保证这些判据不是空转。
 */
import { execFileSync } from "node:child_process";
import path from "node:path";
import { test } from "node:test";
import assert from "node:assert/strict";
import { fileURLToPath } from "node:url";

import {
  renderPythonDesktopCopyModule,
  renderRustDesktopCopyModule,
  renderSplashDesktopCopyModule,
  validateDesktopCopySource,
} from "../contracts/desktop-copy-contracts.mjs";
import {
  checkDesktopCopyArtifacts,
  checkLocalizationParity,
  scanRustProductionSource,
  scanSplashProductionSource,
} from "./i18n-source-checks.mjs";
import {
  checkGatewayLocalizationGate,
  checkGatewayLocalizationTables,
  checkLocalizationTextParity,
  checkToolOutcomeTemplateParity,
  scanGatewayProductionSource,
} from "./check-i18n-completeness.mjs";

const here = path.dirname(fileURLToPath(import.meta.url));
const repoRoot = path.resolve(here, "../..");

test("every Chinese literal in production sources has a bilingual outlet", () => {
  const scanner = path.join(here, "check-i18n-completeness.mjs");
  // 扫描器违规时以非零码退出并把清单打到 stderr；execFileSync 让失败在这里现形。
  execFileSync(process.execPath, [scanner], { encoding: "utf8" });
});

test("the desktop copy source keeps language parity and generated dictionaries stay in sync", () => {
  const source = {
    "zh-CN": { "app.name": "Prophex", "error.sample": "失败：{code}" },
    "en-US": { "app.name": "Prophex", "error.sample": "Failed: {code}" },
  };
  assert.deepEqual(validateDesktopCopySource(source), []);
  assert.match(renderRustDesktopCopyModule(source), /"error\.sample"/);
  assert.match(renderSplashDesktopCopyModule(source), /__PROPHEX_DESKTOP_COPY__/);
  assert.match(renderPythonDesktopCopyModule(source), /def desktop_copy_text/);

  const missing = structuredClone(source);
  delete missing["en-US"]["error.sample"];
  assert.ok(validateDesktopCopySource(missing).some((item) => item.includes("en-US")));

  const empty = structuredClone(source);
  empty["zh-CN"]["app.name"] = " ";
  assert.ok(validateDesktopCopySource(empty).some((item) => item.includes("app.name")));

  const placeholderMismatch = structuredClone(source);
  placeholderMismatch["en-US"]["error.sample"] = "Failed";
  assert.ok(validateDesktopCopySource(placeholderMismatch).some((item) => item.includes("error.sample")));

  assert.deepEqual(checkDesktopCopyArtifacts(repoRoot), []);
});

test("the Rust scanner flags hardcoded copy but ignores comments and test modules", () => {
  const cjk = String.fromCharCode(0x542f, 0x52a8);
  const offending = `fn copy() -> &'static str { "${cjk}" }\n`;
  assert.ok(scanRustProductionSource(offending).some((item) => item.includes("hardcoded-cjk")));

  const branch = 'fn label(en: bool) -> &\'static str { if en { "On" } else { "Off" } }\n';
  assert.ok(scanRustProductionSource(branch).some((item) => item.includes("inline-language-branch")));

  const clean = `// ${cjk} 注释
fn label() -> &'static str { "error.sample" }
#[cfg(test)]
mod tests {
    #[test]
    fn fixture() { let _ = "${cjk}"; }
}
`;
  assert.deepEqual(scanRustProductionSource(clean), []);
});

test("the splash scanner flags hardcoded text and inline language branches", () => {
  const cjk = String.fromCharCode(0x542f, 0x52a8);
  assert.ok(
    scanSplashProductionSource("<section><h1>Prophex failed</h1></section>").some((item) =>
      item.includes("hardcoded-text"),
    ),
  );
  assert.ok(
    scanSplashProductionSource(`<script>const copy = isEn ? "a" : "${cjk}";</script>`).some(
      (item) => item.includes("inline-language-branch") || item.includes("hardcoded-cjk"),
    ),
  );
  assert.deepEqual(
    scanSplashProductionSource(
      `<!-- ${cjk} 注释 --><button id="go" aria-label=""></button><script>const label = "go";</script>`,
    ),
    [],
  );
});

test("gateway zh/en error tables keep key and placeholder parity", () => {
  const zh = `_ERROR_MESSAGES_ZH: dict[str, str] = {
    "sample": "示例 {name}",
    "plain": (
        "没有参数"
    ),
}`;
  const en = `_ERROR_MESSAGES_EN: dict[str, str] = {
    "sample": "Sample {name}",
    "plain": "No params",
}`;
  assert.deepEqual(checkLocalizationParity(`${zh}\n${en}`), []);

  const placeholderDrift = en.replace("Sample {name}", "Sample");
  assert.ok(checkLocalizationParity(`${zh}\n${placeholderDrift}`).some((item) => item.includes("占位符")));
  const missingKey = en.replace('    "plain": "No params",\n', "");
  assert.ok(checkLocalizationParity(`${zh}\n${missingKey}`).some((item) => item.includes("缺少错误键")));
});

test("gateway localization text tables keep parity, placeholders, non-empty values, and unique keys", () => {
  const zh = `TEXT_ZH: dict[str, str] = {
    "sample.one": "示例 {name}",
    "sample.two": (
        "没有参数"
    ),
}`;
  const en = `TEXT_EN: dict[str, str] = {
    "sample.one": "Sample {name}",
    "sample.two": "No params",
}`;
  assert.deepEqual(checkLocalizationTextParity(zh, en), []);

  const missingEn = en.replace('    "sample.two": "No params",\n', "");
  assert.ok(checkLocalizationTextParity(zh, missingEn).some((item) => item.includes("en-US 缺少键")));
  const missingZh = zh.replace('    "sample.two": (\n        "没有参数"\n    ),\n', "");
  assert.ok(checkLocalizationTextParity(missingZh, en).some((item) => item.includes("zh-CN 缺少键")));
  const placeholderDrift = en.replace("Sample {name}", "Sample");
  assert.ok(checkLocalizationTextParity(zh, placeholderDrift).some((item) => item.includes("占位符")));
  const emptyEn = en.replace("No params", " ");
  assert.ok(checkLocalizationTextParity(zh, emptyEn).some((item) => item.includes("en-US 文案为空")));
  const duplicateZh = zh.replace('    "sample.two":', '    "sample.one": "重复",\n    "sample.two":');
  assert.ok(checkLocalizationTextParity(duplicateZh, en).some((item) => item.includes("重复键")));
  assert.ok(checkLocalizationTextParity("not a table", en).some((item) => item.includes("gateway localizations")));
});

test("gateway tool outcome templates keep bilingual parity and placeholder params", () => {
  const zh = `TEXT_ZH: dict[str, str] = {
    "chat.tool.outcome.no_data": "本地数据没有 {symbol} {timeframe}",
    "unrelated.key": "仅中文有",
}`;
  const en = `TEXT_EN: dict[str, str] = {
    "chat.tool.outcome.no_data": "No local data for {symbol} {timeframe}",
}`;
  assert.deepEqual(checkToolOutcomeTemplateParity(zh, en), []);
  const drift = en.replace("No local data for {symbol} {timeframe}", "No local data for {symbol}");
  assert.ok(checkToolOutcomeTemplateParity(zh, drift).some((item) => item.includes("占位符")));
  const missing = en.replace('    "chat.tool.outcome.no_data": "No local data for {symbol} {timeframe}",\n', "");
  assert.ok(checkToolOutcomeTemplateParity(zh, missing).some((item) => item.includes("en-US 缺少键")));
  const zhFormat = `TEXT_ZH: dict[str, str] = {"chat.tool.outcome.tool_timeout": "{tool} 超过 {seconds:g} 秒"};\n`;
  const enFormat = `TEXT_EN: dict[str, str] = {"chat.tool.outcome.tool_timeout": "{tool} timed out after {seconds:g}s"};\n`;
  assert.deepEqual(checkToolOutcomeTemplateParity(zhFormat, enFormat), []);
  const formatDrift = enFormat.replace("{seconds:g}", "{seconds}");
  assert.ok(checkToolOutcomeTemplateParity(zhFormat, formatDrift).some((item) => item.includes("占位符")));
});

test("the gateway scanner flags inline language branches and paired tables but allows model-only prompt files", () => {
  const clean = `"""if language == "en-US": docstring"""
# if en: comment
value = localize("sample", language)
`;
  assert.deepEqual(scanGatewayProductionSource(clean, "services/report/demo.py"), []);

  const rawComparison = `def f(language):
    if language == "en-US":
        return "x"
`;
  assert.ok(
    scanGatewayProductionSource(rawComparison, "services/report/demo.py").some((item) =>
      item.includes("inline-language-branch"),
    ),
  );
  const normalizedComparison = 'if normalize_output_language(lang) == "en-US":\n    pass\n';
  assert.ok(
    scanGatewayProductionSource(normalizedComparison, "services/report/demo.py").some((item) =>
      item.includes("inline-language-branch"),
    ),
  );
  const flagBranch = 'if en:\n    return "x"\n';
  assert.ok(
    scanGatewayProductionSource(flagBranch, "services/report/demo.py").some((item) =>
      item.includes("inline-language-branch"),
    ),
  );
  const pairedTables = '_LABEL_ZH = {"a": "甲"}\n_LABEL_EN = {"a": "A"}\n';
  assert.ok(
    scanGatewayProductionSource(pairedTables, "services/report/demo.py").some((item) =>
      item.includes("paired-language-table"),
    ),
  );
  assert.deepEqual(scanGatewayProductionSource(rawComparison, "services/prompt_builder/sections.py"), []);
  assert.deepEqual(scanGatewayProductionSource(rawComparison, "localization.py"), []);
});

test("gateway localization tables and production sources are clean in this repository", () => {
  assert.deepEqual(checkGatewayLocalizationTables(repoRoot), []);
  assert.deepEqual(checkGatewayLocalizationGate(repoRoot), []);
});
