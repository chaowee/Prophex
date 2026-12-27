import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { spawnSync } from "node:child_process";
import { fileURLToPath } from "node:url";

import { ensureRuntimeBundle } from "./fetch_vendor.mjs";
import { computeStateFingerprint, verifyRuntime, verifyWheelhouse } from "./managed_wheelhouse.mjs";

const __filename = fileURLToPath(import.meta.url);
const __dirname = path.dirname(__filename);
const repoRoot = path.resolve(__dirname, "../..");
const gatewayRoot = path.join(repoRoot, "apps", "gateway");

const runtimeManifestPath = path.join(repoRoot, "vendor", "python", "windows-x64", "manifest.json");
const wheelhouseManifestPath = path.join(repoRoot, "vendor", "wheels", "windows-x64", "manifest.json");
const vendorPython = path.join(repoRoot, "vendor", "python", "windows-x64", "tools", "python.exe");
const wheelhouseDir = path.join(repoRoot, "vendor", "wheels", "windows-x64");
const managedRoot = path.join(repoRoot, ".runtime", "python", "windows-x64");
const managedVenv = path.join(managedRoot, "venv");
const managedPython = path.join(managedVenv, "Scripts", "python.exe");
const runtimeTmpDir = path.join(repoRoot, ".runtime", "tmp");
// 并行测试保护窗口：10 分钟内仍在更新的其它进程 run root 不被清扫；当前进程自己的 run root 在退出前立即自洁。
const ACTIVE_RUN_GRACE_MS = 10 * 60 * 1000;
// 这一层自己建的 run root 名字形状；只有匹配它的目录才允许执行 ACL 还原。
const RUN_ROOT_NAME_PATTERN = /^\d+-\d+$/;
const bootstrapStatePath = path.join(managedRoot, "bootstrap-state.json");
const bootstrapSchemaVersion = 3;

const commandMap = {
  "gateway:dev": (args) => ["-m", "prophex_gateway.serve", ...args],
  "gateway:test": (args) => ["-m", "pytest", "tests", ...args],
  "gateway:test:live": (args) => ["-m", "pytest", "tests", "-m", "live", ...args],
  "gateway:lint": (args) => ["-m", "ruff", "check", "src", "tests", ...args],
  "gateway:format": (args) => ["-m", "ruff", "format", "--check", "src", "tests", ...args],
  "gateway:typecheck": (args) => ["-m", "mypy", "src", "tests", ...args],
  "market:reconcile": (args) => ["-m", "prophex_gateway.market_reconcile_cli", ...args],
  "runtime:prepare": () => ["-c", "import prophex_gateway, fastapi, pydantic, httpx, cryptography, websockets"],
};

const gatewayTestCommands = new Set(["gateway:test", "gateway:test:live"]);
const devCommands = new Set([
  "gateway:test",
  "gateway:test:live",
  "gateway:lint",
  "gateway:format",
  "gateway:typecheck",
  "runtime:prepare",
]);

function fail(message) {
  console.error(`[managed-runtime] ${message}`);
  process.exit(1);
}

function loadJson(jsonPath) {
  try {
    const raw = fs.readFileSync(jsonPath, "utf8").replace(/^\uFEFF/, "");
    return JSON.parse(raw);
  } catch (err) {
    if (err instanceof SyntaxError) {
      fail(`Failed to parse JSON in ${jsonPath}: ${err.message}`);
    }
    fail(`Failed to read ${jsonPath}: ${err.message}`);
  }
}

function runStatus(command, args, options = {}) {
  const result = spawnSync(command, args, {
    stdio: "inherit",
    cwd: repoRoot,
    ...options,
  });
  if (result.error) {
    throw new Error(`${command} failed to start: ${result.error.message}`);
  }
  return typeof result.status === "number" ? result.status : 1;
}

function run(command, args, options = {}) {
  let status = 1;
  try {
    status = runStatus(command, args, options);
  } catch (err) {
    fail(err.message);
  }
  if (status !== 0) {
    process.exit(status);
  }
}

