/**
 * Web 构建指纹：判断 dist 是否还能代表当前源码。
 *
 * 源码启动只负责"产物是否最新"，不再每次重跑 tsc；类型与样式仍由 `pnpm check` 的
 * 门禁负责。指纹覆盖所有会影响 Vite 产物的输入，stamp 只存哈希与版本，不存 token。
 */

import { createHash } from "node:crypto";
import { existsSync, readFileSync, readdirSync, renameSync, statSync, writeFileSync } from "node:fs";
import path from "node:path";
import { fileURLToPath, pathToFileURL } from "node:url";

export const BUILD_STAMP_FILE = ".prophex-build.json";
export const BUILD_STAMP_SCHEMA_VERSION = 1;

const ROOT_INPUTS = [
  "index.html",
  "vite.config.ts",
  "tailwind.config.ts",
  "postcss.config.js",
  "package.json",
  "tsconfig.json",
  "tsconfig.app.json",
  "tsconfig.node.json",
  "tsconfig.test.json",
  "scripts/generate-tokens.mjs",
];

const SOURCE_EXCLUDED_PREFIXES = ["src/ui/testing/"];
const SOURCE_EXCLUDED_FILES = new Set(["src/test-setup.ts"]);
const COLOCATED_TEST_HELPER_RE = /(?:^|\/)[^/]*-(?:test-helper|test-harness|test-utils|test-fixture)\.(?:ts|tsx)$/;

function normalizeRelative(root, absolutePath) {
  return path.relative(root, absolutePath).split(path.sep).join("/");
}

function isExcludedSource(relativePath) {
  if (SOURCE_EXCLUDED_FILES.has(relativePath)) return true;
  if (SOURCE_EXCLUDED_PREFIXES.some((prefix) => relativePath.startsWith(prefix))) return true;
  if (COLOCATED_TEST_HELPER_RE.test(relativePath)) return true;
  return /\.(test|spec)\.(ts|tsx)$/.test(relativePath);
}

function walkFiles(directory, predicate) {
  if (!existsSync(directory)) return [];
  const files = [];
  for (const entry of readdirSync(directory, { withFileTypes: true })) {
    const fullPath = path.join(directory, entry.name);
    if (entry.isSymbolicLink()) continue;
    if (entry.isDirectory()) {
      files.push(...walkFiles(fullPath, predicate));
      continue;
    }
    if (predicate(fullPath)) files.push(fullPath);
  }
  return files;
}

function hashFiles(entries) {
  const hash = createHash("sha256");
  for (const [relativePath, content] of entries) {
    hash.update(relativePath, "utf8");
    hash.update("\0");
    hash.update(content);
    hash.update("\0");
  }
  return hash.digest("hex");
}

export function sourceFiles(root) {
  const files = walkFiles(path.join(root, "src"), () => true)
    .map((file) => normalizeRelative(root, file))
    .filter((relativePath) => !isExcludedSource(relativePath))
    .map((relativePath) => path.join(root, relativePath));
  files.push(...walkFiles(path.join(root, "public"), () => true));
  if (existsSync(root)) {
    for (const entry of readdirSync(root, { withFileTypes: true })) {
      if (entry.isFile() && /^\.env(\..+)?$/.test(entry.name)) {
        files.push(path.join(root, entry.name));
      }
    }
  }
  for (const relativePath of ROOT_INPUTS) {
    const fullPath = path.join(root, relativePath);
    if (existsSync(fullPath) && statSync(fullPath).isFile()) files.push(fullPath);
  }
  const repoRoot = path.resolve(root, "../..");
  for (const relativePath of [
    "package.json",
    "pnpm-lock.yaml",
    "pnpm-workspace.yaml",
    "LICENSE",
    "THIRD_PARTY_NOTICES.md",
  ]) {
    const fullPath = path.join(repoRoot, relativePath);
    if (existsSync(fullPath) && statSync(fullPath).isFile()) files.push(fullPath);
  }
  files.push(...walkFiles(path.join(repoRoot, "notices"), () => true));
  const modulesFile = path.join(root, "node_modules", ".modules.yaml");
  if (existsSync(modulesFile)) files.push(modulesFile);
  return files
    .map((file) => normalizeRelative(root, file))
    .sort()
    .map((relativePath) => [relativePath, path.join(root, relativePath)]);
}

function viteEnvironmentEntries() {
  return Object.keys(process.env)
    .filter((key) => key.startsWith("VITE_"))
    .sort()
    .map((key) => [`$env:${key}`, Buffer.from(process.env[key] ?? "", "utf8")]);
}

export function computeSourceFingerprint(root) {
  const fileEntries = sourceFiles(root).map(([relativePath, fullPath]) => [relativePath, readFileSync(fullPath)]);
  return hashFiles([...fileEntries, ...viteEnvironmentEntries()]);
}

