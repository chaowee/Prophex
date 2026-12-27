// Python wheel 依赖许可清点：从 vendor/wheels/windows-x64 读取每个 wheel 的 METADATA 与许可文件，
// 逐字复制到 notices/python/<包名>/ 并生成 INVENTORY.md。--check 只校验、不写盘。
import { spawnSync } from "node:child_process";
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";

const repoRoot = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "../..");
const lockPath = path.join(repoRoot, "apps", "gateway", "requirements-lock.txt");
const wheelsDir = path.join(repoRoot, "vendor", "wheels", "windows-x64");
const noticesDir = path.join(repoRoot, "notices", "python");
const inventoryOut = path.join(noticesDir, "INVENTORY.md");
const checkOnly = process.argv.includes("--check");

function tarBinary() {
  const systemRoot = process.env.SystemRoot ?? process.env.windir ?? "C:\\Windows";
  const candidates = process.platform === "win32" ? [path.join(systemRoot, "System32", "tar.exe"), "tar.exe"] : ["tar"];
  for (const candidate of candidates) {
    if (spawnSync(candidate, ["--version"], { stdio: "ignore" }).status === 0) return candidate;
  }
  throw new Error("No tar executable found for reading wheel archives.");
}

const tar = tarBinary();

function listZip(zipPath) {
  const result = spawnSync(tar, ["-tf", zipPath], { encoding: "utf8", maxBuffer: 64 * 1024 * 1024 });
  if (result.status !== 0) {
    throw new Error(`Cannot list ${path.basename(zipPath)}: ${result.stderr}`);
  }
  return result.stdout
    .split(/\r?\n/)
    .map((line) => line.trim())
    .filter(Boolean);
}

function readZipEntry(zipPath, entry) {
  const result = spawnSync(tar, ["-xOf", zipPath, entry], {
    encoding: "buffer",
    maxBuffer: 64 * 1024 * 1024,
  });
  if (result.status !== 0) {
    throw new Error(`Cannot read ${entry} from ${path.basename(zipPath)}: ${result.stderr}`);
  }
  return result.stdout;
}

function normalizeEol(buffer) {
  const bytes = [];
  for (let i = 0; i < buffer.length; i += 1) {
    if (buffer[i] === 0x0d && buffer[i + 1] === 0x0a) continue;
    bytes.push(buffer[i]);
  }
  return Buffer.from(bytes);
}

function normalizeName(name) {
  return name.toLowerCase().replaceAll("_", "-");
}

function parseLock() {
  const entries = [];
  for (const line of fs.readFileSync(lockPath, "utf8").split(/\r?\n/)) {
    const trimmed = line.trim();
    if (!trimmed || trimmed.startsWith("#")) continue;
    const match = /^([A-Za-z0-9_.-]+)==([^\s]+)\s+--hash=sha256:([0-9a-f]{64})$/.exec(trimmed);
    if (!match) throw new Error(`Malformed requirements-lock line: ${trimmed}`);
    entries.push({
      name: normalizeName(match[1]),
      version: match[2],
      hash: match[3],
    });
  }
  return entries;
}