function runCapture(command, args, options = {}) {
  const result = spawnSync(command, args, {
    stdio: ["ignore", "pipe", "pipe"],
    cwd: repoRoot,
    encoding: "utf8",
    ...options,
  });
  if (result.error) {
    return { ok: false, stdout: "", stderr: result.error.message };
  }
  return {
    ok: result.status === 0,
    stdout: result.stdout ?? "",
    stderr: result.stderr ?? "",
  };
}

function commandEnv(commandName, context = null) {
  if (commandName === "gateway:dev") {
    return {
      ...process.env,
      PROPHEX_STATE_DIR: path.join(repoRoot, ".runtime", "local-state"),
    };
  }
  if (!gatewayTestCommands.has(commandName) || !context) {
    return undefined;
  }
  return {
    ...process.env,
    TMP: path.join(context.testRunRoot, "tmp"),
    TEMP: path.join(context.testRunRoot, "tmp"),
  };
}

function commandCwd(commandName) {
  return devCommands.has(commandName) ? gatewayRoot : repoRoot;
}

function resetRunRootAcl(runDir) {
  if (!RUN_ROOT_NAME_PATTERN.test(path.basename(runDir))) {
    return false;
  }
  const result = spawnSync("icacls", [runDir, "/reset", "/t", "/c", "/q"], { encoding: "utf8" });
  return result.status === 0;
}

function removeRunRoot(runDir) {
  if (!runDir || !fs.existsSync(runDir)) {
    return;
  }
  try {
    fs.rmSync(runDir, { recursive: true, force: true, maxRetries: 3, retryDelay: 100 });
  } catch {
    if (resetRunRootAcl(runDir)) {
      try {
        fs.rmSync(runDir, { recursive: true, force: true, maxRetries: 3, retryDelay: 100 });
      } catch {
        // 清理异常不得掩盖测试自身退出码。
      }
    }
  }
}

function pruneStaleGatewayTestRunRoots(pytestRoot) {
  let entries;
  try {
    entries = fs.readdirSync(pytestRoot, { withFileTypes: true });
  } catch {
    return;
  }
  const cutoff = Date.now() - ACTIVE_RUN_GRACE_MS;
  for (const entry of entries) {
    if (!entry.isDirectory() || !RUN_ROOT_NAME_PATTERN.test(entry.name)) continue;
    const full = path.join(pytestRoot, entry.name);
    try {
      if (fs.statSync(full).mtimeMs <= cutoff) {
        removeRunRoot(full);
      }
    } catch {
      // 已被并发进程清理。
    }
  }
}

function createGatewayTestRunRoot() {
  const runId = `${Date.now()}-${process.pid}`;
  const pytestRoot = path.join(runtimeTmpDir, "pytest");
  pruneStaleGatewayTestRunRoots(pytestRoot);
  const testRunRoot = path.join(pytestRoot, runId);
  fs.mkdirSync(path.join(testRunRoot, "tmp"), { recursive: true });
  fs.mkdirSync(path.join(testRunRoot, "cache"), { recursive: true });
  return testRunRoot;
}

function cleanupCommandContext(context) {
  if (!context?.testRunRoot) {
    return;
  }
  const pytestRoot = path.dirname(context.testRunRoot);
  removeRunRoot(context.testRunRoot);
  try {
    if (fs.existsSync(pytestRoot) && fs.readdirSync(pytestRoot).length === 0) {
      fs.rmdirSync(pytestRoot);
    }
    if (fs.existsSync(runtimeTmpDir) && fs.readdirSync(runtimeTmpDir).length === 0) {
      fs.rmdirSync(runtimeTmpDir);
    }
  } catch {
    // 仍有并行目录或其它缓存时保留父目录。
  }
}

function buildCommandContext(commandName) {
  return gatewayTestCommands.has(commandName) ? { testRunRoot: createGatewayTestRunRoot() } : null;
}

function commandArgs(commandName, args, context = null) {
  if (!gatewayTestCommands.has(commandName)) {
    return commandMap[commandName](args);
  }
  return [
    ...commandMap[commandName](args),
    "--basetemp",
    path.join(context.testRunRoot, "tmp"),
    "-o",
    `cache_dir=${path.join(context.testRunRoot, "cache")}`,
  ];
}

