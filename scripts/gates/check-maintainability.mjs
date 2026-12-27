import { spawnSync } from "node:child_process";
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";

import { analyzeWebComplexity } from "./analyze-web-complexity.mjs";

const repoRoot = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "../..");
// sourceRoots 覆盖生产源码与脚本树（门禁脚本同样受预算与边界约束）；
// 测试文件与测试脚手架按 `isTestFile` 豁免单文件行数上限，避免为过行预算被迫拆碎测试套件。
const sourceRoots = [
  "apps/desktop/src-tauri/src",
  "apps/gateway/src",
  "apps/gateway/tests",
  "apps/web/src",
  "apps/web/scripts",
  "scripts",
];
const colocatedTestHelperPattern =
  /(?:^|\/)[^/]*-(?:test-helper|test-harness|test-utils|test-fixture|test-wrapper)\.(?:ts|tsx)$/;

function isTestFile(rel) {
  if (rel.startsWith("apps/gateway/tests/")) return true;
  if (rel.startsWith("apps/web/src/ui/testing/") || rel === "apps/web/src/test-setup.ts") return true;
  if (/\.(?:test|spec)\.(?:ts|tsx)$/.test(rel) || /\.node-test\.mjs$/.test(rel)) return true;
  return colocatedTestHelperPattern.test(rel);
}

// 生成物按输入展开，行数取决于契约/词表规模而非手写复杂度，不纳入单文件行预算。
const GENERATED_FILES = new Set([
  "apps/gateway/src/prophex_gateway/contracts/generated.py",
  "apps/gateway/src/prophex_gateway/contracts/desktop_copy_generated.py",
  "apps/desktop/src-tauri/src/desktop_copy_generated.rs",
  "apps/desktop/splash/copy.generated.js",
]);

function isGeneratedFile(rel) {
  return GENERATED_FILES.has(rel) || rel.startsWith("apps/web/src/generated/");
}
// .py 预算 750 按 `ruff format` 展开后的机械换行校准，预算衡量复杂度而非格式化膨胀。
// ⚠️ 改动本数值必须同步改
// scripts/gates/gate-contract.node-test.mjs，否则门禁契约测试会失败。
const defaultLimits = { ".py": 750, ".ts": 500, ".tsx": 500, ".css": 600, ".mjs": 500, ".rs": 650 };
const COMPLEXITY_LIMITS = {
  backendBranches: 35,
  backendLines: 150,
  webBranches: 35,
  webHookLines: 200,
};
const complexityBaselinePath = path.join(repoRoot, "scripts", "gates", "complexity-baseline.json");
const pythonComplexityAnalyzerPath = path.join(repoRoot, "scripts", "gates", "analyze_python_complexity.py");

function walk(directory) {
  return fs.readdirSync(directory, { withFileTypes: true }).flatMap((entry) => {
    const resolved = path.join(directory, entry.name);
    return entry.isDirectory() ? walk(resolved) : [resolved];
  });
}

function relative(filePath) {
  return path.relative(repoRoot, filePath).replaceAll(path.sep, "/");
}

function lineCount(contents) {
  if (contents === "") return 0;
  const lines = contents.split(/\r?\n/);
  return /\r?\n$/.test(contents) ? lines.length - 1 : lines.length;
}

const violations = [];
const servicePackageEdges = new Map();
const servicePackageImportPattern = /^\s*(?:from|import)\s+prophex_gateway\.services\.([a-z0-9_]+)\b/gm;
const relativeServiceImportPattern = /^\s*from\s+(\.+)([A-Za-z0-9_.]*)\s+import\b/gm;
const serviceMarker = "/prophex_gateway/services/";

function relativeServiceTarget(file, dots, module) {
  const markerIndex = file.indexOf(serviceMarker);
  if (markerIndex < 0) return null;
  const parts = file.slice(markerIndex + serviceMarker.length).split("/");
  const baseParts = parts.slice(0, -1);
  const levelsUp = dots.length - 1;
  if (levelsUp > baseParts.length) return null;
  const base = baseParts.slice(0, baseParts.length - levelsUp);
  const moduleParts = module ? module.split(".").filter(Boolean) : [];
  const target = [...base, ...moduleParts];
  return target.length > 0 ? target[0] : null;
}