export function distFiles(distDir) {
  return walkFiles(distDir, (file) => path.basename(file) !== BUILD_STAMP_FILE)
    .map((file) => normalizeRelative(distDir, file))
    .sort()
    .map((relativePath) => [relativePath, path.join(distDir, relativePath)]);
}

export function computeDistFingerprint(distDir) {
  if (!existsSync(path.join(distDir, "index.html"))) return null;
  return hashFiles(distFiles(distDir).map(([relativePath, fullPath]) => [relativePath, readFileSync(fullPath)]));
}

function packageVersion(packageJsonPath) {
  try {
    const parsed = JSON.parse(readFileSync(packageJsonPath, "utf8"));
    return typeof parsed.version === "string" ? parsed.version : "unknown";
  } catch {
    return "unknown";
  }
}

function readStamp(distDir) {
  try {
    const parsed = JSON.parse(readFileSync(path.join(distDir, BUILD_STAMP_FILE), "utf8"));
    return parsed && typeof parsed === "object" ? parsed : null;
  } catch {
    return null;
  }
}

function assertMarketStreamSurvives(distDir) {
  const bundles = walkFiles(path.join(distDir, "assets"), (file) => file.endsWith(".js"));
  const hasStreamPath = bundles.some((file) => readFileSync(file, "utf8").includes("/api/v1/market/stream"));
  if (!hasStreamPath) {
    throw new Error(
      "Web build is missing /api/v1/market/stream; the runtime token lookup must not be a build-time constant.",
    );
  }
}

export function recordBuildState(root, distDir) {
  const appVersion = packageVersion(path.join(root, "package.json"));
  const sourceFingerprint = computeSourceFingerprint(root);
  const distFingerprint = computeDistFingerprint(distDir);
  if (distFingerprint === null) {
    throw new Error(`Web build is missing ${path.join(distDir, "index.html")}`);
  }
  assertMarketStreamSurvives(distDir);
  const stamp = {
    schemaVersion: BUILD_STAMP_SCHEMA_VERSION,
    appVersion,
    sourceFingerprint,
    distFingerprint,
    builder: {
      node: process.version,
      vite: packageVersion(path.join(root, "node_modules", "vite", "package.json")),
    },
  };
  const target = path.join(distDir, BUILD_STAMP_FILE);
  const temporary = `${target}.tmp-${process.pid}`;
  writeFileSync(temporary, `${JSON.stringify(stamp, null, 2)}\n`, "utf8");
  renameSync(temporary, target);
  return stamp;
}

export function buildFreshness(root, distDir) {
  const stamp = readStamp(distDir);
  if (!stamp) return { fresh: false, reason: "build stamp missing" };
  if (stamp.schemaVersion !== BUILD_STAMP_SCHEMA_VERSION) {
    return { fresh: false, reason: "build stamp schema changed" };
  }
  const appVersion = packageVersion(path.join(root, "package.json"));
  if (stamp.appVersion !== appVersion) {
    return { fresh: false, reason: "app version changed" };
  }
  const currentVite = packageVersion(path.join(root, "node_modules", "vite", "package.json"));
  if (stamp.builder?.node !== process.version || stamp.builder?.vite !== currentVite) {
    return { fresh: false, reason: "build toolchain changed" };
  }
  if (stamp.sourceFingerprint !== computeSourceFingerprint(root)) {
    return { fresh: false, reason: "web sources changed" };
  }
  if (stamp.distFingerprint !== computeDistFingerprint(distDir)) {
    return { fresh: false, reason: "web dist changed" };
  }
  return { fresh: true, reason: "web assets up to date" };
}

function defaultPaths() {
  const root = fileURLToPath(new URL("../", import.meta.url));
  return { root, distDir: path.join(root, "dist") };
}

function parsePaths(argv) {
  const defaults = defaultPaths();
  let root = defaults.root;
  let distDir = defaults.distDir;
  for (let index = 0; index < argv.length; index += 1) {
    const value = argv[index];
    if (value === "--root" && argv[index + 1]) {
      root = path.resolve(argv[index + 1]);
      index += 1;
    } else if (value === "--dist" && argv[index + 1]) {
      distDir = path.resolve(argv[index + 1]);
      index += 1;
    }
  }
  return { root, distDir };
}

function main() {
  const [command, ...rest] = process.argv.slice(2);
  const { root, distDir } = parsePaths(rest);
  if (command === "check") {
    const result = buildFreshness(root, distDir);
    console.log(result.fresh ? "fresh" : `stale: ${result.reason}`);
    process.exitCode = result.fresh ? 0 : 1;
    return;
  }
  if (command === "record") {
    recordBuildState(root, distDir);
    console.log("recorded");
    return;
  }
  console.error("usage: build-state.mjs <check|record> [--root <dir>] [--dist <dir>]");
  process.exitCode = 2;
}

if (process.argv[1] && pathToFileURL(path.resolve(process.argv[1])).href === import.meta.url) {
  try {
    main();
  } catch (error) {
    console.error(error instanceof Error ? error.message : String(error));
    process.exitCode = 2;
  }
}