function ensureFile(filePath, message) {
  if (!fs.existsSync(filePath)) {
    fail(message);
  }
}

function readBootstrapState() {
  return fs.existsSync(bootstrapStatePath) ? loadJson(bootstrapStatePath) : null;
}

function venvBasePythonMatches() {
  const cfgPath = path.join(managedVenv, "pyvenv.cfg");
  if (!fs.existsSync(cfgPath)) {
    return true;
  }
  const raw = fs.readFileSync(cfgPath, "utf8");
  const homeMatch = /^home\s*=\s*(.+)$/m.exec(raw);
  if (!homeMatch) {
    return false;
  }
  const current = path.normalize(path.dirname(vendorPython));
  const recorded = path.normalize(homeMatch[1].trim());
  return current.toLowerCase() === recorded.toLowerCase();
}

function shouldRebuildEnvironment(runtimeManifest, wheelhouseManifest, state) {
  if (!fs.existsSync(managedPython)) {
    return "managed Python executable missing";
  }
  if (!venvBasePythonMatches()) {
    return "vendored Python location changed";
  }
  if (!state) {
    return "bootstrap state missing";
  }
  if (state.schemaVersion !== bootstrapSchemaVersion) {
    return `bootstrap schema changed (${state.schemaVersion} -> ${bootstrapSchemaVersion})`;
  }
  if (state.runtimeFingerprint !== runtimeManifest.runtimeFingerprint) {
    return "vendored runtime fingerprint changed";
  }
  if (state.wheelhouseFingerprint !== wheelhouseManifest.fingerprint) {
    return "wheelhouse fingerprint changed";
  }
  const expectedStateFp = computeStateFingerprint(runtimeManifest, wheelhouseManifest, bootstrapSchemaVersion);
  if (state.stateFingerprint !== expectedStateFp) {
    return "bootstrap state fingerprint changed";
  }
  return null;
}

function fileStatToken(filePath) {
  try {
    const stat = fs.statSync(filePath);
    return `${stat.size}:${Math.trunc(stat.mtimeMs)}`;
  } catch {
    return null;
  }
}

function computeVerifiedStamp() {
  const tracked = [
    runtimeManifestPath,
    wheelhouseManifestPath,
    vendorPython,
    path.join(gatewayRoot, "requirements-lock.txt"),
    path.join(gatewayRoot, "pyproject.toml"),
    managedPython,
    path.join(managedVenv, "pyvenv.cfg"),
  ];
  const tokens = tracked.map(fileStatToken);
  return tokens.every((token) => token !== null) ? tokens.join("|") : null;
}

function isFastPathValid(runtimeManifest, wheelhouseManifest, state, { needsDev }) {
  if (!state || shouldRebuildEnvironment(runtimeManifest, wheelhouseManifest, state) !== null) {
    return false;
  }
  if (needsDev && !state.devInstalled) {
    return false;
  }
  const stamp = computeVerifiedStamp();
  return stamp !== null && state.verifiedStamp === stamp;
}

function writeBootstrapState(runtimeManifest, wheelhouseManifest, devInstalled) {
  const state = {
    schemaVersion: bootstrapSchemaVersion,
    pythonVersion: runtimeManifest.pythonVersion,
    runtimeFingerprint: runtimeManifest.runtimeFingerprint,
    wheelhouseFingerprint: wheelhouseManifest.fingerprint,
    stateFingerprint: computeStateFingerprint(runtimeManifest, wheelhouseManifest, bootstrapSchemaVersion),
    devInstalled,
    verifiedStamp: computeVerifiedStamp(),
  };
  fs.writeFileSync(bootstrapStatePath, `${JSON.stringify(state, null, 2)}\n`, "utf8");
}