function isLicenseEntry(entry) {
  const base = entry.split("/").at(-1) ?? "";
  if (/\.dist-info\/licenses\//i.test(entry)) return true;
  return /^(licen[cs]e|copying|notice|authors|copyright)/i.test(base);
}

function parseMetadata(text) {
  const headers = new Map();
  const classifiers = [];
  for (const line of text.split(/\r?\n/)) {
    if (!line.trim()) break;
    const match = /^([A-Za-z0-9-]+):\s*(.*)$/.exec(line);
    if (!match) continue;
    if (match[1].toLowerCase() === "classifier") {
      classifiers.push(match[2]);
    } else if (!headers.has(match[1])) {
      headers.set(match[1], match[2]);
    }
  }
  const expression = headers.get("License-Expression");
  const license = headers.get("License");
  const licenseClassifiers = classifiers.filter((value) => value.toLowerCase().startsWith("license ::"));
  const summary = [
    expression ? `License-Expression: ${expression}` : null,
    license ? `License: ${license}` : null,
    licenseClassifiers.length > 0 ? `Classifier: ${licenseClassifiers.join("; ")}` : null,
  ]
    .filter(Boolean)
    .join(" | ");
  return { summary: summary || "（METADATA 未声明）" };
}

function wheelPathFor(entry) {
  const candidates = fs.readdirSync(wheelsDir).filter((file) => file.endsWith(".whl"));
  const parsed = candidates
    .map((file) => {
      const parts = file.replace(/\.whl$/, "").split("-");
      if (parts.length < 5) return null;
      return { file, name: normalizeName(parts[0]), version: parts[1] };
    })
    .filter(Boolean);
  const found = parsed.find((item) => item.name === entry.name && item.version === entry.version);
  if (!found) {
    throw new Error(`Missing wheel for ${entry.name}==${entry.version}`);
  }
  return path.join(wheelsDir, found.file);
}

const lockEntries = parseLock();
const rows = [];
const drift = [];
const missing = [];

for (const entry of lockEntries) {
  const zipPath = wheelPathFor(entry);
  const entries = listZip(zipPath);
  const metadataEntry = entries.find((name) => /\.dist-info\/METADATA$/.test(name));
  if (!metadataEntry) throw new Error(`Missing METADATA in ${path.basename(zipPath)}`);
  const metadata = parseMetadata(readZipEntry(zipPath, metadataEntry).toString("utf8"));
  const licenseEntries = entries.filter(isLicenseEntry).sort();
  if (licenseEntries.length === 0) {
    missing.push(`${entry.name}==${entry.version}`);
    continue;
  }
  const destRoot = path.join(noticesDir, entry.name);
  for (const licenseEntry of licenseEntries) {
    const destPath = path.join(destRoot, ...licenseEntry.split("/"));
    const sourceBytes = normalizeEol(readZipEntry(zipPath, licenseEntry));
    if (checkOnly) {
      if (!fs.existsSync(destPath)) {
        drift.push(`missing ${path.relative(repoRoot, destPath).replaceAll(path.sep, "/")}`);
      } else if (!sourceBytes.equals(normalizeEol(fs.readFileSync(destPath)))) {
        drift.push(`changed ${path.relative(repoRoot, destPath).replaceAll(path.sep, "/")}`);
      }
    } else {
      fs.mkdirSync(path.dirname(destPath), { recursive: true });
      fs.writeFileSync(destPath, sourceBytes);
    }
  }
  rows.push({ ...entry, metadata: metadata.summary, licenseEntries });
}

const lines = [
  "# Python wheel 依赖许可清单（机器生成）",
  "",
  "> 由 `scripts/licenses/scan-python-licenses.mjs` 从 `vendor/wheels/windows-x64/` 的 wheel 与",
  "> `apps/gateway/requirements-lock.txt` 生成。许可文件按 wheel 内原路径逐字复制到本目录，换行统一为 LF。",
  "",
  `- 依赖数：${lockEntries.length}`,
  `- 已落文本：${rows.length} 个包的 ${rows.reduce((sum, row) => sum + row.licenseEntries.length, 0)} 份许可文件`,
  "",
  "| 包@版本 | METADATA 许可声明 | 落盘许可文件数 |",
  "|---|---|---|",
];
for (const row of rows) {
  lines.push(`| \`${row.name}==${row.version}\` | ${row.metadata} | ${row.licenseEntries.length} |`);
}
const renderedInventory = lines.join("\n") + "\n";

if (checkOnly) {
  const actualInventory = fs.existsSync(inventoryOut)
    ? fs.readFileSync(inventoryOut, "utf8").replace(/\r\n/g, "\n")
    : null;
  if (actualInventory !== renderedInventory) drift.push("changed notices/python/INVENTORY.md");
  if (missing.length > 0) {
    for (const item of missing) drift.push(`no license file for ${item}`);
  }
  if (drift.length > 0) {
    console.error("Python license notices drifted from wheelhouse:");
    for (const item of drift) console.error(`  - ${item}`);
    console.error("Run `node scripts/licenses/scan-python-licenses.mjs` to refresh notices/python/.");
    process.exit(1);
  }
  console.log(`Python license check passed (${rows.length} packages).`);
  process.exit(0);
}

fs.mkdirSync(noticesDir, { recursive: true });
fs.writeFileSync(inventoryOut, renderedInventory, "utf8");
console.log(`wrote python license notices for ${rows.length} packages`);
if (missing.length > 0) {
  console.error(`missing license files: ${missing.join(", ")}`);
  process.exit(1);
}
