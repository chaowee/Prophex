import { spawnSync } from "node:child_process";
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath, pathToFileURL } from "node:url";

import { renderRequestContractsModule, REQUEST_SCHEMA_SPECS } from "./openapi-request-contracts.mjs";
import { renderResponseContractsModule, RESPONSE_SCHEMA_SPECS } from "./openapi-response-contracts.mjs";

const __filename = fileURLToPath(import.meta.url);
const __dirname = path.dirname(__filename);
const repoRoot = path.resolve(__dirname, "../..");
const outputPath = path.join(repoRoot, "apps", "web", "src", "generated", "gateway-contracts.ts");
const indicatorOutputPath = path.join(repoRoot, "apps", "web", "src", "generated", "gateway-indicator-contracts.ts");
const requestOutputPath = path.join(repoRoot, "apps", "web", "src", "generated", "gateway-request-contracts.ts");
const responseOutputPath = path.join(repoRoot, "apps", "web", "src", "generated", "gateway-response-contracts.ts");
const prettierConfigPath = path.join(repoRoot, ".prettierrc.json");
const prettierModulePath = path.join(repoRoot, "apps", "web", "node_modules", "prettier", "index.mjs");

function resolvePythonExecutable() {
  const managedWin = path.join(repoRoot, ".runtime", "python", "windows-x64", "venv", "Scripts", "python.exe");
  if (fs.existsSync(managedWin)) return managedWin;
  const managedPosix = path.join(repoRoot, ".runtime", "python", "venv", "bin", "python");
  if (fs.existsSync(managedPosix)) return managedPosix;
  return process.platform === "win32" ? "python" : "python3";
}

