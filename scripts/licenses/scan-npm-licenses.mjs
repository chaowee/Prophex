import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";

// npm 依赖许可扫描与落文本（用户决定）：
// 运行时闭包 + 全部直接依赖的包内许可文件逐字复制进 notices/npm/<包名>/，
// 全量清单（含只进清单、不落文本的 dev 传递依赖）写到 notices/npm/INVENTORY.md。
// 只读依赖树、写 notices/；不动 node_modules。
const repoRoot = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "../..");
const store = path.join(repoRoot, "node_modules", ".pnpm");
const noticesNpm = path.join(repoRoot, "notices", "npm");
const inventoryOut = path.join(noticesNpm, "INVENTORY.md");
// 这两个包的许可文本由 notices/ 顶层承载（设置页 ?raw 指向它们），这里不复制第二份。
const alreadyAtTopLevel = new Set(["klinecharts", "class-variance-authority"]);
// 唯一一个包内不带许可文件、由上游仓库补拉全文的包；其余缺许可文本一律视为缺失。
const MANUAL_TEXT_PACKAGES = new Set(["react-remove-scroll-bar"]);
const compareText = (left, right) => (left < right ? -1 : left > right ? 1 : 0);

const licenseFileRe = /^(license|licence|copying|notice|authors|copyright)/i;

function readPkg(pkgDir) {
  const pjPath = path.join(pkgDir, "package.json");
  if (!fs.existsSync(pjPath)) return null;
  let pj;
  try {
    pj = JSON.parse(fs.readFileSync(pjPath, "utf8"));
  } catch {
    return null;
  }
  const licenseFiles = [];
  for (const e of fs.readdirSync(pkgDir, { withFileTypes: true })) {
    if (e.isFile() && licenseFileRe.test(e.name)) licenseFiles.push(e.name);
  }
  return {
    name: pj.name,
    version: pj.version,
    license: pj.license ?? null,
    dir: pkgDir,
    licenseFiles,
    deps: pj.dependencies ?? {},
  };
}

const pkgs = new Map(); // name@version -> pkg（peer 变体去重；同版本内容相同）
for (const group of fs.readdirSync(store)) {
  if (group === "node_modules" || group.startsWith(".")) continue;
  const nm = path.join(store, group, "node_modules");
  if (!fs.existsSync(nm)) continue;
  for (const entry of fs.readdirSync(nm, { withFileTypes: true })) {
    if (!entry.isDirectory()) continue;
    const candidates = [];
    if (entry.name.startsWith("@")) {
      for (const inner of fs.readdirSync(path.join(nm, entry.name), { withFileTypes: true })) {
        if (inner.isDirectory()) candidates.push(path.join(nm, entry.name, inner.name));
      }
    } else {
      candidates.push(path.join(nm, entry.name));
    }
    for (const pkgDir of candidates) {
      const pkg = readPkg(pkgDir);
      if (pkg && pkg.name && !pkgs.has(pkg.name + "@" + pkg.version)) {
        pkgs.set(pkg.name + "@" + pkg.version, pkg);
      }
    }
  }
}

const rootPkg = JSON.parse(fs.readFileSync(path.join(repoRoot, "package.json"), "utf8"));
const web = JSON.parse(fs.readFileSync(path.join(repoRoot, "apps/web/package.json"), "utf8"));
const runtimeRoots = [...new Set([...Object.keys(rootPkg.dependencies ?? {}), ...Object.keys(web.dependencies ?? {})])];
const devRoots = [
  ...new Set([...Object.keys(rootPkg.devDependencies ?? {}), ...Object.keys(web.devDependencies ?? {})]),
];
const byName = new Map();
for (const p of pkgs.values()) {
  if (!byName.has(p.name)) byName.set(p.name, []);
  byName.get(p.name).push(p);
}
for (const list of byName.values()) {
  list.sort((a, b) => compareText(a.version, b.version));
}
function pickFromSiblingStore(parentDir, depName) {
  const nodeModulesDir = parentDir
    ? parentDir.includes(`${path.sep}@`)
      ? path.dirname(path.dirname(parentDir))
      : path.dirname(parentDir)
    : null;
  if (nodeModulesDir) {
    const candidateDir = path.join(nodeModulesDir, ...depName.split("/"));
    const resolved = readPkg(candidateDir);
    if (resolved && resolved.name === depName) {
      return pkgs.get(`${resolved.name}@${resolved.version}`) ?? resolved;
    }
  }
  const list = byName.get(depName);
  return list && list.length > 0 ? list[0] : null;
}

