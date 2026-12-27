// vendor/ 是运行时 bundle 的落点：内容不入库，按清单下载、校验、解压。
import { spawnSync } from "node:child_process";
import { createHash } from "node:crypto";
import fs from "node:fs";
import http from "node:http";
import https from "node:https";
import path from "node:path";
import { Readable } from "node:stream";
import { pipeline } from "node:stream/promises";
import tls from "node:tls";
import { fileURLToPath } from "node:url";

const __filename = fileURLToPath(import.meta.url);
const __dirname = path.dirname(__filename);
const repoRoot = path.resolve(__dirname, "../..");
const bundleManifestPath = path.join(__dirname, "runtime-bundle.json");
const vendorRoot = path.join(repoRoot, "vendor");
const runtimeManifestPath = path.join(vendorRoot, "python", "windows-x64", "manifest.json");
const wheelhouseManifestPath = path.join(vendorRoot, "wheels", "windows-x64", "manifest.json");
const vendorPython = path.join(vendorRoot, "python", "windows-x64", "tools", "python.exe");
const downloadDir = path.join(repoRoot, ".runtime", "tmp", "runtime-bundle");

function fail(message) {
  console.error(`[runtime-bundle] ${message}`);
  process.exit(1);
}

function readJson(filePath) {
  try {
    return JSON.parse(fs.readFileSync(filePath, "utf8").replace(/^\uFEFF/, ""));
  } catch (error) {
    fail(`无法读取 ${filePath}：${error.message}`);
  }
}

function isFile(filePath) {
  try {
    return fs.statSync(filePath).isFile();
  } catch {
    return false;
  }
}

function formatBytes(bytes) {
  if (!Number.isFinite(bytes) || bytes <= 0) return "未知大小";
  return `${(bytes / 1024 / 1024).toFixed(1)} MB`;
}

function installedRuntime() {
  if (!isFile(vendorPython) || !isFile(runtimeManifestPath) || !isFile(wheelhouseManifestPath)) return null;
  return {
    pythonVersion: readJson(runtimeManifestPath).pythonVersion ?? null,
    wheelhouseFingerprint: readJson(wheelhouseManifestPath).fingerprint ?? null,
  };
}

function sha256File(filePath) {
  return new Promise((resolve, reject) => {
    const hash = createHash("sha256");
    const stream = fs.createReadStream(filePath);
    stream.on("data", (chunk) => hash.update(chunk));
    stream.on("error", reject);
    stream.on("end", () => resolve(hash.digest("hex")));
  });
}

function systemRoot() {
  return process.env.SystemRoot ?? process.env.windir ?? "C:\\Windows";
}

function findExecutable(candidates) {
  for (const candidate of candidates) {
    const result = spawnSync(candidate, ["--version"], { stdio: "ignore" });
    if (result.status === 0) return candidate;
  }
  return null;
}

function curlBinary() {
  return process.platform === "win32"
    ? findExecutable([path.join(systemRoot(), "System32", "curl.exe"), "curl.exe"])
    : findExecutable(["curl"]);
}

function tarBinary() {
  return process.platform === "win32"
    ? findExecutable([path.join(systemRoot(), "System32", "tar.exe"), "tar.exe"])
    : findExecutable(["tar"]);
}

function detectProxy() {
  for (const name of ["HTTPS_PROXY", "https_proxy", "HTTP_PROXY", "http_proxy"]) {
    const value = process.env[name];
    if (value) return value;
  }
  if (process.platform !== "win32") return null;
  const result = spawnSync(
    "reg.exe",
    ["query", "HKCU\\Software\\Microsoft\\Windows\\CurrentVersion\\Internet Settings"],
    { encoding: "utf8" },
  );
  if (result.status !== 0 || !/ProxyEnable\s+REG_DWORD\s+0x1\b/.test(result.stdout)) return null;
  const match = /ProxyServer\s+REG_SZ\s+(.+)/.exec(result.stdout);
  if (!match) return null;
  const raw = match[1].trim();
  let server = raw;
  if (raw.includes("=")) {
    const entries = raw.split(";").map((entry) => entry.split("="));
    server =
      entries.find(([scheme]) => scheme === "https")?.[1] ?? entries.find(([scheme]) => scheme === "http")?.[1] ?? "";
  }
  if (!server) return null;
  return /^[a-z]+:\/\//i.test(server) ? server : `http://${server}`;
}

