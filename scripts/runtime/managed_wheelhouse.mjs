import { createHash } from "node:crypto";
import fs from "node:fs";
import path from "node:path";

export function computeStateFingerprint(runtimeManifest, wheelhouseManifest, schemaVersion) {
  const hash = createHash("sha256");
  hash.update(
    JSON.stringify({
      runtimeFingerprint: runtimeManifest.runtimeFingerprint,
      runtimePythonVersion: runtimeManifest.pythonVersion,
      wheelhouseFingerprint: wheelhouseManifest.fingerprint,
      buildDependencies: wheelhouseManifest.buildDependencies,
      runtimeDependencies: wheelhouseManifest.runtimeDependencies,
      devDependencies: wheelhouseManifest.devDependencies,
      schemaVersion,
    }),
  );
  return hash.digest("hex");
}

export function parseWheelFileName(fileName) {
  const stem = fileName.replace(/\.whl$/, "");
  const parts = stem.split("-");
  if (parts.length < 5) {
    return null;
  }
  // 标签尾部固定是 python-abi-platform，版本总在第二位；可选 build tag 位于版本与标签之间。
  const name = parts[0].toLowerCase().replaceAll("_", "-");
  return { name, version: parts[1] };
}

export function verifyLockCoverage(wheelhouseManifest, { gatewayRoot, ensureFile, fail }) {
  const lockPath = path.join(gatewayRoot, "requirements-lock.txt");
  ensureFile(lockPath, "Missing apps/gateway/requirements-lock.txt.");
  const pinned = new Set();
  for (const line of fs.readFileSync(lockPath, "utf8").split(/\r?\n/)) {
    const trimmed = line.trim();
    if (!trimmed || trimmed.startsWith("#")) {
      continue;
    }
    const match = /^([A-Za-z0-9_.-]+)==([^\s]+)(?:\s+--hash=sha256:[0-9a-f]{64})?$/.exec(trimmed);
    if (!match) {
      fail(`Malformed apps/gateway/requirements-lock.txt line: ${trimmed}`);
    }
    const key = `${match[1].toLowerCase().replaceAll("_", "-")}==${match[2]}`;
    if (key.startsWith("wheel==")) {
      continue;
    }
    pinned.add(key);
  }

  const available = new Set();
  for (const entry of wheelhouseManifest.files) {
    const parsed = parseWheelFileName(entry.file);
    if (parsed) {
      available.add(`${parsed.name}==${parsed.version}`);
    }
  }
  for (const dep of [
    ...wheelhouseManifest.runtimeDependencies,
    ...wheelhouseManifest.devDependencies,
    ...wheelhouseManifest.buildDependencies,
  ]) {
    const [name, version] = dep.split("==");
    if (name && version) {
      available.add(`${name.toLowerCase().replaceAll("_", "-")}==${version}`);
    }
  }

  const missing = [...pinned].filter((key) => !available.has(key));
  if (missing.length > 0) {
    fail(
      `Wheelhouse drift: ${missing.join(", ")} pinned in apps/gateway/requirements-lock.txt but not satisfiable from vendor/wheels/windows-x64. Run scripts/runtime/rebuild-wheelhouse.mjs.`,
    );
  }
}

function validateWheelhouseManifest(wheelhouseManifest, fail) {
  if (!wheelhouseManifest || wheelhouseManifest.schemaVersion !== 1) {
    fail("Wheelhouse manifest has an unsupported schemaVersion.");
  }
  if (wheelhouseManifest.platform !== "windows-x64") {
    fail(`Wheelhouse manifest platform must be windows-x64, got ${wheelhouseManifest.platform}.`);
  }
  if (!Array.isArray(wheelhouseManifest.files) || wheelhouseManifest.files.length === 0) {
    fail("Wheelhouse manifest is missing its files list.");
  }
  for (const depList of [
    wheelhouseManifest.runtimeDependencies,
    wheelhouseManifest.devDependencies,
    wheelhouseManifest.buildDependencies,
  ]) {
    if (!Array.isArray(depList) || depList.some((dep) => typeof dep !== "string" || !dep.includes("=="))) {
      fail("Wheelhouse manifest dependency lists must contain name==version strings.");
    }
  }
}

export function verifyWheelhouse(wheelhouseManifest, { wheelhouseDir, gatewayRoot, ensureFile, fail }) {
  validateWheelhouseManifest(wheelhouseManifest, fail);
  const listed = new Set();
  for (const entry of wheelhouseManifest.files) {
    if (!entry || typeof entry.file !== "string" || !/^[0-9a-f]{64}$/.test(entry.sha256 ?? "")) {
      fail("Wheelhouse manifest file entries must each carry file and sha256.");
    }
    const wheelPath = path.join(wheelhouseDir, entry.file);
    ensureFile(wheelPath, `Wheelhouse is incomplete; missing ${entry.file}.`);
    listed.add(entry.file);
    const actual = createHash("sha256").update(fs.readFileSync(wheelPath)).digest("hex");
    if (actual !== entry.sha256) {
      fail(
        `Wheelhouse integrity check failed for ${entry.file}: sha256 mismatch. Run scripts/runtime/rebuild-wheelhouse.mjs to restore.`,
      );
    }
  }
  const extra = fs.readdirSync(wheelhouseDir).filter((name) => name.endsWith(".whl") && !listed.has(name));
  if (extra.length > 0) {
    fail(
      `Wheelhouse contains unlisted wheel(s): ${extra.join(", ")}. Run scripts/runtime/rebuild-wheelhouse.mjs to restore.`,
    );
  }
  verifyLockCoverage(wheelhouseManifest, { gatewayRoot, ensureFile, fail });
}

export function verifyRuntime(runtimeManifest, { repoRoot, vendorPython, ensureFile, fail }) {
  if (!runtimeManifest || runtimeManifest.schemaVersion !== 1) {
    fail("Runtime manifest has an unsupported schemaVersion.");
  }
  if (runtimeManifest.platform !== "windows-x64") {
    fail(`Runtime manifest platform must be windows-x64, got ${runtimeManifest.platform}.`);
  }
  if (!/^\d+\.\d+\.\d+$/.test(String(runtimeManifest.pythonVersion ?? ""))) {
    fail("Runtime manifest is missing a valid pythonVersion.");
  }
  if (typeof runtimeManifest.runtimeFingerprint !== "string" || runtimeManifest.runtimeFingerprint.length === 0) {
    fail("Runtime manifest is missing runtimeFingerprint.");
  }
  if (!Array.isArray(runtimeManifest.requiredFiles) || runtimeManifest.requiredFiles.length === 0) {
    fail("Runtime manifest is missing requiredFiles.");
  }
  ensureFile(vendorPython, "Vendored Python runtime is missing vendor/python/windows-x64/tools/python.exe.");
  for (const relativePath of runtimeManifest.requiredFiles) {
    ensureFile(
      path.join(repoRoot, "vendor", "python", "windows-x64", relativePath),
      `Vendored Python runtime is missing ${relativePath}.`,
    );
  }
}
