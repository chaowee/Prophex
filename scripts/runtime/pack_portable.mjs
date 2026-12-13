// 打包 Windows x64 免安装便携版：组合 Tauri 桌面壳 + 独立 CPython 运行时 + 仅运行期依赖 + 预构建前端 + 许可文件。
// 打包前在隔离临时目录执行无源码、无 Node 的网关启停与首页冒烟校验，最后生成 zip 与 SHA256SUMS.txt。
import { spawn, spawnSync } from "node:child_process";
import { createHash } from "node:crypto";
import fs from "node:fs";
import net from "node:net";
import os from "node:os";
import path from "node:path";
import { fileURLToPath } from "node:url";

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const repoRoot = path.resolve(__dirname, "../..");
const gatewayRoot = path.join(repoRoot, "apps", "gateway");
const webDistDir = path.join(repoRoot, "apps", "web", "dist");
const vendorPythonTools = path.join(repoRoot, "vendor", "python", "windows-x64", "tools");
const wheelhouseDir = path.join(repoRoot, "vendor", "wheels", "windows-x64");
const wheelhouseManifestPath = path.join(wheelhouseDir, "manifest.json");
const managedPython = path.join(repoRoot, ".runtime", "python", "windows-x64", "venv", "Scripts", "python.exe");
const defaultExePath = path.join(repoRoot, "apps", "desktop", "src-tauri", "target", "release", "Prophex.exe");
const outputDir = path.join(repoRoot, "release");

const SKIP_PYTHON_TOP_DIRS = new Set(["include", "libs", "Scripts", "tcl"]);
const SKIP_PYTHON_TOP_FILES = new Set(["pythonw.exe"]);
const SKIP_STDLIB_DIRS = new Set([
  "test",
  "idlelib",
  "turtledemo",
  "tkinter",
  "ensurepip",
  "venv",
  "pydoc_data",
  "lib2to3",
  "unittest",
]);
const SKIP_DLL_FILES = new Set([
  "tcl86t.dll",
  "tk86t.dll",
  "_tkinter.pyd",
  "_ctypes_test.pyd",
  "_testbuffer.pyd",
  "_testcapi.pyd",
  "_testclinic.pyd",
  "_testconsole.pyd",
  "_testimportmultiple.pyd",
  "_testinternalcapi.pyd",
  "_testmultiphase.pyd",
  "_testsinglephase.pyd",
]);

function fail(message) {
  console.error(`[portable-pack] ${message}`);
  process.exit(1);
}

function readJson(filePath) {
  try {
    return JSON.parse(fs.readFileSync(filePath, "utf8").replace(/^\uFEFF/, ""));
  } catch (error) {
    fail(`无法读取 ${filePath}：${error.message}`);
  }
}

function parseArgs(argv) {
  const opts = { exe: defaultExePath, runtimeOnlySmoke: false };
  for (let i = 0; i < argv.length; i += 1) {
    const arg = argv[i];
    if (arg === "--exe" && argv[i + 1]) {
      opts.exe = path.resolve(argv[++i]);
    } else if (arg === "--smoke-runtime-only") {
      opts.runtimeOnlySmoke = true;
    } else {
      fail(`未知参数：${arg}`);
    }
  }
  return opts;
}

function tarBinary() {
  const systemRoot = process.env.SystemRoot ?? process.env.windir ?? "C:\\Windows";
  const candidates = process.platform === "win32" ? [path.join(systemRoot, "System32", "tar.exe"), "tar.exe"] : ["tar"];
  for (const candidate of candidates) {
    if (spawnSync(candidate, ["--version"], { stdio: "ignore" }).status === 0) return candidate;
  }
  fail("找不到可用的 tar.exe。");
}

function runSync(command, args, options = {}) {
  const result = spawnSync(command, args, { cwd: repoRoot, stdio: "inherit", ...options });
  if (result.error) fail(`无法执行 ${command}：${result.error.message}`);
  if (result.status !== 0) fail(`命令退出码 ${result.status}：${command} ${args.join(" ")}`);
}