const closure = new Set();
const closurePkgs = [];
const queue = runtimeRoots.map((name) => ({ name, parentDir: null }));
while (queue.length > 0) {
  const { name, parentDir } = queue.shift();
  const pkg = pickFromSiblingStore(parentDir, name);
  if (!pkg) continue;
  const key = pkg.name + "@" + pkg.version;
  if (closure.has(key)) continue;
  closure.add(key);
  closurePkgs.push(pkg);
  for (const dep of Object.keys(pkg.deps)) queue.push({ name: dep, parentDir: pkg.dir });
}

// 落文本范围 = 运行时闭包 ∪ 直接依赖（runtime 与 dev 都算），按 name@version 去重
const selectedMap = new Map();
for (const pkg of closurePkgs) selectedMap.set(pkg.name + "@" + pkg.version, pkg);
for (const name of [...runtimeRoots, ...devRoots]) {
  const pkg = pickFromSiblingStore(null, name);
  if (!pkg) {
    console.error("NOT FOUND in store:", name);
    continue;
  }
  const key = pkg.name + "@" + pkg.version;
  if (!selectedMap.has(key)) selectedMap.set(key, pkg);
}
const selected = [...selectedMap.values()].sort((a, b) => compareText(a.name, b.name));

const checkOnly = process.argv.includes("--check");

// 包内许可文件可能是 CRLF，而本仓 .gitattributes 把文本统一存为 LF。
// 比较与落盘前只把 CRLF 归一成 LF，其余字节原样保留，保证 Windows 工作区与 CI 检出结论一致。
function normalizeEol(buffer) {
  const bytes = [];
  for (let i = 0; i < buffer.length; i += 1) {
    if (buffer[i] === 0x0d && buffer[i + 1] === 0x0a) continue;
    bytes.push(buffer[i]);
  }
  return Buffer.from(bytes);
}

const copied = [];
const skippedExisting = [];
const missingText = [];
const driftedFiles = [];
for (const pkg of selected) {
  if (alreadyAtTopLevel.has(pkg.name)) {
    skippedExisting.push(pkg);
    continue;
  }
  const destDir = path.join(noticesNpm, ...pkg.name.split("/"));
  if (pkg.licenseFiles.length === 0) {
    const hasManualText =
      MANUAL_TEXT_PACKAGES.has(pkg.name) &&
      fs.existsSync(destDir) &&
      fs
        .readdirSync(destDir, { withFileTypes: true })
        .some(
          (entry) =>
            entry.isFile() && licenseFileRe.test(entry.name) && fs.statSync(path.join(destDir, entry.name)).size > 0,
        );
    if (!hasManualText) {
      missingText.push(pkg);
    }
    continue;
  }
  if (!checkOnly) {
    fs.mkdirSync(destDir, { recursive: true });
  }
  for (const f of pkg.licenseFiles) {
    const srcPath = path.join(pkg.dir, f);
    const destPath = path.join(destDir, f);
    if (checkOnly) {
      if (!fs.existsSync(destPath)) {
        driftedFiles.push(`missing ${path.relative(repoRoot, destPath).replaceAll(path.sep, "/")}`);
      } else if (!normalizeEol(fs.readFileSync(srcPath)).equals(normalizeEol(fs.readFileSync(destPath)))) {
        driftedFiles.push(`changed ${path.relative(repoRoot, destPath).replaceAll(path.sep, "/")}`);
      }
    } else {
      fs.writeFileSync(destPath, normalizeEol(fs.readFileSync(srcPath)));
    }
  }
  copied.push(pkg);
}

