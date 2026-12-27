// Rebuild vendor/wheels/windows-x64 from the single source of truth:
// apps/gateway/requirements-lock.txt
//
// 1. Download every pinned wheel (plus build dependencies) via pip.
// 2. Prune stale wheels no longer referenced by the lock.
// 3. Regenerate manifest.json with sha256 per file and a stable fingerprint.
//
// Requires network access for `pip download` (a one-off local operation).

import { createHash } from "node:crypto";
import fs from "node:fs";
import path from "node:path";
import { spawnSync } from "node:child_process";
import { fileURLToPath } from "node:url";

const __filename = fileURLToPath(import.meta.url);
const __dirname = path.dirname(__filename);
const repoRoot = path.resolve(__dirname, "../..");
const wheelhouseDir = path.join(repoRoot, "vendor", "wheels", "windows-x64");
const lockPath = path.join(repoRoot, "apps", "gateway", "requirements-lock.txt");
const manifestPath = path.join(wheelhouseDir, "manifest.json");

const BUILD_DEPENDENCIES = [
  "setuptools==84.2.1",
  "wheel==0.48.0",
  "hatchling==1.33.0",
  "editables==0.6",
  "packaging==26.4",
  "pathspec==1.1.1",
  "pluggy==1.7.0",
  "tomlkit==0.15.3",
  "trove-classifiers==2026.9.21.13",
];

function fail(message) {
  console.error(`[rebuild-wheelhouse] ${message}`);
  process.exit(1);
}

function runCapture(command, args) {
  const result = spawnSync(command, args, { stdio: ["ignore", "pipe", "pipe"], encoding: "utf8" });
  if (result.error) {
    return { ok: false, stdout: "", stderr: result.error.message };
  }
  return { ok: result.status === 0, stdout: result.stdout ?? "", stderr: result.stderr ?? "" };
}

// The vendored base interpreter ships without pip, and wheels must be cp312 (matching the
// interpreter vendored under vendor/python/windows-x64). Prefer an interpreter that has pip
// AND reports a 3.12 version.
function findPipPython() {
  const candidates = [
    process.env.PROPHEX_PYTHON,
    path.join(repoRoot, ".runtime", "python", "windows-x64", "venv", "Scripts", "python.exe"),
    "py",
  ].filter(Boolean);
  for (const candidate of candidates) {
    const check = runCapture(candidate, ["-m", "pip", "--version"]);
    if (!check.ok) {
      continue;
    }
    const version = runCapture(candidate, ["--version"]);
    if (!/^Python 3\.12\./m.test(version.stdout)) {
      console.log(`[rebuild-wheelhouse] Skipping ${candidate} (${version.stdout.trim().split("\n")[0] || "unknown"})`);
      continue;
    }
    console.log(`[rebuild-wheelhouse] Using pip from ${candidate}`);
    return candidate;
  }
  fail("No Python 3.12 with pip found. Set PROPHEX_PYTHON to a 3.12 interpreter that has pip.");
}

// Parse the lock file, grouping entries by their comment section.
// The `# Dev` section maps to devDependencies; `# Build` and `wheel` are owned
// by BUILD_DEPENDENCIES and skipped here (a gate asserts the two agree);
// every other section maps to runtimeDependencies.
function parseLock() {
  const raw = fs.readFileSync(lockPath, "utf8");
  const entries = [];
  let section = "runtime";
  for (const line of raw.split(/\r?\n/)) {
    const trimmed = line.trim();
    if (!trimmed || trimmed.startsWith("#")) {
      if (/^#\s*Dev/i.test(trimmed)) {
        section = "dev";
      } else if (/^#\s*Build/i.test(trimmed)) {
        section = "build";
      } else if (/^#/.test(trimmed)) {
        section = "runtime";
      }
      continue;
    }
    const match = /^([A-Za-z0-9_.-]+)==([^\s]+)\s+--hash=sha256:([0-9a-f]{64})$/.exec(trimmed);
    if (!match) {
      fail(`Unsupported lock line (expected name==version --hash=sha256:<64 hex>): ${trimmed}`);
    }
    entries.push({
      name: match[1].toLowerCase().replaceAll("_", "-"),
      version: match[2],
      hash: match[3],
      dev: section === "dev",
      build: section === "build",
    });
  }
  return entries;
}

// Wheel filename -> { name, version }. Names normalize "_" to "-" and lowercase,
// matching PEP 503 normalization used by the lock file.
function parseWheelFileName(fileName) {
  const stem = fileName.replace(/\.whl$/, "");
  const parts = stem.split("-");
  if (parts.length < 5) {
    return null; // not a standard wheel filename (e.g. manifest.json itself)
  }
  return { name: parts[0].toLowerCase().replaceAll("_", "-"), version: parts[1] };
}

function sha256File(filePath) {
  const hash = createHash("sha256");
  hash.update(fs.readFileSync(filePath));
  return hash.digest("hex");
}