function copyTreeFiltered(source, destination, shouldSkip) {
  fs.mkdirSync(destination, { recursive: true });
  for (const entry of fs.readdirSync(source, { withFileTypes: true })) {
    const srcPath = path.join(source, entry.name);
    const relPath = path.relative(source, srcPath);
    if (shouldSkip(entry, relPath, srcPath)) continue;
    const dstPath = path.join(destination, entry.name);
    if (entry.isDirectory()) {
      copyTreeFiltered(srcPath, dstPath, shouldSkip);
    } else if (entry.isFile()) {
      fs.copyFileSync(srcPath, dstPath);
    }
  }
}

function removePycacheAndBin(rootDir, isTopLevel = true) {
  if (!fs.existsSync(rootDir)) return;
  for (const entry of fs.readdirSync(rootDir, { withFileTypes: true })) {
    const full = path.join(rootDir, entry.name);
    if (entry.isDirectory()) {
      if (entry.name === "__pycache__" || (isTopLevel && entry.name === "bin")) {
        fs.rmSync(full, { recursive: true, force: true });
      } else {
        removePycacheAndBin(full, false);
      }
    } else if (entry.name.endsWith(".pyc") || entry.name.endsWith(".pyo")) {
      fs.rmSync(full, { force: true });
    }
  }
}

function findFreePort() {
  return new Promise((resolve, reject) => {
    const server = net.createServer();
    server.unref();
    server.on("error", reject);
    server.listen(0, "127.0.0.1", () => {
      const addr = server.address();
      const port = typeof addr === "object" && addr ? addr.port : 0;
      server.close(() => resolve(port));
    });
  });
}

function sleep(ms) {
  return new Promise((resolve) => setTimeout(resolve, ms));
}

async function smokeTestPortableRuntime(bundleRoot) {
  const pythonExe = path.join(bundleRoot, "app", "python", "python.exe");
  const webDir = path.join(bundleRoot, "app", "web");
  const smokeStateDir = fs.mkdtempSync(path.join(os.tmpdir(), "prophex-portable-smoke-"));
  const port = await findFreePort();
  const baseUrl = `http://127.0.0.1:${port}`;

  const cleanEnv = {
    ...process.env,
    PYTHONUTF8: "1",
    PYTHONIOENCODING: "utf-8",
    PYTHONNOUSERSITE: "1",
    PROPHEX_STATE_DIR: smokeStateDir,
    PROPHEX_HOST: "127.0.0.1",
    PROPHEX_PORT: String(port),
    PROPHEX_SERVE_WEB: "1",
    PROPHEX_WEB_DIST: webDir,
    PROPHEX_DESKTOP_HOST: "1",
    PROPHEX_WEB_ALLOWED_ORIGINS: "",
  };
  delete cleanEnv.PYTHONPATH;
  delete cleanEnv.PYTHONHOME;
  delete cleanEnv.PYTHONSTARTUP;
  delete cleanEnv.PROPHEX_LOCAL_TOKEN;

  console.log("[portable-pack] 正在隔离目录中验证独立 Python 运行时导入…");
  runSync(
    pythonExe,
    [
      "-c",
      "import prophex_gateway, fastapi, uvicorn, pydantic, httpx, cryptography, websockets; " +
        "from prophex_gateway.contracts import SHARED_CONSTANTS; " +
        "assert 'timeframes' in SHARED_CONSTANTS; print('portable-import-ok')",
    ],
    { cwd: smokeStateDir, env: cleanEnv },
  );

  console.log(`[portable-pack] 正在隔离冒烟启动网关（${baseUrl}）…`);
  const child = spawn(pythonExe, ["-m", "prophex_gateway.serve", "--host", "127.0.0.1", "--port", String(port)], {
    cwd: smokeStateDir,
    env: cleanEnv,
    stdio: ["ignore", "pipe", "pipe"],
  });
  let logs = "";
  child.stdout.on("data", (chunk) => {
    logs += chunk.toString("utf8");
  });
  child.stderr.on("data", (chunk) => {
    logs += chunk.toString("utf8");
  });

  try {
    const deadline = Date.now() + 30_000;
    let healthy = false;
    while (Date.now() < deadline) {
      if (child.exitCode !== null) {
        throw new Error(`冒烟网关提前退出（code=${child.exitCode}）：\n${logs}`);
      }
      try {
        const res = await fetch(`${baseUrl}/health`);
        if (res.ok) {
          healthy = true;
          break;
        }
      } catch {
        // 网关尚在启动中，继续等待。
      }
      await sleep(200);
    }
    if (!healthy) {
      throw new Error(`冒烟网关 30 秒内未就绪：\n${logs}`);
    }

    const indexRes = await fetch(`${baseUrl}/`);
    if (!indexRes.ok) throw new Error(`首页响应异常：HTTP ${indexRes.status}`);
    const csp = indexRes.headers.get("content-security-policy") ?? "";
    const html = await indexRes.text();
    if (!html.includes("data-prophex-runtime-config") || !html.includes('"desktopHost":true')) {
      throw new Error("首页缺少桌面宿主运行时注入标记。");
    }
    if (!csp.includes("http://ipc.localhost")) {
      throw new Error(`桌面模式 CSP 缺少 IPC 放行：${csp}`);
    }

    const token = fs.readFileSync(path.join(smokeStateDir, ".token"), "utf8").trim();
    if (!logs.includes("PROPHEX_GATEWAY_READY")) {
      throw new Error(`冒烟网关未输出就绪标记 PROPHEX_GATEWAY_READY：\n${logs}`);
    }
    const alertsRes = await fetch(`${baseUrl}/api/v1/alerts`, {
      headers: { "X-Prophex-Token": token },
    });
    if (!alertsRes.ok) throw new Error(`提醒接口响应异常：HTTP ${alertsRes.status}`);

    const trayRes = await fetch(`${baseUrl}/api/v1/system/tray-summary`, {
      headers: { "X-Prophex-Token": token },
    });
    if (!trayRes.ok) throw new Error(`托盘聚合接口响应异常：HTTP ${trayRes.status}`);
    const trayBody = await trayRes.json();
    if (typeof trayBody?.data?.armed_count !== "number" || typeof trayBody?.data?.language !== "string") {
      throw new Error(`托盘聚合接口字段异常：${JSON.stringify(trayBody)}`);
    }

    const shutdownRes = await fetch(`${baseUrl}/api/v1/system/shutdown`, {
      method: "POST",
      headers: { "X-Prophex-Token": token },
    });
    if (!shutdownRes.ok) throw new Error(`优雅停机接口异常：HTTP ${shutdownRes.status}`);

    const exitDeadline = Date.now() + 10_000;
    while (child.exitCode === null && Date.now() < exitDeadline) {
      await sleep(100);
    }
    if (child.exitCode === null) {
      throw new Error("优雅停机超时，网关进程未在 10 秒内退出。");
    }
    console.log("[portable-pack] 独立运行时与桌面托管冒烟测试通过。");
  } finally {
    if (child.exitCode === null) {
      child.kill();
    }
    fs.rmSync(smokeStateDir, { recursive: true, force: true });
  }
}

