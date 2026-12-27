// Rust 桌面依赖许可清点：从 Cargo.lock 解析出的实际依赖包读取 Cargo.toml 与包根许可文件，
// 逐字复制到 notices/rust/<crate>-<version>/ 并生成 INVENTORY.md。--check 只校验、不写盘。
import { spawnSync } from "node:child_process";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { fileURLToPath } from "node:url";

const repoRoot = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "../..");
const manifestPath = path.join(repoRoot, "apps", "desktop", "src-tauri", "Cargo.toml");
const noticesDir = path.join(repoRoot, "notices", "rust");
const inventoryOut = path.join(noticesDir, "INVENTORY.md");
const checkOnly = process.argv.includes("--check");
const TARGET = "x86_64-pc-windows-msvc";
const compareText = (left, right) => (left < right ? -1 : left > right ? 1 : 0);

function findCargo() {
  const candidates = [
    process.env.CARGO,
    process.platform === "win32" ? path.join(os.homedir(), ".cargo", "bin", "cargo.exe") : null,
    "cargo",
  ].filter(Boolean);
  for (const candidate of candidates) {
    if (spawnSync(candidate, ["--version"], { stdio: "ignore" }).status === 0) return candidate;
  }
  throw new Error("Cargo executable not found; cannot inspect Rust dependency licenses.");
}

function loadMetadata() {
  const result = spawnSync(
    findCargo(),
    ["metadata", "--manifest-path", manifestPath, "--locked", "--filter-platform", TARGET, "--format-version", "1"],
    { encoding: "utf8", maxBuffer: 256 * 1024 * 1024 },
  );
  if (result.status !== 0) {
    throw new Error(`cargo metadata failed:\n${result.stderr || result.stdout}`);
  }
  return JSON.parse(result.stdout);
}

function normalizeEol(buffer) {
  const bytes = [];
  for (let i = 0; i < buffer.length; i += 1) {
    if (buffer[i] === 0x0d && buffer[i + 1] === 0x0a) continue;
    bytes.push(buffer[i]);
  }
  return Buffer.from(bytes);
}

// 包内不带许可文件的 crate：文本从上游仓库对应提交或标准许可正文补拉，随仓库保存在这里，
// 让离线重跑与 CI 校验都拿到同一份字节。来源 URL 记在 notices/README.md。
const MANUAL_LICENSE_DIRS = {
  "alloc-stdlib@0.3.0": "scripts/licenses/manual/rust/alloc-stdlib-0.3.0",
  "selectors@0.41.0": "scripts/licenses/manual/rust/selectors-0.41.0",
  "webview2-com@0.39.1": "scripts/licenses/manual/rust/webview2-com-0.39.1",
  "webview2-com-macros@0.8.1": "scripts/licenses/manual/rust/webview2-com-macros-0.8.1",
  "webview2-com-sys@0.39.1": "scripts/licenses/manual/rust/webview2-com-sys-0.39.1",
};

function licenseFilesOf(pkg) {
  const manifestDir = path.dirname(pkg.manifest_path);
  const files = [];
  if (pkg.license_file) {
    const candidate = path.resolve(manifestDir, pkg.license_file);
    if (fs.existsSync(candidate) && fs.statSync(candidate).isFile()) files.push(candidate);
  }
  for (const entry of fs.readdirSync(manifestDir, { withFileTypes: true })) {
    if (!entry.isFile()) continue;
    if (!/^(licen[cs]e|copying|notice|authors|copyright)/i.test(entry.name)) continue;
    const full = path.join(manifestDir, entry.name);
    if (!files.includes(full)) files.push(full);
  }
  return files.sort((a, b) => compareText(path.basename(a), path.basename(b)));
}

function manualLicenseFilesOf(pkg) {
  const relativeDir = MANUAL_LICENSE_DIRS[`${pkg.name}@${pkg.version}`];
  if (!relativeDir) return [];
  const manualDir = path.join(repoRoot, relativeDir);
  if (!fs.existsSync(manualDir)) return [];
  return fs
    .readdirSync(manualDir, { withFileTypes: true })
    .filter((entry) => entry.isFile() && /^(licen[cs]e|copying|notice|authors|copyright)/i.test(entry.name))
    .map((entry) => path.join(manualDir, entry.name))
    .sort((a, b) => compareText(path.basename(a), path.basename(b)));
}

