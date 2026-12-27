// 维护者命令：把 vendor/ 打成可上传 Release 的运行时 bundle，并输出清单字段。
import { spawnSync } from "node:child_process";
import { createHash } from "node:crypto";
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";

import { verifyRuntime, verifyWheelhouse } from "./managed_wheelhouse.mjs";

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const repoRoot = path.resolve(__dirname, "../..");
const gatewayRoot = path.join(repoRoot, "apps", "gateway");
const runtimeManifestPath = path.join(repoRoot, "vendor", "python", "windows-x64", "manifest.json");
const wheelhouseManifestPath = path.join(repoRoot, "vendor", "wheels", "windows-x64", "manifest.json");
const wheelhouseDir = path.join(repoRoot, "vendor", "wheels", "windows-x64");
const outputDir = path.join(repoRoot, ".runtime", "dist");

function fail(message) {
  console.error(`[runtime-pack] ${message}`);
  process.exit(1);
}

function ensureFile(filePath, message) {
  if (!fs.existsSync(filePath) || !fs.statSync(filePath).isFile()) fail(message);
}

function readJson(filePath) {
  try {
    return JSON.parse(fs.readFileSync(filePath, "utf8").replace(/^\uFEFF/, ""));
  } catch (error) {
    fail(`无法读取 ${filePath}：${error.message}`);
  }
}

function tarBinary() {
  const systemRoot = process.env.SystemRoot ?? process.env.windir ?? "C:\\Windows";
  const candidates = process.platform === "win32" ? [path.join(systemRoot, "System32", "tar.exe"), "tar.exe"] : ["tar"];
  for (const candidate of candidates) {
    const result = spawnSync(candidate, ["--version"], { stdio: "ignore" });
    if (result.status === 0) return candidate;
  }
  fail("找不到可用的 tar。");
}

function precompileRuntime() {
  const pythonExe = path.join(repoRoot, "vendor", "python", "windows-x64", "tools", "python.exe");
  const stdlibDir = path.join(repoRoot, "vendor", "python", "windows-x64", "tools", "Lib");
  if (!fs.existsSync(pythonExe) || !fs.existsSync(stdlibDir)) {
    fail("缺少 vendor/python/windows-x64/tools 运行时，无法预编译。");
  }
  console.log("[runtime-pack] 正在预编译运行时标准库…");
  const result = spawnSync(pythonExe, ["-m", "compileall", "-q", "--invalidation-mode", "unchecked-hash", stdlibDir], {
    cwd: repoRoot,
    stdio: "inherit",
  });
  if (result.error || result.status !== 0) {
    fail(`运行时预编译失败：${result.error?.message ?? `退出码 ${result.status}`}`);
  }
}

function main() {
  for (const filePath of [runtimeManifestPath, wheelhouseManifestPath]) {
    if (!fs.existsSync(filePath)) fail(`缺少 ${path.relative(repoRoot, filePath)}；请先运行 pnpm runtime:fetch。`);
  }
  const runtime = readJson(runtimeManifestPath);
  const wheelhouse = readJson(wheelhouseManifestPath);
  verifyRuntime(runtime, {
    repoRoot,
    vendorPython: path.join(repoRoot, "vendor", "python", "windows-x64", "tools", "python.exe"),
    ensureFile,
    fail,
  });
  verifyWheelhouse(wheelhouse, { wheelhouseDir, gatewayRoot, ensureFile, fail });
  precompileRuntime();
  fs.mkdirSync(outputDir, { recursive: true });
  const output = path.join(
    outputDir,
    `prophex-runtime-win-x64-${runtime.pythonVersion}-${wheelhouse.fingerprint.slice(0, 8)}.zip`,
  );
  fs.rmSync(output, { force: true });

  const result = spawnSync(tarBinary(), ["-a", "-cf", output, "vendor/python", "vendor/wheels"], {
    cwd: repoRoot,
    stdio: "inherit",
  });
  if (result.status !== 0) fail("打包失败。");

  const sizeBytes = fs.statSync(output).size;
  const sha256 = createHash("sha256").update(fs.readFileSync(output)).digest("hex");
  console.log(`[runtime-pack] 已生成 ${path.relative(repoRoot, output)}（${(sizeBytes / 1024 / 1024).toFixed(1)} MB）`);
  console.log(
    "[runtime-pack] 上传到固定 Release 位置后，把 sources 填成按顺序回退的附件地址，其余字段写进 scripts/runtime/runtime-bundle.json：",
  );
  console.log(
    JSON.stringify(
      {
        schemaVersion: 2,
        platform: "windows-x64",
        pythonVersion: runtime.pythonVersion,
        wheelhouseFingerprint: wheelhouse.fingerprint,
        sources: [
          {
            url: "<主固定 Release 附件地址>",
            sha256,
            sizeBytes,
          },
          {
            url: "<备用固定 Release 附件地址>",
            sha256,
            sizeBytes,
          },
        ],
      },
      null,
      2,
    ),
  );
}

main();
