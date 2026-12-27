// 链外依赖漏洞审计：Python 查 OSV（锁文件里每个精确版本），npm 走 pnpm audit。
// 不增加 15 段门禁，避免改动已钉死的段序；CI 与本地发布前单独执行。
import { spawnSync } from "node:child_process";
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";

const repoRoot = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "../..");
const lockPath = path.join(repoRoot, "apps", "gateway", "requirements-lock.txt");
const OSV_BATCH_URL = "https://api.osv.dev/v1/querybatch";

function parsePythonLock() {
  const entries = [];
  for (const line of fs.readFileSync(lockPath, "utf8").split(/\r?\n/)) {
    const trimmed = line.trim();
    if (!trimmed || trimmed.startsWith("#")) continue;
    const match = /^([A-Za-z0-9_.-]+)==([^\s]+)(?:\s+--hash=sha256:[0-9a-f]{64})?$/.exec(trimmed);
    if (!match) {
      throw new Error(`Malformed requirements-lock line: ${trimmed}`);
    }
    entries.push({ name: match[1], version: match[2] });
  }
  return entries;
}

async function auditPython() {
  const entries = parsePythonLock();
  const response = await fetch(OSV_BATCH_URL, {
    method: "POST",
    headers: { "content-type": "application/json" },
    body: JSON.stringify({
      queries: entries.map((entry) => ({
        package: { name: entry.name, ecosystem: "PyPI" },
        version: entry.version,
      })),
    }),
    signal: AbortSignal.timeout(30_000),
  });
  if (!response.ok) {
    throw new Error(`OSV query failed with HTTP ${response.status}`);
  }
  const payload = await response.json();
  const findings = [];
  (payload.results ?? []).forEach((result, index) => {
    for (const vuln of result.vulns ?? []) {
      findings.push(`${entries[index].name}==${entries[index].version}: ${vuln.id}`);
    }
  });
  return findings;
}

function auditNpm() {
  const result = spawnSync("pnpm audit --prod --json", {
    cwd: repoRoot,
    encoding: "utf8",
    shell: true,
  });
  let payload;
  try {
    payload = JSON.parse(result.stdout || "{}");
  } catch {
    throw new Error(`pnpm audit did not return JSON:\n${result.stderr || result.stdout}`);
  }
  const totals = payload.metadata?.vulnerabilities ?? {};
  const count = Object.values(totals).reduce((sum, value) => sum + Number(value || 0), 0);
  if (result.status !== 0 || count > 0) {
    const advisories = Object.values(payload.advisories ?? {})
      .map((advisory) => `${advisory.module_name}: ${advisory.title} (${advisory.severity})`)
      .join("\n");
    throw new Error(`pnpm audit found ${count} vulnerabilities${advisories ? `:\n${advisories}` : ""}`);
  }
  return count;
}

try {
  const pythonFindings = await auditPython();
  const npmCount = auditNpm();
  if (pythonFindings.length > 0) {
    throw new Error(`OSV found vulnerabilities:\n- ${pythonFindings.join("\n- ")}`);
  }
  console.log(`Dependency audit passed (Python lock: 0, npm prod: ${npmCount}).`);
} catch (error) {
  console.error(`[dependencies:audit] ${error instanceof Error ? error.message : String(error)}`);
  process.exit(1);
}
