// 将 FastAPI OpenAPI 响应体 Schema 渲染为 TypeScript 响应契约模块。
// 与 `generate-contracts.mjs` 协同工作，避免前端 *-client.ts 手工抄写网关响应接口。

import { buildUnionLookup, resolveSchemaToTs } from "./openapi-request-contracts.mjs";

export const RESPONSE_SCHEMA_SPECS = [
  { schemaName: "PriceAlertResponse", exportName: "PriceAlertItem" },
  { schemaName: "ReportPlanOutcome", exportName: "ReportPlanOutcomeResponse" },
  { schemaName: "SignalEvent", exportName: "SignalEventResponse" },
  { schemaName: "PersonaViewPoint", exportName: "PersonaViewPointResponse" },
  { schemaName: "PersonaView", exportName: "PersonaViewResponse", optionalFields: ["cited_asset_ids"] },
  { schemaName: "ReportDigest", exportName: "ReportDigestSections" },
  { schemaName: "PriceLadderItem", exportName: "PriceLadderItemResponse" },
  { schemaName: "PositionResult", exportName: "ReportPositionResult" },
  { schemaName: "ReportBackgroundProvenance", exportName: "ReportBackgroundProvenance" },
  { schemaName: "ReportDegradation", exportName: "ReportDegradation" },
  {
    schemaName: "ReportRecognizedStructureEntry",
    exportName: "ReportRecognizedStructureEntry",
    optionalFields: ["bars_ago"],
  },
  { schemaName: "ReportUserDecision", exportName: "ReportUserDecisionResponse" },
];

function sanitizeSchemaName(name) {
  const cleaned = name.replace(/[^A-Za-z0-9_]/g, "_");
  return /^[0-9]/.test(cleaned) ? `_${cleaned}` : cleaned;
}

function isNullableSchema(schema) {
  return Array.isArray(schema?.anyOf) && schema.anyOf.some((branch) => branch?.type === "null");
}

const RESPONSE_OPTIONAL_FIELDS = {
  SettingsData: new Set(["capabilities"]),
  DiagnosticsSummary: new Set(["market_egress"]),
  DiagnosticCheck: new Set(["checked_at", "reason"]),
  SystemLogEntry: new Set(["context"]),
  RuntimeCapabilities: new Set(["chat_vision_models"]),
};

function compareCodeUnits(left, right) {
  return left < right ? -1 : left > right ? 1 : 0;
}

export function renderResponseContractsModule(responseSchemas, unionSources) {
  const knownUnions = new Set(Object.keys(unionSources));
  const legacySpecs = new Map(RESPONSE_SCHEMA_SPECS.map((spec) => [spec.schemaName, spec]));
  const schemaExportByName = {};
  const usedExportNames = new Set();
  for (const schemaName of Object.keys(responseSchemas).sort(compareCodeUnits)) {
    if (knownUnions.has(schemaName)) continue;
    const exportName = legacySpecs.get(schemaName)?.exportName ?? sanitizeSchemaName(schemaName);
    if (usedExportNames.has(exportName)) {
      throw new Error(`Response schema export name collision: ${exportName}`);
    }
    usedExportNames.add(exportName);
    schemaExportByName[schemaName] = exportName;
  }

  const usedImports = new Set();
  const context = {
    knownUnions,
    usedImports,
    unionByValues: buildUnionLookup(unionSources),
    schemaExportByName,
  };

  const blocks = [];
  for (const spec of RESPONSE_SCHEMA_SPECS) {
    const schema = responseSchemas[spec.schemaName];
    if (!schema || typeof schema !== "object") {
      throw new Error(`Missing OpenAPI response schema: ${spec.schemaName}`);
    }
    const optionalOverrides = new Set(spec.optionalFields ?? []);
    const propLines = [];
    for (const [propName, propSchema] of Object.entries(schema.properties ?? {})) {
      const tsType = resolveSchemaToTs(propSchema, context);
      // 响应字段若在 Pydantic 中非可空（不含 null 分支）且非历史兼容可缺省字段，序列化时必定出现。
      const isOptional = isNullableSchema(propSchema) || optionalOverrides.has(propName);
      propLines.push(`  ${propName}${isOptional ? "?" : ""}: ${tsType};`);
    }
    blocks.push(`export interface ${spec.exportName} {\n${propLines.join("\n")}\n}`);
  }

  for (const [schemaName, schema] of Object.entries(responseSchemas).sort(([a], [b]) => compareCodeUnits(a, b))) {
    if (knownUnions.has(schemaName) || legacySpecs.has(schemaName)) continue;
    const exportName = schemaExportByName[schemaName];
    if (schema.type === "object" && schema.properties && Object.keys(schema.properties).length > 0) {
      // 响应模型默认按完整序列化（response_model_exclude_unset 不为真），声明了默认值的字段也会出现；
      // 少数明确为旧网关兼容而可缺省的字段仍保留可选标记。
      const optionalFields = RESPONSE_OPTIONAL_FIELDS[schemaName] ?? new Set();
      const propLines = Object.entries(schema.properties).map(([propName, propSchema]) => {
        const tsType = resolveSchemaToTs(propSchema, context);
        return `  ${propName}${optionalFields.has(propName) ? "?" : ""}: ${tsType};`;
      });
      blocks.push(`export interface ${exportName} {\n${propLines.join("\n")}\n}`);
    } else {
      blocks.push(`export type ${exportName} = ${resolveSchemaToTs(schema, context)};`);
    }
  }

  const lines = ["// 由 `pnpm run contracts:generate` 从 FastAPI OpenAPI 自动生成，请勿手改。", ""];
  if (usedImports.size > 0) {
    const sorted = [...usedImports].sort();
    lines.push(`import type { ${sorted.join(", ")} } from "./gateway-contracts";`);
    lines.push("");
  }
  lines.push(blocks.join("\n\n"));
  lines.push("");
  return lines.join("\n");
}
