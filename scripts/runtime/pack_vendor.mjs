// 维护者命令：把 vendor/ 打成可上传 Release 的运行时 bundle，并输出清单字段。
import { spawnSync } from "node:child_process";
import { createHash } from "node:crypto";
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const repoRoot = path.resolve(__dirname, "../..");
const runtimeManifestPath = path.join(repoRoot, "vendor", "python", "windows-x64", "manifest.json");
const wheelhouseManifestPath = path.join(repoRoot, "vendor", "wheels", "windows-x64", "manifest.json");
const outputDir = path.join(repoRoot, ".runtime", "dist");

function fail(message) {
  console.error(`[runtime-pack] ${message}`);
  process.exit(1);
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

function main() {
  for (const filePath of [runtimeManifestPath, wheelhouseManifestPath]) {
    if (!fs.existsSync(filePath)) fail(`缺少 ${path.relative(repoRoot, filePath)}；请先运行 pnpm runtime:fetch。`);
  }
  const runtime = readJson(runtimeManifestPath);
  const wheelhouse = readJson(wheelhouseManifestPath);
  fs.mkdirSync(outputDir, { recursive: true });
  const output = path.join(
    outputDir,
    `prophex-runtime-win-x64-${runtime.pythonVersion}-${wheelhouse.fingerprint.slice(0, 8)}.zip`,
  );
  fs.rmSync(output, { force: true });

  const result = spawnSync(
    tarBinary(),
    [
      "-a",
      "-cf",
      output,
      "--exclude=*/__pycache__",
      "--exclude=*/__pycache__/*",
      "--exclude=*.pyc",
      "vendor/python",
      "vendor/wheels",
    ],
    { cwd: repoRoot, stdio: "inherit" },
  );
  if (result.status !== 0) fail("打包失败。");

  const sizeBytes = fs.statSync(output).size;
  const sha256 = createHash("sha256").update(fs.readFileSync(output)).digest("hex");
  console.log(`[runtime-pack] 已生成 ${path.relative(repoRoot, output)}（${(sizeBytes / 1024 / 1024).toFixed(1)} MB）`);
  console.log(
    "[runtime-pack] 上传到 Release 后，把 url 换成附件地址，其余字段写进 scripts/runtime/runtime-bundle.json：",
  );
  console.log(
    JSON.stringify(
      {
        schemaVersion: 1,
        platform: "windows-x64",
        pythonVersion: runtime.pythonVersion,
        wheelhouseFingerprint: wheelhouse.fingerprint,
        url: "<上传后填入 Release 附件地址>",
        sha256,
        sizeBytes,
      },
      null,
      2,
    ),
  );
}

main();