const PYTHON_EXTRACTOR = `
import json
from typing import get_args
from fastapi.openapi.utils import get_openapi

from prophex_gateway.api.routers import (
    alerts,
    chart_objects,
    chat,
    debug,
    market,
    market_data,
    market_stream,
    recognition,
    reports,
    research,
    settings,
    system,
    tasks,
    watchlist,
)
from prophex_gateway import __version__
from prophex_gateway.contracts import SHARED_CONSTANTS
from prophex_gateway.localization import OutputLanguage
from prophex_gateway.models import (
    alerts as alert_models,
    chart_objects as chart_models,
    common as common_models,
    levels as level_models,
    market as market_models,
    market_store as market_store_models,
    recognition as recognition_models,
    report_outcome as outcome_models,
    reports as report_models,
    research as research_models,
    research_sync as research_sync_models,
    settings as settings_models,
    tasks as task_models,
    technical as technical_models,
)
from prophex_gateway.services.deterministic import helpers as deterministic_helpers
from prophex_gateway.services.prompt_builder import persona_layers

routes = [
    *market.router.routes,
    *settings.router.routes,
    *tasks.router.routes,
    *reports.router.routes,
    *research.router.routes,
    *chat.router.routes,
    *chart_objects.router.routes,
    *alerts.router.routes,
    *recognition.router.routes,
    *market_data.router.routes,
    *watchlist.router.routes,
    *debug.router.routes,
    *system.router.routes,
]
openapi = get_openapi(title="Prophex Gateway", version=__version__, routes=routes)
schemas = openapi["components"]["schemas"]

chart_params = openapi["paths"]["/api/v1/market/symbol/{symbol}/chart"]["get"]["parameters"]
limit_schema = next(p["schema"] for p in chart_params if p["name"] == "limit")


def field_bounds(schema_name: str, prop_name: str) -> dict[str, int]:
    prop = schemas[schema_name]["properties"][prop_name]
    return {"min": int(prop["minimum"]), "max": int(prop["maximum"])}


layer_by_name = {layer.key: layer.audience for layer in persona_layers._LAYERS}
technical_audience = {
    "technical_appendix": "technical" if layer_by_name["technical_appendix"] == frozenset({"Technical"}) else "all",
    "market_facts": "technical" if layer_by_name["market_facts"] == frozenset({"Technical"}) else "all",
}

stream_reasons = [
    market_stream._invalid_subscription_event()["reason"],
    market_stream._auth_failed_event()["reason"],
    market_stream._server_busy_event()["reason"],
]

payload = {
    "unions": {
        "MarketDataSource": list(get_args(market_models.MarketDataSource)),
        "OutputLanguage": list(get_args(OutputLanguage)),
        "StatusCode": [item.value for item in common_models.StatusCode],
        "ChartAssetKind": list(get_args(chart_models.ChartAssetKind)),
        "MarketLevelKind": list(get_args(level_models.LevelKind)),
        "ReportStatus": list(get_args(report_models.ReportStatus)),
        "ReportOutcomeStatus": list(get_args(outcome_models.ReportOutcomeStatus)),
        "SignalCategory": list(get_args(report_models.SignalCategory)),
        "SignalDirection": list(get_args(report_models.SignalDirection)),
        "SignalStrength": list(get_args(report_models.SignalStrength)),
        "PromptTemplateGroupId": list(get_args(settings_models.PromptTemplateGroupId)),
        "CoreWorkflowStep": list(get_args(task_models.CoreWorkflowStep)),
        "RoleProfileId": list(get_args(task_models.RoleProfileId)),
        "PlanSetup": list(get_args(report_models.PlanSetup)),
        "PlanRulingState": list(get_args(report_models.PlanRulingState)),
        "PlanTriggerState": list(get_args(report_models.PlanTriggerState)),
        "PlanCurrentPricingState": list(get_args(report_models.PlanCurrentPricingState)),
        "PlanTargetSource": list(get_args(report_models.PlanTargetSource)),
        "PlanTargetRole": list(get_args(report_models.PlanTargetRole)),
        "PlanMapAlignment": list(get_args(report_models.PlanMapAlignment)),
        "PriceLadderRole": list(get_args(report_models.PriceLadderRole)),
        "ReferenceAlignment": list(get_args(report_models.ReferenceAlignment)),
        "AlignmentSide": list(get_args(report_models.AlignmentSide)),
        "EmaTopology": list(get_args(report_models.EmaTopology)),
        "AlignmentVsMain": list(get_args(report_models.AlignmentVsMain)),
        "IndicatorId": list(get_args(technical_models.IndicatorId)),
        "IndicatorGroup": list(get_args(technical_models.IndicatorGroup)),
        "IndicatorPane": list(get_args(technical_models.IndicatorPane)),
        "IndicatorMode": list(get_args(technical_models.IndicatorMode)),
        "IndicatorPresetId": list(get_args(technical_models.IndicatorPresetId)),
        "WindowGapReason": list(get_args(market_store_models.WindowGapReason)),
        "PriceAlertSourceKind": list(get_args(alert_models.PriceAlertSourceKind)),
        "PriceAlertTriggerMode": list(get_args(alert_models.PriceAlertTriggerMode)),
        "PriceAlertCondition": list(get_args(alert_models.PriceAlertCondition)),
        "PriceAlertStatus": list(get_args(alert_models.PriceAlertStatus)),
        "RecognitionCategory": list(get_args(recognition_models.RecognitionCategory)),
        "RecognitionScale": list(get_args(recognition_models.RecognitionScale)),
        "RecognitionDirection": list(get_args(recognition_models.RecognitionDirection)),
        "RecognitionState": list(get_args(recognition_models.RecognitionState)),
        "RecognitionScanStatus": list(get_args(recognition_models.RecognitionScanStatus)),
        "RecognitionIntrabarStatus": list(get_args(recognition_models.RecognitionIntrabarStatus)),
        "HarmonicRatioKey": list(get_args(recognition_models.HarmonicRatioKey)),
        "HarmonicFamily": list(get_args(recognition_models.HarmonicFamily)),
        "ResearchLensId": list(get_args(research_models.ResearchLensId)),
        "ResearchDocumentStatus": list(get_args(research_models.ResearchDocumentStatus)),
        "ResearchPulsePillar": list(get_args(research_models.ResearchPulsePillar)),
        "StrategicGuardrailStatus": list(get_args(research_models.StrategicGuardrailStatus)),
        "ReportUserDecisionStatus": list(get_args(research_models.ReportUserDecisionStatus)),
        "MacroRegimeLabel": list(get_args(research_models.MacroRegimeLabel)),
        "MacroPressureLabel": list(get_args(research_models.MacroPressureLabel)),
        "ResearchUpstreamSource": list(get_args(research_models.ResearchUpstreamSource)),
        "ResearchSourceHealth": list(get_args(research_models.ResearchSourceHealth)),
        "ResearchSyncJobKind": list(get_args(research_sync_models.ResearchSyncJobKind)),
        "ResearchSyncJobStatus": list(get_args(research_sync_models.ResearchSyncJobStatus)),
        "ResearchSyncJobStage": list(get_args(research_sync_models.ResearchSyncJobStage)),
        "ResearchSyncJobSourceStatus": list(get_args(research_sync_models.ResearchSyncJobSourceStatus)),
        "AnalogPresetId": list(get_args(research_models.AnalogPresetId)),
        "PositionActionKind": list(get_args(research_models.PositionActionKind)),
        "NarrativeVerificationStatus": list(get_args(research_models.NarrativeVerificationStatus)),
        "EvidenceAlertSeverity": list(get_args(research_models.EvidenceAlertSeverity)),
    },
    "tuples": {
        "ANALYSIS_TIMEFRAMES": list(get_args(task_models.AnalysisTimeframe)),
        "CANDLE_SIGNAL_NAMES": list(get_args(technical_models.CandleSignalName)),
        "MARKET_STREAM_CONNECTION_REASONS": stream_reasons,
    },
    "bounds": {
        "chart_limit": {
            "min": int(limit_schema["minimum"]),
            "max": int(limit_schema["maximum"]),
        },
        "fields": {
            "queue_timeout_seconds": field_bounds("WorkflowDefaults", "queue_timeout_seconds"),
            "provider_request_timeout_seconds": field_bounds("WorkflowDefaults", "provider_request_timeout_seconds"),
            "analysis_global_timeout_seconds": field_bounds("WorkflowDefaults", "analysis_global_timeout_seconds"),
            "gateway_sync_interval_seconds": field_bounds("SystemSettings", "gateway_sync_interval_seconds"),
        },
        "watchlist_max_symbols": int(schemas["MarketDownloadRequest"]["properties"]["symbols"]["maxItems"]),
    },
    "shared": SHARED_CONSTANTS,
    "technical_audience": technical_audience,
    "sentinels": {
        "digest_uncovered": report_models.DIGEST_UNCOVERED_SENTINEL,
        "observation_zone_plan_basis": deterministic_helpers.OBSERVATION_ZONE_PLAN_BASIS,
        "invalidation_level_plan_basis": deterministic_helpers.INVALIDATION_LEVEL_PLAN_BASIS,
    },
    "request_schemas": {
        name: schemas[name]
        for name in ${JSON.stringify(REQUEST_SCHEMA_SPECS.map((entry) => entry.schemaName))}
    },
    "response_schemas": {
        name: schemas[name]
        for name in (
            "AnalysisReport",
            "ReportListItem",
            "RecognitionItem",
            "RecognitionScanResponse",
            *${JSON.stringify(RESPONSE_SCHEMA_SPECS.map((entry) => entry.schemaName))},
        )
    },
}
print(json.dumps(payload, ensure_ascii=False))
`;