function downloadWithCurl(url, destination, proxy) {
  const curl = curlBinary();
  if (!curl) return false;
  const args = [
    "-L",
    "--fail",
    "--retry",
    "3",
    "--retry-delay",
    "2",
    "--connect-timeout",
    "30",
    "--silent",
    "--show-error",
    "-o",
    destination,
  ];
  if (proxy) args.push("-x", proxy);
  args.push(url);
  return spawnSync(curl, args, { stdio: "inherit" }).status === 0;
}

function openProxyTunnel(proxyUrl, targetHost, targetPort) {
  return new Promise((resolve, reject) => {
    const parsedProxy = new URL(proxyUrl);
    const proxyPort = Number(parsedProxy.port) || (parsedProxy.protocol === "https:" ? 443 : 80);
    const headers = { Host: `${targetHost}:${targetPort}` };
    if (parsedProxy.username || parsedProxy.password) {
      const credentials = `${decodeURIComponent(parsedProxy.username)}:${decodeURIComponent(parsedProxy.password)}`;
      headers["Proxy-Authorization"] = `Basic ${Buffer.from(credentials).toString("base64")}`;
    }
    const requester = parsedProxy.protocol === "https:" ? https : http;
    const req = requester.request({
      host: parsedProxy.hostname,
      port: proxyPort,
      method: "CONNECT",
      path: `${targetHost}:${targetPort}`,
      headers,
      timeout: 30_000,
    });
    req.once("connect", (res, socket) => {
      if (res.statusCode !== 200) {
        socket.destroy();
        reject(new Error(`Proxy CONNECT failed with HTTP ${res.statusCode}`));
        return;
      }
      resolve(socket);
    });
    req.once("timeout", () => req.destroy(new Error("Proxy CONNECT timed out")));
    req.once("error", reject);
    req.end();
  });
}

async function downloadViaProxy(url, destination, proxyUrl, redirectsLeft = 5) {
  const target = new URL(url);
  if (target.protocol === "https:") {
    const port = Number(target.port) || 443;
    const tunnel = await openProxyTunnel(proxyUrl, target.hostname, port);
    const tlsSocket = tls.connect({ socket: tunnel, servername: target.hostname });
    const response = await new Promise((resolve, reject) => {
      const req = https.request(
        {
          hostname: target.hostname,
          port,
          path: `${target.pathname}${target.search}`,
          method: "GET",
          createConnection: () => tlsSocket,
          timeout: 60_000,
        },
        resolve,
      );
      req.once("timeout", () => req.destroy(new Error("Proxy download timed out")));
      req.once("error", reject);
      req.end();
    });
    const status = response.statusCode ?? 0;
    if (status >= 300 && status < 400 && response.headers.location && redirectsLeft > 0) {
      response.resume();
      const nextUrl = new URL(response.headers.location, target).toString();
      await downloadViaProxy(nextUrl, destination, proxyUrl, redirectsLeft - 1);
      return;
    }
    if (status < 200 || status >= 300) {
      response.resume();
      throw new Error(`HTTP ${status} ${response.statusMessage ?? ""}`.trim());
    }
    await pipeline(response, fs.createWriteStream(destination));
    return;
  }
  const parsedProxy = new URL(proxyUrl);
  const response = await new Promise((resolve, reject) => {
    const req = http.request(
      {
        host: parsedProxy.hostname,
        port: Number(parsedProxy.port) || 80,
        path: url,
        method: "GET",
        headers: { Host: target.host },
        timeout: 60_000,
      },
      resolve,
    );
    req.once("timeout", () => req.destroy(new Error("Proxy download timed out")));
    req.once("error", reject);
    req.end();
  });
  const status = response.statusCode ?? 0;
  if (status >= 300 && status < 400 && response.headers.location && redirectsLeft > 0) {
    response.resume();
    const nextUrl = new URL(response.headers.location, target).toString();
    await downloadViaProxy(nextUrl, destination, proxyUrl, redirectsLeft - 1);
    return;
  }
  if (status < 200 || status >= 300) {
    response.resume();
    throw new Error(`HTTP ${status} ${response.statusMessage ?? ""}`.trim());
  }
  await pipeline(response, fs.createWriteStream(destination));
}