for (const root of sourceRoots) {
  for (const filePath of walk(path.join(repoRoot, root))) {
    const extension = path.extname(filePath);
    const defaultLimit = defaultLimits[extension];
    if (!defaultLimit) continue;

    const file = relative(filePath);
    const contents = fs.readFileSync(filePath, "utf8");
    const lines = lineCount(contents);
    if (!isTestFile(file) && !isGeneratedFile(file) && lines > defaultLimit) {
      violations.push(`${file}: ${lines} lines exceeds its ${defaultLimit}-line budget`);
    }

    if (file.includes("/services/") && extension === ".py") {
      const packageMatch = file.match(/\/prophex_gateway\/services\/([a-z0-9_]+)\//);
      if (packageMatch) {
        const sourcePkg = packageMatch[1];
        if (!servicePackageEdges.has(sourcePkg)) {
          servicePackageEdges.set(sourcePkg, new Map());
        }
        const targets = [...contents.matchAll(servicePackageImportPattern)].map((match) => match[1]);
        for (const match of contents.matchAll(relativeServiceImportPattern)) {
          const targetPkg = relativeServiceTarget(file, match[1], match[2]);
          if (targetPkg) targets.push(targetPkg);
        }
        for (const targetPkg of targets) {
          if (targetPkg === sourcePkg) continue;
          const outMap = servicePackageEdges.get(sourcePkg);
          if (!outMap.has(targetPkg)) {
            outMap.set(targetPkg, file);
          }
        }
        if (sourcePkg !== "market" && sourcePkg !== "market_store" && targets.includes("market_store")) {
          violations.push(
            `${file}: only services/market may import services.market_store (storage implementation boundary)`,
          );
        }
      }
      if (/from typing import[^\n]*\bTYPE_CHECKING\b|from typing import \([^)]*\bTYPE_CHECKING\b/m.test(contents)) {
        violations.push(`${file}: service type dependencies must use services/infra/protocols.py, not TYPE_CHECKING`);
      }
      if (/^\s*(?:from|import)\s+prophex_gateway\.api\b/m.test(contents)) {
        violations.push(`${file}: services must not depend on prophex_gateway.api`);
      }
      if (/\bHTTPException\b/.test(contents)) {
        violations.push(`${file}: services must not depend on HTTPException`);
      }
      if (/\b__getattr__\b/.test(contents)) {
        violations.push(`${file}: services must not use dynamic __getattr__ dispatch`);
      }
      if (/^\s*#\s*ruff:\s*noqa\b/m.test(contents)) {
        violations.push(`${file}: services must not use file-level ruff noqa`);
      }
      if (/^class\s+\w*Mixin\b/m.test(contents)) {
        violations.push(`${file}: services must use explicit collaborators, not mixins`);
      }
    }

    if (file.includes("/api/routers/") && extension === ".py" && /runtime\.storage\b/.test(contents)) {
      violations.push(`${file}: routers must not access runtime.storage directly`);
    }
    if (
      file.includes("/api/routers/") &&
      extension === ".py" &&
      /^\s*(?:from|import)\s+prophex_gateway\.services\.(?:market_store|infra\.storage)\b/m.test(contents)
    ) {
      violations.push(`${file}: routers must not import storage implementations directly`);
    }

    if (
      file.includes("/api/routers/") &&
      extension === ".py" &&
      (/from prophex_gateway\.services\.[\w.]+ import\s*\([^)]*\b_[a-z]/.test(contents) ||
        /from prophex_gateway\.services\.[\w.]+ import\s+_[a-z]/.test(contents))
    ) {
      violations.push(`${file}: routers must not import private service symbols`);
    }

    if (
      extension === ".py" &&
      (file.endsWith("/services/analysis/analysis_orchestrator_service.py") ||
        file.endsWith("/services/analysis/orchestrator_workflow.py") ||
        file.endsWith("/services/analysis/orchestrator_personas.py") ||
        file.endsWith("/services/analysis/orchestrator_finalizer.py"))
    ) {
      if (/def\s+\w+\([^\n]*\*args[^\n]*\*\*kwargs/.test(contents)) {
        violations.push(`${file}: orchestration collaborators must use explicit method signatures`);
      }
    }

    if (
      extension === ".py" &&
      (file.endsWith("/services/analysis/pop_validator_service.py") ||
        file.endsWith("/services/prompt_builder/pop_normalizer.py") ||
        file.endsWith("/services/infra/provider_registry_service.py") ||
        file.endsWith("/services/infra/protocols.py") ||
        file.endsWith("/services/analysis/orchestrator_types.py") ||
        file.endsWith("/services/market/market_formatting.py") ||
        file.endsWith("/services/market/sentiment_snapshot.py") ||
        file.endsWith("/services/market/market_sentiment.py"))
    ) {
      if (/\bAny\b/.test(contents)) {
        violations.push(`${file}: typed normalization boundaries must not use Any`);
      }
      if (/\bpersona_results:\s*list\b(?!\s*\[)/.test(contents)) {
        violations.push(`${file}: persona result collections must declare their element type`);
      }
    }
  }
}

const visitState = new Map();
const activeStack = [];
const reportedCycles = new Set();

function detectServiceCycles(pkg) {
  visitState.set(pkg, "visiting");
  activeStack.push(pkg);
  const neighbors = servicePackageEdges.get(pkg);
  if (neighbors) {
    for (const [target, sampleFile] of neighbors.entries()) {
      const state = visitState.get(target);
      if (state === "visiting") {
        const cycleStart = activeStack.indexOf(target);
        const cycleNodes = [...activeStack.slice(cycleStart), target];
        const canonical = [...cycleNodes.slice(0, -1)].sort().join("->");
        if (!reportedCycles.has(canonical)) {
          reportedCycles.add(canonical);
          violations.push(`${sampleFile}: service package cycle detected (${cycleNodes.join(" -> ")})`);
        }
      } else if (!state) {
        detectServiceCycles(target);
      }
    }
  }
  activeStack.pop();
  visitState.set(pkg, "visited");
}

for (const pkg of [...servicePackageEdges.keys()].sort()) {
  if (!visitState.has(pkg)) {
    detectServiceCycles(pkg);
  }
}

const uiRoots = [path.join(repoRoot, "apps/web/src/ui"), path.join(repoRoot, "apps/web/src/app")];
const uiLayerRanks = {
  tokens: 0,
  lib: 1,
  primitives: 2,
  notifications: 2,
  streams: 2,
  patterns: 3,
  domains: 3,
  pages: 4,
  app: 5,
};
function isUiProductionFile(filePath) {
  const rel = relative(filePath);
  if (!/\.(?:ts|tsx)$/.test(rel)) return false;
  return !isTestFile(rel);
}

function uiLayerOf(relPath) {
  if (relPath.startsWith("apps/web/src/app/")) return "app";
  const match = relPath.match(/^apps\/web\/src\/ui\/([^/]+)\//);
  return match ? match[1] : null;
}

const uiProductionFiles = uiRoots.flatMap((root) => walk(root)).filter(isUiProductionFile);
const uiFileSet = new Set(uiProductionFiles.map((filePath) => path.resolve(filePath)));

function resolveUiModule(fromFile, specifier) {
  let candidateBase = null;
  if (specifier.startsWith("@/")) {
    candidateBase = path.resolve(repoRoot, "apps/web/src", specifier.slice(2));
  } else if (specifier.startsWith(".")) {
    candidateBase = path.resolve(path.dirname(fromFile), specifier);
  }
  if (!candidateBase) return null;
  for (const candidate of [
    candidateBase,
    `${candidateBase}.ts`,
    `${candidateBase}.tsx`,
    path.join(candidateBase, "index.ts"),
    path.join(candidateBase, "index.tsx"),
  ]) {
    if (uiFileSet.has(candidate)) return candidate;
  }
  return null;
}

const uiRuntimeEdges = new Map();
const tsImportPattern = /(?:import|export)\s+(?!type\b)[\s\S]*?from\s+["']([^"']+)["']/g;
const tsAnyImportPattern = /(?:import|export)\s+[\s\S]*?from\s+["']([^"']+)["']/g;

for (const filePath of uiProductionFiles) {
  const absFrom = path.resolve(filePath);
  const relFrom = relative(absFrom);
  const fromLayer = uiLayerOf(relFrom);
  const fromRank = fromLayer !== null ? uiLayerRanks[fromLayer] : undefined;
  const contents = fs.readFileSync(absFrom, "utf8");

  for (const match of contents.matchAll(tsAnyImportPattern)) {
    const resolved = resolveUiModule(absFrom, match[1]);
    if (!resolved || resolved === absFrom) continue;
    const relTarget = relative(resolved);
    const targetLayer = uiLayerOf(relTarget);
    const targetRank = targetLayer !== null ? uiLayerRanks[targetLayer] : undefined;
    if (
      fromLayer &&
      targetLayer &&
      fromLayer !== targetLayer &&
      fromRank !== undefined &&
      targetRank !== undefined &&
      targetRank >= fromRank
    ) {
      violations.push(
        `${relFrom}: ui/${fromLayer} must not depend on sibling or higher layer ui/${targetLayer} (${relTarget})`,
      );
    }
  }

  const runtimeTargets = [];
  for (const match of contents.matchAll(tsImportPattern)) {
    const resolved = resolveUiModule(absFrom, match[1]);
    if (resolved && resolved !== absFrom) runtimeTargets.push(resolved);
  }
  uiRuntimeEdges.set(absFrom, runtimeTargets);
}

const uiVisitState = new Map();
const uiStack = [];
const reportedUiCycles = new Set();

function detectUiCycles(node) {
  uiVisitState.set(node, "visiting");
  uiStack.push(node);
  for (const target of uiRuntimeEdges.get(node) ?? []) {
    const state = uiVisitState.get(target);
    if (state === "visiting") {
      const start = uiStack.indexOf(target);
      const cycle = [...uiStack.slice(start), target].map((item) => relative(item));
      const canonical = [...cycle.slice(0, -1)].sort().join("->");
      if (!reportedUiCycles.has(canonical)) {
        reportedUiCycles.add(canonical);
        violations.push(`${relative(node)}: web UI module cycle detected (${cycle.join(" -> ")})`);
      }
    } else if (!state) {
      detectUiCycles(target);
    }
  }
  uiStack.pop();
  uiVisitState.set(node, "visited");
}

for (const node of [...uiRuntimeEdges.keys()].sort()) {
  if (!uiVisitState.has(node)) {
    detectUiCycles(node);
  }
}

// 页面目录之间不得互引：共享模块进 ui/domains 或 ui/lib，避免页面彼此绑死。
const uiPagesRoot = path.join(repoRoot, "apps/web/src/ui/pages");
const pageImportPattern = /(?:import|export)\s+[\s\S]*?from\s+["']([^"']+)["']|import\s*\(\s*["']([^"']+)["']\s*\)/g;

function pageScopeOf(relPath) {
  const match = relPath.match(/^apps\/web\/src\/ui\/pages\/([^/]+)(?:\/|$)/);
  return match ? match[1] : null;
}

function resolvePageImportTarget(fromFile, specifier) {
  if (specifier.startsWith("@/")) {
    return path.resolve(repoRoot, "apps/web/src", specifier.slice(2));
  }
  if (specifier.startsWith(".")) {
    return path.resolve(path.dirname(fromFile), specifier);
  }
  return null;
}

for (const filePath of walk(uiPagesRoot)) {
  if (!/\.(?:ts|tsx)$/.test(filePath)) continue;
  const relFrom = relative(filePath);
  const fromPage = pageScopeOf(relFrom);
  if (!fromPage) continue;
  const contents = fs.readFileSync(filePath, "utf8");
  for (const match of contents.matchAll(pageImportPattern)) {
    const specifier = match[1] ?? match[2];
    if (!specifier) continue;
    const target = resolvePageImportTarget(filePath, specifier);
    if (!target) continue;
    const targetPage = pageScopeOf(relative(target));
    if (targetPage && targetPage !== fromPage) {
      violations.push(
        `${relFrom}: ui/pages/${fromPage} must not import ui/pages/${targetPage} (${specifier}); extract the shared module to ui/domains or ui/lib`,
      );
    }
  }
}

function pythonComplexityReport() {
  const candidates = [
    process.env.PROPHEX_PYTHON,
    path.join(repoRoot, ".runtime", "python", "windows-x64", "venv", "Scripts", "python.exe"),
    "python",
  ].filter(Boolean);
  const failures = [];
  for (const candidate of candidates) {
    const result = spawnSync(candidate, [pythonComplexityAnalyzerPath, repoRoot], {
      encoding: "utf8",
      maxBuffer: 64 * 1024 * 1024,
    });
    if (result.error || result.status !== 0) {
      failures.push(`${candidate}: ${result.error?.message ?? result.stderr ?? `exit ${result.status}`}`);
      continue;
    }
    try {
      return JSON.parse(result.stdout);
    } catch (error) {
      failures.push(`${candidate}: invalid JSON (${error.message})`);
    }
  }
  throw new Error(`Could not run Python complexity analyzer:\n- ${failures.join("\n- ")}`);
}

function complexityKey(entry) {
  return `${entry.file}::${entry.name}`;
}

function checkComplexityGroup(label, actual, baseline, compare) {
  const baselineByKey = new Map(baseline.map((entry) => [complexityKey(entry), entry]));
  const actualByKey = new Map(actual.map((entry) => [complexityKey(entry), entry]));
  for (const entry of actual) {
    const allowed = baselineByKey.get(complexityKey(entry));
    if (!allowed) {
      violations.push(
        `${entry.file}:${entry.line} ${entry.name} exceeds the ${label} budget and is absent from complexity-baseline.json`,
      );
      continue;
    }
    compare(entry, allowed);
  }
  for (const entry of baseline) {
    if (!actualByKey.has(complexityKey(entry))) {
      violations.push(
        `${entry.file} ${entry.name} is listed in complexity-baseline.json but no longer exceeds the ${label} budget; remove the stale entry`,
      );
    }
  }
}

const complexityBaseline = JSON.parse(fs.readFileSync(complexityBaselinePath, "utf8"));
const pythonComplexity = pythonComplexityReport();
for (const violation of pythonComplexity.lock_storage_violations ?? []) {
  violations.push(`${violation.file}:${violation.line} storage call while holding a service lock: ${violation.call}`);
}
for (const violation of pythonComplexity.clock_bypass_violations ?? []) {
  violations.push(
    `${violation.file}:${violation.line} direct system-time call must use an injected Clock: ${violation.call}`,
  );
}
checkComplexityGroup(
  "backend function complexity",
  pythonComplexity.offenders,
  complexityBaseline.python ?? [],
  (entry, allowed) => {
    if (entry.branches > COMPLEXITY_LIMITS.backendBranches && entry.branches > allowed.branches) {
      violations.push(
        `${entry.file}:${entry.line} ${entry.name} branch count increased from baseline ${allowed.branches} to ${entry.branches}`,
      );
    }
    if (entry.lines > COMPLEXITY_LIMITS.backendLines && entry.lines > allowed.lines) {
      violations.push(
        `${entry.file}:${entry.line} ${entry.name} line count increased from baseline ${allowed.lines} to ${entry.lines}`,
      );
    }
  },
);

const webComplexity = analyzeWebComplexity(repoRoot);
checkComplexityGroup(
  "web function branch complexity",
  webComplexity.offenders,
  complexityBaseline.web ?? [],
  (entry, allowed) => {
    if (entry.branches > allowed.branches) {
      violations.push(
        `${entry.file}:${entry.line} ${entry.name} branch count increased from baseline ${allowed.branches} to ${entry.branches}`,
      );
    }
  },
);
checkComplexityGroup(
  "web hook length",
  webComplexity.hookOffenders,
  complexityBaseline.webHooks ?? [],
  (entry, allowed) => {
    if (entry.lines > allowed.lines) {
      violations.push(
        `${entry.file}:${entry.line} ${entry.name} line count increased from baseline ${allowed.lines} to ${entry.lines}`,
      );
    }
  },
);

if (violations.length > 0) {
  throw new Error(`Maintainability check failed:\n${violations.join("\n")}`);
}

console.log("Maintainability check passed.");