export function extractGatewayContracts() {
  const pythonExe = resolvePythonExecutable();
  const gatewaySrc = path.join(repoRoot, "apps", "gateway", "src");
  const env = {
    ...process.env,
    PYTHONPATH: process.env.PYTHONPATH ? `${gatewaySrc}${path.delimiter}${process.env.PYTHONPATH}` : gatewaySrc,
    PYTHONIOENCODING: "utf-8",
  };
  const result = spawnSync(pythonExe, ["-c", PYTHON_EXTRACTOR], {
    cwd: repoRoot,
    env,
    encoding: "utf8",
  });
  if (result.status !== 0) {
    throw new Error(`Python contract extraction failed:\n${result.stderr || result.stdout}`);
  }
  return JSON.parse(result.stdout);
}

function renderUnion(name, values) {
  return `export type ${name} = ${values.map((v) => JSON.stringify(v)).join(" | ")};`;
}

function renderTypeScriptModule(data) {
  const lines = [
    "// 由 `pnpm run contracts:generate` 从 FastAPI OpenAPI 与 `shared_constants.json` 自动生成，请勿手改。",
    "",
  ];

  for (const [name, values] of Object.entries(data.unions)) {
    lines.push(renderUnion(name, values));
  }
  lines.push("");

  lines.push(`export const ANALYSIS_TIMEFRAMES = ${JSON.stringify(data.tuples.ANALYSIS_TIMEFRAMES)} as const;`);
  lines.push("export type AnalysisTimeframe = (typeof ANALYSIS_TIMEFRAMES)[number];");
  lines.push("");

  lines.push(`export const CANDLE_SIGNAL_NAMES = ${JSON.stringify(data.tuples.CANDLE_SIGNAL_NAMES)} as const;`);
  lines.push("export type CandleSignalName = (typeof CANDLE_SIGNAL_NAMES)[number];");
  lines.push("");

  lines.push(
    `export const MARKET_STREAM_CONNECTION_REASONS = ${JSON.stringify(data.tuples.MARKET_STREAM_CONNECTION_REASONS)} as const;`,
  );
  lines.push("export type MarketStreamConnectionReason = (typeof MARKET_STREAM_CONNECTION_REASONS)[number];");
  lines.push("");

  lines.push(`export const CHART_REQUEST_MIN_LIMIT = ${data.bounds.chart_limit.min};`);
  lines.push(`export const CHART_REQUEST_MAX_LIMIT = ${data.bounds.chart_limit.max};`);
  lines.push(`export const WATCHLIST_MAX_SYMBOLS = ${data.bounds.watchlist_max_symbols};`);
  lines.push(`export const GATEWAY_FIELD_BOUNDS = ${JSON.stringify(data.bounds.fields, null, 2)} as const;`);
  lines.push("");

  const retracementNums = data.shared.fibonacci.retracement_levels.map(Number);
  const extensionNums = data.shared.fibonacci.extension_levels.map(Number);
  const fibFanNums = data.shared.fans.fib_fan_levels.map(Number);
  const gannItems = data.shared.fans.gann_slope_multipliers.map((item) => ({
    label: item.label,
    multiplier: Number(item.multiplier),
  }));

  lines.push(`export const RETRACEMENT_LEVELS: readonly number[] = ${JSON.stringify(retracementNums)};`);
  lines.push(`export const EXTENSION_LEVELS: readonly number[] = ${JSON.stringify(extensionNums)};`);
  lines.push(
    `export const GANN_SLOPE_MULTIPLIERS: ReadonlyArray<{ label: string; multiplier: number }> = [\n${gannItems
      .map((item) => `  ${JSON.stringify(item)},`)
      .join("\n")}\n];`,
  );
  lines.push(`export const FIB_FAN_LEVELS: readonly number[] = ${JSON.stringify(fibFanNums)};`);
  lines.push("");

  lines.push(
    `export const REQUIRED_ASSET_ANCHOR_COUNTS: Record<ChartAssetKind, number> = ${JSON.stringify(data.shared.chart_assets.required_anchor_counts, null, 2)};`,
  );
  lines.push("");

  lines.push(`export const HARMONIC_BAND_TOLERANCE = ${data.shared.harmonics.band_tolerance};`);
  lines.push(
    `export const HARMONIC_BANDS: Record<HarmonicFamily, Partial<Record<HarmonicRatioKey, readonly [number, number]>>> = ${JSON.stringify(data.shared.harmonics.bands, null, 2)};`,
  );
  lines.push("");

  const refEntries = Object.entries(data.shared.timeframes.reference_map)
    .map(([key, vals]) => `  ${JSON.stringify(key)}: ${JSON.stringify(vals)},`)
    .join("\n");
  lines.push(
    `export const ANALYSIS_REFERENCE_TIMEFRAME_MAP: Record<AnalysisTimeframe, AnalysisTimeframe[]> = {\n${refEntries}\n};`,
  );
  lines.push(
    `export const ANALYSIS_OBJECTIVE_TIMEFRAME_MAP: Record<AnalysisTimeframe, AnalysisTimeframe | null> = ${JSON.stringify(data.shared.timeframes.objective_map, null, 2)};`,
  );
  lines.push("");

  lines.push('export type TechnicalInputSection = "technical_appendix" | "market_facts";');
  lines.push('export type TechnicalInputAudience = "technical" | "all";');
  const techSpecs = data.shared.technical_inputs.map((item) => `  ${JSON.stringify(item)},`).join("\n");
  lines.push(`export const TECHNICAL_INPUT_SPECS = [\n${techSpecs}\n] as const;`);
  lines.push(
    `export const TECHNICAL_INPUT_AUDIENCE: Record<TechnicalInputSection, TechnicalInputAudience> = ${JSON.stringify(data.technical_audience, null, 2)};`,
  );
  lines.push("");

  lines.push(`export const DIGEST_UNCOVERED_SENTINEL = ${JSON.stringify(data.sentinels.digest_uncovered)};`);
  lines.push(
    `export const OBSERVATION_ZONE_PLAN_BASIS = ${JSON.stringify(data.sentinels.observation_zone_plan_basis)};`,
  );
  lines.push(
    `export const INVALIDATION_LEVEL_PLAN_BASIS = ${JSON.stringify(data.sentinels.invalidation_level_plan_basis)};`,
  );
  lines.push("");

  return lines.join("\n");
}

