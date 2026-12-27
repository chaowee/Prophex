// check-version-consistency.mjs — 版本一致性校验
// 比对十一处版本声明字面量：根 package.json / apps/web package.json / pyproject.toml /
//   apps/gateway/src/prophex_gateway/__init__.py 的 __version__ / config.py 的默认值 /
//   apps/desktop/src-tauri/Cargo.toml / apps/desktop/src-tauri/tauri.conf.json /
//   README.md / README.en.md / apps/gateway/.env.example /
//   apps/web/src/ui/pages/settings/about-content.ts 的 RELEASE_NOTES[0]（含内容非空校验）。
// 由 `dependencies:consistency` 以 `--quiet` 调用：成功不输出，保持第 3 段“无输出即通过”；
// 失败仍打印差异。升级版本时改漏一处或漏写版本迭代说明都会立刻让门禁变红。
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";

import { readReleaseNotes, validateReleaseNotes } from "../runtime/release-notes.mjs";

const repoRoot = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "../..");

const sources = [
  {
    label: "根 package.json",
    read: () => JSON.parse(fs.readFileSync(path.join(repoRoot, "package.json"), "utf8")).version,
  },
  {
    label: "apps/web/package.json",
    read: () => JSON.parse(fs.readFileSync(path.join(repoRoot, "apps", "web", "package.json"), "utf8")).version,
  },
  {
    label: "pyproject.toml",
    read: () => {
      const text = fs.readFileSync(path.join(repoRoot, "apps", "gateway", "pyproject.toml"), "utf8");
      const match = /^version\s*=\s*["']([^"']+)["']/m.exec(text);
      if (!match) throw new Error("pyproject.toml 缺少 version 字段");
      return match[1];
    },
  },
  {
    label: "__init__.__version__",
    read: () => {
      const text = fs.readFileSync(
        path.join(repoRoot, "apps", "gateway", "src", "prophex_gateway", "__init__.py"),
        "utf8",
      );
      const match = /__version__\s*=\s*["']([^"']+)["']/.exec(text);
      if (!match) throw new Error("__init__.py 缺少 __version__");
      return match[1];
    },
  },
  {
    label: "config.py 默认值",
    read: () => {
      const text = fs.readFileSync(
        path.join(repoRoot, "apps", "gateway", "src", "prophex_gateway", "config.py"),
        "utf8",
      );
      const match = /os\.getenv\("PROPHEX_VERSION", "([^"]+)"\)/.exec(text);
      if (!match) throw new Error("config.py 缺少 PROPHEX_VERSION 默认值");
      return match[1];
    },
  },
  {
    label: "desktop Cargo.toml",
    read: () => {
      const text = fs.readFileSync(path.join(repoRoot, "apps", "desktop", "src-tauri", "Cargo.toml"), "utf8");
      const match = /^version\s*=\s*["']([^"']+)["']/m.exec(text);
      if (!match) throw new Error("apps/desktop/src-tauri/Cargo.toml 缺少 version 字段");
      return match[1];
    },
  },
  {
    label: "desktop tauri.conf.json",
    read: () =>
      JSON.parse(fs.readFileSync(path.join(repoRoot, "apps", "desktop", "src-tauri", "tauri.conf.json"), "utf8"))
        .version,
  },
  {
    label: "README.md 项目状态",
    read: () => {
      const text = fs.readFileSync(path.join(repoRoot, "README.md"), "utf8");
      const match = /当前为 `([^`]+)` Beta/.exec(text);
      if (!match) throw new Error("README.md 缺少项目状态版本");
      return match[1];
    },
  },
  {
    label: "README.en.md status",
    read: () => {
      const text = fs.readFileSync(path.join(repoRoot, "README.en.md"), "utf8");
      const match = /status\*\*: `([^`]+)` Beta/.exec(text);
      if (!match) throw new Error("README.en.md 缺少项目状态版本");
      return match[1];
    },
  },
  {
    label: "apps/gateway/.env.example",
    read: () => {
      const text = fs.readFileSync(path.join(repoRoot, "apps", "gateway", ".env.example"), "utf8");
      const match = /^# PROPHEX_VERSION=(\S+)\s*$/m.exec(text);
      if (!match) throw new Error(".env.example 缺少 PROPHEX_VERSION");
      return match[1];
    },
  },
];

let releaseNotes = [];
try {
  releaseNotes = readReleaseNotes(repoRoot);
} catch (error) {
  const message = error instanceof Error ? error.message : String(error);
  console.error(`版本一致性检查读取失败：关于页 RELEASE_NOTES — ${message}`);
  process.exit(2);
}

const values = [];
for (const source of sources) {
  try {
    values.push({ label: source.label, value: source.read() });
  } catch (error) {
    const message = error instanceof Error ? error.message : String(error);
    console.error(`版本一致性检查读取失败：${source.label} — ${message}`);
    process.exit(2);
  }
}

const first = values[0].value;
const mismatches = values.filter((entry) => entry.value !== first);
const releaseNoteErrors = validateReleaseNotes(releaseNotes, first);
if (mismatches.length > 0 || releaseNoteErrors.length > 0) {
  for (const entry of mismatches) console.error(`  ${entry.label}: ${entry.value}（基准 ${first}）`);
  for (const issue of releaseNoteErrors) console.error(`  ${issue}`);
  process.exit(1);
}
const quiet = process.argv.includes("--quiet");
if (!quiet) console.log(`版本一致性检查通过：${values.length + 1} 处声明均为 ${first}`);
