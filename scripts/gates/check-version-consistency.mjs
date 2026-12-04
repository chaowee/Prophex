// check-version-consistency.mjs — 版本一致性校验
// 比对七处版本声明字面量：根 package.json / apps/web package.json / pyproject.toml /
//   apps/gateway/src/prophex_gateway/__init__.py 的 __version__ / config.py 的默认值 /
//   apps/desktop/src-tauri/Cargo.toml / apps/desktop/src-tauri/tauri.conf.json。
// 由 `dependencies:consistency` 以 `--quiet` 调用：成功不输出，保持第 3 段“无输出即通过”；
// 失败仍打印差异。升级版本时改漏一处会立刻让门禁变红。
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";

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
];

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
if (mismatches.length > 0) {
  for (const entry of mismatches) console.error(`  ${entry.label}: ${entry.value}（基准 ${first}）`);
  process.exit(1);
}
const quiet = process.argv.includes("--quiet");
if (!quiet) console.log(`版本一致性检查通过：${values.length} 处声明均为 ${first}`);