function renderIndicatorContractsModule(data) {
  const lines = [
    "// 由 `pnpm run contracts:generate` 从 `shared_constants.json` 自动生成，请勿手改。",
    "",
    'import type { IndicatorGroup, IndicatorId, IndicatorPane, IndicatorPresetId } from "./gateway-contracts";',
    "",
    `export const INDICATOR_MAX_PARAM = ${data.shared.indicators.max_param};`,
    "export interface IndicatorCatalogSpec {",
    "  readonly id: IndicatorId;",
    "  readonly label: string;",
    "  readonly group: IndicatorGroup;",
    "  readonly pane: IndicatorPane;",
    "  readonly min_params: number;",
    "  readonly max_params: number;",
    "  readonly float_slots: readonly number[];",
    "  readonly max_float: number | null;",
    "  readonly default_params: readonly number[];",
    "  readonly supports_divergence: boolean;",
    "}",
  ];
  const catalogRows = data.shared.indicators.catalog
    .map((item) =>
      JSON.stringify([
        item.id,
        item.label,
        item.group,
        item.pane,
        item.min_params,
        item.max_params,
        item.float_slots,
        item.max_float,
        item.default_params,
        item.supports_divergence,
      ]),
    )
    .map((row) => `  ${row},`)
    .join("\n");
  lines.push(
    "const INDICATOR_CATALOG_ROWS: ReadonlyArray<readonly [IndicatorId, string, IndicatorGroup, IndicatorPane, number, number, readonly number[], number | null, readonly number[], boolean]> = [",
  );
  lines.push(catalogRows);
  lines.push("];");
  lines.push(
    "export const INDICATOR_CATALOG: readonly IndicatorCatalogSpec[] = INDICATOR_CATALOG_ROWS.map(([id, label, group, pane, min_params, max_params, float_slots, max_float, default_params, supports_divergence]) => ({ id, label, group, pane, min_params, max_params, float_slots, max_float, default_params, supports_divergence }));",
  );
  const presetRows = data.shared.indicators.preset.map((item) => `  ${JSON.stringify(item)},`).join("\n");
  lines.push(
    `export const PRESET_INDICATORS: ReadonlyArray<{ readonly type: IndicatorId; readonly params: readonly number[] }> = [\n${presetRows}\n];`,
  );
  const presetMapEntries = Object.entries(data.shared.indicators.presets)
    .map(([key, items]) => `  ${JSON.stringify(key)}: ${JSON.stringify(items)},`)
    .join("\n");
  lines.push(
    `export const INDICATOR_PRESETS: Record<IndicatorPresetId, ReadonlyArray<{ readonly type: IndicatorId; readonly params: readonly number[] }>> = {\n${presetMapEntries}\n};`,
  );
  lines.push("");
  return lines.join("\n");
}