const metadata = loadMetadata();
const workspaceMembers = new Set(metadata.workspace_members ?? []);
const packages = metadata.packages
  .filter((pkg) => !workspaceMembers.has(pkg.id))
  .sort((a, b) => compareText(a.name, b.name) || compareText(a.version, b.version));

const rows = [];
const drift = [];
const missing = [];

for (const pkg of packages) {
  const key = `${pkg.name}@${pkg.version}`;
  let files = licenseFilesOf(pkg);
  let origin = "Cargo 包内";
  if (files.length === 0) {
    files = manualLicenseFilesOf(pkg);
    origin = "上游仓库/标准许可正文（scripts/licenses/manual/rust）";
  }
  if (files.length === 0) {
    missing.push(key);
    continue;
  }
  const destRoot = path.join(noticesDir, `${pkg.name}-${pkg.version}`);
  const names = [];
  for (const sourcePath of files) {
    const fileName = path.basename(sourcePath);
    const destPath = path.join(destRoot, fileName);
    const sourceBytes = normalizeEol(fs.readFileSync(sourcePath));
    names.push(fileName);
    if (checkOnly) {
      if (!fs.existsSync(destPath)) {
        drift.push(`missing ${path.relative(repoRoot, destPath).replaceAll(path.sep, "/")}`);
      } else if (!sourceBytes.equals(normalizeEol(fs.readFileSync(destPath)))) {
        drift.push(`changed ${path.relative(repoRoot, destPath).replaceAll(path.sep, "/")}`);
      }
    } else {
      fs.mkdirSync(destRoot, { recursive: true });
      fs.writeFileSync(destPath, sourceBytes);
    }
  }
  rows.push({ ...pkg, key, names, origin });
}

const lines = [
  "# Rust 依赖许可清单（机器生成）",
  "",
  "> 由 `scripts/licenses/scan-rust-licenses.mjs` 通过 `cargo metadata --locked --filter-platform",
  `> ${TARGET}` + "` 枚举依赖包，许可文件从 Cargo registry 中对应包目录逐字复制到本目录，换行统一为 LF。",
  "> 包内没有许可文件的 crate 使用 `scripts/licenses/manual/rust/` 保存的上游/标准正文。",
  "",
  `- 依赖数：${packages.length}`,
  `- 已落文本：${rows.length} 个包的 ${rows.reduce((sum, row) => sum + row.names.length, 0)} 份许可文件`,
  "",
  "| crate@版本 | Cargo.toml license | 落盘许可文件 | 文本来源 | 源码仓库 |",
  "|---|---|---|---|---|",
];
for (const row of rows) {
  lines.push(
    `| \`${row.key}\` | ${row.license ?? "（未声明）"} | ${row.names.join(", ")} | ${row.origin} | ${row.repository ?? ""} |`,
  );
}
const renderedInventory = lines.join("\n") + "\n";

if (checkOnly) {
  const actualInventory = fs.existsSync(inventoryOut)
    ? fs.readFileSync(inventoryOut, "utf8").replace(/\r\n/g, "\n")
    : null;
  if (actualInventory !== renderedInventory) drift.push("changed notices/rust/INVENTORY.md");
  for (const key of missing) drift.push(`no license file found for ${key}`);
  if (drift.length > 0) {
    console.error("Rust license notices drifted from Cargo dependencies:");
    for (const item of drift) console.error(`  - ${item}`);
    console.error("Run `node scripts/licenses/scan-rust-licenses.mjs` to refresh notices/rust/.");
    process.exit(1);
  }
  console.log(`Rust license check passed (${rows.length} packages).`);
  process.exit(0);
}

fs.mkdirSync(noticesDir, { recursive: true });
fs.writeFileSync(inventoryOut, renderedInventory, "utf8");
console.log(`wrote Rust license notices for ${rows.length} packages`);
if (missing.length > 0) {
  console.error(`missing license files: ${missing.join(", ")}`);
  process.exit(1);
}