async function downloadWithNode(url, destination, proxy) {
  if (proxy) {
    await downloadViaProxy(url, destination, proxy);
    return;
  }
  const response = await fetch(url, { redirect: "follow", signal: AbortSignal.timeout(300_000) });
  if (!response.ok || !response.body) {
    throw new Error(`HTTP ${response.status} ${response.statusText}`);
  }
  await pipeline(Readable.fromWeb(response.body), fs.createWriteStream(destination));
}

function cleanupStaleVendorDirs(logger) {
  if (!fs.existsSync(downloadDir)) return;
  for (const entry of fs.readdirSync(downloadDir, { withFileTypes: true })) {
    if (!entry.isDirectory() || !entry.name.startsWith("stale-")) continue;
    const stalePath = path.join(downloadDir, entry.name);
    try {
      fs.rmSync(stalePath, { recursive: true, force: true });
    } catch (error) {
      logger.warn?.(`[runtime-bundle] 清理过期临时目录失败 ${stalePath}：${error.message}`);
    }
  }
}

function extractZip(zipPath, destination) {
  const tar = tarBinary();
  if (!tar) throw new Error("找不到 tar，无法解压运行时 bundle。");
  const result = spawnSync(tar, ["-xf", zipPath, "-C", destination], { stdio: "inherit" });
  if (result.status !== 0) throw new Error("解压运行时 bundle 失败。");
}

function bundleSources(bundle) {
  if (!Array.isArray(bundle.sources) || bundle.sources.length === 0) {
    fail("runtime-bundle.json 缺少 sources 列表。");
  }
  return bundle.sources.map((source, index) => {
    if (
      !source ||
      typeof source.url !== "string" ||
      !/^https?:\/\//.test(source.url) ||
      !/^[0-9a-f]{64}$/.test(source.sha256 ?? "") ||
      !Number.isInteger(source.sizeBytes) ||
      source.sizeBytes <= 0
    ) {
      fail(`runtime-bundle.json 的第 ${index + 1} 个 source 缺少合法的 url、sha256 或 sizeBytes。`);
    }
    return source;
  });
}

async function verifyZipAgainstSource(zipPath, source) {
  const actualSize = fs.statSync(zipPath).size;
  if (actualSize !== source.sizeBytes) {
    throw new Error(`体积不符：期望 ${source.sizeBytes}，实际 ${actualSize}`);
  }
  const actualHash = await sha256File(zipPath);
  if (actualHash !== source.sha256) {
    throw new Error(`SHA-256 校验失败：期望 ${source.sha256}，实际 ${actualHash}`);
  }
}

async function fetchVerifiedSource(source, zipPath, proxy) {
  let downloaded = downloadWithCurl(source.url, zipPath, proxy);
  if (!downloaded) {
    try {
      await downloadWithNode(source.url, zipPath, proxy);
      downloaded = true;
    } catch (error) {
      throw new Error(`下载失败：${error.message}`);
    }
  }
  if (!downloaded) {
    throw new Error("curl 与 Node 内置下载均失败");
  }
  await verifyZipAgainstSource(zipPath, source);
}

function swapVendorFromStaging(staging, logger) {
  const staleDir = path.join(downloadDir, `stale-${Date.now()}`);
  const movedOld = [];
  const movedNew = [];
  try {
    for (const relative of ["python", "wheels"]) {
      const target = path.join(vendorRoot, relative);
      if (fs.existsSync(target)) {
        fs.mkdirSync(staleDir, { recursive: true });
        const backup = path.join(staleDir, relative);
        fs.renameSync(target, backup);
        movedOld.push([target, backup]);
      }
    }
    for (const relative of ["python", "wheels"]) {
      fs.renameSync(path.join(staging, "vendor", relative), path.join(vendorRoot, relative));
      movedNew.push(relative);
    }
    logger.log(`[runtime-bundle] 已替换本地运行时；旧目录备份到 ${staleDir}。`);
  } catch (error) {
    for (const relative of movedNew) {
      try {
        fs.rmSync(path.join(vendorRoot, relative), { recursive: true, force: true });
      } catch (rollbackError) {
        logger.log(`[runtime-bundle] 回滚新目录 ${relative} 失败：${rollbackError.message}`);
      }
    }
    for (const [target, backup] of movedOld) {
      if (!fs.existsSync(target) && fs.existsSync(backup)) {
        try {
          fs.renameSync(backup, target);
        } catch (rollbackError) {
          logger.log(`[runtime-bundle] 回滚旧目录 ${target} 失败：${rollbackError.message}`);
        }
      }
    }
    throw error;
  }
}

