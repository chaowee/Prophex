// 依赖声明一致性门禁。
//
// 存在的理由：`apps/gateway/pyproject.toml` 与 `apps/gateway/requirements-lock.txt`
// 是两条独立的真相源，而一次 `pip install --no-build-isolation -r <lock> -e .`
// 会同时消费它们。若有人往 pyproject 加了依赖却忘了写进 lock：
//   - 按 lock 从 PyPI 装的那条路会拿到一个**未固定**的版本（pip 不报错）；
//   - 本地受管运行时用 wheelhouse 离线安装，会**不装**该依赖，直到 import 时才炸。
// 两条路径行为相反，只有这条对账能在装包前发现失配。
//
// 同时也校验构建后端：lock 的 `# Build` 段必须与 rebuild-wheelhouse.mjs 的
// BUILD_DEPENDENCIES 完全一致，否则 wheelhouse 构建与按 lock 安装会各用一套后端版本。
import { spawnSync } from "node:child_process";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { fileURLToPath } from "node:url";

const repoRoot = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "../..");
const gatewayDir = path.join(repoRoot, "apps", "gateway");
const pyprojectPath = path.join(gatewayDir, "pyproject.toml");
const lockPath = path.join(gatewayDir, "requirements-lock.txt");
const rebuildScriptPath = path.join(repoRoot, "scripts", "runtime", "rebuild-wheelhouse.mjs");
const cargoManifestPath = path.join(repoRoot, "apps", "desktop", "src-tauri", "Cargo.toml");
const cargoLockPath = path.join(repoRoot, "apps", "desktop", "src-tauri", "Cargo.lock");

// 名称按 PEP 503 归一化，与 rebuild-wheelhouse.mjs 的 parseLock 保持一致。
function normalize(name) {
  return name.trim().toLowerCase().replaceAll("_", "-");
}