async function formatGeneratedSource(raw, targetPath) {
  const prettierConfig = JSON.parse(fs.readFileSync(prettierConfigPath, "utf8"));
  const prettier = await import(pathToFileURL(prettierModulePath).href);
  return prettier.format(raw, { ...prettierConfig, filepath: targetPath });
}

export async function buildGatewayContractsSource(data = extractGatewayContracts()) {
  return formatGeneratedSource(renderTypeScriptModule(data), outputPath);
}

export async function buildGatewayIndicatorContractsSource(data = extractGatewayContracts()) {
  return formatGeneratedSource(renderIndicatorContractsModule(data), indicatorOutputPath);
}

export async function buildGatewayRequestContractsSource(data = extractGatewayContracts()) {
  const unionSources = {
    ...data.unions,
    AnalysisTimeframe: data.tuples.ANALYSIS_TIMEFRAMES,
  };
  return formatGeneratedSource(renderRequestContractsModule(data.request_schemas, unionSources), requestOutputPath);
}

export async function buildGatewayResponseContractsSource(data = extractGatewayContracts()) {
  const unionSources = {
    ...data.unions,
    AnalysisTimeframe: data.tuples.ANALYSIS_TIMEFRAMES,
  };
  return formatGeneratedSource(renderResponseContractsModule(data.response_schemas, unionSources), responseOutputPath);
}