export async function ensureRuntimeBundle(logger = console) {
  const bundle = readJson(bundleManifestPath);
  const sources = bundleSources(bundle);

  const installed = installedRuntime();
  if (installed) {
    const samePython = installed.pythonVersion === bundle.pythonVersion;
    const sameWheelhouse =
      !bundle.wheelhouseFingerprint || installed.wheelhouseFingerprint === bundle.wheelhouseFingerprint;
    if (samePython && sameWheelhouse) {
      logger.log(`[runtime-bundle] 已就绪（Python ${installed.pythonVersion}）。`);
      return false;
    }
    logger.log("[runtime-bundle] 本地运行时与清单不一致，准备重新下载。");
  }

  fs.mkdirSync(downloadDir, { recursive: true });
  const zipName = path.basename(new URL(sources[0].url).pathname) || "prophex-runtime.zip";
  const manualZipPath = path.join(downloadDir, zipName);
  const proxy = detectProxy();
  if (proxy) logger.log(`[runtime-bundle] 使用代理 ${proxy}`);

  let sourceZip = null;
  if (fs.existsSync(manualZipPath)) {
    for (const source of sources) {
      try {
        await verifyZipAgainstSource(manualZipPath, source);
        sourceZip = manualZipPath;
        logger.log(`[runtime-bundle] 复用已下载并通过校验的 ${manualZipPath}。`);
        break;
      } catch (error) {
        logger.log(`[runtime-bundle] 现有 ${manualZipPath} 不匹配源：${error.message}`);
      }
    }
    if (!sourceZip) {
      logger.log(`[runtime-bundle] 现有 ${manualZipPath} 未通过校验；保留原文件并重新下载临时副本。`);
    }
  }

  const failures = [];
  if (!sourceZip) {
    for (let index = 0; index < sources.length; index += 1) {
      const source = sources[index];
      const candidatePath = path.join(downloadDir, `${zipName}.download-${process.pid}-${index}`);
      logger.log(
        `[runtime-bundle] 正在从源 ${index + 1}/${sources.length} 下载 Windows 运行时（${formatBytes(source.sizeBytes)}）：${source.url}`,
      );
      fs.rmSync(candidatePath, { force: true });
      try {
        await fetchVerifiedSource(source, candidatePath, proxy);
        sourceZip = candidatePath;
        break;
      } catch (error) {
        const message = error instanceof Error ? error.message : String(error);
        failures.push(`${source.url}：${message}`);
        fs.rmSync(candidatePath, { force: true });
        logger.log(`[runtime-bundle] 源 ${index + 1} 校验失败，尝试下一个源：${message}`);
      }
    }
  }
  if (!sourceZip) {
    fail(
      `所有运行时源均失败：\n- ${failures.join("\n- ")}\n` +
        `可设置 HTTPS_PROXY 后重试，或手动下载后放到 ${manualZipPath}（需匹配清单体积与 SHA-256）。`,
    );
  }

  logger.log("[runtime-bundle] 校验通过，正在解压。");
  const staging = path.join(downloadDir, `extract-${process.pid}`);
  fs.rmSync(staging, { recursive: true, force: true });
  fs.mkdirSync(staging, { recursive: true });
  try {
    extractZip(sourceZip, staging);
    for (const relative of ["vendor/python", "vendor/wheels"]) {
      if (!fs.existsSync(path.join(staging, ...relative.split("/")))) {
        throw new Error(`运行时 bundle 缺少 ${relative}。`);
      }
    }
    fs.mkdirSync(vendorRoot, { recursive: true });
    swapVendorFromStaging(staging, logger);
  } catch (error) {
    fs.rmSync(staging, { recursive: true, force: true });
    if (sourceZip !== manualZipPath) fs.rmSync(sourceZip, { force: true });
    fail(error.message);
  }
  fs.rmSync(staging, { recursive: true, force: true });
  if (sourceZip !== manualZipPath) fs.rmSync(sourceZip, { force: true });
  cleanupStaleVendorDirs(logger);
  logger.log(`[runtime-bundle] 已就绪（Python ${bundle.pythonVersion}）。`);
  return true;
}

const invokedDirectly = process.argv[1] && path.resolve(process.argv[1]) === __filename;
if (invokedDirectly) {
  ensureRuntimeBundle().catch((error) => fail(error.message));
}