function sha256File(filePath) {
  return createHash("sha256").update(fs.readFileSync(filePath)).digest("hex");
}

async function main() {
  const opts = parseArgs(process.argv.slice(2));
  const pkg = readJson(path.join(repoRoot, "package.json"));
  const version = pkg.version;
  const wheelhouseManifest = readJson(wheelhouseManifestPath);

  if (!fs.existsSync(path.join(webDistDir, "index.html")) || !fs.existsSync(path.join(webDistDir, "assets"))) {
    fail("缺少 apps/web/dist 构建产物，请先执行 pnpm --filter web build。");
  }
  if (!fs.existsSync(path.join(vendorPythonTools, "python.exe"))) {
    fail("缺少 vendor/python/windows-x64/tools/python.exe，请先执行 pnpm runtime:fetch。");
  }
  if (!fs.existsSync(managedPython)) {
    fail("缺少受管 Python 环境，请先执行 pnpm runtime:prepare。");
  }
  if (!opts.runtimeOnlySmoke && !fs.existsSync(opts.exe)) {
    fail(`找不到已编译的桌面可执行文件：${opts.exe}。请先编译 apps/desktop/src-tauri。`);
  }

  const bundleName = `Prophex-${version}-windows-x64-portable`;
  const stagingParent = opts.runtimeOnlySmoke
    ? fs.mkdtempSync(path.join(os.tmpdir(), "prophex-portable-stage-"))
    : path.join(outputDir, "staging");
  const bundleRoot = path.join(stagingParent, bundleName);
  if (!opts.runtimeOnlySmoke) {
    fs.rmSync(stagingParent, { recursive: true, force: true });
  }
  fs.mkdirSync(bundleRoot, { recursive: true });

  const appPythonDir = path.join(bundleRoot, "app", "python");
  const appWebDir = path.join(bundleRoot, "app", "web");
  const sitePackagesDir = path.join(appPythonDir, "Lib", "site-packages");

  try {
    console.log("[portable-pack] 正在复制独立 CPython 运行时…");
    copyTreeFiltered(vendorPythonTools, appPythonDir, (entry, _rel, fullPath) => {
      if (entry.name === "__pycache__" || entry.name.endsWith(".pyc") || entry.name.endsWith(".pyo")) {
        return true;
      }
      const relFromTools = path.relative(vendorPythonTools, fullPath).replaceAll("\\", "/");
      const segments = relFromTools.split("/");
      if (segments.length === 1 && entry.isDirectory() && SKIP_PYTHON_TOP_DIRS.has(entry.name)) {
        return true;
      }
      if (segments.length === 1 && entry.isFile() && SKIP_PYTHON_TOP_FILES.has(entry.name)) {
        return true;
      }
      if (segments.length === 2 && segments[0] === "Lib" && entry.isDirectory() && SKIP_STDLIB_DIRS.has(entry.name)) {
        return true;
      }
      if (segments.length === 2 && segments[0] === "DLLs" && entry.isFile() && SKIP_DLL_FILES.has(entry.name)) {
        return true;
      }
      return false;
    });

    console.log("[portable-pack] 正在安装纯运行期 Python 依赖与 prophex-gateway…");
    fs.mkdirSync(sitePackagesDir, { recursive: true });
    runSync(managedPython, [
      "-m",
      "pip",
      "install",
      "--no-index",
      "--find-links",
      wheelhouseDir,
      "--only-binary=:all:",
      "--no-compile",
      "--target",
      sitePackagesDir,
      ...wheelhouseManifest.runtimeDependencies,
    ]);
    runSync(managedPython, [
      "-m",
      "pip",
      "install",
      "--no-index",
      "--find-links",
      wheelhouseDir,
      "--no-build-isolation",
      "--no-deps",
      "--no-compile",
      "--target",
      sitePackagesDir,
      gatewayRoot,
    ]);
    removePycacheAndBin(sitePackagesDir);

    console.log("[portable-pack] 正在复制预构建前端产物与许可文件…");
    copyTreeFiltered(webDistDir, appWebDir, (entry) => entry.name === ".prophex-build.json");
    fs.copyFileSync(path.join(repoRoot, "LICENSE"), path.join(bundleRoot, "LICENSE"));
    fs.copyFileSync(path.join(repoRoot, "THIRD_PARTY_NOTICES.md"), path.join(bundleRoot, "THIRD_PARTY_NOTICES.md"));
    copyTreeFiltered(path.join(repoRoot, "notices"), path.join(bundleRoot, "notices"), () => false);

    await smokeTestPortableRuntime(bundleRoot);

    if (opts.runtimeOnlySmoke) {
      console.log("[portable-pack] 仅运行时冒烟模式完成。");
      return;
    }

    fs.copyFileSync(opts.exe, path.join(bundleRoot, "Prophex.exe"));

    const zipName = `${bundleName}.zip`;
    const zipPath = path.join(outputDir, zipName);
    const checksumPath = path.join(outputDir, "SHA256SUMS.txt");
    fs.rmSync(zipPath, { force: true });

    console.log(`[portable-pack] 正在压缩生成 ${zipName}…`);
    runSync(tarBinary(), ["-a", "-cf", zipPath, bundleName], { cwd: stagingParent });

    const sizeMb = (fs.statSync(zipPath).size / 1024 / 1024).toFixed(1);
    const hash = sha256File(zipPath);
    fs.writeFileSync(checksumPath, `${hash}  ${zipName}\n`, "utf8");

    console.log(`[portable-pack] 完成：${path.relative(repoRoot, zipPath)}（${sizeMb} MB）`);
    console.log(`[portable-pack] SHA256：${hash}`);
  } finally {
    fs.rmSync(stagingParent, { recursive: true, force: true });
  }
}

main().catch((error) => fail(error instanceof Error ? error.message : String(error)));
