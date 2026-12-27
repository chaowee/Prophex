// pnpm clean：删除可再生成物（dist / 缓存 / tsbuildinfo / .runtime 日志）。
// 永不触碰：prophex.db 与 .bak-*、.token、encryption.key、discovery.json、vendor、python 环境。
// 被占用或被 ACL 锁定的文件：跳过并登记，不报错（Windows 文件锁）。
import { existsSync, readdirSync, rmSync, statSync } from "node:fs";
import { spawnSync } from "node:child_process";
import { fileURLToPath } from "node:url";
import { dirname, join } from "node:path";

const repoRoot = dirname(dirname(dirname(fileURLToPath(import.meta.url))));

const targets = [
  join(repoRoot, "apps", "web", "dist"),
  join(repoRoot, "apps", "web", "tsconfig.app.tsbuildinfo"),
  join(repoRoot, "apps", "web", "tsconfig.node.tsbuildinfo"),
  join(repoRoot, "apps", "web", "tsconfig.test.tsbuildinfo"),
  join(repoRoot, "apps", "web", ".zcode-lint.json"),
  join(repoRoot, ".zcode"),
  // 从**仓根**跑一次 mypy 就会在这里长一份缓存（门禁用的是 apps/gateway 那一份）：
  // 它长到 39 MB 而没有任何东西清它。
  join(repoRoot, ".mypy_cache"),
  join(repoRoot, ".ruff_cache"),
  join(repoRoot, "apps", "gateway", ".ruff_cache"),
  join(repoRoot, "apps", "gateway", ".mypy_cache"),
  // 这两个 .runtime 是"在子目录里直接跑"留下的空壳（活状态在仓根 `.runtime/local-state`）。
  join(repoRoot, "apps", "web", ".runtime"),
  join(repoRoot, "apps", "gateway", ".runtime"),
  join(repoRoot, ".runtime", "logs"),
  // release/ 是本机交付目录，可能含用户 data/；便携包由 desktop:pack 显式重写，clean 不代删。
  join(repoRoot, ".runtime", "local-state", "gateway.log"),
  join(repoRoot, ".runtime", "local-state", "gateway-stdout.log"),
  join(repoRoot, ".runtime", "tmp"),
];

/**
 * `__pycache__` 散在网关的源码树与测试树里：按**目录名**扫，不按已知路径列——
 * 每加一个模块就会多一个，列路径等于永远落后一步。
 */
function removePycacheDirs() {
  let removed = 0;
  const walk = (dir) => {
    for (const entry of readdirSync(dir, { withFileTypes: true })) {
      if (!entry.isDirectory()) continue;
      const full = join(dir, entry.name);
      if (entry.name === "__pycache__") {
        if (removeRecursively(full) === "deleted") removed += 1;
        continue;
      }
      walk(full);
    }
  };
  walk(join(repoRoot, "apps", "gateway"));
  if (existsSync(join(repoRoot, "vendor"))) walk(join(repoRoot, "vendor"));
  return removed;
}

function removeRecursively(target) {
  try {
    if (!existsSync(target)) return "missing";
    rmSync(target, { recursive: true, force: true, maxRetries: 3, retryDelay: 200 });
    return "deleted";
  } catch (error) {
    return `skipped (${error.code ?? error.message})`;
  }
}

// tmp 内 pytest 会话可能遗留 ACL 只读的 .token 临时文件（config.py 的 icacls 锁定）。
// 对匹配 `<毫秒>-<pid>` 的 pytest 运行目录先按需重置 ACL，再递归清空整个 tmp。
function removeTmpDir() {
  const tmp = join(repoRoot, ".runtime", "tmp");
  if (!existsSync(tmp)) return "missing";
  const pytestDir = join(tmp, "pytest");
  if (existsSync(pytestDir)) {
    for (const name of readdirSync(pytestDir)) {
      if (!/^\d+-\d+$/.test(name)) continue;
      const runDir = join(pytestDir, name);
      if (removeRecursively(runDir) !== "deleted") {
        spawnSync("icacls", [runDir, "/reset", "/t", "/c", "/q"], { encoding: "utf8" });
        removeRecursively(runDir);
      }
    }
  }
  let cleared = 0;
  let locked = 0;
  const walk = (dir) => {
    for (const name of readdirSync(dir)) {
      const p = join(dir, name);
      if (statSync(p).isDirectory()) walk(p);
      else if (removeRecursively(p) === "deleted") cleared += 1;
      else locked += 1;
    }
  };
  walk(tmp);
  const final = removeRecursively(tmp);
  if (final === "deleted") return `deleted (顶层文件 ${cleared})`;
  return `partial (清 ${cleared} 个文件，锁 ${locked} 个；目录保留，可手动删除)`;
}

for (const target of targets) {
  const isTmp = target.endsWith("\\tmp") || target.endsWith("/tmp");
  const result = isTmp ? removeTmpDir() : removeRecursively(target);
  if (result !== "missing") console.log(`${result.padEnd(60)} ${target}`);
}

const pycacheRemoved = removePycacheDirs();
if (pycacheRemoved > 0) console.log(`deleted ${pycacheRemoved} __pycache__ dirs`.padEnd(60));

/**
 * `.runtime` 根下的散落 .log 是手动调试重定向的产物；受管运行时的正式日志住在
 * `.runtime/logs/`。按扩展名清，不列名字——新的一次性调试日志不需要记得登记。
 */
function removeRuntimeRootLogs() {
  const runtimeRoot = join(repoRoot, ".runtime");
  if (!existsSync(runtimeRoot)) return 0;
  let removed = 0;
  for (const entry of readdirSync(runtimeRoot, { withFileTypes: true })) {
    if (entry.isDirectory() || !entry.name.endsWith(".log")) continue;
    if (removeRecursively(join(runtimeRoot, entry.name)) === "deleted") removed += 1;
  }
  return removed;
}

const runtimeLogsRemoved = removeRuntimeRootLogs();
if (runtimeLogsRemoved > 0) console.log(`deleted ${runtimeLogsRemoved} .runtime/*.log files`.padEnd(60));

/**
 * `.runtime/local-state/` 下的轮转备份日志（`gateway.log.1`、`gateway-stdout.log.1`、历史轮转日志名 `gateway.1`、`ui-start.log`）
 * 与 0 字节历史空壳文件（`gateway.db`）：永不触碰 `prophex.db`、`.bak-*`、`market-data`、`.token`、`encryption.key`。
 */
function removeLocalStateArtifacts() {
  const localState = join(repoRoot, ".runtime", "local-state");
  if (!existsSync(localState)) return 0;
  let removed = 0;
  for (const entry of readdirSync(localState, { withFileTypes: true })) {
    if (entry.isDirectory()) continue;
    const full = join(localState, entry.name);
    const isRotatedLog = /^(?:gateway(?:-stdout)?\.log\.\d+|gateway\.\d+|ui-start\.log)$/.test(entry.name);
    const isEmptyLegacyDb = entry.name === "gateway.db" && statSync(full).size === 0;
    if (!isRotatedLog && !isEmptyLegacyDb) continue;
    if (removeRecursively(full) === "deleted") removed += 1;
  }
  return removed;
}

const localStateRemoved = removeLocalStateArtifacts();
if (localStateRemoved > 0) console.log(`deleted ${localStateRemoved} local-state rotated logs/shells`.padEnd(60));

console.log("done");