function downloadWheels(python, entries) {
  const args = [
    "-m",
    "pip",
    "download",
    "--only-binary=:all:",
    "--require-hashes",
    "--index-url",
    process.env.PROPHEX_PIP_INDEX_URL || "https://pypi.org/simple",
    "--dest",
    wheelhouseDir,
    "-r",
    lockPath,
  ];
  console.log(`[rebuild-wheelhouse] Downloading ${entries.length} hashed packages from requirements-lock.txt...`);
  const result = spawnSync(python, args, { stdio: "inherit" });
  if (result.error) {
    fail(`pip download failed to start: ${result.error.message}`);
  }
  if (typeof result.status === "number" && result.status !== 0) {
    process.exit(result.status);
  }
}

function pruneStaleWheels(expected) {
  const wheelFiles = fs
    .readdirSync(wheelhouseDir)
    .filter((f) => f.endsWith(".whl"))
    .sort();
  let pruned = 0;
  for (const fileName of wheelFiles) {
    const parsed = parseWheelFileName(fileName);
    if (!parsed) {
      continue;
    }
    const key = `${parsed.name}==${parsed.version}`;
    if (!expected.has(key)) {
      fs.unlinkSync(path.join(wheelhouseDir, fileName));
      console.log(`[rebuild-wheelhouse] Pruned stale ${fileName}`);
      pruned += 1;
    }
  }
  console.log(`[rebuild-wheelhouse] Pruned ${pruned} stale wheels.`);
}

// The manifest must record **the interpreter that actually produced these wheels**, not a
// hand-copied constant: after the vendored CPython is upgraded, a copied number would keep
// claiming 3.12.13 for cp313-built files. `findPipPython`'s cp312 test stays (that one is a
// compatibility requirement, a different fact).
function pythonVersionOf(python) {
  const probe = runCapture(python, ["-c", "import platform; print(platform.python_version())"]);
  const version = probe.ok
    ? String(probe.stdout ?? "")
        .trim()
        .split("\n")
        .pop()
    : "";
  if (!/^\d+\.\d+\.\d+$/.test(version)) {
    fail(`Cannot read the Python version from ${python}; the manifest records what built the wheels.`);
  }
  return version;
}

function verifyLockHashes(entries) {
  const wheels = new Map();
  for (const fileName of fs.readdirSync(wheelhouseDir).filter((f) => f.endsWith(".whl"))) {
    const parsed = parseWheelFileName(fileName);
    if (parsed) {
      wheels.set(`${parsed.name}==${parsed.version}`, fileName);
    }
  }
  for (const entry of entries) {
    const key = `${entry.name}==${entry.version}`;
    const fileName = wheels.get(key);
    if (!fileName) {
      fail(`Locked wheel missing from wheelhouse: ${key}`);
    }
    const actual = sha256File(path.join(wheelhouseDir, fileName));
    if (actual !== entry.hash) {
      fail(`Locked wheel hash mismatch for ${key}: expected ${entry.hash}, got ${actual} (${fileName}).`);
    }
  }
}

function rebuildManifest(requirements, python) {
  const runtime = [];
  const dev = [];
  for (const req of requirements) {
    if (req.build) {
      continue;
    }
    const pinned = `${req.name.replaceAll("_", "-")}==${req.version}`;
    (req.dev ? dev : runtime).push(pinned);
  }

  const files = fs
    .readdirSync(wheelhouseDir)
    .filter((f) => f.endsWith(".whl"))
    .sort()
    .map((fileName) => ({ file: fileName, sha256: sha256File(path.join(wheelhouseDir, fileName)) }));

  const fingerprint = createHash("sha256")
    .update(
      JSON.stringify({
        buildDependencies: BUILD_DEPENDENCIES,
        runtimeDependencies: runtime,
        devDependencies: dev,
        files,
      }),
    )
    .digest("hex");

  const manifest = {
    schemaVersion: 1,
    platform: "windows-x64",
    pythonVersion: pythonVersionOf(python),
    fingerprint,
    buildDependencies: BUILD_DEPENDENCIES,
    runtimeDependencies: runtime,
    devDependencies: dev,
    files,
  };
  fs.writeFileSync(manifestPath, `${JSON.stringify(manifest, null, 2)}\n`, "utf8");
  console.log(
    `[rebuild-wheelhouse] Wrote ${manifestPath} (${files.length} wheels, ${runtime.length} runtime, ${dev.length} dev).`,
  );
  return manifest;
}

function main() {
  if (!fs.existsSync(lockPath)) {
    fail(`Missing lock file ${lockPath}`);
  }
  fs.mkdirSync(wheelhouseDir, { recursive: true });

  const requirements = parseLock();
  const expected = new Set(requirements.map((r) => `${r.name}==${r.version}`));
  const existingKeys = new Set(
    fs
      .readdirSync(wheelhouseDir)
      .filter((f) => f.endsWith(".whl"))
      .map((f) => parseWheelFileName(f))
      .filter(Boolean)
      .map((p) => `${p.name}==${p.version}`),
  );
  const missingCount = [...expected].filter((key) => !existingKeys.has(key)).length;
  const python = findPipPython();
  if (missingCount > 0) {
    downloadWheels(python, requirements);
  } else {
    console.log(`[rebuild-wheelhouse] All ${expected.size} pinned wheels already present locally; skipping download.`);
  }
  pruneStaleWheels(expected);
  verifyLockHashes(requirements);
  rebuildManifest(requirements, python);
  console.log("[rebuild-wheelhouse] Done.");
}

main();