function bootstrapManagedEnvironment(runtimeManifest, wheelhouseManifest, { needsDev }) {
  fs.mkdirSync(managedRoot, { recursive: true });
  const priorState = readBootstrapState();
  const rebuildReason = shouldRebuildEnvironment(runtimeManifest, wheelhouseManifest, priorState);
  if (rebuildReason) {
    console.log(`[managed-runtime] Rebuilding managed environment: ${rebuildReason}`);
    fs.rmSync(managedVenv, { recursive: true, force: true });
    run(vendorPython, ["-m", "venv", managedVenv]);
  }

  let devInstalled = !rebuildReason && Boolean(priorState?.devInstalled);
  const runtimeCheck = runCapture(managedPython, [
    "-c",
    "import prophex_gateway, uvicorn, fastapi, httpx, cryptography, websockets",
  ]);
  if (rebuildReason || !runtimeCheck.ok) {
    run(managedPython, [
      "-m",
      "pip",
      "install",
      "--no-index",
      "--find-links",
      wheelhouseDir,
      ...wheelhouseManifest.buildDependencies,
      ...wheelhouseManifest.runtimeDependencies,
    ]);
    run(managedPython, [
      "-m",
      "pip",
      "install",
      "--no-index",
      "--find-links",
      wheelhouseDir,
      "--no-build-isolation",
      "--no-deps",
      "-e",
      path.join(repoRoot, "apps", "gateway"),
    ]);
    writeBootstrapState(runtimeManifest, wheelhouseManifest, devInstalled);
  }

  if (needsDev) {
    const devCheck = devInstalled && runCapture(managedPython, ["-c", "import mypy, pytest, ruff"]).ok;
    if (!devCheck) {
      console.log("[managed-runtime] Installing dev/gate dependencies into managed environment...");
      run(managedPython, [
        "-m",
        "pip",
        "install",
        "--no-index",
        "--find-links",
        wheelhouseDir,
        ...wheelhouseManifest.devDependencies,
      ]);
      devInstalled = true;
    }
  }
  writeBootstrapState(runtimeManifest, wheelhouseManifest, devInstalled);
}

async function main() {
  const [, , commandName, ...args] = process.argv;
  const [nodeMajor, nodeMinor] = process.versions.node.split(".").map((part) => Number.parseInt(part, 10));
  if (
    !Number.isInteger(nodeMajor) ||
    !Number.isInteger(nodeMinor) ||
    nodeMajor < 22 ||
    (nodeMajor === 22 && nodeMinor < 12)
  ) {
    fail(`Node.js 22.12 or newer is required (detected ${process.versions.node}).`);
  }
  if (!commandName || !Object.hasOwn(commandMap, commandName)) {
    const supported = Object.keys(commandMap).join(", ");
    fail(`Unknown command. Expected one of: ${supported}`);
  }

  const platform = os.platform();
  const arch = os.arch();
  if (platform !== "win32" || arch !== "x64") {
    fail(`Prophex managed runtime currently only supports Windows x64 (detected: ${platform} ${arch}).`);
  }

  await ensureRuntimeBundle();

  ensureFile(runtimeManifestPath, "Missing runtime manifest under vendor/python/windows-x64.");
  ensureFile(wheelhouseManifestPath, "Missing wheelhouse manifest under vendor/wheels/windows-x64.");
  const runtimeManifest = loadJson(runtimeManifestPath);
  const wheelhouseManifest = loadJson(wheelhouseManifestPath);
  const needsDev = devCommands.has(commandName);
  const forceVerify = commandName === "runtime:prepare" || process.env.PROPHEX_VERIFY_RUNTIME === "1";

  if (forceVerify || !isFastPathValid(runtimeManifest, wheelhouseManifest, readBootstrapState(), { needsDev })) {
    verifyRuntime(runtimeManifest, { repoRoot, vendorPython, ensureFile, fail });
    verifyWheelhouse(wheelhouseManifest, { wheelhouseDir, gatewayRoot, ensureFile, fail });
    bootstrapManagedEnvironment(runtimeManifest, wheelhouseManifest, { needsDev });
  }

  const context = buildCommandContext(commandName);
  let status = 1;
  let launchError = null;
  try {
    status = runStatus(managedPython, commandArgs(commandName, args, context), {
      env: commandEnv(commandName, context),
      cwd: commandCwd(commandName),
    });
  } catch (err) {
    launchError = err;
  } finally {
    cleanupCommandContext(context);
  }

  if (launchError) {
    fail(launchError.message);
  }
  if (status !== 0) {
    process.exit(status);
  }
}

main().catch((error) => fail(error.message));