// 全量清单：逐包 name@version + license 字段（字段是自由文本，原样照抄）
const all = [...pkgs.values()].sort((a, b) => compareText(a.name, b.name) || compareText(a.version, b.version));
const lines = [
  "# npm 依赖全量清单（机器生成）",
  "",
  "> 由 `scripts/licenses/scan-npm-licenses.mjs` 从本仓实际安装树 `node_modules/.pnpm/` 枚举生成。",
  "> 每行写的是**安装树里那个包自己的 `package.json`** 的 `name` / `version` / `license` 字段，不是推断。",
  '> `license` 字段是自由文本，不保证是 SPDX 表达式；"包内无许可文件"的那几行里，',
  "> `react-remove-scroll-bar` 的文本是上游补拉的（见 `THIRD_PARTY_NOTICES.md`）。",
  "",
  "- 安装总数（去重后 name@version）：" + all.length,
  "- 运行时闭包（从 `apps/web/package.json` 的 dependencies 出发沿 `dependencies` 边遍历）：" + closure.size,
  "- 直接依赖（dependencies + devDependencies）：" + (runtimeRoots.length + devRoots.length),
  "- 落文本范围：运行时闭包 + 全部直接依赖；包内许可文件已逐字复制到本目录对应子目录。",
  "- dev 传递依赖只进本清单、不落文本：它们是构建/测试工具链，不随任何分发出仓。",
  "",
  "| 包@版本 | license 字段 | 在运行时闭包 | 是直接依赖 | 许可文件（包内） |",
  "|---|---|---|---|---|",
];
for (const p of all) {
  lines.push(
    "| " +
      p.name +
      "@" +
      p.version +
      " | " +
      String(p.license).replace(/\|/g, "\\|") +
      " | " +
      (closure.has(p.name + "@" + p.version) ? "是" : "") +
      " | " +
      (runtimeRoots.includes(p.name) || devRoots.includes(p.name) ? "是" : "") +
      " | " +
      (p.licenseFiles.join(", ") || "（包内无许可文件）") +
      " |",
  );
}
const renderedInventory = lines.join("\n") + "\n";
if (checkOnly) {
  const actualInventory = fs.existsSync(inventoryOut)
    ? fs.readFileSync(inventoryOut, "utf8").replace(/\r\n/g, "\n")
    : null;
  if (actualInventory !== renderedInventory) {
    driftedFiles.push("changed notices/npm/INVENTORY.md");
  }
  if (driftedFiles.length > 0 || missingText.length > 0) {
    console.error("npm license notices drifted from installed dependencies:");
    for (const item of driftedFiles) console.error(`  - ${item}`);
    for (const pkg of missingText) {
      console.error(`  - missing license text for ${pkg.name}@${pkg.version}`);
    }
    console.error("Run `node scripts/licenses/scan-npm-licenses.mjs` to refresh notices/npm/.");
    process.exit(1);
  }
  console.log(`npm license check passed (${all.length} packages, ${copied.length} notice directories verified).`);
  process.exit(0);
}
fs.writeFileSync(inventoryOut, renderedInventory, "utf8");

console.log("installed packages:", all.length);
console.log("runtime closure:", closure.size);
console.log("direct dependencies:", runtimeRoots.length + devRoots.length);
console.log("selected (closure + direct):", selected.length);
console.log("dev transitive:", all.length - closure.size - devRoots.length);
console.log("copied:", copied.length);
console.log("skipped (already at notices/ top level):", skippedExisting.map((p) => p.name).join(", "));
console.log(
  "missing text (needs upstream fetch):",
  missingText.map((p) => p.name + "@" + p.version).join(", ") || "none",
);