function parseLock(lockText) {
  const entries = [];
  let section = "runtime";
  for (const line of lockText.split(/\r?\n/)) {
    const trimmed = line.trim();
    if (!trimmed || trimmed.startsWith("#")) {
      if (/^#\s*Dev/i.test(trimmed)) section = "dev";
      else if (/^#\s*Build/i.test(trimmed)) section = "build";
      else if (/^#/.test(trimmed)) section = "runtime";
      continue;
    }
    const match = /^([A-Za-z0-9_.-]+)==([^\s]+)\s+--hash=sha256:([0-9a-f]{64})$/.exec(trimmed);
    if (!match) {
      throw new Error(`Malformed lock line (expected name==version --hash=sha256:<64 hex>): ${trimmed}`);
    }
    entries.push({ name: normalize(match[1]), version: match[2], hash: match[3], section });
  }
  return entries;
}

// 取 [project] 的 dependencies 与 [project.optional-dependencies] 各组的依赖名。
//
// **解析不了的必须报错，不能跳过**：这一段的产物就是"逐条去 lock 里查有没有钉"，
// 一条被静默跳过的声明等于这道门禁对它永久失明——而 PEP 508 的写法（`uvicorn[standard]>=0.30`、
// `foo>=1; python_version < "3.12"`）恰好是最容易被顺手加上的那种。今天 pyproject 里九条全都匹配，
// 所以这里不是修一个正在发生的漏，是把"以后悄悄不查了"这条路堵掉。
//
// 严格只作用于**依赖数组内部**：`[project]` 里还有 `classifiers = ["Topic :: …"]` 这类同样以引号开头
// 的行，它们不是依赖，拿依赖图案去要求它们会把门禁自己判死（本函数的第一版就死在这上面）。
function parsePyprojectDependencies(pyprojectText) {
  const declared = [];
  const unparsed = [];
  let section = null; // "project" | "optional"
  let inDepsArray = false;
  for (const line of pyprojectText.split(/\r?\n/)) {
    const trimmed = line.trim();
    if (/^\[project\]$/.test(trimmed)) {
      section = "project";
      inDepsArray = false;
      continue;
    }
    if (/^\[project\.optional-dependencies\]$/.test(trimmed)) {
      section = "optional";
      inDepsArray = false;
      continue;
    }
    if (/^\[.+\]$/.test(trimmed)) {
      section = null;
      inDepsArray = false;
      continue;
    }
    if (section === null) continue;

    const arrayStart = /^([A-Za-z0-9_.-]+)\s*=\s*\[$/.exec(trimmed);
    if (arrayStart) {
      // [project] 里只有 `dependencies` 是依赖；optional 组里每个键都是一组依赖。
      inDepsArray = section === "optional" || arrayStart[1] === "dependencies";
      continue;
    }
    if (inDepsArray && trimmed === "]") {
      inDepsArray = false;
      continue;
    }
    if (!inDepsArray) continue;

    if (/^[A-Za-z0-9_.-]+\s*=\s*\[[^\]]+\]/.test(trimmed)) {
      unparsed.push(`${trimmed}  ← 单行依赖数组；本门禁按"一行一条"读，请展开或改这里`);
      continue;
    }
    const match = /^"([A-Za-z0-9_.-]+)\s*(?:[<>=!~;].*)?",?$/.exec(trimmed);
    if (match) {
      declared.push(match[1]);
    } else {
      unparsed.push(trimmed);
    }
  }
  if (unparsed.length > 0) {
    throw new Error(
      `apps/gateway/pyproject.toml has dependency lines this gate cannot parse, so they would never be ` +
        `checked against requirements-lock.txt:\n- ${unparsed.join("\n- ")}\n` +
        `Extend parsePyprojectDependencies to cover that PEP 508 form deliberately (a skipped declaration ` +
        `means the pin check is silently off for it).`,
    );
  }
  return declared;
}

function parseBuildDependencies(scriptText) {
  const match = /const BUILD_DEPENDENCIES = \[([^\]]*)\];/.exec(scriptText);
  if (!match) {
    throw new Error("Could not find BUILD_DEPENDENCIES in scripts/runtime/rebuild-wheelhouse.mjs");
  }
  return match[1]
    .split(",")
    .map((entry) => entry.trim().replace(/^"|"$/g, ""))
    .filter(Boolean);
}

const lockEntries = parseLock(fs.readFileSync(lockPath, "utf8"));
const lockNames = new Set(lockEntries.map((entry) => entry.name));
const declared = parsePyprojectDependencies(fs.readFileSync(pyprojectPath, "utf8"));

const problems = [];

for (const name of declared) {
  if (!lockNames.has(normalize(name))) {
    problems.push(
      `apps/gateway/pyproject.toml declares "${name}" but apps/gateway/requirements-lock.txt does not pin it — ` +
        `a PyPI install would resolve an unpinned version while the offline wheelhouse would skip it entirely.`,
    );
  }
}

const buildFromLock = lockEntries
  .filter((entry) => entry.section === "build")
  .map((entry) => `${entry.name}==${entry.version}`);
const buildFromScript = parseBuildDependencies(fs.readFileSync(rebuildScriptPath, "utf8")).map((entry) => {
  const [name, version] = entry.split("==");
  return `${normalize(name)}==${version}`;
});

if (buildFromLock.length === 0) {
  problems.push(
    "apps/gateway/requirements-lock.txt has no `# Build` section (the build backend must be pinned there).",
  );
} else if (buildFromLock.join(",") !== buildFromScript.join(",")) {
  problems.push(
    `Build backend mismatch:\n    lock  # Build      : ${buildFromLock.join(", ")}\n` +
      `    rebuild-wheelhouse : ${buildFromScript.join(", ")}\n` +
      `    These two must agree; installs follow the lock, the wheelhouse is built from the script.`,
  );
}

function findCargo() {
  const candidates = [
    process.env.CARGO,
    process.platform === "win32" ? path.join(os.homedir(), ".cargo", "bin", "cargo.exe") : null,
    "cargo",
  ].filter(Boolean);
  for (const candidate of candidates) {
    const probe = spawnSync(candidate, ["--version"], { stdio: "ignore" });
    if (probe.status === 0) return candidate;
  }
  return null;
}

if (!fs.existsSync(cargoLockPath)) {
  problems.push(
    "apps/desktop/src-tauri/Cargo.lock is missing — the desktop executable would be built from " +
      "unpinned Cargo.toml ranges instead of a committed lockfile.",
  );
} else {
  const cargo = findCargo();
  if (!cargo) {
    problems.push("Cargo is unavailable, so the desktop Cargo.lock cannot be verified against Cargo.toml.");
  } else {
    const metadata = spawnSync(
      cargo,
      ["metadata", "--manifest-path", cargoManifestPath, "--locked", "--no-deps", "--format-version", "1"],
      { encoding: "utf8" },
    );
    if (metadata.status !== 0) {
      problems.push(
        `apps/desktop/src-tauri/Cargo.lock is out of sync with Cargo.toml:\n` +
          `${(metadata.stderr || metadata.stdout || "").trim()}`,
      );
    }
  }
}

if (problems.length > 0) {
  throw new Error(`Dependency consistency check failed:\n- ${problems.join("\n- ")}`);
}
