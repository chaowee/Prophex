import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";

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
const colocatedTestHelperPattern = /(?:^|\/)[^/]*-(?:test-helper|test-harness|test-utils|test-fixture)\.(?:ts|tsx)$/;

function isTestFile(rel) {
  if (rel.startsWith("apps/gateway/tests/")) return true;
  if (rel.startsWith("apps/web/src/ui/testing/") || rel === "apps/web/src/test-setup.ts") return true;
  if (/\.(?:test|spec)\.(?:ts|tsx)$/.test(rel) || /\.node-test\.mjs$/.test(rel)) return true;
  return colocatedTestHelperPattern.test(rel);
}
// .py 预算 750 按 `ruff format` 实测校准：它的重排是**机械换行**，同样的逻辑内容
// 按官方风格展开后整体长约 20%（实测 93/135 个文件、净 +2675 行，语义未变——
// 由 196 项测试与 mypy strict 佐证）。预算衡量的是复杂度，不是格式化膨胀。
// ⚠️ 改动本数值必须同步改
// scripts/gates/gate-contract.node-test.mjs，否则门禁契约测试会失败。
const defaultLimits = { ".py": 750, ".ts": 500, ".tsx": 500, ".css": 600, ".mjs": 500, ".rs": 650 };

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

for (const root of sourceRoots) {
  for (const filePath of walk(path.join(repoRoot, root))) {
    const extension = path.extname(filePath);
    const defaultLimit = defaultLimits[extension];
    if (!defaultLimit) continue;

    const file = relative(filePath);
    const contents = fs.readFileSync(filePath, "utf8");
    const lines = lineCount(contents);
    if (!isTestFile(file) && lines > defaultLimit) {
      violations.push(`${file}: ${lines} lines exceeds its ${defaultLimit}-line budget`);
    }

    if (file.includes("/services/") && extension === ".py") {
      const packageMatch = file.match(/\/prophex_gateway\/services\/([a-z0-9_]+)\//);
      if (packageMatch) {
        const sourcePkg = packageMatch[1];
        if (!servicePackageEdges.has(sourcePkg)) {
          servicePackageEdges.set(sourcePkg, new Map());
        }
        for (const match of contents.matchAll(servicePackageImportPattern)) {
          const targetPkg = match[1];
          if (targetPkg === sourcePkg) continue;
          const outMap = servicePackageEdges.get(sourcePkg);
          if (!outMap.has(targetPkg)) {
            outMap.set(targetPkg, file);
          }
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
        file.endsWith("/services/market/helpers.py") ||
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
  utils: 0,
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

if (violations.length > 0) {
  throw new Error(`Maintainability check failed:\n${violations.join("\n")}`);
}

console.log("Maintainability check passed.");