async function syncTargetFile(filePath, expected, checkOnly) {
  if (checkOnly) {
    if (!fs.existsSync(filePath)) {
      console.error(`Missing generated contract file: ${filePath}. Run 'pnpm run contracts:generate'.`);
      process.exit(1);
    }
    const actual = fs.readFileSync(filePath, "utf8").replace(/\r\n/g, "\n");
    if (actual !== expected) {
      console.error(
        `Generated contract file drifted from backend OpenAPI / shared_constants.json: ${filePath}. Run 'pnpm run contracts:generate'.`,
      );
      process.exit(1);
    }
    return;
  }
  fs.mkdirSync(path.dirname(filePath), { recursive: true });
  fs.writeFileSync(filePath, expected, "utf8");
  console.log(`Generated ${path.relative(repoRoot, filePath).replaceAll(path.sep, "/")}`);
}

async function main() {
  const checkOnly = process.argv.includes("--check");
  const data = extractGatewayContracts();
  const [expectedContracts, expectedIndicators, expectedRequests, expectedResponses] = await Promise.all([
    buildGatewayContractsSource(data),
    buildGatewayIndicatorContractsSource(data),
    buildGatewayRequestContractsSource(data),
    buildGatewayResponseContractsSource(data),
  ]);
  await syncTargetFile(outputPath, expectedContracts, checkOnly);
  await syncTargetFile(indicatorOutputPath, expectedIndicators, checkOnly);
  await syncTargetFile(requestOutputPath, expectedRequests, checkOnly);
  await syncTargetFile(responseOutputPath, expectedResponses, checkOnly);
}

const invokedDirectly = process.argv[1] && path.resolve(process.argv[1]) === path.resolve(__filename);
if (invokedDirectly) {
  await main();
}
