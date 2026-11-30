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
  const version = parts[parts.length - 4];
  const name = parts
    .slice(0, parts.length - 4)
    .join("-")
    .toLowerCase()
    .replaceAll("_", "-");
  return { name, version };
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
    const match = /^([A-Za-z0-9_.-]+)==([^\s]+)$/.exec(trimmed);
    if (!match) {
      continue;
    }
    const key = `${match[1].toLowerCase().replaceAll("_", "-")}==${match[2]}`;
    if (key.startsWith("wheel==")) {
      continue;
    }
    pinned.add(key);
  }

  const available = new Set();
  for (const entry of wheelhouseManifest.files) {
    const fileName = typeof entry === "string" ? entry : entry.file;
    const parsed = parseWheelFileName(fileName);
    if (parsed) {
      available.add(`${parsed.name}==${parsed.version}`);
    }
  }
  for (const dep of [
    ...(wheelhouseManifest.runtimeDependencies ?? []),
    ...(wheelhouseManifest.devDependencies ?? []),
    ...(wheelhouseManifest.buildDependencies ?? []),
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

export function verifyWheelhouse(wheelhouseManifest, { wheelhouseDir, gatewayRoot, ensureFile, fail }) {
  for (const entry of wheelhouseManifest.files) {
    const fileName = typeof entry === "string" ? entry : entry.file;
    const expectedSha256 = typeof entry === "string" ? null : entry.sha256;
    const wheelPath = path.join(wheelhouseDir, fileName);
    ensureFile(wheelPath, `Wheelhouse is incomplete; missing ${fileName}.`);
    if (expectedSha256) {
      const actual = createHash("sha256").update(fs.readFileSync(wheelPath)).digest("hex");
      if (actual !== expectedSha256) {
        fail(
          `Wheelhouse integrity check failed for ${fileName}: sha256 mismatch. Run scripts/runtime/rebuild-wheelhouse.mjs to restore.`,
        );
      }
    }
  }
  verifyLockCoverage(wheelhouseManifest, { gatewayRoot, ensureFile, fail });
}

export function verifyRuntime(runtimeManifest, { repoRoot, vendorPython, ensureFile }) {
  ensureFile(vendorPython, "Vendored Python runtime is missing vendor/python/windows-x64/tools/python.exe.");
  for (const relativePath of runtimeManifest.requiredFiles) {
    ensureFile(
      path.join(repoRoot, "vendor", "python", "windows-x64", relativePath),
      `Vendored Python runtime is missing ${relativePath}.`,
    );
  }
}
